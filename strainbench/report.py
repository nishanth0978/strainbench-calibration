"""Human-readable rendering of the same fields returned in JSON."""

import html
import re


def escape(text: str) -> str:
    return re.sub(r"([\\\x60*_[\]{}()#!|])", r"\\\1", html.escape(text))


def show(value: float | None) -> str:
    return "unavailable" if value is None else f"{value:.7g}"


def exact_number(value: float) -> str:
    """Keep model parameters and inputs usable at large offsets."""
    return repr(value).removesuffix(".0")


def markdown(report: dict) -> str:
    calibration = report["calibration"]
    model = report["model"]
    held_out = calibration["held_out"]
    diagnostic = calibration["diagnostics"]
    uncertainty = report["uncertainty"]
    boot = uncertainty["bootstrap"]
    coefficients = ", ".join(map(exact_number, model["coefficients_n"]))
    lines = [
        "# StrainBench calibration report",
        "",
        f"Data origin — {report['data_origin']}. Seed {report['seed']}.",
        "",
        "## Model selection",
        "",
        f"**{calibration['selected_model'].title()}**. {calibration['reason']}",
        "",
        f"Split method **{calibration['split']}**. "
        f"{len(calibration['development_trials'])} development trials and "
        f"{len(calibration['test_trials'])} final test trials.",
        "",
        "| Candidate | Validation RMSE (N) | Folds scored |",
        "| --- | ---: | ---: |",
    ]
    for name, candidate in calibration["candidates"].items():
        rmse = show(candidate["validation_rmse_n"])
        lines.append(f"| {name} | {rmse} | {len(candidate['folds'])} |")
    lines.append("")
    for name, candidate in calibration["candidates"].items():
        if candidate["unavailable_reason"]:
            lines.append(f"- {name.title()} unavailable. {escape(candidate['unavailable_reason'])}")
    improvement = calibration["quadratic_relative_improvement"]
    if improvement is not None:
        threshold = calibration["quadratic_min_relative_improvement"]
        lines += [f"Quadratic RMSE improvement {improvement:.1%}. Selection threshold {threshold:.0%}.", ""]
    lines += [
        f"Final test RMSE **{show(held_out['trial_weighted_rmse_n'])} N** across "
        f"{held_out['reading_count']} readings. "
        f"{held_out['out_of_range_count']} were outside the development signal range.",
        "",
        f"Final test trials — {', '.join(map(escape, calibration['test_trials']))}.",
        "",
        f"Fit domain [{exact_number(model['signal_range_mv'][0])}, "
        f"{exact_number(model['signal_range_mv'][1])}] mV.",
        "",
        "The force estimate is a polynomial in "
        f"`z = (signal_mv - ({exact_number(model['center_mv'])})) / {exact_number(model['scale_mv'])}`. "
        f"Coefficients in ascending order are [{coefficients}] N.",
        "",
        "## Out-of-fold residual flags",
        "",
        f"{len(diagnostic['flags'])} of {diagnostic['count']} validation readings flagged. "
        f"MAD {show(diagnostic['mad_n'])} N. Rule — {escape(diagnostic['rule'])}.",
        "Every reading was retained.",
        "",
    ]
    if diagnostic["flags"]:
        lines += ["| CSV line | Trial | Residual (N) | Modified z |", "| ---: | --- | ---: | ---: |"]
        for flag in diagnostic["flags"]:
            lines.append(
                f"| {flag['line']} | {escape(flag['trial'])} | {show(flag['residual_n'])} "
                f"| {show(flag['modified_z'])} |"
            )
        lines.append("")
    lines += [
        "## Uncertainty at the requested reading",
        "",
        f"Signal {exact_number(uncertainty['signal_mv'])} mV. "
        f"Resolution step {exact_number(uncertainty['signal_resolution_mv'])} mV.",
    ]
    if uncertainty["deflection_mm"] is not None:
        lines += [
            f"Deflection {exact_number(uncertainty['deflection_mm'])} mm. "
            f"Resolution step {exact_number(uncertainty['deflection_resolution_mm'])} mm. "
            "Stiffness uses force divided by deflection in metres.",
        ]
    lines += [
        f"Whole-trial bootstrap accepted {boot['accepted']}/{boot['attempted']} draws "
        f"from {boot['trial_count']} development trials. "
        f"{boot['rejected_unstable_fit']} unstable fits and "
        f"{boot['rejected_out_of_range']} out-of-range fits were discarded.",
        "",
        "| Resolution multiplier | Quantity | Estimate | 95% percentile interval | Standard uncertainty |",
        "| ---: | --- | ---: | ---: | ---: |",
    ]
    for factor, outputs in uncertainty["scenarios_by_resolution_multiplier"].items():
        for quantity, result in outputs.items():
            low, high = map(show, result["interval_95"])
            lines.append(
                f"| {factor}x | {quantity} ({result['unit']}) | {show(result['estimate'])} | "
                f"[{low}, {high}] | {show(result['standard_uncertainty'])} |"
            )
    lines += [
        "",
        "The intervals combine fitted-curve variation with independent uniform rounding "
        "errors of ±half a resolution step. They assume exchangeable development trials and "
        "condition on the selected model and accepted bootstrap fits. They exclude separate "
        "future-reading error, reference-standard uncertainty, and systematic effects such as drift.",
    ]
    if report.get("synthetic_truth"):
        truth = report["synthetic_truth"]
        flags = {flag["line"] for flag in diagnostic["flags"]}
        injected = truth["injected_outlier_csv_line"]
        trial = truth["injected_outlier_trial"]
        validation_trials = {
            name
            for fold in calibration["candidates"][calibration["selected_model"]]["folds"]
            for name in fold["validation_trials"]
        }
        outlier_result = (
            "flagged" if injected in flags else
            "scored without a flag" if trial in validation_trials else
            "outside the validation folds"
        )
        lines += [
            "",
            "## Synthetic truth",
            "",
            f"Generating force at {show(truth['signal_mv'])} mV was {show(truth['force_n'])} N. "
            f"Generating spring stiffness was {show(truth['spring_stiffness_n_per_m'])} N/m.",
            f"The injected outlier on CSV line {injected} was {outlier_result}.",
        ]
    return "\n".join(lines)
