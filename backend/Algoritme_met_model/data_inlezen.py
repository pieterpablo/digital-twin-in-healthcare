"""Leest de patiëntgegevens in en zet ze om naar de vorm die het model verwacht.

De Excel-bestanden staan in een map BUITEN de repository (standaard: de map
'digital-twin-data' in je gebruikersmap). Een andere map kies je met de
omgevingsvariabele DIGITAL_TWIN_DATA. Staan daar geen Excel-bestanden, dan
worden de fictieve patiënten uit fake_patients.json gebruikt.

Controleren of het inlezen lukt:  python data_inlezen.py
Met patiëntnummers bij meldingen: python data_inlezen.py --details
"""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
from openpyxl import load_workbook
from openpyxl.reader import excel


# Tekeningen en grafieken overslaan: een kapotte verwijzing daarnaar liet het inlezen crashen.
excel.find_images = lambda archive, path: ([], [])

# Pas deze namen aan als jullie bestanden anders heten.
KENMERKEN_BESTAND = 'patientkenmerken.xlsx'
SCANS_BESTAND = 'scans.xlsx'

REPO = Path(__file__).resolve().parents[2]
DEMO_BESTAND = Path(__file__).with_name('fake_patients.json')

# Per gegeven de kolomkoppen die worden herkend (hoofdletters, spaties en leestekens tellen niet).
PATIENT = ('patientnummer', 'patientnumber', 'patientnr', 'patientno', 'patientid', 'patient')
KENMERKEN_KOLOMMEN = {
    'patient': PATIENT,
    'sex': ('sex', 'gender'),
    'age': ('age', 'leeftijd'),
    'subtype': ('subtypelc', 'subytypelc', 'subtype', 'subytype'),
    'stage': ('stagelc', 'stage'),
    'start': ('startdatetreatment', 'startdateoftreatment', 'startdate'),
    'treatment': ('typeoftreatment', 'treatmenttype', 'treatment'),
    'ecog': ('ecog', 'ecogstatus', 'ecogperformancestatus'),
    'egfr': ('egfrmutation', 'egfr', 'egfrstatus'),
    'pdl1': ('pdl1status', 'pdl1', 'pdl1expression'),
}
SCAN_KOLOMMEN = {
    'patient': PATIENT,
    'reference': ('reference',),
    'date': ('datescans', 'datescan', 'datofscan', 'dateofscan', 'scandate'),
    'target': ('sumoftargetlesionsmm', 'sumoftargetlesions'),
    'non_target': ('sumofnontargetlesionsmm', 'sumofnontargetlesions'),
    'new_lesions': ('metastasesnrofnewlesions', 'metastases', 'nrofnewlesions', 'newlesions'),
}
ONBEKEND = ('', '-', '?', 'na', 'n/a', 'nvt', 'unknown', 'onbekend', 'missing', 'not tested', 'nottested')


def data_map():
    """De map met Excel-bestanden en opgeslagen voorspellingen, altijd buiten de repository."""
    folder = Path(os.environ.get('DIGITAL_TWIN_DATA') or Path.home() / 'digital-twin-data').expanduser().resolve()
    if folder == REPO or REPO in folder.parents:
        raise ValueError('De datamap moet buiten de repository liggen (patiëntgegevens nooit in GitHub)')
    return folder


# --- losse waarden omzetten -------------------------------------------------

def _leeg(value):
    return value is None or str(value).strip().lower() in ONBEKEND


def _number(value):
    """Eerste getal uit een cel; accepteert ook '17,5 mm'."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    match = re.search(r'\d+(?:[.,]\d+)?', str(value))
    return float(match.group().replace(',', '.')) if match else None


def _patient_id(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r'[^A-Za-z0-9_-]+', '-', str(value).strip()).strip('-')


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):  # Excel-datumgetal
        return date(1899, 12, 30) + timedelta(days=int(value))
    for pattern in ('%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%Y-%m-%d', '%d-%m-%y', '%d/%m/%y'):
        try:
            return datetime.strptime(str(value).strip(), pattern).date()
        except ValueError:
            pass
    return None


def _ecog(value):
    match = re.fullmatch(r'(?:ecog|who)?\s*([0-4])(?:\.0)?', str(value).strip().lower())
    return int(match.group(1)) if match else None


def _egfr(value):
    """Geeft (status, mutatietype)."""
    text = re.sub(r'[\s_-]+', '', str(value).lower())
    if 'exon19' in text or 'del19' in text:
        return 'positive', 'exon19del'
    if 'l858r' in text:
        return 'positive', 'L858R'
    if text in ('yes', 'ja', 'y', 'j', 'positive', 'pos', '+', '1', '1.0', 'true', 'mutated', 'mutation'):
        return 'positive', None
    if text in ('no', 'nee', 'n', 'negative', 'neg', '0', '0.0', 'false', 'wildtype', 'wt'):
        return 'negative', None
    return None, None


def _pdl1(value):
    """PD-L1 als percentage. Bij een bereik (1-49%) telt de ondergrens."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text.startswith('<') and _number(text) is not None and _number(text) <= 1:
            return 0.0
        if text in ('negative', 'neg'):
            return 0.0
    number = _number(value)
    return number if number is not None and 0 <= number <= 100 else None


