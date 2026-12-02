"""Business workflow for dual-version trial shifts and stop-issue."""

from uuid import UUID

import psycopg

from src.database import pool
from src.domain import trials as trial_rules
from src.enums import RunState, Verdict
from src.errors import Problem
from src.models import audit, reviews, runs, shifts, versions
from src.schemas.trials import MeasurementInput, ModelVersionInput, ShiftInput


def _approved_run(conn, run_id):
    run = runs.retrieve(conn, run_id)
    if run is None:
        raise Problem(404, "run_missing", "The referenced model run was not found.")
    if run["state"] != RunState.SUCCEEDED:
        raise Problem(409, "run_not_complete", "Only a succeeded model run can be registered as a version.")
    review = reviews.retrieve(conn, run_id)
    if review is None or review["verdict"] != Verdict.APPROVE:
        raise Problem(409, "model_not_approved", "Both model versions must carry an approving review.")
    return run


def _segment_release(conn, version, segment_id):
    """Return the released prediction record for a segment id, if present."""
    run = runs.retrieve(conn, version["run_id"])
    report = run.get("report") if run else None
    records = ((report or {}).get("artifact") or {}).get("records") or []
    for record in records:
        if record.get("id") == segment_id:
            return record
    return None


def _window_and_cost(conn, version, segment_id, window_km, service_cost):
    if window_km is not None and service_cost is not None:
        return float(window_km), float(service_cost)
    record = _segment_release(conn, version, segment_id)
    if record is None:
        raise Problem(
            422, "segment_not_released",
            f"Segment {segment_id!r} is not covered by the approved release of version {version['name']}.",
        )
    return float(record["replacement_window_km"]), float(record["service_cost"])


def register_version(data: ModelVersionInput, actor_id):
    with pool.connection() as conn:
        _approved_run(conn, data.run_id)
        try:
            version, created = versions.insert(conn, data.name, data.run_id, actor_id)
        except psycopg.errors.UniqueViolation:
            raise Problem(409, "version_conflict", "That version name or run is already registered.") from None
        if not created and version["name"] != data.name:
            raise Problem(409, "version_conflict", "That run is already registered under another name.")
        if created:
            audit.record(conn, actor_id, "model_version.registered", version["id"],
                        {"name": data.name, "run_id": str(data.run_id)})
        return version


def list_versions(limit, offset):
    with pool.connection() as conn:
        return versions.latest(conn, limit, offset)


def get_version(version_id):
    with pool.connection() as conn:
        version = versions.retrieve(conn, version_id)
    if version is None:
        raise Problem(404, "version_missing", "Model version was not found.")
    return version


def issue_shift(data: ShiftInput, actor_id):
    with pool.connection() as conn:
        version = versions.retrieve(conn, data.version_id, lock=True)
        if version is None:
            raise Problem(404, "version_missing", "Model version was not found.")
        if version["stopped_at"] is not None:
            raise Problem(409, "version_stopped", f"Version {version['name']} is stopped; no new orders may be issued.")
        window_km, service_cost = _window_and_cost(
            conn, version, data.segment_id, data.window_km, data.service_cost,
        )
        if data.trial and shifts.live_trial_exists(conn, data.segment_id, version["id"]):
            raise Problem(409, "trial_already_issued",
                          "A live trial order already exists for this segment and version.")
        try:
            shift = shifts.insert(
                conn, segment_id=data.segment_id, version_id=version["id"],
                window_km=window_km, service_cost=service_cost, trial=data.trial,
            )
        except psycopg.errors.UniqueViolation:
            raise Problem(409, "trial_already_issued",
                          "A live trial order already exists for this segment and version.") from None
        audit.record(conn, actor_id, "trial_shift.issued", shift["id"], {
            "segment_id": data.segment_id, "version_id": str(version["id"]),
            "trial": data.trial, "window_km": window_km, "service_cost": service_cost,
        })
        return shift


def list_shifts(segment_id, limit, offset):
    with pool.connection() as conn:
        return shifts.latest(conn, segment_id, limit, offset)


def get_shift(shift_id):
    with pool.connection() as conn:
        shift = shifts.retrieve(conn, shift_id)
    if shift is None:
        raise Problem(404, "shift_missing", "Shift order was not found.")
    return shift


