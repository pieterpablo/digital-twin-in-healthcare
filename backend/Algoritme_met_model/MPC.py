"""Hier staan de CT-voorspellingen en de MPC bij elkaar.

We gebruiken geen verzonnen krimpfactoren of herstel van toxiciteit.
Zonder passende behandelcurves voorspellen we alleen hoe de tumor nu verloopt.
"""
from copy import deepcopy
import math
from numbers import Real
from twinning import predict


RECIST_RELATIVE_INCREASE = 0.20
RECIST_ABSOLUTE_INCREASE_MM = 5.0
RECIST_PARTIAL_RESPONSE = 0.30
IRECIST_CONFIRMATION_DAYS = [28, 56]
DEFAULT_STEP_DAYS = 42  # OAK gebruikte eerst scans om de 6 weken. Dit is geen scanadvies.
RECIST_SOURCE = 'https://recist.eortc.org/recist-1-1/'
IRECIST_SOURCE = 'https://recist.eortc.org/irecist/'



def stop_if(condition, message):
    """Stop met deze foutmelding als de invoer niet klopt."""
    if condition:
        raise ValueError(message)

def number(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(value) or value < minimum:
        raise ValueError(f'{name} moet een eindig getal >= {minimum} zijn')
    return float(value)


def recist_target_status(measurements):
    """We kijken alleen naar de som van de targetlaesies, dus niet naar heel RECIST/iRECIST."""
    stop_if(not measurements, 'Minstens één meting nodig')
    values = [number(m['sld_mm'], 'sld_mm') for m in measurements]
    nadir, latest = min(values), values[-1]
    threshold = nadir + max(RECIST_RELATIVE_INCREASE * nadir, RECIST_ABSOLUTE_INCREASE_MM)
    pd = latest >= threshold
    partial = len(values) > 1 and latest <= (1 - RECIST_PARTIAL_RESPONSE) * values[0]
    return dict(target_pd=pd, threshold_mm=threshold, nadir_mm=nadir,
                target_partial_response_signal=partial and not pd,
                complete_recist=False, source=RECIST_SOURCE,
                note='Target-SLD-signaal; nieuwe laesies en non-targetprogressie apart beoordelen.')


def cost_function(trajectory, measurements, *, tumor_weight=1.0, uncertainty_weight=0.25):
    """De score telt tumorgrootte en onzekerheid mee. Bijwerkingen zitten er niet in.

    We nemen het gemiddelde over de tijd. Meer voorspelpunten geven zo niet
    vanzelf een hogere score. De gewichten kiezen we voor ons onderzoek;
    het zijn geen vaste waardes uit de literatuur.
    """
    tumor_weight = number(tumor_weight, 'gewicht')
    uncertainty_weight = number(uncertainty_weight, 'gewicht')
    reference = number(measurements[0]['sld_mm'], 'baseline-SLD', minimum=1e-12)
    last_scan = measurements[-1]
    duration = trajectory[-1]['day'] - last_scan['day']
    stop_if(duration <= 0, 'Positieve voorspelhorizon vereist')

    tumor_area = 0.0
    uncertainty_area = 0.0
    previous_day = last_scan['day']
    previous_sld = last_scan['sld_mm']
    # Voor het begin gebruiken we ook de breedte van de eerste voorspellingsband.
    previous_width = trajectory[0]['p90'] - trajectory[0]['p10']
    for point in trajectory:
        days = point['day'] - previous_day
        stop_if(days <= 0, 'Voorspeldagen moeten strikt oplopen')
        width = point['p90'] - point['p10']
        # Tussen twee punten: aantal dagen keer de gemiddelde hoogte.
        tumor_area += days * (previous_sld + point['sld_mm']) / 2
        uncertainty_area += days * (previous_width + width) / 2
        previous_day, previous_sld, previous_width = point['day'], point['sld_mm'], width

    components = {
        'tumor': tumor_weight * tumor_area / (duration * reference),
        'uncertainty': uncertainty_weight * uncertainty_area / (duration * reference),
    }
    return {'score': sum(components.values()), 'components': components}

def check_scenario(scenario, baseline, measurements, variables):
    """Check of de bron erbij staat en het scenario past bij deze patiënt en scan."""
    # We houden hier de OAK-onderzoeksgroep aan. Leeftijd en ECOG zijn geen vermenigvuldigingsfactor.
    if variables.get('performance_status') not in (0, 1) or isinstance(variables.get('performance_status'), bool):
        raise ValueError('Dit OAK-gebaseerde onderzoeksbereik vereist bekende ECOG 0-1')
    line = variables.get('treatment_line')
    if type(line) is not int or line not in (2, 3) or variables.get('prior_platinum') is not True:
        raise ValueError('Dit onderzoeksbereik vereist vastgelegde tweede/derde lijn na platinumtherapie')
    stop_if(scenario.get('guideline_approved') is not True, 'Route niet expliciet toegestaan na richtlijnbeoordeling')
    stop_if(not str(scenario.get('eligibility_source', '')).startswith('https://'), 'Bron van richtlijnbeoordeling ontbreekt')
    if not variables.get('patient_id') or scenario.get('patient_id') != variables['patient_id']:
        raise ValueError('Scenario hoort niet aantoonbaar bij deze patiënt')
    stop_if(scenario.get('as_of_day') != measurements[-1]['day'], 'Scenario niet bijgewerkt voor de huidige CT')
    plan = scenario.get('plan')
    if not isinstance(plan, list) or not plan or len(plan) != len(baseline):
        raise ValueError('Plan moet één systeemtherapiestap per voorspelinterval bevatten')
    stop_if(any(a not in ('docetaxel', 'atezolizumab') for a in plan), 'Dit onderzoeksmodel ondersteunt alleen expliciet docetaxel/atezolizumab')
    source = scenario.get('response_source', {})
    stop_if(not isinstance(source, dict), 'response_source moet een object zijn')
    if source.get('measure') != 'SLD_mm' or not str(source.get('url', '')).startswith('https://'):
        raise ValueError('Behandelresponsmodel met bron en uitkomst SLD_mm ontbreekt')
    if any(a != variables.get('current_treatment') for a in plan) and source.get('treatment_change_supported') is not True:
        raise ValueError('Huidige Stein-curve onderbouwt geen behandelwissel')
    points = deepcopy(scenario.get('trajectory', []))
    stop_if(not isinstance(points, list), 'trajectory moet een lijst zijn')
    stop_if(len(points) != len(baseline), 'Scenariocurve heeft niet dezelfde horizon')
    for point, expected in zip(points, baseline):
        stop_if(not isinstance(point, dict), 'Elk curvepunt moet een object zijn')
        stop_if(point.get('day') != expected['day'], 'Scenariocurves moeten dezelfde voorspeldagen gebruiken')
        for field in ('day', 'sld_mm', 'p10', 'p90'):
            number(point.get(field), field)
        stop_if(not point['p10'] <= point['sld_mm'] <= point['p90'], 'Ongeldig voorspelinterval')
    return points


def optimize_plan(baseline, measurements, variables, scenarios=None, *,
                  tumor_weight=1.0, uncertainty_weight=0.25):
    """Check de scenario's en kies degene met de laagste score.

    De invoerder geeft aan wat de bron is en of de behandeling is toegestaan.
    We checken die invoer; dat bewijst nog niet dat het model medisch klopt.
    Zonder scenario's voorspellen we alleen het huidige verloop.
    """
    # 1. Eerst checken we de metingen, dagen en instellingen.
    stop_if(not baseline or not measurements, 'CT-metingen en basisvoorspelling zijn nodig')
    for weight in (tumor_weight, uncertainty_weight):
        number(weight, 'gewicht')
    previous_day = measurements[-1]['day']
    for point in baseline:
        number(point['day'], 'dag')
        stop_if(point['day'] <= previous_day, 'Voorspeldagen moeten strikt oplopen na de CT')
        number(point['median'], 'basisvoorspelling')
        previous_day = point['day']

    # 2. Kijk welke info mist en zet de huidige voorspelling klaar.
    current = variables.get('current_treatment')
    assessment = recist_target_status(measurements)
    missing = []
    if current not in ('docetaxel', 'atezolizumab'):
        missing.append('current_treatment (expliciet middel, niet alleen chemo/immunotherapie)')
    if not scenarios:
        missing.append('treatment_response_scenarios')
    for field in ('performance_status', 'treatment_line', 'prior_platinum'):
        if variables.get(field) is None:
            missing.append(field)

    trajectory = [dict(day=p['day'], sld_mm=p['median'], p10=p['p10'], p90=p['p90'],
                       p_pd=p.get('p_pd'), action='huidig_verloop') for p in baseline]
    result = {
        'status': 'forecast_only', 'simulation_only': True,
        'clinical_review_required': True, 'optimization_performed': False,
        'plan': None, 'next_action': None, 'score': None,
        'components': {}, 'candidates': [], 'trajectory': trajectory,
        'method': 'Discrete onderzoeks-MPC met expliciete scenario-invoer',
        'reason': 'Alleen huidig verloop voorspeld: behandelafhankelijke alternatieve curves ontbreken.',
        'ontbreekt': missing, 'missing_info': bool(missing), 'voorwaardelijk': True,
        'waarschuwingen': [
            'Geen gevalideerd behandeladvies. Geen automatische behandelwissel.',
            'Toxiciteit is niet opgenomen: de score beoordeelt geen bijwerkingen.',
            'De Stein-curve wordt niet nogmaals met een behandelingseffect vermenigvuldigd.',
        ],
        'target_assessment': assessment, 'weights': dict(tumor=tumor_weight, uncertainty=uncertainty_weight),
        'weights_origin': 'Onderzoekskeuze; niet uit klinische literatuur geschat',
        'selected_scenario': None,
    }
    if missing:
        result['waarschuwingen'].append('Ontbrekende gegevens: ' + ', '.join(missing) + '.')

    # 3. Check of deze patiënt binnen ons onderzoek valt.
    histology = str(variables.get('histology', '')).strip().lower()
    stage = str(variables.get('tumor_stage', '')).strip().upper()
    if histology not in ('adenocarcinoma', 'adenocarcinoom', 'nsclc adenocarcinoma', 'nsclc adenocarcinoom') or stage not in ('IIIB', 'IIIC', 'IV', 'IVA', 'IVB'):
        result['status'] = 'out_of_scope'
        result['reason'] = 'MPC-scope: systeemtherapie bij gevorderd longadenocarcinoom; geen lokale behandeling simuleren.'
        return result
    age = variables.get('age_years')
    if type(age) in (int, float) and math.isfinite(age) and age > 75:
        result['waarschuwingen'].append('Ouder dan 75 jaar: extra aandacht voor toxiciteit; geen onbewezen leeftijdsmultiplier toegepast.')

    # 4. Bij een signaal van progressie moet iemand het eerst opnieuw beoordelen.
    if assessment['target_pd'] or variables.get('new_lesions') or variables.get('non_target_progression') is True:
        result['status'] = 'review_required'
        result['reason'] = 'Progressiesignaal: menselijke herbeoordeling nodig, geen automatische behandelkeuze.'
        if current == 'atezolizumab':
            result['waarschuwingen'].append('Bij immunotherapie: pseudoprogressie niet gemodelleerd. iRECIST noemt bevestiging na 4-8 weken, alleen voortzetten na klinische beoordeling.')
            result['irecist_reference'] = {
                'confirmation_window_days': IRECIST_CONFIRMATION_DAYS,
                'source': IRECIST_SOURCE, 'requires_clinical_stability': True,
                'complete_irecist': False,
            }
        return result

    # 5. Check elk scenario en bereken de score als het is toegestaan.
    stop_if(scenarios is not None and not isinstance(scenarios, list), 'Scenario-invoer moet een lijst zijn')
    for scenario in scenarios or []:
        stop_if(not isinstance(scenario, dict), 'Elk scenario moet een object zijn')
        candidate = {
            'name': scenario.get('name', 'scenario'), 'plan': scenario.get('plan', []),
            'status': 'excluded', 'score': None, 'reasons': [],
            'provenance': deepcopy(scenario),
        }
        try:
            points = check_scenario(scenario, baseline, measurements, variables)
            costs = cost_function(points, measurements, tumor_weight=tumor_weight,
                                  uncertainty_weight=uncertainty_weight)
            candidate.update(costs, status='allowed', trajectory=points)
        except ValueError as error:
            candidate['reasons'].append(str(error))
        result['candidates'].append(candidate)

    # 6. Kies alleen uit de scenario's die door de checks komen.
    allowed = [c for c in result['candidates'] if c['status'] == 'allowed']
    if not allowed:
        return result

    best = min(allowed, key=lambda candidate: candidate['score'])
    result.update(status='research_only', selected_scenario=best['name'],
                  plan=best['plan'], next_action=best['plan'][0], score=best['score'],
                  components=best['components'], optimization_performed=len(allowed) > 1,
                  trajectory=[dict(point, action=action)
                              for point, action in zip(best['trajectory'], best['plan'])])
    if len(allowed) > 1:
        result['reason'] = 'Laagste onderzoeksscore onder aangeleverde, als toegestaan beoordeelde scenario’s.'
    else:
        result['reason'] = 'Eén bruikbaar scenario: geen vergelijking tussen behandelingen.'
    return result

def valid_number(name, value, positive=False):
    number(value, name)
    stop_if(positive and value == 0, f'{name} moet positief zijn')


def predict_from_scans(scans, day, *, n_samples, seed):
    """Roep twinning aan. De eerste meegegeven scan telt als dag 0."""
    origin = scans[0]['day']
    return predict([scan['day'] - origin for scan in scans],
                   [scan['sld_mm'] for scan in scans], day - origin,
                   n_samples=n_samples, seed=seed)

class SLDTwin:
    def __init__(self, patient_id, variables):
        self.patient_id = patient_id
        self.variables = deepcopy(variables)
        self.measurements = []
        self.forecasts = []

    def observe_ct(self, day, sld_mm):
        valid_number('day', day)
        valid_number('sld_mm', sld_mm, positive=not self.measurements)
        stop_if(self.measurements and day <= self.measurements[-1]['day'], 'CT-dagen moeten strikt oplopen')
        stop_if(sld_mm > 1000, 'SLD boven de 1000-mm-clip van het oorspronkelijke model')
        self.measurements.append({'day': float(day), 'sld_mm': float(sld_mm)})

    def forecast(self, future_days, *, n_samples=20_000, seed=0):
        stop_if(not self.measurements, 'Voer eerst een CT-meting in')
        for name, value, minimum in [('n_samples', n_samples, 1), ('seed', seed, 0)]:
            stop_if(isinstance(value, bool) or not isinstance(value, int) or value < minimum, f'{name} moet een geheel getal >= {minimum} zijn')
        future_days = list(future_days)
        stop_if(not future_days, 'Geef minstens een toekomstig tijdstip')
        previous = self.measurements[-1]['day']
        for day in future_days:
            valid_number('future_day', day)
            stop_if(day <= previous, 'Voorspeldagen moeten oplopen en na de laatste CT liggen')
            previous = day
        warnings = ['De curve beschrijft het waargenomen verloop, geen effect van een nieuwe behandeling.',
                    'p10-p90: puntgewijs 80%-interval inclusief meetruis; vaste priors en 1000-mm-clip.']
        if len(self.measurements) < 3:
            warnings.append('Weinig scans: beide snelheden zijn beperkt te bepalen; priors kunnen sterk doorwerken.')
        trajectory = []
        threshold = recist_target_status(self.measurements)['threshold_mm']
        for day in future_days:
            result = predict_from_scans(self.measurements, float(day), n_samples=n_samples, seed=seed)
            samples = result['samples']
            stop_if(not all(math.isfinite(value) for value in samples), 'Model geeft niet-eindige voorspelsamples terug')
            if min(samples) < 0:
                warnings.append(f'Dag {day}: negatieve samples door meetruis; origineel modelresultaat behouden.')
            trajectory.append({'day': float(day), 'median': result['median'],
                               'p10': result['p10'], 'p90': result['p90'],
                               'p_pd': sum(value >= threshold for value in samples) / len(samples)})
        optimization = optimize_plan(trajectory, self.measurements, self.variables,
                                     scenarios=self.variables.get('mpc_scenarios'),
                                     **self.variables.get('mpc_settings', {}))
        # run_voorspelling gebruikt deze indeling. We maken hier geen fictief behandelplan.
        treatment = dict(plan=optimization['plan'], status=optimization['status'],
                         allowed_plans=[c['plan'] for c in optimization['candidates'] if c['status'] == 'allowed'],
                         explanation=optimization['reason'], note=optimization['reason'])
        output = {
            'patient_id': self.patient_id, 'research_only': True,
            'model': 'twinning.biexp + twinning.predict', 'unit': 'mm', 'measure': 'SLD',
            'start_day': self.measurements[-1]['day'],
            'patient_variables': deepcopy(self.variables),
            'measurements': deepcopy(self.measurements), 'trajectory': trajectory,
            'warnings': warnings, 'n_samples': n_samples, 'seed': seed,
            'target_progression_probability': trajectory[0]['p_pd'],
            'progression_threshold_mm': threshold,
            'treatment_demo': treatment, 'treatment_optimization': optimization,
        }
        self.forecasts.append(deepcopy(output))
        return output


def scan_progress(previous_scans, current_scan, n_samples=20_000, seed=0):
    """Vergelijk de tumorsom met de kleinste eerdere waarde via RECIST-grenzen, niet heel RECIST."""
    assessment = recist_target_status(previous_scans + [current_scan])
    if not previous_scans:
        return dict(direction='baseline', message='Eerste scan van deze behandellijn: nog geen vergelijking.',
                    target_assessment=assessment)
    previous_sld = previous_scans[-1]['sld_mm']
    change = None if previous_sld == 0 else 100 * (current_scan['sld_mm'] - previous_sld) / previous_sld
    if assessment['target_pd']:
        direction, message = 'increasing', 'Target-SLD voldoet aan de RECIST-toenamegrenzen t.o.v. de nadir: herbeoordelen.'
    elif assessment['target_partial_response_signal']:
        direction, message = 'decreasing', 'Target-SLD minstens 30% onder de baseline; geen volledige responsclassificatie.'
    else:
        direction, message = 'stable', 'Geen target-SLD-progressie volgens de 20%- en 5-mm-grenzen.'
    prediction = predict_from_scans(previous_scans, current_scan['day'], n_samples=n_samples, seed=seed)
    outside = not prediction['p10'] <= current_scan['sld_mm'] <= prediction['p90']
    # Voorspel met alleen eerdere scans. Gebruik deze CT daarna om de fout te checken.
    error = prediction['median'] - current_scan['sld_mm']
    validation = dict(day=current_scan['day'], n_previous_scans=len(previous_scans),
                      predicted_sld_mm=prediction['median'], measured_sld_mm=current_scan['sld_mm'],
                      error_mm=error, absolute_error_mm=abs(error),
                      p10=prediction['p10'], p90=prediction['p90'],
                      within_80_percent_interval=not outside)
    return dict(direction=direction, message=message, change_percent=change,
                validation=validation, target_assessment=assessment,
                previous_sld_mm=previous_sld, current_sld_mm=current_scan['sld_mm'],
                previous_baseline_prediction={key: prediction[key] for key in ('median', 'p10', 'p90')},
                outside_prediction_interval=outside,
                prediction_message='Meting buiten eerdere 80%-voorspelling.' if outside else 'Meting binnen eerdere 80%-voorspelling.',
                note='Targetmetingen alleen. Nieuwe laesies/non-targetprogressie en immunotherapie vragen aparte beoordeling.')


def validation_summary(reports):
    """Vat de fouten samen. Dit kan pas vanaf de tweede CT van dezelfde behandellijn."""
    comparisons = [dict(scan_number=r['scan_number'], **r['progress']['validation'])
                   for r in reports if r['progress'].get('validation') is not None]
    count = len(comparisons)
    return dict(n_comparisons=count, comparisons=comparisons,
                mae_mm=sum(v['absolute_error_mm'] for v in comparisons) / count if count else None,
                rmse_mm=math.sqrt(sum(v['error_mm'] ** 2 for v in comparisons) / count) if count else None,
                interval_coverage=sum(v['within_80_percent_interval'] for v in comparisons) / count if count else None,
                note='Terugtest van huidige-verloopvoorspellingen, geen validatie van alternatieve behandelingen. '
                     'De huidige CT is niet gebruikt voor zijn eigen voorspelling. '
                     'Bij onbekende behandelwissels kunnen vergelijkingen verschillende behandelingen omvatten.')

def warn_new_lesions(progress, new_lesions):
    if new_lesions:
        progress.update(direction='increasing', new_lesions=new_lesions)
        progress['message'] += f' Nieuwe laesie(s): {new_lesions}; herbeoordeling nodig.'


def treatment_context(patient, day):
    """Pak de bekende behandeling tot deze scan. Leid geen middel af uit geslacht of PD-L1."""
    variables = deepcopy(patient['variables'])
    variables['patient_id'] = patient['id']
    if isinstance(variables.get('current_treatment'), str):
        variables['current_treatment'] = variables['current_treatment'].strip().lower()
    start = variables.get('current_treatment_start_day')
    if start is not None:
        if isinstance(start, bool) or not isinstance(start, Real) or not math.isfinite(start):
            raise ValueError('current_treatment_start_day moet eindig zijn')
        if start > day:
            variables.pop('current_treatment', None)
            start = None
    entries = []
    for entry in patient.get('treatment_history', []):
        start_day = entry.get('start_day')
        if isinstance(start_day, bool) or not isinstance(start_day, Real):
            continue
        if not math.isfinite(start_day) or start_day > day:
            continue
        if entry.get('administered') is not False:
            entries.append(entry)
    if entries:
        entry = max(entries, key=lambda e: e['start_day'])
        start = entry['start_day']
        label = str(entry.get('regimen', entry.get('label', ''))).strip().lower()
        variables['current_treatment'] = label if label in ('docetaxel', 'atezolizumab') else None
        for field in ('treatment_line', 'prior_platinum'):
            if field in entry:
                variables[field] = entry[field]
        if entry.get('end_day') is not None and entry['end_day'] < day:
            variables['current_treatment'] = None
    # Gebruik alleen scenario's die voor deze scandag zijn gemaakt.
    scenarios = patient.get('mpc_scenarios', variables.get('mpc_scenarios', []))
    stop_if(not isinstance(scenarios, list), 'mpc_scenarios moet een lijst zijn')
    variables['mpc_scenarios'] = [s for s in scenarios
                                 if isinstance(s, dict) and s.get('as_of_day') == day]
    return variables, start


def patient_forecasts(patient, *, horizon=3, step_days=DEFAULT_STEP_DAYS, n_samples=20_000, seed=0, scan_number=None):
    """Bereken opnieuw na elke CT. Bij een bekende nieuwe behandellijn fitten we het Stein-model opnieuw."""
    stop_if(isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1, 'horizon moet een positief geheel getal zijn')
    valid_number('step_days', step_days, positive=True)
    scans = patient['ct_scans']
    if scan_number is not None:
        if isinstance(scan_number, bool) or not isinstance(scan_number, int) or not 1 <= scan_number <= len(scans):
            raise ValueError(f'Scannummer moet tussen 1 en {len(scans)} liggen')
        scans = scans[:scan_number]
    twin = SLDTwin(patient['id'], patient['variables'])
    all_measurements, previous_line = [], None
    for number, scan in enumerate(scans, start=1):
        context, line = treatment_context(patient, scan['day'])
        if line != previous_line and line is not None:
            twin.measurements = []
        previous_line = line
        context.update(new_lesions=scan.get('new_lesions'),
                       non_target_progression=scan.get('non_target_progression'))
        twin.variables = context
        previous_scans = deepcopy(twin.measurements)
        twin.observe_ct(scan['day'], scan['sld_mm'])
        all_measurements.append(dict(day=scan['day'], sld_mm=scan['sld_mm']))
        days = [scan['day'] + step_days * k for k in range(1, horizon + 1)]
        forecast = twin.forecast(days, n_samples=n_samples, seed=seed)
        forecast.update(scan_number=number, all_measurements=deepcopy(all_measurements),
                        treatment_line_start_day=line,
                        progress=scan_progress(previous_scans, scan, n_samples=n_samples, seed=seed))
        warn_new_lesions(forecast['progress'], scan.get('new_lesions'))
        if line is None:
            forecast['warnings'].append('Start behandellijn onbekend: controleer dat alle gebruikte scans bij hetzelfde behandeltraject horen.')
        twin.forecasts[-1] = deepcopy(forecast)
    stop_if(not twin.forecasts, 'Patiënt heeft geen CT-metingen')
    return dict(patient_id=patient['id'], name=patient['name'], variables=deepcopy(patient['variables']),
                treatment_history=deepcopy(patient.get('treatment_history', [])),
                validation_summary=validation_summary(twin.forecasts),
                latest_forecast=deepcopy(twin.forecasts[-1]), forecast_history=deepcopy(twin.forecasts[:-1]))
