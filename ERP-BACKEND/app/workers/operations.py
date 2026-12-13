"""Durable PostgreSQL operation reconciliation worker.

POS domain mutations remain synchronous and atomic. This worker only reconciles
persisted operations through registered, idempotent handlers; it never uses
Redis or the legacy SQLite journal as financial state.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
from datetime import UTC, datetime
from collections.abc import Awaitable, Callable
from contextlib import suppress
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from prometheus_client import Gauge, start_http_server
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.runtime import AgentEventValidationError, handle_agent_event
from app.core.config import settings
from app.core.errors import ConflictError
from app.db.session import SessionFactory, engine
from app.models.erp import Invoice, InvoiceItem, Payment, StockMovement
from app.models.operations import Operation, OperationState
from app.services.orchestration import OperationService

logger = logging.getLogger("erp03.operation_worker")
MONEY_QUANTUM = Decimal("0.01")
OPERATION_QUEUE_DEPTH = Gauge(
    "erp03_operation_queue_depth",
    "Number of durable operations by state",
    ["state"],
)
OPERATION_OLDEST_PENDING_AGE_SECONDS = Gauge(
    "erp03_operation_oldest_pending_age_seconds",
    "Age of the oldest pending or retryable operation",
)


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


OperationHandler = Callable[[AsyncSession, Operation], Awaitable[dict[str, Any]]]


class PermanentOperationError(Exception):
    """A domain inconsistency that requires operator reconciliation, not retry."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class OperationHandlerRegistry:
    """Explicit mapping from durable operation types to async domain handlers."""

    def __init__(self) -> None:
        self._handlers: dict[str, OperationHandler] = {}

    def register(self, operation_type: str, handler: OperationHandler) -> None:
        key = operation_type.strip()
        if not key:
            raise ValueError("operation_type must not be blank")
        if key in self._handlers:
            raise ValueError(f"handler already registered for {key}")
        self._handlers[key] = handler

    def get(self, operation_type: str) -> OperationHandler | None:
        return self._handlers.get(operation_type)


async def reconcile_pos_sale(session: AsyncSession, operation: Operation) -> dict[str, Any]:
    """Verify an already-committed POS sale without replaying financial side effects.

    POS invoice, payment, stock and operation rows are created in one PostgreSQL
    transaction. A pending operation is therefore reconciled by verifying those
    rows; the worker must never decrement stock or create a second payment.
    """
    raw_invoice_id = operation.payload_json.get("invoice_id")
    try:
        invoice_id = UUID(str(raw_invoice_id))
    except (TypeError, ValueError):
        raise PermanentOperationError(
            "POS_INVOICE_ID_MISSING",
            "POS operation has no valid persisted invoice identity",
        ) from None

    invoice = await session.scalar(
        select(Invoice)
        .where(
            Invoice.id == invoice_id,
            Invoice.business_id == operation.business_id,
            Invoice.branch_id == operation.branch_id,
        )
        .with_for_update()
    )
    if invoice is None:
        raise PermanentOperationError(
            "POS_INVOICE_NOT_FOUND",
            "The invoice for this POS operation is missing or outside its tenant scope",
        )

    items = (
        await session.scalars(
            select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id).with_for_update()
        )
    ).all()
    payments = (
        await session.scalars(
            select(Payment).where(Payment.invoice_id == invoice.id).with_for_update()
        )
    ).all()
    movements = (
        await session.scalars(
            select(StockMovement)
            .where(
                StockMovement.reference_type == "invoice",
                StockMovement.reference_id == invoice.id,
                StockMovement.movement_type == "sale",
            )
            .with_for_update()
        )
    ).all()

    if not items:
        raise PermanentOperationError(
            "POS_INVOICE_ITEMS_MISSING", "The POS invoice has no persisted line items"
        )

    request_fingerprint = operation.payload_json.get("request_fingerprint")
    if request_fingerprint and invoice.request_fingerprint != request_fingerprint:
        raise PermanentOperationError(
            "POS_REQUEST_FINGERPRINT_MISMATCH",
            "Invoice identity does not match the operation request fingerprint",
        )

    # The sale service rounds invoice-level subtotal after aggregating raw
    # line extensions, while each persisted line_total is rounded per line.
    # Reproduce both rules separately; summing rounded line extensions can
    # differ from the invoice total by a cent for fractional quantities.
    raw_subtotal = sum(
        (item.unit_price * item.quantity for item in items),
        start=Decimal("0"),
    )
    subtotal = _round_money(raw_subtotal)
    discount_total = sum((item.discount for item in items), start=Decimal("0.00"))
    tax_total = sum((item.tax for item in items), start=Decimal("0.00"))
    expected_invoice_total = subtotal - discount_total + tax_total
    paid_total = sum((payment.amount for payment in payments), start=Decimal("0.00"))
    line_totals_match = all(
        item.line_total == _round_money(item.unit_price * item.quantity - item.discount + item.tax)
        for item in items
    )
    if (
        subtotal != invoice.subtotal
        or discount_total != invoice.discount
        or tax_total != invoice.tax
        or expected_invoice_total != invoice.total
        or not line_totals_match
    ):
        raise PermanentOperationError(
            "POS_INVOICE_TOTAL_MISMATCH",
            "Persisted invoice and line totals do not reconcile with sale rounding rules",
        )
    if paid_total != invoice.paid or invoice.paid > invoice.total:
        raise PermanentOperationError(
            "POS_PAYMENT_TOTAL_MISMATCH",
            "Persisted invoice paid amount does not reconcile with payment rows",
        )
    if any(payment.currency != invoice.currency for payment in payments):
        raise PermanentOperationError(
            "POS_PAYMENT_CURRENCY_MISMATCH",
            "A payment currency does not match the invoice currency",
        )

    expected_quantity: dict[UUID, Decimal] = {}
    actual_quantity: dict[UUID, Decimal] = {}
    for item in items:
        expected_quantity[item.product_id] = (
            expected_quantity.get(item.product_id, Decimal("0.000")) + item.quantity
        )
    for movement in movements:
        if movement.quantity_delta >= 0:
            raise PermanentOperationError(
                "POS_STOCK_MOVEMENT_DIRECTION",
                "A sale stock movement must decrement stock",
            )
        actual_quantity[movement.product_id] = (
            actual_quantity.get(movement.product_id, Decimal("0.000")) - movement.quantity_delta
        )
    if len(movements) != len(items) or actual_quantity != expected_quantity:
        raise PermanentOperationError(
            "POS_STOCK_MOVEMENT_MISMATCH",
            "Persisted sale stock movements do not match invoice item quantities",
        )

    return {
        "invoice_id": str(invoice.id),
        "total": str(invoice.total),
        "paid": str(invoice.paid),
        "balance": str(invoice.total - invoice.paid),
    }


