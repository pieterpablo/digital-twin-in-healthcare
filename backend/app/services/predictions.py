"""Koppeling tussen de API en het voorspelmodel."""
from pathlib import Path
import sys

MODEL_DIR = Path(__file__).resolve().parents[2] / 'Algoritme_met_model'
sys.path.insert(0, str(MODEL_DIR))

from adaptive_curve import build_full_treatment_trajectory
from data_inlezen import data_map, load_dataset
from run_voorspelling import compact_patient, patient_output_path, predict_patient, save_predictions

OUTPUT_DIR = data_map() / 'voorspellingen_output'


def list_patients():
    return [{'id': p['id'], 'name': p['name'], 'scans': [
        {'scan_number': i, 'day': scan['day']} for i, scan in enumerate(p['ct_scans'], 1)]}
        for p in load_dataset()['patients']]


def prediction(patient_id, scan_number=None):
    patient = predict_patient(patient_id, scan_number=scan_number)
    reports = patient['forecast_history'] + [patient['latest_forecast']]
    patient['latest_forecast']['full_treatment_trajectory'] = build_full_treatment_trajectory(reports)
    patient['available_scans'] = next(p['scans'] for p in list_patients() if p['id'] == patient['patient_id'])
    return patient


def store_prediction(patient_id, scan_number, clear_old):
    patient = prediction(patient_id, scan_number)
    target = patient_output_path(OUTPUT_DIR, patient['patient_id'], patient['name'])
    output = {'measure': 'SLD', 'unit': 'mm', 'patients': [compact_patient(patient)]}
    save_predictions(target, output, clear_old=clear_old)
    return {'filename': target.name, 'clear_old': clear_old}