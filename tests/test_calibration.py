import unittest
from dataclasses import replace

from strainbench.calibration import calibrate, fit, outliers, trial_partitions
from strainbench.data import Reading, synthetic_readings


def exact_trials(force_fn, count=8, signals=(-2, -1, 0, 1, 2)):
    rows = []
    for trial in range(count):
        for i, signal in enumerate(signals):
            rows.append(Reading(str(trial), signal, force_fn(signal), 10 * trial + i, len(rows) + 2))
    return rows


class FitTests(unittest.TestCase):
    def test_constant_reference_force_cannot_gain_a_slope_from_roundoff(self):
        signals = (0.03, 0.2, 0.27, 0.41, 0.48, 0.62, 0.71, 0.84)
        rows = [Reading("flat", signal, 10.0, None, i) for i, signal in enumerate(signals)]
        for degree in (1, 2):
            with self.subTest(degree=degree), self.assertRaisesRegex(ValueError, "nonzero slope"):
                fit(rows, degree)

    def test_large_tare_offset_preserves_a_resolved_calibration_slope(self):
        rows = [Reading("tare", signal, 1e9 + 0.002 * signal, None, i)
                for i, signal in enumerate((0.0, 0.3, 1.0, 2.5, 4.0))]
        model = fit(rows, 1)
        self.assertAlmostEqual(model.force(2) - model.force(0), 0.004, places=6)

    def test_exact_linear_calibration_handles_negative_slope_and_signal_offset(self):
        rows = exact_trials(lambda x: 2 - 4 * (x - 1000), signals=(999, 1000, 1001))
        model = fit(rows, 1)
        self.assertAlmostEqual(model.force(999.75), 3)
        self.assertEqual((model.lower, model.upper), (999, 1001))

    def test_chooses_linear_when_validation_error_is_at_roundoff(self):
        model, _, report = calibrate(exact_trials(lambda x: 2 + 4 * x), "group", 2, 17)
        self.assertEqual(model.name, "linear")
        self.assertIsNone(report["quadratic_relative_improvement"])

    def test_selects_exact_monotone_quadratic(self):
        model, _, report = calibrate(exact_trials(lambda x: 2 + 6 * x + x**2), "group", 2, 17)
        self.assertEqual(model.name, "quadratic")
        self.assertAlmostEqual(model.force(0.5), 5.25)
        self.assertLess(report["held_out"]["trial_weighted_rmse_n"], 1e-12)

    def test_rejects_turning_curve(self):
        model, _, report = calibrate(exact_trials(lambda x: 2 + 0.5 * x + x**2), "group", 2, 17)
        self.assertEqual(model.name, "linear")
        self.assertIn("nonzero slope", report["candidates"]["quadratic"]["unavailable_reason"])

    def test_rank_deficient_quadratic_uses_linear_baseline(self):
        rows = exact_trials(lambda x: 4 + x, signals=(0, 1))
        model, _, report = calibrate(rows, "group", 2, 17)
        self.assertEqual(model.name, "linear")
        self.assertIn("identify", report["candidates"]["quadratic"]["unavailable_reason"])


class ValidationTests(unittest.TestCase):
    def test_group_holdout_changes_test_error_without_touching_fit_and_selection(self):
        rows = exact_trials(lambda x: x**2 + 6 * x)
        model, _, report = calibrate(rows, "group", 2, 17)
        test = set(report["test_trials"])
        development = set(report["development_trials"])
        self.assertTrue(test.isdisjoint(development))
        folds = report["candidates"][model.name]["folds"]
        self.assertCountEqual([name for fold in folds for name in fold["validation_trials"]], development)
        for fold in folds:
            train, validation = set(fold["train_trials"]), set(fold["validation_trials"])
            self.assertTrue(train.isdisjoint(validation))
            self.assertEqual(train | validation, development)

        changed_rows = [replace(row, force=row.force + 100) if row.trial in test else row for row in rows]
        changed_model, _, changed = calibrate(changed_rows, "group", 2, 17)
        self.assertEqual(model, changed_model)
        self.assertEqual(report["candidates"], changed["candidates"])
        self.assertAlmostEqual(changed["held_out"]["trial_weighted_rmse_n"], 100)

    def test_rolling_folds_keep_entire_trials_in_time_order(self):
        rows = exact_trials(lambda x: x, count=10)
        by_trial, development, test, folds = trial_partitions(rows[::-1], "time", 2, 91)
        self.assertEqual(development, list("01234567"))
        self.assertEqual(test, ["8", "9"])
        self.assertEqual([validation for _, validation in folds], [["5"], ["6"], ["7"]])
        for train, validation in folds:
            last_train = max(row.time for name in train for row in by_trial[name])
            first_validation = min(row.time for name in validation for row in by_trial[name])
            self.assertLess(last_train, first_validation)

    def test_time_split_requires_complete_disjoint_windows(self):
        rows = exact_trials(lambda x: x)
        with self.assertRaisesRegex(ValueError, "time_s"):
            trial_partitions([replace(rows[0], time=None), *rows[1:]], "time", 2, 17)
        with self.assertRaisesRegex(ValueError, "separated"):
            trial_partitions([replace(rows[0], time=10), *rows[1:]], "time", 2, 17)

    def test_held_out_range_is_reported_without_refit(self):
        rows = exact_trials(lambda x: 2 + 3 * x)
        _, _, original = calibrate(rows, "time", 2, 17)
        rows[-1] = replace(rows[-1], signal=4.0, force=14.0)
        model, _, report = calibrate(rows, "time", 2, 17)
        self.assertEqual(model.upper, 2)
        self.assertEqual(report["held_out"]["out_of_range_count"], 1)
        self.assertEqual(report["candidates"], original["candidates"])

    def test_outlier_is_flagged_with_zero_mad(self):
        row = Reading("r", 2, 3, 0, 10)
        diagnostics = outliers([(row, 0.0)] * 5 + [(row, 2.0)])
        self.assertEqual(diagnostics["mad_n"], 0)
        self.assertEqual([flag["line"] for flag in diagnostics["flags"]], [10])
        self.assertIsNone(diagnostics["flags"][0]["modified_z"])

    def test_flags_seeded_outlier_without_removing_it_from_development_fit(self):
        rows, truth = synthetic_readings(17, "curved")
        model, trials, report = calibrate(rows, "group", 2, 17)
        line = truth["injected_outlier_csv_line"]
        self.assertIn(line, [flag["line"] for flag in report["diagnostics"]["flags"]])
        training_rows = [row for trial in trials for row in trial]
        self.assertIn(line, [row.line for row in training_rows])
        self.assertEqual(model, fit(training_rows, 2))
