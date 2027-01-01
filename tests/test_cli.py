import contextlib
import io
import json
import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from strainbench.data import Reading, read_csv, write_csv


def cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "strainbench", *map(str, args)],
        # Start the CLI with a Windows-style encoding even on UTF-8 hosts.
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


class CliTests(unittest.TestCase):
    def test_help_and_argparse_diagnostics_use_utf8(self):
        help_result = cli("analyze", "--help")
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("100–5000", help_result.stdout)
        error = cli("analyze", "unused.csv", "--signal-mv", "nan", "--signal-resolution-mv", 0)
        self.assertEqual(error.returncode, 2)
        self.assertIn("must be finite and within ±", error.stderr)
        self.assertEqual(error.stdout, "")

    def test_demo_is_reproducible_and_has_known_truth(self):
        first = cli("demo", "--format", "json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, cli("demo", "--format", "json").stdout)
        report = json.loads(first.stdout)
        self.assertEqual(report["calibration"]["selected_model"], "quadratic")
        self.assertEqual(report["uncertainty"]["bootstrap"]["accepted"], 600)
        self.assertIn("synthetic", report["data_origin"])
        interval = report["uncertainty"]["scenarios_by_resolution_multiplier"]["1"]["stiffness"]["interval_95"]
        truth = report["synthetic_truth"]["spring_stiffness_n_per_m"]
        self.assertLessEqual(interval[0], truth)
        self.assertGreaterEqual(interval[1], truth)

    def test_real_entry_point_replays_generated_csv_without_overwriting_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "calibration data.csv"
            demo = cli("demo", "--write-csv", path, "--format", "json")
            self.assertEqual(demo.returncode, 0, demo.stderr)
            before = path.read_bytes()
            self.assertEqual(len(read_csv(path)), 108)
            report = json.loads(demo.stdout)
            result = cli(
                "analyze", path, "--data-kind", "synthetic", "--signal-mv", "2.8",
                "--signal-resolution-mv", "0.02", "--deflection-mm", "42.6",
                "--deflection-resolution-mm", "0.2", "--sensitivity", "--format", "json",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            replay = json.loads(result.stdout)
            for key in ("model", "calibration", "uncertainty"):
                self.assertEqual(report[key], replay[key])
            self.assertIsNone(replay["synthetic_truth"])
            conflict = cli("demo", "--write-csv", path, "--draws", 100)
            self.assertEqual(conflict.returncode, 2)
            self.assertEqual(path.read_bytes(), before)

    def test_temporal_demo_reports_why_early_outlier_was_not_scored(self):
        result = cli("demo", "--case", "linear", "--split", "time", "--draws", 100)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("**Linear**", result.stdout)
        self.assertIn("outside the validation folds", result.stdout)

    def test_model_and_range_diagnostic_preserve_large_signal_offsets(self):
        tare = 1_000_000_000.0
        rows = [Reading(f"trial-{trial}", tare + level, 10 + 2 * level, None, 0)
                for trial in range(6) for level in range(4)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tare.csv"
            write_csv(path, rows)
            result = cli("analyze", path, "--signal-mv", tare + 2,
                         "--signal-resolution-mv", 0.02, "--draws", 100)
            outside = cli("analyze", path, "--signal-mv", tare + 2.99,
                          "--signal-resolution-mv", 0.04, "--draws", 100)
        self.assertEqual(result.returncode, 0, result.stderr)
        domain = re.search(r"Fit domain \[([^,]+), ([^\]]+)\]", result.stdout)
        basis = re.search(r"signal_mv - \(([^)]+)\)\) / ([^`]+)`", result.stdout)
        query = re.search(r"^Signal (\S+) mV\.", result.stdout, re.MULTILINE)
        coefficients = re.search(r"ascending order are \[([^\]]+)\]", result.stdout)
        for match in (domain, basis, query, coefficients):
            self.assertIsNotNone(match, result.stdout)
        self.assertEqual(tuple(map(float, domain.groups())), (tare, tare + 3))
        self.assertEqual(float(query[1]), tare + 2)
        center, scale = map(float, basis.groups())
        intercept, slope = map(float, coefficients[1].split(", "))
        self.assertAlmostEqual(intercept + slope * ((tare + 2 - center) / scale), 14)
        self.assertEqual(outside.returncode, 2)
        intervals = re.findall(r"\[([^,]+), ([^\]]+)\]", outside.stderr)
        self.assertEqual(len(intervals), 2, outside.stderr)
        requested, training = [tuple(map(float, endpoints)) for endpoints in intervals]
        self.assertEqual(training, (tare, tare + 3))
        self.assertLess(requested[0], training[1])
        self.assertGreater(requested[1], training[1])

    def test_module_entry_point_allows_redirected_text_streams(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["strainbench", "demo", "--draws", "100", "--format", "json"]
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(stdout), \
                contextlib.redirect_stderr(stderr):
            runpy.run_module("strainbench", run_name="__main__")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(json.loads(stdout.getvalue())["calibration"]["selected_model"], "quadratic")

    def test_malformed_csv_fails_at_line(self):
        examples = [
            ("trial,signal_mv,reference_force_n\nt1,nan,2", "CSV line 2"),
            ("trial,signal_mv,reference_force_n\nt1,2,3,4", "CSV line 2"),
            ("trial,signal_mv,reference_force_n\nt1,2", "CSV line 2"),
            ('trial,signal_mv,reference_force_n\n"t1,2,3', "CSV near line"),
            ("trial,signal_mv,reference_force_n,trial\nt1,2,3,t1", "headers"),
            ("trial,signal_mv,reference_force_n\n" + "a" * 129 + ",2,3", "printable characters"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            for data, message in examples:
                with self.subTest(data=data):
                    path.write_text(data, encoding="utf-8-sig")
                    error = cli("analyze", path, "--signal-mv", 2, "--signal-resolution-mv", 0)
                    self.assertEqual(error.returncode, 2)
                    self.assertIn(message, error.stderr)
                    self.assertEqual(error.stdout, "")

    def test_absent_test_trials_fail_with_clear_message(self):
        result = cli("demo", "--test-trials", 0)
        self.assertEqual(result.returncode, 2)
        self.assertIn("at least one final test trial", result.stderr)