async def _handle_agent_event(
    session: AsyncSession,
    operation: Operation,
) -> dict[str, Any]:
    try:
        return await handle_agent_event(session, operation)
    except AgentEventValidationError as exc:
        raise PermanentOperationError("AGENT_EVENT_INVALID", str(exc)) from exc


def build_default_registry() -> OperationHandlerRegistry:
    registry = OperationHandlerRegistry()
    registry.register("pos.sale", reconcile_pos_sale)
    registry.register("agent.event.evaluate", _handle_agent_event)
    return registry


async def _heartbeat_loop(operation_id: str, worker_id: str) -> None:
    while True:
        await asyncio.sleep(settings.operation_worker_heartbeat_seconds)
        try:
            async with SessionFactory() as session, session.begin():
                await OperationService(session, worker_id=worker_id).heartbeat(operation_id)
        except ConflictError:
            logger.warning(
                "operation_worker_lease_lost",
                extra={"operation_id": operation_id, "worker_id": worker_id},
            )
            return
        except Exception as exc:
            logger.warning(
                "operation_worker_heartbeat_failed",
                extra={
                    "operation_id": operation_id,
                    "worker_id": worker_id,
                    "error_type": type(exc).__name__,
                },
            )


async def _record_failure(
    operation_id: str,
    worker_id: str,
    *,
    error_code: str,
    error_message: str,
    permanent: bool,
) -> None:
    try:
        async with SessionFactory() as session, session.begin():
            service = OperationService(session, worker_id=worker_id)
            operation = await service.get_operation(operation_id)
            if operation is None:
                return
            await service.fail_operation(
                operation,
                error_code=error_code,
                error_message=error_message,
                permanent=permanent,
            )
    except Exception as exc:
        logger.error(
            "operation_worker_failure_record_failed",
            extra={
                "operation_id": operation_id,
                "worker_id": worker_id,
                "error_type": type(exc).__name__,
            },
        )


async def _execute_claimed_operation(
    operation_id: str,
    *,
    worker_id: str,
    handler: OperationHandler,
) -> None:
    heartbeat = asyncio.create_task(_heartbeat_loop(operation_id, worker_id))
    try:
        async with SessionFactory() as session, session.begin():
            service = OperationService(session, worker_id=worker_id)
            current = await service.get_operation(operation_id)
            if current is None:
                raise PermanentOperationError(
                    "OPERATION_DISAPPEARED", "Claimed operation no longer exists"
                )
            result = await handler(session, current)
            await service.commit_operation(current, result=result)
    except PermanentOperationError as exc:
        await _record_failure(
            operation_id,
            worker_id,
            error_code=exc.error_code,
            error_message=str(exc),
            permanent=True,
        )
    except Exception as exc:
        logger.error(
            "operation_worker_handler_failed",
            extra={
                "operation_id": operation_id,
                "worker_id": worker_id,
                "error_type": type(exc).__name__,
            },
        )
        await _record_failure(
            operation_id,
            worker_id,
            error_code="OPERATION_HANDLER_FAILED",
            error_message="Operation handler failed; inspect worker diagnostics",
            permanent=False,
        )
    finally:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