def start_shift(shift_id, actor_id):
    with pool.connection() as conn:
        shift = shifts.retrieve(conn, shift_id, lock=True)
        if shift is None:
            raise Problem(404, "shift_missing", "Shift order was not found.")
        updated = shifts.start(conn, shift_id)
        if updated is None:
            raise Problem(409, "shift_not_issuable",
                          f"Shift is {shift['state']}; only an issued order can start scanning.")
        current = shifts.retrieve(conn, shift_id)
        audit.record(conn, actor_id, "trial_shift.started", shift_id, {
            "segment_id": shift["segment_id"],
            "started_version_id": str(current["started_version_id"]),
        })
        return current


def measure_shift(shift_id, data: MeasurementInput, actor_id):
    with pool.connection() as conn:
        shift = shifts.retrieve(conn, shift_id, lock=True)
        if shift is None:
            raise Problem(404, "shift_missing", "Shift order was not found.")
        updated = shifts.complete(conn, shift_id, data.measured_km)
        if updated is None:
            raise Problem(409, "shift_not_started",
                          f"Shift is {shift['state']}; measurement is only accepted after scan starts.")
        current = shifts.retrieve(conn, shift_id)
        audit.record(conn, actor_id, "trial_shift.measured", shift_id, {
            "segment_id": shift["segment_id"],
            "started_version_id": str(current["started_version_id"]),
            "measured_km": data.measured_km,
        })
        return current


def cancel_shift(shift_id, actor_id):
    with pool.connection() as conn:
        shift = shifts.retrieve(conn, shift_id, lock=True)
        if shift is None:
            raise Problem(404, "shift_missing", "Shift order was not found.")
        updated = shifts.cancel(conn, shift_id)
        if updated is None:
            raise Problem(409, "shift_not_issuable",
                          f"Shift is {shift['state']}; only an issued order can be cancelled.")
        audit.record(conn, actor_id, "trial_shift.cancelled", shift_id,
                     {"segment_id": shift["segment_id"]})
        return shifts.retrieve(conn, shift_id)


def _pair_evidence(rows, baseline_id, candidate_id):
    groups: dict[str, dict[UUID, dict]] = {}
    for row in rows:
        groups.setdefault(row["segment_id"], {})[row["started_version_id"]] = row
    evidence = []
    for segment_id in sorted(groups):
        sides = groups[segment_id]
        baseline = sides.get(baseline_id)
        candidate = sides.get(candidate_id)
        if baseline is None or candidate is None:
            continue
        evidence.append({
            "segment_id": segment_id,
            "service_cost": float(baseline["service_cost"]),
            "baseline": {
                "shift_id": str(baseline["id"]),
                "version_id": str(baseline_id),
                "window_km": float(baseline["current_window_km"]),
                "measured_km": float(baseline["measured_km"]),
                "overshoot_km": trial_rules.overshoot(
                    baseline["current_window_km"], baseline["measured_km"]),
            },
            "candidate": {
                "shift_id": str(candidate["id"]),
                "version_id": str(candidate_id),
                "window_km": float(candidate["current_window_km"]),
                "measured_km": float(candidate["measured_km"]),
                "overshoot_km": trial_rules.overshoot(
                    candidate["current_window_km"], candidate["measured_km"]),
            },
        })
    return evidence


def _shift_readback(conn, candidate_id):
    return [
        {
            "shift_id": row["id"],
            "segment_id": row["segment_id"],
            "state": row["state"],
            "trial": row["trial"],
            "original_order": {
                "version_id": row["original_version_id"],
                "window_km": row["original_window_km"],
            },
            "current_order": {
                "version_id": row["current_version_id"],
                "window_km": row["current_window_km"],
            },
            "started_version_id": row["started_version_id"],
            "measured_km": row["measured_km"],
            "switched": row["switched_at"] is not None,
        }
        for row in shifts.by_original_version(conn, candidate_id)
    ]


