"""Eenvoudige overwegingsboom voor longadenocarcinoom, geen gevalideerd behandeladvies.

Alle opties vragen beoordeling van operabiliteit, contra-indicaties en behandelwens.
De leeftijdsweging en stadium-I-voorkeur zijn zelfgekozen demoregels.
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

    # 2. Stadium I: zelfgekozen demovoorkeur, geen medische selectie.
    if groep == 1:
        #if ontbreekt('age_years'):
        #    return r
        #leeftijd = p['age_years']
        #if type(leeftijd) not in (int, float) or not isfinite(leeftijd) or leeftijd < 0:
        #    raise ValueError('Leeftijd moet een eindig, niet-negatief getal zijn')
        #gewicht = round(1 + max(0, int(leeftijd) - 70) * 0.1, 10)
        #r['simulatie'] = dict(niet_medisch_gevalideerd=True, ecog_gewicht=gewicht,
        #                     gewogen_ecog=round(ecog * gewicht, 10))
        
        volgorde = ['operatie_beoordelen', 'bestraling_beoordelen']
        if ecog == 4:
            volgorde.reverse()
        for code in volgorde:
            optie(code, 'Demovolgorde; operabiliteit en veilige bestraling moeten nog worden beoordeeld.')
        #r['uitleg'] = ['Vanaf 70 jaar stijgt het demogewicht jaarlijks met 0,1. '
        #              'Dit verandert alleen de score; alleen ECOG 4 wisselt de demovoorkeur.']
        r['uitleg'].append('Alleen ECOG 4 wisselt de demovolgorde.' if ecog is not None else
                          'ECOG onbekend: beide opties alleen als overzicht, zonder voorkeur.')
        return r

    # 3. Stadium II-III: laat het geschikte lokale traject beoordelen.
    if groep in (2, 3):
        optie('chirurgisch_multimodaal_traject_beoordelen',
              'Alleen bij resectabele ziekte en voldoende operabiliteit: operatie met eventuele voor-/nabehandeling.')
        optie('chemoradiotherapie_beoordelen' if groep == 3 else 'radiotherapie_beoordelen',
              'Alternatief traject laten beoordelen als chirurgie niet passend is.')
        r['uitleg'].append('Algemene lokale trajecten; resectabiliteit en belastbaarheid nog beoordelen. '
                          'EGFR wordt in deze eenvoudige versie alleen bij stadium IV verwerkt.')
        return r

    # 4. Stadium IV: eerst driver-afwijkingen, daarna ECOG en PD-L1.
    driver, egfr, mutatie = p.get('actionable_driver'), p.get('EGFR'), p.get('EGFR_mutation')
    if driver is not None and type(driver) is not bool:
        raise ValueError('actionable_driver moet True, False of None zijn')
    if egfr not in (None, 'positive', 'negative'):
        raise ValueError('EGFR moet positive, negative of None zijn')
    if mutatie is not None and (not isinstance(mutatie, str) or not mutatie.strip()):
        raise ValueError('EGFR_mutation moet tekst of None zijn')
    specifiek = mutatie in ('exon19del', 'L858R')
    if (egfr == 'negative' and mutatie is not None) or (specifiek and driver is False):
        raise ValueError('Tegenstrijdige EGFR- en driveruitslagen')
    if not specifiek and driver is not True:
        ontbreekt('EGFR')
    if driver is None and not specifiek:
        ontbreekt('actionable_driver')
    if egfr == 'positive' and mutatie is None:
        ontbreekt('EGFR_mutation')
    if r['missing_info']:
        # Vergelijk scenario's, zonder ontbrekende uitslagen in te vullen.
        # Een scenario is geen vaststelling dat de behandeling passend is.
        if driver is True or egfr == 'positive' or specifiek:
            optie('mutatiespecifieke_therapie_beoordelen',
                  'Voorwaardelijk: alleen bij een passende behandelbare mutatie en voldoende geschiktheid.')
        else:
            if driver is None:
                optie('mutatiespecifieke_therapie_beoordelen',
                      'Scenario als diagnostiek een behandelbare mutatie aantoont; niet als aanwezig aangenomen.')
            if ecog is not None and ecog >= 3:
                optie('ondersteunende_zorg_bespreken',
                      'Scenario zonder behandelbare driver bij ECOG 3-4.')
            elif ecog == 2:
                optie('systeemtherapie_ECOG2_beoordelen',
                      'Voorwaardelijk: beoordeel systeemtherapie voor ECOG 2 na moleculaire diagnostiek.')
            else:
                ontbreekt('PD_L1_percent')
                if pd is not None and pd >= 50:
                    optie('immunotherapie_mono_beoordelen',
                          'Scenario alleen zonder behandelbare driver, bij ECOG 0-1 en zonder contra-indicaties.')
                optie('chemo_immunotherapie_niet_plaveiselcel',
                      'Scenario alleen zonder behandelbare driver en bij voldoende belastbaarheid.')
                if ecog is None:
                    optie('ondersteunende_zorg_bespreken',
                          'Scenario als de nog onbekende conditie tumorgerichte therapie niet toelaat.')
        r['uitleg'].append('Voorwaardelijke scenariovergelijking: de laagste demoscore bewijst niet '
                          'welke route geschikt is. Ontbrekende gegevens kunnen de uitkomst veranderen.')
        return r
    if specifiek:
        driver = True
    if driver is None:
        ontbreekt('actionable_driver')  # EGFR-negatief sluit andere drivers niet uit.
    elif driver:
        code = ('doelgerichte_therapie_slechte_conditie_beoordelen' if ecog >= 3 else
                'EGFR_doelgerichte_therapie_beoordelen' if specifiek else 'mutatiespecifieke_therapie_beoordelen')
        optie(code, 'Specifieke mutatie en geschiktheid beoordelen; bij ECOG 3-4 ook oorzaak slechte conditie.')
    elif ecog >= 3:
        optie('ondersteunende_zorg_bespreken', 'ECOG 3-4 zonder behandelbare driver.')
    elif not ontbreekt('PD_L1_percent'):
        if ecog == 2:
            optie('systeemtherapie_ECOG2_beoordelen', 'Individuele afweging van chemo of immunotherapie; contra-indicaties ontbreken.')
        else:
            if pd >= 50:
                optie('immunotherapie_mono_beoordelen', 'PD-L1 >=50%: immunotherapie alleen beoordelen.')
            optie('chemo_immunotherapie_niet_plaveiselcel',
                  'Combinatie beoordelen; bij PD-L1 >=50% een alternatief voor monotherapie.')
    return r

CODE_NAAR_PLAN = {
    'operatie_beoordelen': ['operatie'],
    'bestraling_beoordelen': ['bestraling'],
    'radiotherapie_beoordelen': ['bestraling'],
    'chirurgisch_multimodaal_traject_beoordelen': ['chemo', 'operatie'],
    'chemoradiotherapie_beoordelen': ['chemo', 'bestraling'],
    'EGFR_doelgerichte_therapie_beoordelen': ['doelgericht'] * 3,
    'mutatiespecifieke_therapie_beoordelen': ['doelgericht'] * 3,
    'doelgerichte_therapie_slechte_conditie_beoordelen': ['doelgericht'] * 3,
    'immunotherapie_mono_beoordelen': ['immunotherapie'] * 3,
    'chemo_immunotherapie_niet_plaveiselcel': ['chemo', 'immunotherapie', 'immunotherapie'],
    'systeemtherapie_ECOG2_beoordelen': ['chemo', 'rust'],
    'ondersteunende_zorg_bespreken': ['rust'] * 3,
}

def kwetsbaarheid(p):
    """Zachte weging: factor >= 1 waarmee de MPC de toxiciteit opschaalt. Verzonnen demowaarden."""
    factor, uitleg = 1.0, []
    leeftijd, hb = p.get('age_years'), p.get('hemoglobin_mmol_l')
    if isinstance(leeftijd, (int, float)):
        factor += 0.02 * max(0, leeftijd - 65)
    else:
        uitleg.append('Leeftijd onbekend: geen leeftijdsweging.')
    if isinstance(hb, (int, float)):
        factor += 0.15 * max(0, 8.0 - hb)
    else:
        uitleg.append('Hb onbekend: geen Hb-weging.')
    return round(min(factor, 2.0), 3), uitleg


def demo_treatment_plan(variables, synthetic=False):
    """Zet het resultaat van beoordeel_patient om naar wat MPC.py verwacht."""
    leeg = dict(status='unavailable', plan=None, allowed_plans=[], alternatives=[], toxicity_factor=1.0)
    if not synthetic:
        return dict(leeg, note='Alleen beschikbaar voor fictieve data.', explanation='')
    r = beoordeel_patient(variables)
    # Ook onvolledige invoer mag fictieve scenario's vergelijken, met waarschuwing.
    plannen = [CODE_NAAR_PLAN[o['code']] for o in r['opties']]
    leeg.update(missing_info=r['missing_info'], ontbreekt=r['ontbreekt'],
                voorwaardelijk=r['missing_info'], clinical_review_required=True)
    factor, extra = kwetsbaarheid(variables)
    uitleg = '; '.join(r['uitleg'] + extra)
    if not plannen:
        reden = r['status'] + (f" ({', '.join(r['ontbreekt'])})" if r['ontbreekt'] else '')
        return dict(leeg, note=reden + (': ' + uitleg if uitleg else ''), explanation=uitleg)
    return dict(status='demo_only', plan=plannen[0], allowed_plans=plannen, alternatives=[],
                toxicity_factor=factor, note=uitleg or r['status'], explanation=uitleg,
                missing_info=r['missing_info'], ontbreekt=r['ontbreekt'],
                voorwaardelijk=r['missing_info'], clinical_review_required=True)

if __name__ == '__main__':
    from pprint import pprint
    pprint(beoordeel_patient(dict(histology='NSCLC adenocarcinoma', tumor_stage='IV',
                                 performance_status=1, actionable_driver=False, PD_L1_percent=60)))
