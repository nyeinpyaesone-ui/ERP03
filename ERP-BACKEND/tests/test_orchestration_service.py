"""Coverage for the cross-module operation orchestration state machine."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.operation_metrics import defer_until_commit
from app.db.session import SessionFactory
from app.models.operations import Operation, OperationState
from app.services.bootstrap import bootstrap_business
from app.services.orchestration import OperationService
from app.workers.operations import (
    OperationHandlerRegistry,
    PermanentOperationError,
    process_next_operation,
)
from pydantic import ValidationError
from sqlalchemy import delete, select


@pytest.mark.asyncio
async def test_after_commit_observers_are_discarded_on_rollback_and_flushed_on_commit():
    """Only the outer transaction commit may publish durable observations."""
    rolled_back = Mock()
    with pytest.raises(RuntimeError, match="force rollback"):
        async with SessionFactory() as session:
            async with session.begin():
                defer_until_commit(session.sync_session, rolled_back)
                raise RuntimeError("force rollback")
    rolled_back.assert_not_called()

    committed = Mock()
    async with SessionFactory() as session:
        async with session.begin():
            defer_until_commit(session.sync_session, committed)
        committed.assert_called_once_with()


@pytest.fixture(autouse=True)
async def _clean_operations():
    """Remove all operations after each test so tests stay isolated."""
    yield
    async with SessionFactory() as session, session.begin():
        await session.execute(delete(Operation))
        await session.commit()


async def _bootstrap(prefix: str):
    async with SessionFactory() as session, session.begin():
        return await bootstrap_business(
            session,
            business_name=f"{prefix} Business",
            business_code=f"{prefix}-{uuid4().hex[:8]}",
            branch_name="Main Branch",
            branch_code="MAIN",
            owner_email=f"owner-{uuid4().hex[:8]}@example.com",
            owner_password="Correct-Horse-123",
            owner_name="Owner",
        )


@pytest.mark.asyncio
async def test_after_commit_observers_cannot_be_registered_inside_savepoints():
    """Reject nested registration so rolled-back savepoints cannot leak callbacks."""
    outer_callback = Mock()
    nested_callback = Mock()
    async with SessionFactory() as session:
        async with session.begin():
            defer_until_commit(session.sync_session, outer_callback)
            with pytest.raises(RuntimeError, match="outside savepoints"):
                async with session.begin_nested():
                    defer_until_commit(session.sync_session, nested_callback)
            outer_callback.assert_not_called()
            nested_callback.assert_not_called()
        outer_callback.assert_called_once_with()
        nested_callback.assert_not_called()


@pytest.mark.asyncio
async def test_create_operation_is_idempotent_by_operation_id():
    """Same operation_id returns the existing operation (no duplicate)."""
    business, branch, _warehouse, _user = await _bootstrap("ORCH")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        first = await service.create_operation(
            operation_id="orch-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget", "qty": 1},
        )
        await session.commit()
    assert first.state == OperationState.PENDING
    assert first.operation_id == "orch-001"

    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        second = await service.create_operation(
            operation_id="orch-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget", "qty": 1},
        )
        await session.commit()
    assert second.id == first.id
    assert second.state == OperationState.PENDING


@pytest.mark.asyncio
async def test_request_id_does_not_change_operation_command_identity():
    """A retry may carry a new request ID without changing the idempotent command."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHRID")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        first = await service.create_operation(
            operation_id="orch-request-id-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget", "qty": 1, "request_id": "request-a"},
        )
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        replay = await service.create_operation(
            operation_id="orch-request-id-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget", "qty": 1, "request_id": "request-b"},
        )
    assert replay.id == first.id
    assert replay.payload_json["request_id"] == "request-a"


@pytest.mark.asyncio
async def test_claim_next_marks_pending_operation_processing():
    """Claiming transitions PENDING -> PROCESSING and stamps the worker."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHC")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-claim-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
        )
        await session.commit()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        claimed = await service.claim_next()
        await session.commit()
    assert claimed is not None
    assert claimed.state == OperationState.PROCESSING
    assert claimed.claimed_by == "worker-a"
    assert claimed.claimed_at is not None


@pytest.mark.asyncio
async def test_claim_next_returns_none_when_no_claimable_operations():
    """An empty queue returns None instead of raising."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHE")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        claimed = await service.claim_next()
        await session.commit()
    assert claimed is None


