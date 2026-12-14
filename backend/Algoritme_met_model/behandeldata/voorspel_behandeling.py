"""Onderzoeksvoorspelling voor voortzetting van docetaxel OF atezolizumab.

De populatie bevat gemengde NSCLC-histologie en eerder behandelde patiënten.
Deze functie is niet aangesloten op de klinische beslisboom of de MPC-demo.
"""
import json
from pathlib import Path
from analyse_behandeldata import ARM_NAMES, forecast


def voorspel_huidige_behandeling(scan_days, diameter_mm, t_future, current_treatment,
                                 parameter_file=None, seed=0, n_samples=20_000):
    """Voorspel één doellaesiediameter; de reeks moet bij hetzelfde middel horen.

    current_treatment moet expliciet zijn: geen automatische vertaling van 'chemo',
    'immunotherapie', EGFR of PD-L1 naar een specifiek onderzocht middel.
    Tijd wordt vanaf de eerste verstrekte scan uitgedrukt.
    """
    names = {name:arm for arm,name in ARM_NAMES.items()}
    if current_treatment not in names:
        raise ValueError('Alleen expliciet docetaxel of atezolizumab wordt ondersteund')
    path = Path(parameter_file) if parameter_file else Path(__file__).parent/'resultaten'/'parameters_en_evaluatie.json'
    report = json.loads(path.read_text(encoding='utf-8'))
    arm = names[current_treatment]
    result = forecast(scan_days,diameter_mm,t_future,report['priors'][arm],n_samples,seed)
    result.update(status='research_only', current_treatment=current_treatment,
                  measurement='Diameter van één doellaesie in mm, geen SLD',
                  clinically_validated=False, safe_for_mpc_switching=False,
                  limitations=report['limitations'],
                  parameter_boundary_fraction=report['priors'][arm]['boundary_fraction'])
    return result


def toxiciteit_referentie(current_treatment):
    """Geef een studiepercentage terug, nooit een toxiciteitskost per cyclus."""
    path=Path(__file__).parent/'toxiciteit_bronnen.json'
    rows=json.loads(path.read_text(encoding='utf-8'))['records']
    for row in rows:
        if row['treatment']==current_treatment:
            return row
    raise ValueError('Geen bijpassende toxiciteitsbron')


if __name__ == '__main__':
    # Fictief meetvoorbeeld om de interface uit te proberen, geen onderzoeksresultaat.
    print(json.dumps(voorspel_huidige_behandeling(
        [0,42,84],[30,28,27],126,current_treatment='docetaxel'),indent=2,ensure_ascii=False))
