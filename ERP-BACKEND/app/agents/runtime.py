"""Deterministic, allowlisted event policies executed by the durable worker.

This module deliberately does not execute model-generated code or arbitrary tools.
High-impact outcomes are recorded as proposals and require a human approval workflow.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

SUPPORTED_EVENTS = frozenset(
    {"inventory.low_stock", "sales.payment.overdue", "sales.invoice.created"}
)


class AgentEventValidationError(ValueError):
    """An event is structurally valid JSON but violates its domain contract."""


def _decimal(data: dict[str, Any], key: str) -> Decimal:
    value = data.get(key)
    if isinstance(value, bool) or value is None:
        raise AgentEventValidationError(f"{key} must be a numeric value")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise AgentEventValidationError(f"{key} must be a numeric value") from None
    if not result.is_finite() or result < 0:
        raise AgentEventValidationError(f"{key} must be a finite non-negative value")
    return result


def evaluate_event(event_name: str, event_data: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one allowlisted ERP event and return an auditable action proposal."""
    if event_name not in SUPPORTED_EVENTS:
        raise AgentEventValidationError("Unsupported agent event")
    if not isinstance(event_data, dict):
        raise AgentEventValidationError("event_data must be an object")

    if event_name == "inventory.low_stock":
        if set(event_data) != {"available_quantity", "reorder_point"}:
            raise AgentEventValidationError(
                "inventory.low_stock requires only available_quantity and reorder_point"
            )
        available = _decimal(event_data, "available_quantity")
        reorder_point = _decimal(event_data, "reorder_point")
        triggered = available <= reorder_point
        return {
            "event_name": event_name,
            "decision": "action_proposed" if triggered else "no_action",
            "priority": (
                "critical"
                if triggered and available == 0
                else "high"
                if triggered
                else "normal"
            ),
            "proposed_action": "draft_replenishment" if triggered else None,
            "approval_required": triggered,
            "evidence": {
                "available_quantity": str(available),
                "reorder_point": str(reorder_point),
            },
        }

    if event_name == "sales.payment.overdue":
        if set(event_data) != {"days_overdue", "outstanding_balance"}:
            raise AgentEventValidationError(
                "sales.payment.overdue requires only days_overdue and outstanding_balance"
            )
        days_overdue = event_data.get("days_overdue")
        if isinstance(days_overdue, bool) or not isinstance(days_overdue, int) or days_overdue < 0:
            raise AgentEventValidationError("days_overdue must be a non-negative integer")
        balance = _decimal(event_data, "outstanding_balance")
        triggered = balance > 0
        return {
            "event_name": event_name,
            "decision": "action_proposed" if triggered else "no_action",
            "priority": "high" if days_overdue >= 30 else "medium" if days_overdue >= 7 else "low",
            "proposed_action": "draft_collection_follow_up" if triggered else None,
            "approval_required": triggered,
            "evidence": {
                "days_overdue": days_overdue,
                "outstanding_balance": str(balance),
            },
        }

    if event_data:
        raise AgentEventValidationError("sales.invoice.created does not accept event_data")

    return {
        "event_name": event_name,
        "decision": "observed",
        "priority": "normal",
        "proposed_action": None,
        "approval_required": False,
        "evidence": {},
    }


async def handle_agent_event(_session, operation) -> dict[str, Any]:
    """Worker entrypoint. It records a proposal; it never performs side effects."""
    payload = operation.payload_json
    try:
        return evaluate_event(
            str(payload.get("event_name", "")),
            payload.get("event_data", {}),
        )
    except AgentEventValidationError as exc:
        # Imported lazily to keep the policy module independent from worker setup.
        from app.workers.operations import PermanentOperationError

        raise PermanentOperationError("AGENT_EVENT_INVALID", str(exc)) from exc