def _stage(value):
    text = re.sub(r'stage|stadium|\s', '', str(value), flags=re.I).upper()
    match = re.fullmatch(r'([1-4])(?:\.0)?([ABC]?\d?)', text)
    return ['I', 'II', 'III', 'IV'][int(match.group(1)) - 1] + match.group(2) if match else text


def _new_lesions(value):
    if str(value).strip().lower() in ('no', 'nee', 'none', 'geen'):
        return 0
    number = _number(value)
    return None if number is None else int(number)


def _is_adenocarcinoma(value):
    text = str(value).lower()
    return 'adeno' in text and 'squam' not in text


# --- Excel lezen ------------------------------------------------------------

def _key(header):
    return re.sub(r'[^a-z0-9]', '', str(header or '').lower().replace('ë', 'e'))


def read_table(path, columns):
    """Zoek de kopregel en geef elke rij terug als dict met vaste namen."""
    workbook = load_workbook(path, data_only=True)
    best_missing = list(columns)
    for sheet in workbook.worksheets:
        # Samengevoegde cellen (bv. één patiëntnummer voor meerdere scans) invullen.
        for merged in list(sheet.merged_cells.ranges):
            value = sheet.cell(merged.min_row, merged.min_col).value
            sheet.unmerge_cells(str(merged))
            for row in sheet[str(merged)]:
                for cell in row:
                    cell.value = value
        rows = list(sheet.iter_rows())
        for header_number, header in enumerate(rows[:10]):
            names = [_key(cell.value) for cell in header]
            found = {field: next((names.index(a) for a in aliases if a in names), None)
                     for field, aliases in columns.items()}
            missing = [field for field, index in found.items() if index is None]
            if len(missing) < len(best_missing):
                best_missing = missing
            if missing:
                continue
            table = []
            for row in rows[header_number + 1:]:
                record = {}
                for field, index in found.items():
                    cell = row[index]
                    value = cell.value
                    # Excel bewaart 60% als 0,6.
                    if field == 'pdl1' and isinstance(value, (int, float)) and '%' in cell.number_format:
                        value = value * 100
                    record[field] = None if _leeg(value) else value
                if any(value is not None for value in record.values()):
                    table.append(record)
            return table
    raise ValueError(f'{path.name}: kolom(men) niet gevonden: {", ".join(best_missing)}. '
                     'Voeg de kolomkop toe aan de lijst bovenaan data_inlezen.py.')


# --- omzetten naar patiënten ------------------------------------------------

def _variables(row, note):
    """Kenmerken van één patiënt; onbekende waarden blijven None."""
    def convert(field, function):
        if row[field] is None:
            return None
        result = function(row[field])
        if result is None:
            note(f'waarde van {field} niet herkend: {row[field]!r}')
        return result

    egfr, mutation = None, None
    if row['egfr'] is not None:
        egfr, mutation = _egfr(row['egfr'])
        if egfr is None:
            note(f'waarde van egfr niet herkend: {row["egfr"]!r}')
    age = convert('age', _number)
    return {
        'age_years': None if age is None else int(age),
        'sex': row['sex'],
        'performance_status': convert('ecog', _ecog),
        'tumor_stage': convert('stage', _stage),
        'histology': 'adenocarcinoma',
        'EGFR': egfr,
        'EGFR_mutation': mutation,
        'PD_L1_percent': convert('pdl1', _pdl1),
    }