@pytest.mark.skipif(
    os.environ.get("DATABASE_URL", "").startswith("sqlite"),
    reason="independent worker claims require PostgreSQL row locks",
)
@pytest.mark.asyncio
async def test_concurrent_workers_claim_different_operations():
    """Two independent PostgreSQL sessions must never claim the same row."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHCC")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-cc-1",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"n": 1},
        )
        await service.create_operation(
            operation_id="orch-cc-2",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"n": 2},
        )

    async def claim(worker_id: str):
        async with SessionFactory() as session, session.begin():
            operation = await OperationService(session, worker_id=worker_id).claim_next()
            await asyncio.sleep(0.1)
            if operation is None:
                return None
            return operation.id, operation.claimed_by

    claimed_a, claimed_b = await asyncio.gather(
        claim("worker-a"),
        claim("worker-b"),
    )
    assert claimed_a is not None and claimed_b is not None
    assert claimed_a[0] != claimed_b[0]
    assert {claimed_a[1], claimed_b[1]} == {"worker-a", "worker-b"}


@pytest.mark.asyncio
async def test_commit_operation_transitions_to_committed():
    """A claimed operation can be committed with a stored result."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHCM")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-cm-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
        )
        await session.commit()
    invoice_id = str(uuid4())
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await service.claim_next()
        await service.commit_operation(op, result={"invoice_id": invoice_id})
        await session.commit()
    async with SessionFactory() as session:
        result = await session.execute(
            select(Operation).where(Operation.operation_id == "orch-cm-001")
        )
        op = result.scalar_one()
    assert op.state == OperationState.COMMITTED
    assert op.result_json == {"invoice_id": invoice_id}
    assert op.committed_at is not None
    assert op.claimed_at is None
    assert op.claimed_by is None


@pytest.mark.asyncio
async def test_fail_operation_retries_with_backoff():
    """A failed operation schedules a retry with exponential backoff."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHF")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-f-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
            max_retries=3,
        )
        await session.commit()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await service.claim_next()
        await service.fail_operation(op, error_code="PAYMENT_ERROR", error_message="card declined")
        await session.commit()
    async with SessionFactory() as session:
        result = await session.execute(
            select(Operation).where(Operation.operation_id == "orch-f-001")
        )
        op = result.scalar_one()
    assert op.state == OperationState.FAILED
    assert op.retry_count == 1
    assert op.error_code == "PAYMENT_ERROR"
    assert op.claimed_at is None
    assert op.claimed_by is None
    assert op.backoff_until is not None
    backoff = op.backoff_until
    if backoff.tzinfo is None:
        backoff = backoff.replace(tzinfo=UTC)
    assert backoff > datetime.now(UTC)


@pytest.mark.asyncio
async def test_fail_beyond_max_retries_escalates_to_reconciliation():
    """Exceeding max_retries moves the operation to reconciliation_required."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHR")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-r-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
            max_retries=1,
        )
        await session.commit()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await service.claim_next()
        await service.fail_operation(op, error_code="PAYMENT_ERROR", error_message="card declined")
        await session.commit()
    async with SessionFactory() as session:
        result = await session.execute(
            select(Operation).where(Operation.operation_id == "orch-r-001")
        )
        op = result.scalar_one()
    assert op.state == OperationState.RECONCILIATION_REQUIRED
    assert op.retry_count == 1


