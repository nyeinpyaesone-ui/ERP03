"""Low-cardinality metrics emitted only after durable operation commits."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from prometheus_client import Counter
from sqlalchemy import event
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

OPERATION_TRANSITIONS = Counter(
    "erp03_operation_transitions_total",
    "Total durable operation state transitions",
    ["operation_type", "from_state", "to_state"],
)
OPERATION_RETRIES = Counter(
    "erp03_operation_retries_total",
    "Total scheduled durable-operation retries",
    ["operation_type", "error_code"],
)

_CALLBACKS_KEY = "erp03_after_commit_callbacks"
_OUTCOME_KEY = "erp03_transaction_outcome"


def defer_until_commit(session: Session, callback: Callable[[], None]) -> None:
    """Run an observation only if the outer database transaction commits.

    Callbacks must be registered in the outer transaction, never inside a
    savepoint. This keeps a rolled-back nested unit of work from leaking an
    observation into a later successful outer commit.
    """
    if session.in_nested_transaction():
        raise RuntimeError("after-commit observers must be registered outside savepoints")
    if session.get_transaction() is None:
        raise RuntimeError("after-commit observers require an active transaction")
    callbacks = session.info.setdefault(_CALLBACKS_KEY, [])
    callbacks.append(callback)


@event.listens_for(Session, "after_commit")
def _mark_transaction_committed(session: Session) -> None:
    session.info[_OUTCOME_KEY] = "commit"


@event.listens_for(Session, "after_rollback")
def _mark_transaction_rolled_back(session: Session) -> None:
    session.info[_OUTCOME_KEY] = "rollback"


@event.listens_for(Session, "after_transaction_end")
def _flush_after_outer_transaction(session: Session, transaction: Any) -> None:
    if transaction.parent is not None:
        return
    callbacks = session.info.pop(_CALLBACKS_KEY, [])
    outcome = session.info.pop(_OUTCOME_KEY, None)
    if outcome != "commit":
        return
    for callback in callbacks:
        try:
            callback()
        except Exception:
            logger.exception("operation_after_commit_observer_failed")


def record_operation_transition(operation_type: str, from_state: str, to_state: str) -> None:
    """Record a committed state transition without high-cardinality labels."""
    OPERATION_TRANSITIONS.labels(
        operation_type=operation_type,
        from_state=from_state,
        to_state=to_state,
    ).inc()


def record_operation_retry(operation_type: str, error_code: str) -> None:
    """Record a committed retry using its stable error code."""
    OPERATION_RETRIES.labels(
        operation_type=operation_type,
        error_code=error_code or "unknown",
    ).inc()
