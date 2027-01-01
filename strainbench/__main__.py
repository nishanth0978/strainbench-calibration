"""Command-line entry point for StrainBench."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .calibration import calibrate
from .data import bounded_number, read_csv, synthetic_readings, write_csv
from .report import markdown
from .uncertainty import propagate


def number(text: str) -> float:
    try:
        return bounded_number(text, "input")
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--split", choices=("group", "time"), default="group")
    parser.add_argument("--test-trials", type=int, default=2, help="number of final test trials")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--draws", type=int, default=600, help="bootstrap draws (100–5000)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Calibrate a load cell and estimate lab measurement uncertainty.")
    parser.add_argument("--version", action="version", version=f"StrainBench {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="run a synthetic load-cell and spring experiment")
    add_common(demo)
    demo.add_argument("--case", choices=("curved", "linear"), default="curved")
    demo.add_argument("--write-csv", type=Path, help="save the synthetic input to a new CSV file")

    analyze = commands.add_parser("analyze", help="analyze a calibration CSV")
    add_common(analyze)
    analyze.add_argument("csv", type=Path)
    analyze.add_argument("--data-kind", choices=("user", "synthetic"), default="user")
    analyze.add_argument("--signal-mv", type=number, required=True)
    analyze.add_argument("--signal-resolution-mv", type=number, required=True)
    analyze.add_argument("--deflection-mm", type=number, help="displacement from the unloaded position")
    analyze.add_argument("--deflection-resolution-mm", type=number)
    analyze.add_argument("--sensitivity", action="store_true", help="compare 0x, 1x and 2x rounding steps")
    return parser


def run(args: argparse.Namespace) -> dict:
    truth = None
    if args.command == "demo":
        rows, truth = synthetic_readings(args.seed, args.case)
        signal = truth["signal_mv"]
        signal_step, deflection_step = 0.02, 0.2
        deflection = round(truth["force_n"] / truth["spring_stiffness_n_per_m"] * 1000 / deflection_step)
        deflection *= deflection_step
        sensitivity = True
        origin = f"seeded synthetic {args.case} experiment"
    else:
        rows = read_csv(args.csv)
        signal = args.signal_mv
        signal_step = args.signal_resolution_mv
        deflection = args.deflection_mm
        deflection_step = args.deflection_resolution_mm
        sensitivity = args.sensitivity
        origin = "user-supplied CSV"
        if args.data_kind == "synthetic":
            origin = "user-supplied synthetic CSV"

    model, trials, calibration = calibrate(rows, args.split, args.test_trials, args.seed)
    uncertainty = propagate(
        model, trials, signal=signal, signal_step=signal_step,
        deflection_mm=deflection, deflection_step_mm=deflection_step,
        draws=args.draws, seed=args.seed, sensitivity=sensitivity,
    )
    if args.command == "demo" and args.write_csv is not None:
        write_csv(args.write_csv, rows)
    return {
        "report_version": 1,
        "data_origin": origin,
        "seed": args.seed,
        "calibration": calibration,
        "model": {
            "coefficients_n": model.coefficients,
            "center_mv": model.center,
            "scale_mv": model.scale,
            "signal_range_mv": [model.lower, model.upper],
        },
        "uncertainty": uncertainty,
        "synthetic_truth": truth,
    }


def main() -> None:
    parser = make_parser()
    args = parser.parse_args()
    try:
        report = run(args)
    except (OSError, ValueError) as error:
        parser.exit(2, f"strainbench: {error}\n")
    if args.format == "json":
        rendered = json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False)
    else:
        rendered = markdown(report)
    print(rendered)


if __name__ == "__main__":
    # Reports and diagnostics both contain symbols outside legacy Windows code pages.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    main()
