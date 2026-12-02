from enum import StrEnum


class Role(StrEnum):
    ANALYST = "analyst"
    REVIEWER = "reviewer"
    READER = "reader"


class RunState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Verdict(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class ShiftState(StrEnum):
    ISSUED = "issued"
    STARTED = "started"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class StopDecision(StrEnum):
    STOPPED = "stopped"
    CONTINUE = "continue"
