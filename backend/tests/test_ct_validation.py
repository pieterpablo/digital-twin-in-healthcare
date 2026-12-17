"""CT-terugtests gebruiken uitsluitend eerdere scans voor de voorspelling."""
from unittest.mock import patch
import unittest
from MPC import scan_progress, validation_summary, patient_forecasts


class TestCTValidation(unittest.TestCase):
    def test_prediction_does_not_receive_held_out_measurement(self):
        previous = [dict(day=10, sld_mm=40), dict(day=58, sld_mm=35)]
        with patch('MPC.predict', return_value=dict(median=34, p10=30, p90=38)) as predict:
            report = scan_progress(previous, dict(day=95, sld_mm=32), n_samples=100)
        self.assertEqual(predict.call_args.args, ([0, 48], [40, 35], 85))
        self.assertEqual(report['validation']['error_mm'], 2)
        self.assertEqual(report['validation']['absolute_error_mm'], 2)
        self.assertTrue(report['validation']['within_80_percent_interval'])

    def test_first_scan_has_no_comparison(self):
        with patch('MPC.predict') as predict:
            report = scan_progress([], dict(day=0, sld_mm=40))
        predict.assert_not_called()
        self.assertNotIn('validation', report)
        summary = validation_summary([dict(scan_number=1, progress=report)])
        self.assertEqual(summary['n_comparisons'], 0)
        self.assertIsNone(summary['mae_mm'])

    def test_summary_uses_absolute_errors_and_interval_coverage(self):
        reports = []
        for i, (predicted, measured) in enumerate([(34, 32), (30, 34)], start=2):
            with patch('MPC.predict', return_value=dict(median=predicted, p10=31, p90=33)):
                progress = scan_progress([dict(day=0, sld_mm=40)], dict(day=42, sld_mm=measured))
            reports.append(dict(scan_number=i, progress=progress))
        summary = validation_summary(reports)
        self.assertEqual(summary['mae_mm'], 3)
        self.assertAlmostEqual(summary['rmse_mm'], 10 ** 0.5)
        self.assertEqual(summary['interval_coverage'], 0.5)

    def test_scan_selection_and_treatment_line_reset(self):
        patient = dict(id='TEST', name='Test', variables={},
                       ct_scans=[dict(day=d, sld_mm=s) for d, s in [(0,40),(42,35),(84,32),(126,30)]],
                       treatment_history=[dict(start_day=0, end_day=60, label='docetaxel'),
                                          dict(start_day=70, end_day=200, label='atezolizumab')])
        with patch('MPC.predict', return_value=dict(median=34, p10=30, p90=38, samples=[34])):
            selected = patient_forecasts(patient, scan_number=2, n_samples=10)
            complete = patient_forecasts(patient, n_samples=10)
        self.assertEqual(selected['validation_summary']['n_comparisons'], 1)
        self.assertEqual(complete['validation_summary']['n_comparisons'], 2)
        self.assertEqual([v['scan_number'] for v in complete['validation_summary']['comparisons']], [2,4])


if __name__ == '__main__':
    unittest.main()
