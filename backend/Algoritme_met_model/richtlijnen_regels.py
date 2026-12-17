"""Eenvoudige overwegingsboom voor longadenocarcinoom, geen gevalideerd behandeladvies.

Alle opties vragen beoordeling van operabiliteit, contra-indicaties en behandelwens.
De regels volgen de projectrichtlijnen. Aannames voor dit project:
- de tumordiameter is gelijk aan de SLD van de eerste scan;
- stadium IIIB/IIIC is niet resectabel, IIIA wel (tenzij 'resectable' anders zegt).
De leeftijdsweging in de kosten is een zelfgekozen demoregel.
Bronnen: Richtlijnendatabase NSCLC, modules operabiliteit, perioperatieve therapie,
leeftijd/performance status, EGFR en eerstelijns immunotherapie.
"""
from math import isfinite


def beoordeel_patient(p):
    # Ontbrekende databasewaarden blijven onbekend, nooit automatisch 0 of negatief.
    p = dict(p)
    for naam in ('histology', 'tumor_stage', 'performance_status', 'EGFR',
                 'EGFR_mutation', 'actionable_driver', 'PD_L1_percent'):
        waarde = p.get(naam)
        if (isinstance(waarde, str) and waarde.strip().lower() in ('', 'unknown', 'onbekend', 'missing', 'n/a')) or (
                isinstance(waarde, float) and not isfinite(waarde)):
            p[naam] = None
    r = dict(status='beoordeling_nodig', opties=[], ontbreekt=[], uitleg=[],
             missing_info=False, clinical_review_required=True, recidiefrisico_meegenomen=False)

    def ontbreekt(*namen):
        nieuw = [naam for naam in namen if p.get(naam) is None and naam not in r['ontbreekt']]
        if nieuw:
            r['ontbreekt'].extend(nieuw)
            r['status'] = 'onvoldoende_informatie'
            r['missing_info'] = True
            r['uitleg'].append('Missing info: ' + ', '.join(nieuw) +
                '. Demo rekent voorwaardelijk door; geschiktheid is niet vastgesteld.')
        return any(p.get(naam) is None for naam in namen)

    def optie(code, uitleg):
        r['opties'].append(dict(code=code, uitleg=uitleg, niveau='beoordeling_nodig', bron=None))

    # 1. Alleen adenocarcinoom.
    if ontbreekt('histology'):
        return r
    if str(p['histology']).strip().lower() not in (
            'adenocarcinoma', 'adenocarcinoom', 'nsclc adenocarcinoma', 'nsclc adenocarcinoom'):
        r.update(status='ongeldig_voor_model', uitleg=['Alleen longadenocarcinoom valt binnen dit model.'])
        return r
    if ontbreekt('tumor_stage'):
        return r
    ontbreekt('performance_status')
    ecog, pd = p.get('performance_status'), p.get('PD_L1_percent')
    if ecog is not None and (type(ecog) is not int or ecog not in range(5)):
        raise ValueError('ECOG moet een geheel getal van 0 t/m 4 zijn')
    if pd is not None and (type(pd) not in (int, float) or not isfinite(pd) or not 0 <= pd <= 100):
        raise ValueError('PD-L1 moet tussen 0 en 100 liggen')
    stadium = str(p['tumor_stage']).strip().upper()
    groepen = [('I', 'IA', 'IA1', 'IA2', 'IA3', 'IB'), ('II', 'IIA', 'IIB'),
               ('III', 'IIIA', 'IIIB', 'IIIC'), ('IV', 'IVA', 'IVB')]
    groep = next((i for i, namen in enumerate(groepen, 1) if stadium in namen), None)
    if groep is None:
        r['status'] = 'buiten_scope'
        return r

    driver, egfr, mutatie = p.get('actionable_driver'), p.get('EGFR'), p.get('EGFR_mutation')
    if driver is not None and type(driver) is not bool:
        raise ValueError('actionable_driver moet True, False of None zijn')
    if egfr not in (None, 'positive', 'negative'):
        raise ValueError('EGFR moet positive, negative of None zijn')
    if mutatie is not None and (not isinstance(mutatie, str) or not mutatie.strip()):
        raise ValueError('EGFR_mutation moet tekst of None zijn')
    # Osimertinib geldt alleen voor deze twee mutaties op het EGFR-gen.
    specifiek = mutatie in ('exon19del', 'L858R')
    if (egfr == 'negative' and mutatie is not None) or (specifiek and driver is False):
        raise ValueError('Tegenstrijdige EGFR- en driveruitslagen')
    egfr_positief = specifiek or egfr == 'positive'

    def controleer_egfr():
        if not specifiek:
            ontbreekt('EGFR')
        if egfr == 'positive' and mutatie is None:
            ontbreekt('EGFR_mutation')

    fit = ecog is None or ecog <= 1  # onbekende conditie: voorwaardelijk doorrekenen

    # 2. Stadium I: operatie.
    if groep == 1:
        optie('operatie_beoordelen', 'Stadium I: operatie.')
        return r

    # 3. Stadium II en resectabel stadium III.
    resectabel = p.get('resectable')
    if resectabel is None:
        resectabel = stadium not in ('IIIB', 'IIIC')
    if groep == 2 or (groep == 3 and resectabel):
        if stadium == 'III':
            r['uitleg'].append('Substadium onbekend: gerekend als IIIA.')
        if not fit:
            optie('operatie_beoordelen', 'Operatie zonder chemotherapie (geen ECOG 0-1).')
            if groep == 3:
                optie('chemoradiotherapie_beoordelen', 'Richtlijn dekt stadium III met ECOG 2-4 niet.')
            return r
        controleer_egfr()
        diameter = p.get('tumor_diameter_mm')
        if diameter is not None and diameter > 40 and not egfr_positief:
            optie('neoadjuvant_chemo_immuno_operatie',
                  'Tumor >40 mm zonder EGFR-mutatie: chemo + immunotherapie, daarna operatie.')
        elif specifiek:
            optie('operatie_chemo_osimertinib', 'Operatie, chemotherapie en daarna osimertinib.')
        else:
            optie('operatie_adjuvante_chemo', 'Operatie, daarna chemotherapie.')
        return r

    # 4. Niet-resectabel stadium III.
    if groep == 3:
        if fit:
            controleer_egfr()
            if specifiek:
                optie('chemoradiotherapie_osimertinib', 'Chemoradiotherapie, daarna osimertinib.')
            else:
                optie('chemoradiotherapie_beoordelen', 'Niet-resectabel stadium III: chemoradiotherapie.')
        elif ecog >= 3 and egfr_positief:
            optie('EGFR_doelgerichte_therapie_beoordelen', 'ECOG 3-4: doelgerichte therapie kan helpen.')
        elif ecog >= 3:
            optie('ondersteunende_zorg_bespreken', 'ECOG 3-4 zonder EGFR-mutatie.')
        else:
            optie('bestraling_beoordelen', 'Richtlijn dekt niet-resectabel stadium III met ECOG 2 niet (demokeuze).')
        return r

    # 5. Stadium IV: eerst EGFR (of andere driver), daarna ECOG en PD-L1.
    if driver is not True:
        controleer_egfr()
    if egfr_positief or driver is True:
        # Osimertinib is bij exon19del/L858R direct de eerstelijnsbehandeling.
        optie('EGFR_doelgerichte_therapie_beoordelen' if specifiek else 'mutatiespecifieke_therapie_beoordelen',
              'Doelgerichte therapie (osimertinib bij exon19del/L858R).')
    elif ecog is not None and ecog >= 3:
        optie('ondersteunende_zorg_bespreken', 'ECOG 3-4 zonder behandelbare mutatie.')
    elif ecog == 2 and pd is not None and pd >= 50:
        optie('immunotherapie_mono_beoordelen', 'ECOG 2 en PD-L1 >=50%: immunotherapie zonder chemo.')
    elif ecog == 2:
        ontbreekt('PD_L1_percent')
        optie('chemo_ECOG2_beoordelen', 'ECOG 2 en PD-L1 <50%: chemotherapie.')
    else:
        ontbreekt('PD_L1_percent')
        if pd is not None and pd >= 50:
            optie('immunotherapie_mono_beoordelen', 'PD-L1 >=50%: immunotherapie alleen beoordelen.')
        optie('chemo_immunotherapie_niet_plaveiselcel', 'Chemotherapie + immunotherapie.')
        if ecog is None:
            optie('ondersteunende_zorg_bespreken', 'Als de onbekende conditie therapie niet toelaat.')
    if r['missing_info']:
        r['uitleg'].append('Voorwaardelijk scenario: ontbrekende gegevens kunnen de uitkomst veranderen.')
    return r

