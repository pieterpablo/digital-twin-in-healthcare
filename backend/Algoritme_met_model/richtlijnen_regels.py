"""Eenvoudige overwegingsboom voor longadenocarcinoom, geen gevalideerd behandeladvies.

Alle opties vragen beoordeling van operabiliteit, contra-indicaties en behandelwens.
De leeftijdsweging en stadium-I-voorkeur zijn zelfgekozen demoregels.
Bronnen: Richtlijnendatabase NSCLC, modules operabiliteit, perioperatieve therapie,
leeftijd/performance status, EGFR en eerstelijns immunotherapie.
"""
from math import isfinite


def beoordeel_patient(p):
    r = dict(status='beoordeling_nodig', opties=[], ontbreekt=[], uitleg=[],
             clinical_review_required=True, recidiefrisico_meegenomen=False)

    def ontbreekt(*namen):
        r['ontbreekt'] = [naam for naam in namen if p.get(naam) is None]
        if r['ontbreekt']:
            r['status'] = 'onvoldoende_informatie'
        return bool(r['ontbreekt'])

    def optie(code, uitleg):
        r['opties'].append(dict(code=code, uitleg=uitleg, niveau='beoordeling_nodig', bron=None))

    # 1. Alleen adenocarcinoom.
    if ontbreekt('histology'):
        return r
    if str(p['histology']).strip().lower() not in (
            'adenocarcinoma', 'adenocarcinoom', 'nsclc adenocarcinoma', 'nsclc adenocarcinoom'):
        r.update(status='ongeldig_voor_model', uitleg=['Alleen longadenocarcinoom valt binnen dit model.'])
        return r
    if ontbreekt('tumor_stage', 'performance_status'):
        return r
    ecog, pd = p['performance_status'], p.get('PD_L1_percent')
    driver, egfr, mutatie = p.get('actionable_driver'), p.get('EGFR'), p.get('EGFR_mutation')
    if egfr == 'unknown':
        egfr = None
    if type(ecog) is not int or ecog not in range(5):
        raise ValueError('ECOG moet een geheel getal van 0 t/m 4 zijn')
    if pd is not None and (type(pd) not in (int, float) or not isfinite(pd) or not 0 <= pd <= 100):
        raise ValueError('PD-L1 moet tussen 0 en 100 liggen')
    if driver is not None and type(driver) is not bool:
        raise ValueError('actionable_driver moet True, False of None zijn')
    if egfr not in (None, 'positive', 'negative'):
        raise ValueError('EGFR moet positive, negative of None zijn')
    if mutatie is not None and (not isinstance(mutatie, str) or not mutatie.strip()):
        raise ValueError('EGFR_mutation moet tekst of None zijn')
    specifiek = mutatie in ('exon19del', 'L858R')
    if (egfr == 'negative' and mutatie is not None) or (specifiek and driver is False):
        raise ValueError('Tegenstrijdige EGFR- en driveruitslagen')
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
        r['uitleg'] = ['Alleen ECOG 4 wisselt de demovolgorde.']
        return r

    # 3. Stadium II-III: laat het geschikte lokale traject beoordelen.
    if groep in (2, 3):
        optie('chirurgisch_multimodaal_traject_beoordelen',
              'Alleen bij resectabele ziekte en voldoende operabiliteit: operatie met eventuele voor-/nabehandeling.')
        optie('chemoradiotherapie_beoordelen' if groep == 3 else 'radiotherapie_beoordelen',
              'Alternatief traject laten beoordelen als chirurgie niet passend is.')
        r['uitleg'] = ['Mutaties en PD-L1 meewegen bij aanvullende therapie; PD-L1 bepaalt geen operabiliteit.']
        return r

    # 4. Stadium IV: eerst driver-afwijkingen, daarna ECOG en PD-L1.
    if egfr == 'positive' and mutatie is None:
        ontbreekt('EGFR_mutation')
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
    plannen = [CODE_NAAR_PLAN[o['code']] for o in r['opties']]
    factor, extra = kwetsbaarheid(variables)
    uitleg = '; '.join(r['uitleg'] + extra)
    if not plannen:
        reden = r['status'] + (f" ({', '.join(r['ontbreekt'])})" if r['ontbreekt'] else '')
        return dict(leeg, note=reden, explanation=uitleg)
    return dict(status='demo_only', plan=plannen[0], allowed_plans=plannen, alternatives=[],
                toxicity_factor=factor, note=uitleg or r['status'], explanation=uitleg)

if __name__ == '__main__':
    from pprint import pprint
    pprint(beoordeel_patient(dict(histology='NSCLC adenocarcinoma', tumor_stage='IV',
                                 performance_status=1, actionable_driver=False, PD_L1_percent=60)))
