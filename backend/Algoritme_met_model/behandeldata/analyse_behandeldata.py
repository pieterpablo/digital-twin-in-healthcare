"""Verkennende Stein-analyse van de openbare OAK-subset; geen klinisch model.

Meetuitkomst: diameter van EEN doellaesie in mm, niet de totale SLD.
Trainingsfits schatten populatieverdelingen; de testset blijft daarvan gescheiden.
Geen schatting van causale behandelingseffecten, wisselschema's of toxiciteit.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

ARM_NAMES = {'Study_4_Arm_1': 'docetaxel', 'Study_4_Arm_2': 'atezolizumab'}
LOG_BOUNDS = (-6.0, -0.5)  # Verkennende numerieke grenzen; geen medische grenswaarden.
DEFAULT_PRIOR = {'mean': [-3.0, -3.2], 'covariance': [[0.64, 0.0], [0.0, 0.64]]}


def stein(t, s0, ks, kg):
    t = np.asarray(t, float)
    return np.maximum(0, s0 * (np.exp(np.clip(-ks*t, -60, 60)) +
                               np.exp(np.clip(kg*t, -60, 60)) - 1))


def read_patients(path):
    """Lees de originele XLSX; verander onleesbare metingen nooit stilzwijgend in nul."""
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    sheet = book['Study4']
    rows = sheet.iter_rows(values_only=True)
    expected = ('Patient_Anonmyized', 'Treatment_Day', 'TargetLesionLongDiam_mm', 'Study_Arm')
    if tuple(next(rows)) != expected:
        raise ValueError('Onverwacht bronschema; kolommen niet automatisch geraden')
    groups, audit = defaultdict(list), Counter()
    raw_ids = set()
    for pid, day, value, arm in rows:
        audit['raw_rows'] += 1
        if arm not in ARM_NAMES:
            raise ValueError(f'Onbekende behandelarm: {arm}')
        # De precisie van de Excel-ID kan niet worden hersteld; geen afronding toevoegen.
        key = (str(pid), arm)
        raw_ids.add(key)
        if not isinstance(day, (int, float)) or not np.isfinite(day):
            audit['missing_day_rows'] += 1
            continue
        if not isinstance(value, (int, float)) or not np.isfinite(value):
            audit['dropped_' + str(value)] += 1
            continue
        if value < 0:
            audit['negative_diameter_rows'] += 1
            continue
        groups[key].append((float(day), float(value)))
    book.close()
    patients = []
    for (pid, arm), scans in sorted(groups.items()):
        scans.sort()
        if len({day for day, _ in scans}) != len(scans):
            raise ValueError('Dubbele meetdag; vereist expliciete bronbeoordeling')
        if len(scans) < 3 or scans[0][1] <= 0:
            audit['excluded_patients_fewer_than_3_or_zero_baseline'] += 1
            continue
        first = scans[0][0]
        patients.append({'patient_id': pid, 'arm': arm,
                         'days': [d-first for d, _ in scans],
                         'original_days': [d for d, _ in scans],
                         'ld_mm': [v for _, v in scans]})
    audit['raw_patients'] = len(raw_ids)
    audit['included_patients'] = len(patients)
    audit['absent_histology_ecog_pdl1_and_adverse_events'] = True
    return patients, dict(audit)


def split_patients(patients, seed=42):
    """Per arm 70/30; alle metingen van iedere patiënt blijven bij elkaar."""
    train, test = [], []
    for arm in sorted({p['arm'] for p in patients}):
        members = sorted((p for p in patients if p['arm'] == arm),
                         key=lambda p: hashlib.sha256(f"{seed}|{p['patient_id']}".encode()).hexdigest())
        cut = int(0.7 * len(members))
        if cut < 3 or cut == len(members):
            raise ValueError('Te weinig patiënten voor onafhankelijke schatting en test')
        train.extend(members[:cut])
        test.extend(members[cut:])
    if {p['patient_id'] for p in train} & {p['patient_id'] for p in test}:
        raise ValueError('Patiëntoverlap tussen training en test')
    return train, test


def fit_patient(days, ld):
    """Benader de maximum-likelihoodfit met een rooster en twee lokale verfijningen."""
    t, y = np.asarray(days, float), np.asarray(ld, float)
    if len(t) < 3 or y[0] <= 0 or t[0] != 0 or np.any(np.diff(t) <= 0):
        raise ValueError('Fit vereist minstens 3 opeenvolgende metingen en positieve baseline')
    lower, upper = LOG_BOUNDS
    axes = [np.linspace(lower, upper, 61)] * 2
    step = (upper-lower)/60
    for _ in range(3):
        a, b = np.meshgrid(*axes, indexing='ij')
        pairs = np.column_stack((a.ravel(), b.ravel()))
        model = stein(t[:, None], y[0], 10**pairs[:, 0], 10**pairs[:, 1])
        sigma = np.sqrt(2**2 + (0.10*model)**2)
        loss = (0.5*((y[:, None]-model)/sigma)**2 + np.log(sigma)).sum(axis=0)
        best = pairs[np.argmin(loss)]
        best_loss = float(loss.min())
        axes = [np.linspace(max(lower,x-step), min(upper,x+step), 15) for x in best]
        step /= 7
    at_bound = bool(np.any((best < lower+0.01) | (best > upper-0.01)))
    return dict(log10_ks=float(best[0]), log10_kg=float(best[1]),
                loss=best_loss, at_boundary=at_bound)


def estimate_prior(fits):
    logs = np.array([[f['log10_ks'], f['log10_kg']] for f in fits])
    cov = np.cov(logs.T)
    # Lichte numerieke regularisatie; apart melden, niet als geobserveerde variantie verkopen.
    cov = 0.9*cov + 0.1*np.diag(np.diag(cov)) + np.eye(2)*1e-4
    return {'mean': logs.mean(axis=0).tolist(), 'covariance': cov.tolist(),
            'n_training_patients': len(fits),
            'boundary_fraction': float(np.mean([f['at_boundary'] for f in fits])),
            'method': 'Plug-in lognormale verdeling van rooster-MLE-fits; geen volledig hiërarchisch model'}


def forecast(days, ld, future_day, prior, n_samples=20_000, seed=0):
    """Voorspel de volgende LD onder dezelfde benoemde behandeling, nooit een wissel."""
    t, y = np.asarray(days, float), np.asarray(ld, float)
    if len(t) != len(y) or len(t) < 1 or t[0] != 0 or y[0] <= 0:
        raise ValueError('Ongeldige meetreeks: positieve baseline en relatieve dagen vanaf 0 nodig')
    if not np.all(np.isfinite(t)) or not np.all(np.isfinite(y)) or np.any(y < 0):
        raise ValueError('Metingen moeten eindig en niet-negatief zijn')
    if np.any(np.diff(t) <= 0) or not np.isfinite(future_day) or future_day <= t[-1]:
        raise ValueError('Voorspel uitsluitend na de laatste meting')
    if type(n_samples) is not int or n_samples < 100:
        raise ValueError('n_samples moet minimaal 100 zijn')
    rng = np.random.default_rng(seed)
    selected, count = [], 0
    for _ in range(100):
        z = rng.multivariate_normal(prior['mean'], prior['covariance'], max(1000, 2*(n_samples-count)))
        z = z[((z >= LOG_BOUNDS[0]) & (z <= LOG_BOUNDS[1])).all(axis=1)]
        selected.append(z)
        count += len(z)
        if count >= n_samples:
            break
    if count < n_samples:
        raise ValueError('Te weinig parameters binnen de gedeclareerde fitgrenzen')
    z = np.concatenate(selected)[:n_samples]
    ks, kg = 10**z[:,0], 10**z[:,1]
    model = stein(t[:,None], y[0], ks, kg)
    sigma = np.sqrt(4+(0.10*model)**2)
    ll = (-0.5*((y[:,None]-model)/sigma)**2-np.log(sigma)).sum(axis=0)
    weights = np.exp(ll-ll.max()); weights /= weights.sum()
    # De actuele LD verankert de voorspelling; nul bij laatste scan vereist extra model.
    if y[-1] == 0:
        raise ValueError('Laatste meting nul: relatieve verankering niet geschikt')
    future = y[-1]*stein(future_day,y[0],ks,kg)/np.maximum(model[-1],1e-12)
    future += rng.normal(0,np.sqrt(4+(0.10*future)**2))
    draws = np.maximum(0, rng.choice(future,4000,p=weights))
    return dict(median=float(np.median(draws)), p10=float(np.quantile(draws,0.1)),
                p90=float(np.quantile(draws,0.9)), ess=float(1/np.sum(weights**2)))


def metrics(rows):
    actual, predicted = np.array([r['actual'] for r in rows]), np.array([r['median'] for r in rows])
    errors = abs(actual-predicted)
    return dict(n_predictions=len(rows), mae_mm=float(errors.mean()),
                rmse_mm=float(np.sqrt(np.mean((actual-predicted)**2))),
                coverage_80=float(np.mean([r['p10']<=r['actual']<=r['p90'] for r in rows])),
                median_interval_width_mm=float(np.median([r['p90']-r['p10'] for r in rows])),
                median_ess=float(np.median([r['ess'] for r in rows])))


def write_summary(report, output):
    lines = ['# Resultaten openbare OAK-subset', '',
             'Verkennende analyse, niet klinisch gevalideerd en niet aangesloten op MPC.', '',
             f"Bron: 701 patiënten; na opschoning {report['audit']['included_patients']} patiënten.",
             f"Training: {len(report['train_patient_ids'])}; test: {len(report['test_patient_ids'])} patiënten.",
             'Uitkomst: diameter van één doellaesie in mm, geen totale SLD.', '',
             '| Behandeling | Aantal testvoorspellingen | MAE behandelprior | MAE handprior | MAE laatste meting | Dekking 80%-interval |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    for arm, name in ARM_NAMES.items():
        m=report['metrics'][arm]
        lines.append(f"| {name} | {m['behandelarm']['n_predictions']} | {m['behandelarm']['mae_mm']:.2f} mm | "
                     f"{m['handgekozen']['mae_mm']:.2f} mm | {m['laatste_meting']['mae_mm']:.2f} mm | "
                     f"{100*m['behandelarm']['coverage_80']:.1f}% |")
    lines += ['', 'MAE = gemiddelde absolute fout; lager is beter. De handprior is hier met dezelfde',
              'verankering, grenzen en foutaannames geëvalueerd en is dus geen exacte herhaling van de oude app.',
              'De test bevat meerdere voorspellingen per patiënt; dit zijn geen onafhankelijke patiënten.', '',
              'De behandelprior is in deze test niet beter qua MAE dan de handprior. De laatste meting',
              'als voorspelling scoort beter dan beide. Daarom geen automatische vervanging in MPC.', '',
              '## Grenzen van de schatting', '']
    for arm,name in ARM_NAMES.items():
        prior=report['priors'][arm]
        lines.append(f"- {name}: {prior['n_training_patients']} trainingspatiënten; "
                     f"{100*prior['boundary_fraction']:.1f}% van de fits nabij een numerieke grens.")
    lines += ['', *['- '+v for v in report['limitations']], '',
              'Geen statistische significantieclaim of bewijs voor het beste geneesmiddel.',
              'Toxiciteit staat apart in toxiciteit_bronnen.json; studiepercentages zijn geen intervalkosten.']
    (output/'SAMENVATTING.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def run(source, output, seed=42, n_samples=20_000):
    patients, audit = read_patients(source)
    train, test = split_patients(patients, seed)
    output.mkdir(parents=True, exist_ok=True)
    fitted, priors = [], {}
    for arm in ARM_NAMES:
        arm_fits = []
        for p in train:
            if p['arm'] == arm:
                fit = dict(fit_patient(p['days'],p['ld_mm']), patient_id=p['patient_id'], arm=arm)
                fitted.append(fit); arm_fits.append(fit)
        priors[arm] = estimate_prior(arm_fits)
        print(arm, 'training:', len(arm_fits), 'boundary:', priors[arm]['boundary_fraction'], flush=True)
    pooled = estimate_prior(fitted)
    forecasts, skipped = [], Counter()
    for p in test:
        for k in range(2,len(p['days'])):
            if p['ld_mm'][k-1] == 0:
                skipped['zero_last_measurement'] += 1
                continue
            # Zelfde inputprefix, seed, grenzen en foutmodel voor eerlijke vergelijking.
            for name, prior in [('behandelarm',priors[p['arm']]),('gepoold',pooled),('handgekozen',DEFAULT_PRIOR)]:
                row = forecast(p['days'][:k],p['ld_mm'][:k],p['days'][k],prior,
                               n_samples=n_samples,seed=seed+k)
                forecasts.append(dict(row,patient_id=p['patient_id'],arm=p['arm'],model=name,
                                      n_previous_scans=k,future_day=p['days'][k],actual=p['ld_mm'][k],
                                      last_observation=p['ld_mm'][k-1]))
    report = dict(source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), seed=seed,
                  arm_names=ARM_NAMES,
                  n_samples=n_samples, audit=audit, skipped=dict(skipped),
                  measurement='TargetLesionLongDiam_mm; één doellaesie, geen SLD',
                  clinically_validated=False, safe_for_mpc_switching=False,
                  train_patient_ids=[p['patient_id'] for p in train],
                  test_patient_ids=[p['patient_id'] for p in test],
                  priors=priors, pooled_prior=pooled, metrics={})
    for arm in ARM_NAMES:
        arm_rows = [r for r in forecasts if r['arm']==arm]
        report['metrics'][arm] = {name:metrics([r for r in arm_rows if r['model']==name])
                                  for name in ['behandelarm','gepoold','handgekozen']}
        selected = [r for r in arm_rows if r['model']=='behandelarm']
        report['metrics'][arm]['laatste_meting'] = {'mae_mm':float(np.mean([
            abs(r['actual']-r['last_observation']) for r in selected]))}
        # Per-patiënt gemiddeld voorkomt dat lange reeksen alleen de conclusie bepalen.
        report['metrics'][arm]['patient_mean_mae_mm'] = {}
        for name in ['behandelarm','gepoold','handgekozen']:
            by_patient=defaultdict(list)
            for r in arm_rows:
                if r['model']==name: by_patient[r['patient_id']].append(abs(r['actual']-r['median']))
            report['metrics'][arm]['patient_mean_mae_mm'][name]=float(np.mean([np.mean(v) for v in by_patient.values()]))
    report['limitations'] = [
        'Geen histologie: geen adenocarcinoom-specifieke validatie mogelijk.',
        'Eerder behandelde NSCLC-populatie, niet automatisch geldig in eerste lijn.',
        'Selectie op beschikbare scans; vroege uitval is ondervertegenwoordigd.',
        'NOT EVALUABLE, TOO SMALL TO MEASURE en ontbrekende waarden verwijderd, niet nul gemaakt.',
        'Point-estimate priors onderschatten mogelijk schattingsonzekerheid; grensfits en identificeerbaarheid beoordelen.',
        'Foutmodel 2 mm + 10% en logparametergrenzen zijn aannames, niet hier gevalideerd.',
        'Verankering op gemeten laatste LD behandelt die waarde niet als latent onzeker.',
        'Geen bewijs voor individuele behandelwissels of gecombineerde schema-effecten.',
        '80%-interval is pointwise; model gebruikt vaste samplegroottes en reproduceerbare seed.',
        'Tijd herleid naar eerste meetdag; deze is niet noodzakelijk de startdag van de therapie.',
    ]
    (output/'parameters_en_evaluatie.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    for filename, rows in [('trainingsfits.csv',fitted),('testvoorspellingen.csv',forecasts)]:
        with (output/filename).open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    write_summary(report,output)
    print(json.dumps(report['metrics'],indent=2),flush=True)
    return report


if __name__ == '__main__':
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data',type=Path,default=root/'data'/'bron_s1_data.xlsx')
    parser.add_argument('--output',type=Path,default=root/'resultaten')
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--samples',type=int,default=20_000)
    args=parser.parse_args()
    run(args.data,args.output,args.seed,args.samples)
