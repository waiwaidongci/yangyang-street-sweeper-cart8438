from uuid import uuid4

from psycopg.types.json import Jsonb


SUMMARY = "id, version_number, name, run_id, registered_by, registered_at, stopped_at, stopped_by"


def insert(conn, name, run_id, actor_id):
    created = conn.execute(
        f"INSERT INTO model_versions(id,name,run_id,registered_by) VALUES (%s,%s,%s,%s) "
        f"ON CONFLICT(run_id) DO NOTHING RETURNING {SUMMARY}",
        (uuid4(), name, run_id, actor_id),
    ).fetchone()
    if created:
        return created, True
    return conn.execute(f"SELECT {SUMMARY} FROM model_versions WHERE run_id=%s", (run_id,)).fetchone(), False


def retrieve(conn, version_id, lock=False):
    statement = "SELECT * FROM model_versions WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (version_id,)).fetchone()


def by_name(conn, name):
    return conn.execute(f"SELECT {SUMMARY} FROM model_versions WHERE name=%s", (name,)).fetchone()


def latest(conn, limit, offset):
    return conn.execute(
        f"SELECT {SUMMARY} FROM model_versions ORDER BY version_number DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def mark_stopped(conn, version_id, actor_id, report):
    return conn.execute(
        """UPDATE model_versions SET stopped_at=now(), stopped_by=%s, stop_report=%s
        WHERE id=%s AND stopped_at IS NULL RETURNING id""",
        (actor_id, Jsonb(report), version_id),
    ).fetchone()