def _scans(rows, note):
    """Sorteer de scans op datum; dag 0 is de eerste scan."""
    scans = []
    for row in rows:
        scan_date = None if row['date'] is None else _date(row['date'])
        target = None if row['target'] is None else _number(row['target'])
        if scan_date is None or target is None or target > 1000:
            note('scanrij overgeslagen: datum of som target-laesies ontbreekt of klopt niet')
            continue
        scans.append((scan_date, target, row))
    scans.sort(key=lambda scan: scan[0])
    result, first_date, previous = [], None, None
    for scan_date, target, row in scans:
        if scan_date == previous:
            note('twee scans op dezelfde datum: alleen de eerste gebruikt')
            continue
        previous = scan_date
        if first_date is None:
            if target <= 0:
                note('eerste scan heeft SLD 0: overgeslagen (model heeft een startwaarde nodig)')
                continue
            first_date = scan_date
            if row['reference'] is not None and 'base' not in str(row['reference']).lower():
                note('eerste scan op datum heet niet "baseline": controleer de datums')
        result.append({
            'day': (scan_date - first_date).days,
            'sld_mm': target,
            'reference': str(row['reference'] or ''),
            'non_target_mm': None if row['non_target'] is None else _number(row['non_target']),
            'new_lesions': None if row['new_lesions'] is None else _new_lesions(row['new_lesions']),
        })
    return result, first_date


def read_excel(folder):
    """Koppel beide bestanden op patiëntnummer en filter op adenocarcinoom."""
    warnings, excluded = [], []
    characteristics = read_table(folder / KENMERKEN_BESTAND, KENMERKEN_KOLOMMEN)
    scan_rows, current = {}, None
    for row in read_table(folder / SCANS_BESTAND, SCAN_KOLOMMEN):
        # Staat het nummer alleen op de eerste regel van een patiënt, dan geldt het ook eronder.
        current = current if row['patient'] is None else _patient_id(row['patient'])
        if current:
            scan_rows.setdefault(current, []).append(row)
    counts = Counter(_patient_id(row['patient']) for row in characteristics if row['patient'] is not None)
    patients = []
    for row in characteristics:
        if row['patient'] is None:
            continue
        number = _patient_id(row['patient'])

        def note(message, number=number):
            warnings.append((number, message))

        if counts[number] > 1:
            excluded.append((number, 'patiëntnummer staat vaker in het kenmerkenbestand'))
            continue
        if not _is_adenocarcinoma(row['subtype']):
            excluded.append((number, 'subtype onbekend' if row['subtype'] is None else 'geen adenocarcinoom'))
            continue
        scans, first_date = _scans(scan_rows.get(number, []), note)
        if not scans:
            excluded.append((number, 'geen bruikbare scans'))
            continue
        start = None if row['start'] is None else _date(row['start'])
        history = []
        if row['treatment'] is not None:
            history.append({'start_day': None if start is None else (start - first_date).days,
                            'label': str(row['treatment']).strip()})
        patients.append({'id': number, 'name': f'Patiënt {number}', 'variables': _variables(row, note),
                         'ct_scans': scans, 'treatment_history': history})
    return {'source': 'excel', 'patients': patients, 'excluded': excluded, 'warnings': warnings}


def load_dataset():
    """Excel-bestanden uit de datamap, of de fictieve patiënten als die er niet zijn."""
    folder = data_map()
    present = [(folder / name).exists() for name in (KENMERKEN_BESTAND, SCANS_BESTAND)]
    if all(present):
        return read_excel(folder)
    if any(present):
        raise ValueError(f'In de datamap moeten zowel {KENMERKEN_BESTAND} als {SCANS_BESTAND} staan')
    demo = json.loads(DEMO_BESTAND.read_text(encoding='utf-8'))
    return {'source': 'demo', 'patients': demo['patients'], 'excluded': [], 'warnings': []}


def main():
    parser = argparse.ArgumentParser(description='Controleer het inlezen van de patiëntgegevens')
    parser.add_argument('--details', action='store_true', help='Toon patiëntnummers bij meldingen')
    args = parser.parse_args()
    try:
        data = load_dataset()
    except ValueError as error:
        parser.exit(1, f'Fout: {error}\n')
    print(f'Datamap: {data_map()}')
    print('Bron:', 'Excel-bestanden' if data['source'] == 'excel' else 'FICTIEVE demopatiënten (geen Excel gevonden)')
    print(f'Ingelezen patiënten: {len(data["patients"])}')
    for title, items in (('Niet meegenomen', data['excluded']), ('Meldingen', data['warnings'])):
        if items:
            print(f'\n{title}:')
            for message, count in Counter(message for _, message in items).items():
                numbers = [number for number, other in items if other == message]
                print(f'  {count}x {message}' + (f'  (patiënt {", ".join(numbers)})' if args.details else ''))


if __name__ == '__main__':
    main()
