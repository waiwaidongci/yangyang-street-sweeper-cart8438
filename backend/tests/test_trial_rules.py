"""Unit tests for the cost-weighted dual-version overshoot decision."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from src.domain.trials import compare, overshoot, weighted_overshoot


def pair(segment, base_window, base_measured, cand_window, cand_measured, cost=2.0):
    return {
        "segment_id": segment,
        "service_cost": cost,
        "baseline": {"window_km": base_window, "measured_km": base_measured, "service_cost": cost},
        "candidate": {"window_km": cand_window, "measured_km": cand_measured, "service_cost": cost},
    }


def test_overshoot_clips_at_zero():
    assert overshoot(500, 300) == 200
    assert overshoot(300, 500) == 0
    assert overshoot(400, 400) == 0


def test_weighted_average_uses_segment_cost():
    pairs = [
        # Cheap segment: huge raw overshoot but low weight.
        pair("cheap", 0, 0, 1000, 0, cost=1),
        # Costly segment: modest overshoot with high weight.
        pair("costly", 0, 0, 100, 0, cost=9),
    ]
    # candidate weighted mean = (1*1000 + 9*100) / 10 = 190
    assert weighted_overshoot(pairs, "candidate") == pytest.approx(190.0)


def test_stop_fires_only_when_candidate_strictly_more():
    worse = [pair("S1", 400, 380, 500, 300)]  # baseline 20 vs candidate 200
    result = compare(worse)
    assert result["decision"] == "stopped"
    assert result["weighted_overshoot_km"]["baseline"] == 20.0
    assert result["weighted_overshoot_km"]["candidate"] == 200.0
    assert result["pair_count"] == 1

    equal = [pair("S1", 500, 400, 500, 400)]  # both overshoot 100
    assert compare(equal)["decision"] == "continue"

    better = [pair("S1", 500, 100, 400, 390, cost=8)]  # 400 vs 10
    assert compare(better)["decision"] == "continue"


def test_compare_requires_pairs():
    with pytest.raises(ValueError):
        compare([])