@pytest.mark.asyncio
async def test_reconcile_stale_recovers_processing_operations_with_bounded_backoff():
    """A crashed worker consumes one retry and cannot immediately hot-loop."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHS")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-s-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
            max_retries=3,
        )
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await service.claim_next()
        assert op is not None
        op.updated_at = datetime.now(UTC) - timedelta(hours=2)

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-b")
        recovered = await service.reconcile_stale(stale_after_seconds=300)

    assert len(recovered) == 1
    assert recovered[0].state == OperationState.FAILED
    assert recovered[0].retry_count == 1
    assert recovered[0].error_code == "WORKER_LEASE_EXPIRED"
    assert recovered[0].backoff_until is not None
    assert recovered[0].claimed_by is None
    assert recovered[0].claimed_at is None

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-b")
        assert await service.claim_next() is None
        operation = await session.scalar(
            select(Operation).where(Operation.operation_id == "orch-s-001")
        )
        assert operation is not None
        operation.backoff_until = datetime.now(UTC) - timedelta(seconds=1)

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-b")
        reclaimed = await service.claim_next()
    assert reclaimed is not None
    assert reclaimed.state == OperationState.PROCESSING
    assert reclaimed.claimed_by == "worker-b"
    assert reclaimed.error_code is None
    assert reclaimed.backoff_until is None


@pytest.mark.asyncio
async def test_stale_recovery_retry_metric_is_discarded_on_rollback(monkeypatch):
    """A rolled-back stale recovery must not publish a retry metric."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHSROLLBACK")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-stale-rollback",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
            max_retries=3,
        )
    async with SessionFactory() as session, session.begin():
        operation = await OperationService(session, worker_id="worker-a").claim_next()
        assert operation is not None
        operation.updated_at = datetime.now(UTC) - timedelta(hours=2)

    observer = Mock()
    monkeypatch.setattr("app.services.orchestration.record_operation_retry", observer)
    with pytest.raises(RuntimeError, match="rollback stale recovery"):
        async with SessionFactory() as session:
            async with session.begin():
                recovered = await OperationService(
                    session, worker_id="worker-b"
                ).reconcile_stale(stale_after_seconds=300)
                assert len(recovered) == 1
                raise RuntimeError("rollback stale recovery")
    observer.assert_not_called()


@pytest.mark.asyncio
async def test_reconcile_stale_escalates_when_crash_retry_limit_is_reached():
    """Repeated worker crashes stop automatic retries and require manual review."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHSFINAL")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-s-final-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
            max_retries=1,
        )
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        operation = await service.claim_next()
        assert operation is not None
        operation.updated_at = datetime.now(UTC) - timedelta(hours=2)

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-b")
        recovered = await service.reconcile_stale(stale_after_seconds=300)

    assert len(recovered) == 1
    assert recovered[0].state == OperationState.RECONCILIATION_REQUIRED
    assert recovered[0].retry_count == 1
    assert recovered[0].error_code == "WORKER_LEASE_EXPIRED"
    assert recovered[0].backoff_until is None


@pytest.mark.asyncio
async def test_heartbeat_renews_lease_and_prevents_stale_reconciliation():
    """A live owner can renew its lease so another worker does not reclaim it."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHHB")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        await service.create_operation(
            operation_id="orch-heartbeat-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
        )
        operation = await service.claim_next()
        assert operation is not None
        operation.updated_at = datetime.now(UTC) - timedelta(hours=2)

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        renewed = await service.heartbeat("orch-heartbeat-001")
        assert renewed.updated_at > datetime.now(UTC) - timedelta(seconds=10)

    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-b")
        recovered = await service.reconcile_stale(stale_after_seconds=300)
    assert recovered == []


@pytest.mark.asyncio
async def test_stale_worker_cannot_commit_after_operation_is_reclaimed():
    """Lease fencing rejects a late commit after another worker reclaims the row."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHFENCE")
    async with SessionFactory() as stale_session:
        stale_service = OperationService(stale_session, worker_id="worker-a")
        async with stale_session.begin():
            await stale_service.create_operation(
                operation_id="orch-fence-001",
                operation_type="pos.sale",
                business_id=business.id,
                branch_id=branch.id,
                payload={"product": "widget"},
            )
        async with stale_session.begin():
            stale_operation = await stale_service.claim_next()
            assert stale_operation is not None

        async with SessionFactory() as session, session.begin():
            operation = await session.scalar(
                select(Operation).where(Operation.operation_id == "orch-fence-001")
            )
            operation.updated_at = datetime.now(UTC) - timedelta(hours=2)

        async with SessionFactory() as session, session.begin():
            new_service = OperationService(session, worker_id="worker-b")
            recovered = await new_service.reconcile_stale(stale_after_seconds=300)
            assert len(recovered) == 1
            operation = await new_service.get_operation("orch-fence-001")
            assert operation is not None
            operation.backoff_until = datetime.now(UTC) - timedelta(seconds=1)
            await session.flush()
            reclaimed = await new_service.claim_next()
            assert reclaimed is not None
            assert reclaimed.claimed_by == "worker-b"

        with pytest.raises(ConflictError, match="no longer owns"):
            async with stale_session.begin():
                await stale_service.commit_operation(
                    stale_operation,
                    result={"invoice_id": "must-not-commit"},
                )


@pytest.mark.asyncio
async def test_sqlite_claim_never_double_claims_same_operation():
    """On SQLite (no SKIP LOCKED), sequential claims never return the same operation."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHD")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-d-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
        )
        await session.commit()
    claimed_ids = set()
    async with SessionFactory() as session, session.begin():
        service_a = OperationService(session, worker_id="worker-a")
        service_b = OperationService(session, worker_id="worker-b")
        for _ in range(2):
            claimed_a = await service_a.claim_next()
            claimed_b = await service_b.claim_next()
            for op in (claimed_a, claimed_b):
                if op is not None:
                    claimed_ids.add(op.id)
        await session.commit()
    # Only one operation exists; only one claim should succeed.
    assert len(claimed_ids) == 1


