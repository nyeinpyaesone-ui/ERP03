"""Unit tests for safe, deterministic ERP agent event policies."""

import pytest
from app.agents.runtime import AgentEventValidationError, evaluate_event
from app.api.agents import AgentEventRequest
from app.workers.operations import build_default_registry, refresh_operation_queue_metrics
from pydantic import ValidationError


def test_low_stock_event_proposes_approval_gated_replenishment():
    result = evaluate_event(
        "inventory.low_stock",
        {"available_quantity": "0", "reorder_point": "5"},
    )
    assert result["decision"] == "action_proposed"
    assert result["priority"] == "critical"
    assert result["proposed_action"] == "draft_replenishment"
    assert result["approval_required"] is True


def test_inventory_above_reorder_point_does_not_propose_action():
    result = evaluate_event(
        "inventory.low_stock",
        {"available_quantity": 12, "reorder_point": 5},
    )
    assert result["decision"] == "no_action"
    assert result["proposed_action"] is None
    assert result["approval_required"] is False


def test_overdue_payment_proposes_follow_up_but_requires_approval():
    result = evaluate_event(
        "sales.payment.overdue",
        {"days_overdue": 31, "outstanding_balance": "120.00"},
    )
    assert result["priority"] == "high"
    assert result["proposed_action"] == "draft_collection_follow_up"
    assert result["approval_required"] is True


@pytest.mark.parametrize(
    "event_name,event_data",
    [
        ("unknown.event", {}),
        ("inventory.low_stock", {"available_quantity": -1, "reorder_point": 3}),
        ("inventory.low_stock", {"available_quantity": True, "reorder_point": 3}),
        ("sales.payment.overdue", {"days_overdue": -1, "outstanding_balance": 10}),
        ("sales.payment.overdue", {"days_overdue": 1, "outstanding_balance": "NaN"}),
    ],
)
def test_invalid_events_are_rejected(event_name, event_data):
    with pytest.raises(AgentEventValidationError):
        evaluate_event(event_name, event_data)


def test_agent_event_contract_rejects_oversized_payloads_and_unknown_fields():
    with pytest.raises(ValidationError, match="16 KiB"):
        AgentEventRequest(
            event_name="inventory.low_stock",
            event_data={"large": "x" * 17_000},
        )
    with pytest.raises(ValidationError):
        AgentEventRequest(event_name="inventory.low_stock", unexpected="not-allowed")


def test_worker_registry_contains_only_explicit_agent_event_handler():
    registry = build_default_registry()
    assert registry.get("agent.event.evaluate") is not None
    assert registry.get("agent.event.execute_shell") is None


@pytest.mark.asyncio
async def test_worker_queue_metrics_refreshes_from_durable_operation_table():
    await refresh_operation_queue_metrics()
