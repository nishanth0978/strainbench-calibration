"""Polynomial fits, trial splits, and out-of-fold residual diagnostics."""

import math
import random
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean, median

from .data import Reading

QUADRATIC_MIN_IMPROVEMENT = 0.10


@dataclass(frozen=True)
class Model:
    coefficients: tuple[float, ...]
    center: float
    scale: float
    lower: float
    upper: float

    @property
    def name(self) -> str:
        return "linear" if len(self.coefficients) == 2 else "quadratic"

    def force(self, signal: float) -> float:
        z = (signal - self.center) / self.scale
        result = 0.0
        for coefficient in reversed(self.coefficients):
            result = result * z + coefficient
        return result

    def covers(self, low: float, high: float) -> bool:
        return self.lower <= low and high <= self.upper


def fit(rows: list[Reading], degree: int) -> Model:
    """Solve least squares by modified Gram–Schmidt QR on a centered design."""
    signals = [row.signal for row in rows]
    lower, upper = min(signals), max(signals)
    scale = (upper - lower) / 2
    if scale <= 1e-12 * max(1.0, abs(lower), abs(upper)):
        raise ValueError("training signals are too close together for a stable fit")
    center = lower + scale
    z = [(signal - center) / scale for signal in signals]
    q = []
    r = [[0.0] * (degree + 1) for _ in range(degree + 1)]
    for column in range(degree + 1):
        vector = [value**column for value in z]
        for previous, basis in enumerate(q):
            projection = math.fsum(v * b for v, b in zip(vector, basis))
            r[previous][column] = projection
            vector = [v - projection * b for v, b in zip(vector, basis)]
        length = math.sqrt(math.fsum(v * v for v in vector))
        if length <= 1e-10 * math.sqrt(len(rows)):
            raise ValueError("training signals do not identify the polynomial coefficients")
        r[column][column] = length
        q.append([value / length for value in vector])

    # Remove the force offset before projection so it cannot create a false gradient.
    force_origin = rows[0].force
    forces = [row.force - force_origin for row in rows]
    projected = [math.fsum(w * force for w, force in zip(basis, forces)) for basis in q]
    coefficient = [0.0] * (degree + 1)
    for i in range(degree, -1, -1):
        tail = math.fsum(r[i][j] * coefficient[j] for j in range(i + 1, degree + 1))
        coefficient[i] = (projected[i] - tail) / r[i][i]
    coefficient[0] += force_origin
    curvature = coefficient[2] if degree == 2 else 0.0
    slope = coefficient[1]
    first_slope, last_slope = slope - 2 * curvature, slope + 2 * curvature
    slope_tolerance = 16 * math.ulp(max(abs(row.force) for row in rows))
    if (min(abs(first_slope), abs(last_slope)) <= slope_tolerance
            or (first_slope > 0) != (last_slope > 0)):
        raise ValueError("fit lacks a consistent nonzero slope above roundoff over its training signal range")
    return Model(tuple(coefficient), center, scale, lower, upper)


def trial_partitions(rows: list[Reading], mode: str, test_count: int, seed: int):
    by_trial = defaultdict(list)
    for row in rows:
        by_trial[row.trial].append(row)
    if test_count < 1:
        raise ValueError("at least one final test trial is required")
    if len(by_trial) < test_count + 4:
        raise ValueError(f"need at least {test_count + 4} distinct trials for this split")

    names = sorted(by_trial)
    if mode == "time":
        windows = {}
        for name in names:
            times = [row.time for row in by_trial[name]]
            if any(time is None for time in times):
                raise ValueError("time split needs time_s on every reading")
            windows[name] = (min(times), max(times))
        names.sort(key=lambda name: windows[name][0])
        for earlier, later in zip(names, names[1:]):
            if windows[earlier][1] >= windows[later][0]:
                raise ValueError("time split needs strictly separated trial time ranges")
    else:
        random.Random(f"strainbench-split:{seed}").shuffle(names)

    development, test = names[:-test_count], names[-test_count:]
    if mode == "time":
        first_validation = max(2, len(development) - 3)
        folds = [(development[:i], [development[i]]) for i in range(first_validation, len(development))]
    else:
        folds = [
            ([name for i, name in enumerate(development) if i % 3 != fold], development[fold::3])
            for fold in range(3)
        ]
    return dict(by_trial), development, test, folds


def gather(by_trial: dict[str, list[Reading]], names: list[str]) -> list[Reading]:
    return [row for name in names for row in by_trial[name]]