async def reconcile_operation_manually(
    operation_id: str,
    *,
    operator: str,
    reason: str,
    confirm: bool,
) -> None:
    """Run one audited handler attempt for a manually approved operation."""
    if not confirm:
        raise ValueError("manual reconciliation requires explicit confirmation")
    worker_id = f"manual:{operator.strip()[:120]}"
    registry = build_default_registry()
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id=worker_id)
        existing = await service.get_operation(operation_id)
        if existing is None:
            raise ValueError("operation_id was not found")
        handler = registry.get(existing.operation_type)
        if handler is None:
            raise ValueError("operation type has no registered recovery handler")
        await service.claim_for_manual_reconciliation(
            operation_id,
            operator=operator,
            reason=reason,
        )

    await _execute_claimed_operation(
        operation_id,
        worker_id=worker_id,
        handler=handler,
    )


async def process_next_operation(
    *,
    registry: OperationHandlerRegistry,
    worker_id: str,
) -> bool:
    """Claim and process one operation; return False when the queue is empty."""
    operation_id: str | None = None
    operation_type: str | None = None
    async with SessionFactory() as session, session.begin():
        service = OperationService(session, worker_id=worker_id)
        await service.reconcile_stale(stale_after_seconds=settings.operation_worker_stale_seconds)
        operation = await service.claim_next()
        if operation is not None:
            operation_id = operation.operation_id
            operation_type = operation.operation_type

    if operation_id is None or operation_type is None:
        return False

    handler = registry.get(operation_type)
    if handler is None:
        await _record_failure(
            operation_id,
            worker_id,
            error_code="UNHANDLED_OPERATION_TYPE",
            error_message="No registered handler exists for this operation type",
            permanent=True,
        )
        return True

    await _execute_claimed_operation(
        operation_id,
        worker_id=worker_id,
        handler=handler,
    )
    return True


async def refresh_operation_queue_metrics() -> None:
    """Publish durable queue depth and age without exposing event payloads."""
    async with SessionFactory() as session:
        result = await session.execute(
            select(Operation.state, func.count()).group_by(Operation.state)
        )
        counts = {
            state.value if isinstance(state, OperationState) else str(state): count
            for state, count in result.all()
        }
        for state in OperationState:
            OPERATION_QUEUE_DEPTH.labels(state=state.value).set(counts.get(state.value, 0))

        oldest = await session.scalar(
            select(func.min(Operation.created_at)).where(
                Operation.state.in_([OperationState.PENDING, OperationState.FAILED])
            )
        )
        if oldest is None:
            OPERATION_OLDEST_PENDING_AGE_SECONDS.set(0)
        else:
            if oldest.tzinfo is None:
                oldest = oldest.replace(tzinfo=UTC)
            age = max(0.0, (datetime.now(UTC) - oldest).total_seconds())
            OPERATION_OLDEST_PENDING_AGE_SECONDS.set(age)


async def run_worker() -> None:
    """Run the polling worker with graceful SIGINT/SIGTERM shutdown."""
    metrics_server, metrics_thread = start_http_server(
        settings.worker_metrics_port,
        addr="0.0.0.0",
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(signum, stop.set)

    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    registry = build_default_registry()
    logger.info(
        "operation_worker_started",
        extra={"worker_id": worker_id, "metrics_port": settings.worker_metrics_port},
    )
    last_metrics_refresh = 0.0

    try:
        while not stop.is_set():
            now = loop.time()
            if now - last_metrics_refresh >= settings.operation_worker_metrics_refresh_seconds:
                try:
                    await refresh_operation_queue_metrics()
                except Exception:
                    logger.exception("operation_worker_metrics_refresh_failed")
                last_metrics_refresh = loop.time()

            processed = await process_next_operation(
                registry=registry,
                worker_id=worker_id,
            )
            if not processed:
                with suppress(TimeoutError):
                    await asyncio.wait_for(
                        stop.wait(),
                        timeout=settings.operation_worker_poll_seconds,
                    )
    finally:
        metrics_server.shutdown()
        metrics_server.server_close()
        metrics_thread.join(timeout=2)
        await engine.dispose()
        logger.info("operation_worker_stopped", extra={"worker_id": worker_id})


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="ERP03 durable operation worker")
    subparsers = parser.add_subparsers(dest="command")
    reconcile = subparsers.add_parser(
        "reconcile", help="run one operator-approved reconciliation attempt"
    )
    reconcile.add_argument("--operation-id", required=True)
    reconcile.add_argument("--operator", required=True)
    reconcile.add_argument("--reason", required=True)
    reconcile.add_argument("--confirm", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=settings.log_level)
    if args.command == "reconcile":
        if not args.confirm:
            parser.error("reconcile requires --confirm")
        asyncio.run(
            reconcile_operation_manually(
                args.operation_id,
                operator=args.operator,
                reason=args.reason,
                confirm=args.confirm,
            )
        )
        return
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