@pytest.mark.asyncio
async def test_cannot_transition_from_terminal_state():
    """Committed operations reject further transitions."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHT")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-t-001",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget"},
        )
        await session.commit()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await service.claim_next()
        await service.commit_operation(op, result={"ok": True})
        await session.commit()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id="worker-a")
        op = await session.get(Operation, op.id)
        with pytest.raises(ConflictError):
            await service.fail_operation(op, error_code="BOOM", error_message="too late")
        with pytest.raises(ConflictError):
            await service.cancel_operation(op)
        await session.rollback()


@pytest.mark.asyncio
async def test_get_operation_returns_none_for_unknown_id():
    """Looking up a missing operation_id returns None."""
    async with SessionFactory() as session:
        service = OperationService(session)
        result = await service.get_operation("does-not-exist")
    assert result is None


@pytest.mark.asyncio
async def test_reusing_operation_id_with_different_payload_conflicts():
    """An idempotency key cannot silently replay a different business command."""
    business, branch, _warehouse, _user = await _bootstrap("ORCHPAY")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-payload-conflict",
            operation_type="pos.sale",
            business_id=business.id,
            branch_id=branch.id,
            payload={"product": "widget", "qty": 1},
        )
        await session.commit()

    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        with pytest.raises(ConflictError, match="different command"):
            await service.create_operation(
                operation_id="orch-payload-conflict",
                operation_type="pos.sale",
                business_id=business.id,
                branch_id=branch.id,
                payload={"product": "widget", "qty": 2},
            )
        await session.rollback()


@pytest.mark.asyncio
async def test_operation_id_cannot_replay_across_businesses():
    """A global operation ID collision must not disclose/replay another tenant's work."""
    business_a, branch_a, _warehouse_a, _user_a = await _bootstrap("ORCHTENANTA")
    business_b, branch_b, _warehouse_b, _user_b = await _bootstrap("ORCHTENANTB")
    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        await service.create_operation(
            operation_id="orch-cross-tenant-conflict",
            operation_type="pos.sale",
            business_id=business_a.id,
            branch_id=branch_a.id,
            payload={"product": "widget", "qty": 1},
        )
        await session.commit()

    async with SessionFactory() as session, session.begin():
        service = OperationService(session)
        with pytest.raises(ConflictError, match="different command"):
            await service.create_operation(
                operation_id="orch-cross-tenant-conflict",
                operation_type="pos.sale",
                business_id=business_b.id,
                branch_id=branch_b.id,
                payload={"product": "widget", "qty": 1},
            )
        await session.rollback()


@pytest.mark.asyncio
async def test_worker_commits_registered_operation_once():
    business, branch, _warehouse, _user = await _bootstrap("WORKEROK")
    async with SessionFactory() as session, session.begin():
        await OperationService(session).create_operation(
            operation_id="worker-ok-001",
            operation_type="test.echo",
            business_id=business.id,
            branch_id=branch.id,
            payload={"answer": 42},
        )

    registry = OperationHandlerRegistry()

    async def echo_handler(session, operation):
        return {"answer": operation.payload_json["answer"]}

    registry.register("test.echo", echo_handler)
    assert await process_next_operation(registry=registry, worker_id="worker-test")

    async with SessionFactory() as session:
        operation = await session.scalar(
            select(Operation).where(Operation.operation_id == "worker-ok-001")
        )
    assert operation is not None
    assert operation.state == OperationState.COMMITTED
    assert operation.result_json == {"answer": 42}
    assert not await process_next_operation(registry=registry, worker_id="worker-test")


