"""Technische tests met expliciet fictieve scenariocurves, geen klinische validatie."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import unittest

# Ook uitvoerbaar vanuit backend/tests in de repository.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Algoritme_met_model'))
from MPC import optimize_plan, recist_target_status, cost_function

MEASUREMENTS = [{'day': 0, 'sld_mm': 40}, {'day': 42, 'sld_mm': 30}]
BASELINE = [dict(day=d, median=s, p10=s-3, p90=s+3, p_pd=0.2)
            for d, s in [(84, 31), (126, 32), (168, 33)]]
VARIABLES = dict(histology='adenocarcinoma', tumor_stage='IV', patient_id='TEST',
                 current_treatment='docetaxel', performance_status=1,
                 treatment_line=2, prior_platinum=True)

def scenario(name, value):
    # Voorbeeldwaarden voor softwaretests; ze zijn geen literatuurparameters.
    return dict(name=name, patient_id='TEST', as_of_day=42,
                plan=['docetaxel'] * 3, guideline_approved=True,
                eligibility_source='https://example.org/test-guideline',
                response_source=dict(url='https://example.org/test-model', measure='SLD_mm',
                                     treatment_change_supported=False),
                trajectory=[dict(day=p['day'], sld_mm=value, p10=value-2, p90=value+2)
                            for p in BASELINE])


class TestMPC(unittest.TestCase):
    def test_scenario_without_toxicity_is_accepted(self):
        r = optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [scenario('zonder bijwerkingengegevens', 20)])
        self.assertEqual(r['selected_scenario'], 'zonder bijwerkingengegevens')
        self.assertEqual(set(r['components']), {'tumor', 'uncertainty'})
        self.assertEqual(set(r['weights']), {'tumor', 'uncertainty'})
        self.assertNotIn('horizon_specific_toxicity', r['ontbreekt'])

    def test_cost_matches_hand_calculation(self):
        measurements = [dict(day=0, sld_mm=40), dict(day=84, sld_mm=32)]
        points = [dict(day=d, sld_mm=v, p10=v-2, p90=v+2)
                  for d, v in [(126, 29), (168, 27), (210, 26)]]
        r = cost_function(points, measurements)
        self.assertAlmostEqual(r['components']['tumor'], 3570 / 5040)
        self.assertAlmostEqual(r['components']['uncertainty'], 0.25 * 0.10)
        self.assertAlmostEqual(r['score'], 3570 / 5040 + 0.025)

    def test_wrong_curve_horizon_excluded(self):
        a = scenario('verkeerde horizon', 15)
        a['trajectory'][0]['day'] += 1
        self.assertIsNone(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a])['plan'])

    def test_no_invented_treatment_effect(self):
        r = optimize_plan(BASELINE, MEASUREMENTS, VARIABLES)
        self.assertEqual([p['sld_mm'] for p in r['trajectory']], [31, 32, 33])
        self.assertIsNone(r['plan'])
        self.assertFalse(r['optimization_performed'])
        self.assertEqual(r['status'], 'forecast_only')

    def test_recist_requires_both_thresholds(self):
        self.assertFalse(recist_target_status([dict(day=0, sld_mm=10), dict(day=42, sld_mm=12)])['target_pd'])
        r = recist_target_status([dict(day=0, sld_mm=10), dict(day=42, sld_mm=15)])
        self.assertTrue(r['target_pd'])
        self.assertEqual(r['threshold_mm'], 15)

    def test_approval_is_hard_constraint(self):
        a, b = scenario('niet toegestaan', 5), scenario('wel toegestaan', 25)
        a['guideline_approved'] = False
        r = optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a, b])
        self.assertEqual(r['selected_scenario'], 'wel toegestaan')
        self.assertEqual(r['candidates'][0]['status'], 'excluded')
        self.assertFalse(r['optimization_performed'])

    def test_wrong_patient_stale_forecast_and_missing_source(self):
        for field, value in [('patient_id', 'OTHER'), ('as_of_day', 0), ('response_source', {})]:
            a = scenario('ongeldig', 15)
            a[field] = value
            self.assertEqual(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a])['status'], 'forecast_only')

    def test_current_curve_is_not_a_switch_model(self):
        a = scenario('overstappen', 15)
        a['plan'] = ['atezolizumab'] * 3
        self.assertIsNone(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a])['plan'])

    def test_new_lesions_need_review(self):
        r = optimize_plan(BASELINE, MEASUREMENTS, dict(VARIABLES, new_lesions=1),
                          [scenario('doorgaan', 15)])
        self.assertEqual(r['status'], 'review_required')
        self.assertIsNone(r['next_action'])

    def test_local_treatment_not_supported(self):
        r = optimize_plan(BASELINE, MEASUREMENTS, dict(VARIABLES, tumor_stage='I'))
        self.assertEqual(r['status'], 'out_of_scope')

    def test_nonfinite_or_negative_values_excluded(self):
        for value in (float('nan'), -1):
            a = scenario('ongeldige curve', 15)
            a['trajectory'][0]['sld_mm'] = value
            self.assertIsNone(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a])['plan'])

    def test_inputs_not_mutated(self):
        a = scenario('test', 15)
        before = deepcopy(a)
        optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a])
        self.assertEqual(a, before)

    def test_uncertainty_can_change_choice(self):
        a, b = scenario('breed', 15), scenario('smal', 20)
        for p in a['trajectory']:
            p.update(p10=0, p90=100)
        self.assertEqual(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a, b],
                                      uncertainty_weight=0)['selected_scenario'], 'breed')
        self.assertEqual(optimize_plan(BASELINE, MEASUREMENTS, VARIABLES, [a, b],
                                      uncertainty_weight=2)['selected_scenario'], 'smal')

    def test_nadir_is_not_previous_scan(self):
        r = recist_target_status([dict(day=0, sld_mm=100), dict(day=42, sld_mm=40),
                                  dict(day=84, sld_mm=47), dict(day=126, sld_mm=48)])
        self.assertTrue(r['target_pd'])
        self.assertEqual(r['threshold_mm'], 48)

    def test_unknown_ecog_and_first_line_not_assumed_eligible(self):
        for changes in (dict(performance_status=None), dict(performance_status=2),
                        dict(treatment_line=1), dict(prior_platinum=None)):
            v = dict(VARIABLES, **changes)
            r = optimize_plan(BASELINE, MEASUREMENTS, v, [scenario('ongeschikt', 15)])
            self.assertIsNone(r['plan'])

if __name__ == '__main__':
    unittest.main()
