"""Cost-weighted comparison of two brush-life model versions on paired trials.

A segment becomes a pair only after both versions have a completed trial shift
whose measurement was taken with the model the shift actually started on.
Overshoot is the part of the replacement window that lies beyond the measured
brush life; weaker (lower) maintenance cost carries proportionally less weight.
"""

import numpy as np

from src.domain.numeric import number


def overshoot(window_km, measured_km):
    return max(float(window_km) - float(measured_km), 0.0)


def weighted_overshoot(rows, side):
    if not rows:
        raise ValueError("Pairing requires at least one completed trial on each model version.")
    cost = np.asarray([float(row["service_cost"]) for row in rows], dtype=float)
    value = np.asarray([overshoot(row[side]["window_km"], row[side]["measured_km"]) for row in rows], dtype=float)
    return float(np.average(value, weights=cost))


def compare(pairs):
    """Return the stop decision and both weighted overshoot values."""
    if not pairs:
        raise ValueError("Pairing requires at least one completed trial on each model version.")
    baseline = weighted_overshoot(pairs, "baseline")
    candidate = weighted_overshoot(pairs, "candidate")
    return {
        "decision": "stopped" if candidate > baseline else "continue",
        "weighted_overshoot_km": {
            "baseline": number(baseline),
            "candidate": number(candidate),
        },
        "pair_count": len(pairs),
    }
