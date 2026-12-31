"""Trial bootstrap and resolution propagation for force and spring stiffness."""

import math
import random
from statistics import stdev

from .calibration import Model, fit
from .data import Reading

MAX_BOOTSTRAP_READINGS = 5_000_000


def percentile(ordered: list[float], fraction: float) -> float:
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (position - lower) * (ordered[upper] - ordered[lower])


def summarize(samples: list[float], estimate: float, unit: str) -> dict:
    ordered = sorted(samples)
    return {
        "estimate": estimate,
        "unit": unit,
        "interval_95": [percentile(ordered, 0.025), percentile(ordered, 0.975)],
        "standard_uncertainty": stdev(samples),
    }


def propagate(
    model: Model, trials: list[list[Reading]], *, signal: float, signal_step: float,
    deflection_mm: float | None, deflection_step_mm: float | None,
    draws: int, seed: int, sensitivity: bool,
) -> dict:
    if not 100 <= draws <= 5000:
        raise ValueError("draws must be between 100 and 5000")
    if not math.isfinite(signal_step) or signal_step < 0:
        raise ValueError("signal resolution must be finite and nonnegative")
    if draws * sum(len(trial) for trial in trials) > MAX_BOOTSTRAP_READINGS:
        raise ValueError("bootstrap workload exceeds 5 million reading fits; reduce --draws")

    factors = (0, 1, 2) if sensitivity else (1,)
    widest_half_signal_step = factors[-1] * signal_step / 2
    lower, upper = signal - widest_half_signal_step, signal + widest_half_signal_step
    if not model.covers(lower, upper):
        raise ValueError(
            f"requested signal interval [{lower:.8g}, {upper:.8g}] mV extends outside "
            f"the development fit range [{model.lower:.8g}, {model.upper:.8g}] mV"
        )

    if deflection_mm is None and deflection_step_mm is not None:
        raise ValueError("deflection resolution requires a deflection")
    if deflection_mm is not None:
        if (deflection_step_mm is None or not math.isfinite(deflection_step_mm)
                or deflection_step_mm < 0):
            raise ValueError("stiffness requires an explicit finite nonnegative deflection resolution")
        if not math.isfinite(deflection_mm):
            raise ValueError("deflection must be finite")
        if deflection_mm - factors[-1] * deflection_step_mm / 2 < 1e-6:
            raise ValueError("the full deflection interval must be at least 1e-6 mm")

    bootstrap_rng = random.Random(f"strainbench-bootstrap:{seed}")
    resolution_rng = random.Random(f"strainbench-resolution:{seed}")
    degree = len(model.coefficients) - 1
    force_by_factor = {factor: [] for factor in factors}
    stiffness_by_factor = {factor: [] for factor in factors}
    rejected_fit = 0
    rejected_range = 0
    remaining_readings = MAX_BOOTSTRAP_READINGS

    for _ in range(draws):
        sampled_trials = bootstrap_rng.choices(trials, k=len(trials))
        remaining_readings -= sum(map(len, sampled_trials))
        if remaining_readings < 0:
            raise ValueError("bootstrap workload exceeds 5 million reading fits; reduce --draws")
        try:
            draw_model = fit([row for trial in sampled_trials for row in trial], degree)
        except ValueError:
            rejected_fit += 1
            continue
        if not draw_model.covers(lower, upper):
            rejected_range += 1
            continue
        signal_error = resolution_rng.uniform(-0.5, 0.5) * signal_step
        deflection_error = resolution_rng.uniform(-0.5, 0.5) * (deflection_step_mm or 0.0)
        for factor in factors:
            force = draw_model.force(signal + factor * signal_error)
            force_by_factor[factor].append(force)
            if deflection_mm is not None:
                stiffness_by_factor[factor].append(
                    force / ((deflection_mm + factor * deflection_error) / 1000)
                )

    accepted = draws - rejected_fit - rejected_range
    if 5 * accepted < 4 * draws:
        raise ValueError(
            f"only {accepted}/{draws} bootstrap draws supported this estimate "
            f"({rejected_fit} unstable fits, {rejected_range} insufficient signal ranges); "
            "collect more independent trials spanning the query or use a more central signal"
        )

    nominal_force = model.force(signal)
    scenarios = {}
    for factor in factors:
        results = {"force": summarize(force_by_factor[factor], nominal_force, "N")}
        if deflection_mm is not None:
            stiffness = nominal_force / (deflection_mm / 1000)
            results["stiffness"] = summarize(stiffness_by_factor[factor], stiffness, "N/m")
        scenarios[str(factor)] = results
    return {
        "signal_mv": signal,
        "signal_resolution_mv": signal_step,
        "deflection_mm": deflection_mm,
        "deflection_resolution_mm": deflection_step_mm,
        "signal_resolution_sd_mv": signal_step / math.sqrt(12),
        "deflection_resolution_sd_mm": (
            deflection_step_mm / math.sqrt(12) if deflection_step_mm is not None else None
        ),
        "interval_model": {
            "quantiles": [0.025, 0.975],
            "rounding": "independent uniform half-step errors",
            "conditions": ["selected model", "accepted bootstrap fits", "exchangeable development trials"],
            "excludes": ["future-reading error", "reference-standard uncertainty", "systematic effects"],
        },
        "bootstrap": {
            "unit": "development trial", "trial_count": len(trials),
            "attempted": draws, "accepted": accepted,
            "rejected_unstable_fit": rejected_fit, "rejected_out_of_range": rejected_range,
        },
        "scenarios_by_resolution_multiplier": scenarios,
    }