CODE_NAAR_PLAN = {
    'operatie_beoordelen': ['operatie'],
    'bestraling_beoordelen': ['bestraling'],
    'operatie_adjuvante_chemo': ['operatie', 'chemo'],
    'operatie_chemo_osimertinib': ['operatie', 'chemo', 'doelgericht'],
    'neoadjuvant_chemo_immuno_operatie': ['chemo', 'immunotherapie', 'operatie'],
    'chemoradiotherapie_beoordelen': ['chemo', 'bestraling'],
    'chemoradiotherapie_osimertinib': ['chemo', 'bestraling', 'doelgericht'],
    'EGFR_doelgerichte_therapie_beoordelen': ['doelgericht'] * 3,
    'mutatiespecifieke_therapie_beoordelen': ['doelgericht'] * 3,
    'immunotherapie_mono_beoordelen': ['immunotherapie'] * 3,
    'chemo_immunotherapie_niet_plaveiselcel': ['chemo', 'immunotherapie', 'immunotherapie'],
    'chemo_ECOG2_beoordelen': ['chemo', 'rust'],
    'ondersteunende_zorg_bespreken': ['rust'] * 3,
}

def kwetsbaarheid(p):
    """Zachte weging: factor >= 1 waarmee de MPC de toxiciteit opschaalt. Verzonnen demowaarden."""
    factor, uitleg = 1.0, []
    leeftijd = p.get('age_years')
    if isinstance(leeftijd, (int, float)):
        factor += 0.02 * max(0, leeftijd - 65)
    else:
        uitleg.append('Leeftijd onbekend: geen leeftijdsweging.')
    return round(min(factor, 2.0), 3), uitleg


