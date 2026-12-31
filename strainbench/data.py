"""Input records and the reproducible synthetic experiment."""

import csv
import math
import random
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG

COLUMNS = ("trial", "signal_mv", "reference_force_n", "time_s")
REQUIRED_COLUMNS = set(COLUMNS[:3])
MAX_MAGNITUDE = 1e12
MAX_CSV_BYTES = 16 * 1024 * 1024
MAX_READINGS = 50_000
MAX_TRIAL_CHARS = 128


@dataclass(frozen=True)
class Reading:
    trial: str
    signal: float
    force: float
    time: float | None
    line: int


def bounded_number(text: str | None, name: str) -> float:
    try:
        value = float(text)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number") from None
    if not math.isfinite(value) or abs(value) > MAX_MAGNITUDE:
        raise ValueError(f"{name} must be finite and within ±{MAX_MAGNITUDE:g}")
    return value


def read_csv(path: Path) -> list[Reading]:
    info = path.stat()
    if not S_ISREG(info.st_mode):
        raise ValueError("calibration input must be a regular CSV file")
    if info.st_size > MAX_CSV_BYTES:
        raise ValueError("calibration CSV exceeds 16 MiB")
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        try:
            headers = reader.fieldnames or []
            if len(headers) != len(set(headers)) or "" in headers:
                raise ValueError("CSV headers must be unique and nonempty")
            if not REQUIRED_COLUMNS.issubset(headers):
                required = ", ".join(COLUMNS[:3])
                raise ValueError(f"CSV requires headers {required}")
            for row in reader:
                try:
                    if len(rows) >= MAX_READINGS:
                        raise ValueError(f"calibration CSV exceeds {MAX_READINGS:,} readings")
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError("row has a different number of fields than the header")
                    trial = row["trial"].strip()
                    if not 1 <= len(trial) <= MAX_TRIAL_CHARS or not trial.isprintable():
                        raise ValueError(f"trial must have 1–{MAX_TRIAL_CHARS} printable characters")
                    time = row.get("time_s")
                    rows.append(Reading(
                        trial,
                        bounded_number(row["signal_mv"], "signal_mv"),
                        bounded_number(row["reference_force_n"], "reference_force_n"),
                        bounded_number(time, "time_s") if time and time.strip() else None,
                        reader.line_num,
                    ))
                except ValueError as error:
                    raise ValueError(f"CSV line {reader.line_num}: {error}") from error
        except csv.Error as error:
            raise ValueError(f"CSV near line {reader.line_num}: {error}") from error
    return rows


def write_csv(path: Path, rows: list[Reading]) -> None:
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            writer.writerow((row.trial, row.signal, row.force, row.time))


def synthetic_force(signal: float, case: str) -> float:
    curvature = 1.8 if case == "curved" else 0.0
    return 2.0 + 11.0 * signal + curvature * signal**2


def synthetic_readings(
    seed: int, case: str,
) -> tuple[list[Reading], dict[str, str | int | float]]:
    rng = random.Random(f"strainbench-demo:{seed}")
    rows = []
    injected_line = 0
    for trial in range(12):
        trial_offset = rng.gauss(0.0, 0.22)
        trial_gain = rng.gauss(0.0, 0.035)
        for level in range(9):
            signal = 0.5 * level + rng.uniform(-0.009, 0.009)
            force = (
                synthetic_force(signal, case) + trial_offset
                + trial_gain * signal + rng.gauss(0.0, 0.10)
            )
            line = len(rows) + 2
            if trial == 4 and level == 4:
                force += 3.5
                injected_line = line
            rows.append(Reading(f"trial-{trial + 1:02}", signal, force, trial * 60 + level, line))
    return rows, {
        "case": case,
        "signal_mv": 2.8,
        "force_n": synthetic_force(2.8, case),
        "spring_stiffness_n_per_m": 1100.0,
        "injected_outlier_csv_line": injected_line,
        "injected_outlier_trial": "trial-05",
    }