def stop_issue(candidate_id: UUID, baseline_id: UUID | None, actor_id):
    """Compare paired trials and, when the new version overshoots more, stop it.

    Retries are idempotent: a version already stopped returns its frozen report
    and a fresh per-shift read-back without switching any order again.
    """
    with pool.connection() as conn:
        candidate = versions.retrieve(conn, candidate_id, lock=True)
        if candidate is None:
            raise Problem(404, "version_missing", "Candidate model version was not found.")

        if candidate["stopped_at"] is not None:
            report = candidate["stop_report"] or {}
            return {
                "replayed": True,
                "decision": report.get("decision", "stopped"),
                "candidate_version_id": str(candidate_id),
                "baseline_version_id": report.get("baseline_version_id"),
                "stopped_at": candidate["stopped_at"],
                "weighted_overshoot_km": report.get("weighted_overshoot_km"),
                "pair_count": report.get("pair_count", 0),
                "trigger_measurements": report.get("trigger_measurements", []),
                "shifts": _shift_readback(conn, candidate_id),
            }

        if baseline_id is None:
            previous = conn.execute(
                "SELECT id FROM model_versions WHERE version_number < %s "
                "ORDER BY version_number DESC LIMIT 1",
                (candidate["version_number"],),
            ).fetchone()
            if previous is None:
                raise Problem(409, "baseline_missing",
                               "Provide baseline_version_id or register an older version first.")
            baseline_id = previous["id"]
        baseline = versions.retrieve(conn, baseline_id)
        if baseline is None:
            raise Problem(404, "version_missing", "Baseline model version was not found.")
        if baseline_id == candidate_id:
            raise Problem(422, "same_version", "Baseline and candidate must be different versions.")
        _approved_run(conn, baseline["run_id"])
        _approved_run(conn, candidate["run_id"])

        rows = shifts.completed_trials_for_pair(conn, baseline_id, candidate_id)
        evidence = _pair_evidence(rows, baseline_id, candidate_id)
        if not evidence:
            raise Problem(
                409, "pairing_incomplete",
                "Stop-issue needs at least one segment with measured trial shifts on both versions.",
            )
        decision = trial_rules.compare(evidence)

        if decision["decision"] != "stopped":
            audit.record(conn, actor_id, "model_version.stop_evaluated", candidate_id, {
                "baseline_version_id": str(baseline_id),
                "pair_count": decision["pair_count"],
                "weighted_overshoot_km": decision["weighted_overshoot_km"],
                "decision": decision["decision"],
            })
            return {
                "replayed": False,
                "decision": "continue",
                "candidate_version_id": str(candidate_id),
                "baseline_version_id": str(baseline_id),
                "stopped_at": None,
                "weighted_overshoot_km": decision["weighted_overshoot_km"],
                "pair_count": decision["pair_count"],
                "trigger_measurements": evidence,
                "shifts": _shift_readback(conn, candidate_id),
            }

        switched = []
        for order in shifts.open_issued_for_version(conn, candidate_id):
            baseline_window = shifts.window_for_segment_version(
                conn, order["segment_id"], baseline_id,
            )
            if baseline_window is None:
                release = _segment_release(conn, baseline, order["segment_id"])
                baseline_window = float(release["replacement_window_km"]) if release else None
            if baseline_window is None:
                raise Problem(
                    409, "baseline_window_missing",
                    f"Baseline version {baseline['name']} has no window for segment {order['segment_id']}; "
                    "cannot switch order back.",
                )
            result = shifts.switch_to_baseline(conn, order["id"], baseline_id, baseline_window)
            if result is not None:
                switched.append(str(order["id"]))

        report = {
            "decision": "stopped",
            "baseline_version_id": str(baseline_id),
            "candidate_version_id": str(candidate_id),
            "weighted_overshoot_km": decision["weighted_overshoot_km"],
            "pair_count": decision["pair_count"],
            "trigger_measurements": evidence,
            "switched_shift_ids": switched,
        }
        versions.mark_stopped(conn, candidate_id, actor_id, report)
        audit.record(conn, actor_id, "model_version.stopped", candidate_id, {
            "baseline_version_id": str(baseline_id),
            "pair_count": decision["pair_count"],
            "weighted_overshoot_km": decision["weighted_overshoot_km"],
            "switched_shift_ids": switched,
        })
        stopped = versions.retrieve(conn, candidate_id)
        return {
            "replayed": False,
            "decision": "stopped",
            "candidate_version_id": str(candidate_id),
            "baseline_version_id": str(baseline_id),
            "stopped_at": stopped["stopped_at"],
            "weighted_overshoot_km": decision["weighted_overshoot_km"],
            "pair_count": decision["pair_count"],
            "trigger_measurements": evidence,
            "switched_shift_ids": switched,
            "shifts": _shift_readback(conn, candidate_id),
        }