def waarschuwingen(p):
    """Meldingen die de arts altijd moet zien."""
    leeftijd = p.get('age_years')
    if isinstance(leeftijd, (int, float)) and leeftijd > 75:
        return ['Patiënt is ouder dan 75 jaar: let op toxiciteit.']
    return []


def demo_treatment_plan(variables):
    """Zet het resultaat van beoordeel_patient om naar wat MPC.py verwacht."""
    leeg = dict(status='unavailable', plan=None, allowed_plans=[], alternatives=[], toxicity_factor=1.0,
                waarschuwingen=waarschuwingen(variables))
    r = beoordeel_patient(variables)
    # Ook onvolledige invoer mag scenario's vergelijken, met waarschuwing.
    plannen = [CODE_NAAR_PLAN[o['code']] for o in r['opties']]
    leeg.update(missing_info=r['missing_info'], ontbreekt=r['ontbreekt'],
                voorwaardelijk=r['missing_info'], clinical_review_required=True)
    factor, extra = kwetsbaarheid(variables)
    uitleg = '; '.join(r['uitleg'] + extra)
    if not plannen:
        reden = r['status'] + (f" ({', '.join(r['ontbreekt'])})" if r['ontbreekt'] else '')
        return dict(leeg, note=reden + (': ' + uitleg if uitleg else ''), explanation=uitleg)
    return dict(status='demo_only', plan=plannen[0], allowed_plans=plannen, alternatives=[],
                toxicity_factor=factor, waarschuwingen=leeg['waarschuwingen'], note=uitleg or r['status'], explanation=uitleg,
                missing_info=r['missing_info'], ontbreekt=r['ontbreekt'],
                voorwaardelijk=r['missing_info'], clinical_review_required=True)

if __name__ == '__main__':
    from pprint import pprint
    pprint(beoordeel_patient(dict(histology='NSCLC adenocarcinoma', tumor_stage='IV',
                                 performance_status=1, actionable_driver=False, PD_L1_percent=60)))