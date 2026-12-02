from uuid import uuid4


SUMMARY = (
    "id, segment_id, trial, state, original_version_id, original_window_km, "
    "current_version_id, current_window_km, service_cost, started_version_id, "
    "measured_km, measured_at, switched_at, created_at, started_at, completed_at, "
    "cancelled_at"
)


def insert(conn, *, segment_id, version_id, window_km, service_cost, trial):
    return conn.execute(
        f"""INSERT INTO trial_shifts(id,segment_id,trial,state,original_version_id,
            original_window_km,current_version_id,current_window_km,service_cost)
        VALUES (%s,%s,%s,'issued',%s,%s,%s,%s,%s) RETURNING {SUMMARY}""",
        (uuid4(), segment_id, trial, version_id, window_km, version_id, window_km, service_cost),
    ).fetchone()


def retrieve(conn, shift_id, lock=False):
    statement = f"SELECT {SUMMARY} FROM trial_shifts WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (shift_id,)).fetchone()


def latest(conn, segment_id, limit, offset):
    if segment_id is None:
        return conn.execute(
            f"SELECT {SUMMARY} FROM trial_shifts ORDER BY created_at DESC, id DESC "
            "LIMIT %s OFFSET %s",
            (limit, offset),
        ).fetchall()
    return conn.execute(
        f"SELECT {SUMMARY} FROM trial_shifts WHERE segment_id=%s "
        "ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (segment_id, limit, offset),
    ).fetchall()


def start(conn, shift_id):
    # Conditional update is the concurrency gate: start vs cancel/switch race
    # on the same row; the first committed transition wins and the loser sees
    # zero affected rows.
    return conn.execute(
        """UPDATE trial_shifts SET state='started', started_at=now(),
        started_version_id=current_version_id
        WHERE id=%s AND state='issued' RETURNING id""",
        (shift_id,),
    ).fetchone()


def complete(conn, shift_id, measured_km):
    return conn.execute(
        """UPDATE trial_shifts SET state='completed', measured_km=%s, measured_at=now(),
        completed_at=now()
        WHERE id=%s AND state='started' RETURNING id""",
        (measured_km, shift_id),
    ).fetchone()


def cancel(conn, shift_id):
    return conn.execute(
        """UPDATE trial_shifts SET state='cancelled', cancelled_at=now()
        WHERE id=%s AND state='issued' RETURNING id""",
        (shift_id,),
    ).fetchone()


def switch_to_baseline(conn, shift_id, baseline_id, baseline_window):
    """Switch an unstarted candidate ticket back to the baseline version."""
    return conn.execute(
        """UPDATE trial_shifts SET current_version_id=%s, current_window_km=%s,
        trial=false, switched_at=now()
        WHERE id=%s AND state='issued' AND current_version_id<>%s RETURNING id""",
        (baseline_id, baseline_window, shift_id, baseline_id),
    ).fetchone()


def open_issued_for_version(conn, version_id):
    return conn.execute(
        f"SELECT {SUMMARY} FROM trial_shifts WHERE current_version_id=%s AND state='issued' "
        "ORDER BY created_at, id",
        (version_id,),
    ).fetchall()


def completed_trials_for_pair(conn, baseline_id, candidate_id):
    """Completed trial orders for the two compared versions, grouped by segment.

    Measurement attribution follows the version the shift actually started on
    (started_version_id); switched orders have trial=false and never pair.
    """
    return conn.execute(
        f"""SELECT {SUMMARY} FROM trial_shifts
        WHERE state='completed' AND trial
          AND started_version_id IN (%s, %s)
        ORDER BY segment_id, started_version_id, completed_at, id""",
        (baseline_id, candidate_id),
    ).fetchall()


def by_original_version(conn, version_id):
    return conn.execute(
        f"SELECT {SUMMARY} FROM trial_shifts WHERE original_version_id=%s "
        "ORDER BY created_at, id",
        (version_id,),
    ).fetchall()


def live_trial_exists(conn, segment_id, version_id):
    return conn.execute(
        """SELECT 1 FROM trial_shifts
        WHERE segment_id=%s AND original_version_id=%s AND trial
          AND state<>'cancelled' LIMIT 1""",
        (segment_id, version_id),
    ).fetchone()


def window_for_segment_version(conn, segment_id, version_id):
    """Window recorded by the most recent live order of a version on a segment."""
    row = conn.execute(
        f"SELECT {SUMMARY} FROM trial_shifts WHERE segment_id=%s "
        "AND original_version_id=%s AND state<>'cancelled' "
        "ORDER BY trial DESC, created_at DESC, id DESC LIMIT 1",
        (segment_id, version_id),
    ).fetchone()
    return float(row["current_window_km"]) if row else None
