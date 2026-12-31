import math
import unittest
from unittest.mock import patch

from strainbench.calibration import fit
from strainbench.data import Reading
from strainbench.uncertainty import propagate


class UncertaintyTests(unittest.TestCase):
    def setUp(self):
        self.trials = [
            [Reading(str(trial), x, 2 + 10 * x, None, i + 2) for i, x in enumerate((0, 1, 2, 3, 4))]
            for trial in range(4)
        ]
        self.model = fit([row for trial in self.trials for row in trial], 1)

    def query(self, **overrides):
        settings = {
            "signal": 2, "signal_step": 0, "deflection_mm": 20,
            "deflection_step_mm": 0, "draws": 300, "seed": 17, "sensitivity": False,
        }
        return propagate(self.model, self.trials, **(settings | overrides))

    def test_exact_force_and_si_stiffness_with_zero_resolution(self):
        report = self.query()
        result = report["scenarios_by_resolution_multiplier"]["1"]
        for key, expected in (("force", 22), ("stiffness", 1100)):
            self.assertAlmostEqual(result[key]["estimate"], expected)
            self.assertAlmostEqual(result[key]["standard_uncertainty"], 0)
            for endpoint in result[key]["interval_95"]:
                self.assertAlmostEqual(endpoint, expected)
        self.assertEqual(result["stiffness"]["unit"], "N/m")

    def test_uniform_rounding_has_analytic_force_distribution(self):
        report = self.query(signal_step=0.4, deflection_mm=None, deflection_step_mm=None,
                            draws=5000, sensitivity=True)
        result = report["scenarios_by_resolution_multiplier"]
        nominal = result["1"]["force"]
        low, high = nominal["interval_95"]
        self.assertAlmostEqual(low, 22 - 1.9, delta=0.025)
        self.assertAlmostEqual(high, 22 + 1.9, delta=0.025)
        self.assertAlmostEqual(nominal["standard_uncertainty"], 4 / math.sqrt(12), delta=0.04)
        self.assertNotIn("stiffness", result["1"])
        self.assertAlmostEqual(
            result["2"]["force"]["standard_uncertainty"], 2 * nominal["standard_uncertainty"],
        )

    def test_displacement_resolution_has_analytic_reciprocal_quantiles(self):
        report = self.query(deflection_step_mm=4, draws=5000)
        low, high = report["scenarios_by_resolution_multiplier"]["1"]["stiffness"]["interval_95"]
        self.assertAlmostEqual(low, 22000 / 21.9, delta=2)
        self.assertAlmostEqual(high, 22000 / 18.1, delta=2)

    def test_trial_bootstrap_preserves_shared_offsets(self):
        offsets = (-3, -1, 1, 3)
        self.trials = [
            [Reading(row.trial, row.signal, row.force + offset, row.time, row.line) for row in trial]
            for trial, offset in zip(self.trials, offsets)
        ]
        report = self.query(draws=5000)
        force = report["scenarios_by_resolution_multiplier"]["1"]["force"]
        # A draw's fitted force averages four offsets drawn from variance 5 N².
        self.assertAlmostEqual(force["standard_uncertainty"], math.sqrt(5 / 4), delta=0.04)

    def test_prevents_extrapolation_across_full_resolution_interval(self):
        with self.assertRaisesRegex(ValueError, "extends outside"):
            self.query(signal=0.15, signal_step=0.2, sensitivity=True)

    def test_rejects_displacement_uncertainty_reaching_zero(self):
        with self.assertRaisesRegex(ValueError, "deflection interval"):
            self.query(deflection_mm=1, deflection_step_mm=2)

    def test_rejects_query_with_few_bootstrap_trials_covering_it(self):
        self.trials[1:] = [trial[1:] for trial in self.trials[1:]]
        with self.assertRaisesRegex(ValueError, "insufficient signal ranges"):
            self.query(signal=0.5)

    def test_draws_are_reproducible(self):
        first = self.query(signal_step=0.4, sensitivity=True)
        self.assertEqual(first, self.query(signal_step=0.4, sensitivity=True))

    def test_bootstrap_rejects_work_over_budget(self):
        with patch("strainbench.uncertainty.MAX_BOOTSTRAP_READINGS", 5999):
            with self.assertRaisesRegex(ValueError, "bootstrap workload"):
                self.query()

    def test_interval_report_names_its_conditions_and_exclusions(self):
        interval = self.query()["interval_model"]
        self.assertEqual(interval["quantiles"], [0.025, 0.975])
        self.assertIn("exchangeable development trials", interval["conditions"])
        self.assertIn("future-reading error", interval["excludes"])