@pytest.mark.asyncio
async def test_worker_unknown_operation_requires_manual_reconciliation():
    business, branch, _warehouse, _user = await _bootstrap("WORKERUNKNOWN")
    async with SessionFactory() as session, session.begin():
        await OperationService(session).create_operation(
            operation_id="worker-unknown-001",
            operation_type="unregistered.operation",
            business_id=business.id,
            branch_id=branch.id,
            payload={"opaque": True},
        )

    assert await process_next_operation(
        registry=OperationHandlerRegistry(), worker_id="worker-test"
    )

    async with SessionFactory() as session:
        operation = await session.scalar(
            select(Operation).where(Operation.operation_id == "worker-unknown-001")
        )
    assert operation is not None
    assert operation.state == OperationState.RECONCILIATION_REQUIRED
    assert operation.error_code == "UNHANDLED_OPERATION_TYPE"
    assert operation.claimed_by is None


@pytest.mark.asyncio
async def test_worker_rolls_back_handler_changes_before_scheduling_retry():
    business, branch, _warehouse, _user = await _bootstrap("WORKERFAIL")
    async with SessionFactory() as session, session.begin():
        await OperationService(session).create_operation(
            operation_id="worker-fail-001",
            operation_type="test.fail",
            business_id=business.id,
            branch_id=branch.id,
            payload={"work": "must rollback"},
            max_retries=2,
        )

    registry = OperationHandlerRegistry()

    async def failing_handler(session, operation):
        operation.result_json = {"must_not_commit": True}
        raise RuntimeError("injected handler failure")

    registry.register("test.fail", failing_handler)
    assert await process_next_operation(registry=registry, worker_id="worker-test")

    async with SessionFactory() as session:
        operation = await session.scalar(
            select(Operation).where(Operation.operation_id == "worker-fail-001")
        )
    assert operation is not None
    assert operation.state == OperationState.FAILED
    assert operation.retry_count == 1
    assert operation.result_json is None
    assert operation.error_code == "OPERATION_HANDLER_FAILED"


@pytest.mark.asyncio
async def test_worker_permanent_handler_error_escalates_without_retry():
    business, branch, _warehouse, _user = await _bootstrap("WORKERPERM")
    async with SessionFactory() as session, session.begin():
        await OperationService(session).create_operation(
            operation_id="worker-permanent-001",
            operation_type="test.permanent",
            business_id=business.id,
            branch_id=branch.id,
            payload={},
            max_retries=5,
        )

    registry = OperationHandlerRegistry()

    async def permanent_handler(session, operation):
        raise PermanentOperationError("DOMAIN_INVARIANT", "manual review required")

    registry.register("test.permanent", permanent_handler)
    assert await process_next_operation(registry=registry, worker_id="worker-test")

    async with SessionFactory() as session:
        operation = await session.scalar(
            select(Operation).where(Operation.operation_id == "worker-permanent-001")
        )
    assert operation is not None
    assert operation.state == OperationState.RECONCILIATION_REQUIRED
    assert operation.retry_count == 1
    assert operation.error_code == "DOMAIN_INVARIANT"


def test_operation_worker_uses_a_bounded_database_pool():
    settings = Settings(
        _env_file=None,
        environment="production",
        process_role="worker",
        secret_key="test-secret-key-that-is-long-enough-for-production",
        cors_origins="https://erp.example.com",
        database_url="postgresql+asyncpg://erp03:secret@localhost/erp03",
        db_pool_size=20,
        db_max_overflow=50,
    )

    assert settings.db_pool_size == 2
    assert settings.db_max_overflow == 2


def test_worker_heartbeat_must_precede_stale_lease_timeout():
    with pytest.raises(ValidationError, match="HEARTBEAT_SECONDS must be less than"):
        Settings(
            _env_file=None,
            operation_worker_heartbeat_seconds=30,
            operation_worker_stale_seconds=30,
        )
