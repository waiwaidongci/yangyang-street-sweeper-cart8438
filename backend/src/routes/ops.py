from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.cache import client
from src.database import pool
from src.domain import contract, decision
from src.enums import Role
from src.models import audit
from src.principal import require


router = APIRouter(tags=["Operations"])


@router.get("/healthz")
def health():
    with pool.connection() as conn:
        conn.execute("SELECT 1").fetchone()
    client.ping()
    return {"status": "healthy", "project": contract.SLUG, "postgres": "ready", "redis": "ready"}


@router.get("/api/workflow")
def workflow():
    return {
        "project": contract.SLUG, "title": contract.TITLE, "method": contract.METHOD,
        "team": contract.TEAM, "workflow": contract.WORKFLOW, "downstream": contract.DOWNSTREAM,
        "resource": f"/api/{contract.RESOURCE}", "sample_file": contract.SAMPLE_FILE,
        "observation": contract.Observation.model_json_schema(),
        "parameters": contract.Parameters.model_json_schema(),
        "handoff_rule": decision.RULE,
        "dual_version_trials": {
            "versions": "/api/model-versions",
            "register_version": "POST /api/model-versions {name, run_id} (run must be approved)",
            "issue_order": "POST /api/trial-shifts {segment_id, version_id, window_km?, service_cost?, trial?}",
            "start": "POST /api/trial-shifts/{id}/start",
            "measure": "POST /api/trial-shifts/{id}/measure {measured_km}",
            "cancel": "POST /api/trial-shifts/{id}/cancel",
            "stop_issue": "POST /api/model-versions/{id}/stop-issue {baseline_version_id?}",
            "rules": [
                "A segment pairs only when both versions have completed trial measurements.",
                "Overshoot is max(replacement_window_km - measured_km, 0), weighted by segment service_cost.",
                "Stop-issue fires only when the candidate (new) weighted overshoot is strictly greater.",
                "Only issued, not-started candidate orders are switched back to the baseline; started orders finish on their original model.",
                "Start vs cancel/switch is resolved by the first committed conditional update.",
                "Measurements are grouped by started_version_id (the model used at scan start).",
                "Switched orders become non-trial and never backfill a trial pairing.",
                "Repeated stop-issue returns the frozen report and read-back without switching again.",
            ],
        },
    }


@router.get("/api/audit")
def recent_audit(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    _user=Depends(require(Role.REVIEWER)),
):
    with pool.connection() as conn:
        return audit.recent(conn, limit)