def score(model: Model, rows: list[Reading]) -> tuple[dict, list[tuple[Reading, float]]]:
    residuals = [(row, row.force - model.force(row.signal)) for row in rows]
    grouped = defaultdict(list)
    for row, residual in residuals:
        grouped[row.trial].append(residual)
    errors = [mean(residual**2 for residual in residual_group) for residual_group in grouped.values()]
    return {
        "trial_weighted_rmse_n": math.sqrt(mean(errors)),
        "mean_residual_n": mean(residual for _, residual in residuals),
        "out_of_range_count": sum(not model.covers(row.signal, row.signal) for row in rows),
        "reading_count": len(rows),
    }, residuals


def outliers(residuals: list[tuple[Reading, float]]) -> dict:
    center = median(residual for _, residual in residuals)
    mad = median(abs(residual - center) for _, residual in residuals)
    tolerance = 128 * math.ulp(max(1.0, max(abs(row.force) for row, _ in residuals)))
    flags = []
    for row, residual in residuals:
        deviation = abs(residual - center)
        modified_z = 0.6744897501960817 * (residual - center) / mad if mad > tolerance else None
        flagged = deviation > tolerance if modified_z is None else abs(modified_z) > 3.5
        if flagged:
            flags.append({
                "line": row.line, "trial": row.trial, "residual_n": residual,
                "modified_z": modified_z,
            })
    return {
        "median_n": center, "mad_n": mad, "count": len(residuals),
        "rule": (
            "absolute modified z-score > 3.5" if mad > tolerance
            else "MAD within numerical tolerance; non-tied residuals flagged"
        ),
        "numerical_tolerance_n": tolerance,
        "flags": sorted(flags, key=lambda flag: flag["line"]),
    }


def calibrate(rows: list[Reading], mode: str, test_count: int, seed: int):
    by_trial, development, test, folds = trial_partitions(rows, mode, test_count, seed)
    development_rows = gather(by_trial, development)
    candidates = {}
    for degree, name in ((1, "linear"), (2, "quadratic")):
        fold_reports = []
        residuals = []
        fitted = None
        reason = None
        for train_names, validation_names in folds:
            try:
                fold_model = fit(gather(by_trial, train_names), degree)
            except ValueError as error:
                reason = f"Validation trial(s) {', '.join(validation_names)}: {error}"
                break
            metrics, fold_residuals = score(fold_model, gather(by_trial, validation_names))
            fold_reports.append({
                "train_trials": train_names, "validation_trials": validation_names, **metrics,
            })
            residuals.extend(fold_residuals)
        if reason is None:
            try:
                fitted = fit(development_rows, degree)
            except ValueError as error:
                reason = f"Development fit: {error}"
        candidates[name] = (fitted, {
            "validation_rmse_n": (
                math.sqrt(
                    math.fsum(
                        fold["trial_weighted_rmse_n"]**2 * len(fold["validation_trials"])
                        for fold in fold_reports
                    ) / sum(len(fold["validation_trials"]) for fold in fold_reports)
                )
                if fitted is not None else None
            ),
            "folds": fold_reports,
            "unavailable_reason": reason,
        }, residuals)

    linear, linear_report, _ = candidates["linear"]
    quadratic, quadratic_report, _ = candidates["quadratic"]
    if linear is None:
        raise ValueError(f"linear baseline unavailable: {linear_report['unavailable_reason']}")

    baseline_error = linear_report["validation_rmse_n"]
    quadratic_error = quadratic_report["validation_rmse_n"]
    force_tolerance = 128 * math.ulp(max(1.0, max(abs(row.force) for row in development_rows)))
    improvement = None
    if quadratic is not None and baseline_error > force_tolerance:
        improvement = 1 - quadratic_error / baseline_error

    selected = linear
    if quadratic is None:
        reason = "Quadratic unavailable under the fit checks."
    elif improvement is None:
        reason = "Linear validation error is at numerical precision."
    elif improvement >= QUADRATIC_MIN_IMPROVEMENT:
        selected = quadratic
        reason = "Quadratic met the required cross-validation improvement."
    else:
        reason = "Quadratic did not meet the required cross-validation improvement."

    held_out, _ = score(selected, gather(by_trial, test))
    return selected, [by_trial[name] for name in development], {
        "split": mode,
        "development_trials": development,
        "test_trials": test,
        "selected_model": selected.name,
        "reason": reason,
        "quadratic_min_relative_improvement": QUADRATIC_MIN_IMPROVEMENT,
        "quadratic_relative_improvement": improvement,
        "candidates": {name: report for name, (_, report, _) in candidates.items()},
        "held_out": held_out,
        "diagnostics": outliers(candidates[selected.name][2]),
    }
