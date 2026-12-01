"""Tenant-scoped double-entry accounting models."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import GUID, Base, utcnow, uuid_pk


class FinanceAccount(Base):
    __tablename__ = "finance_accounts"
    __table_args__ = (
        UniqueConstraint(
            "business_id", "code", name="uq_finance_accounts_business_code"
        ),
        Index("ix_finance_accounts_business_type", "business_id", "account_type"),
    )

    id: Mapped[UUID] = uuid_pk()
    business_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    allow_posting: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint(
            "business_id", "branch_id", "entry_no",
            name="uq_journal_entries_branch_no",
        ),
        UniqueConstraint(
            "business_id", "branch_id", "idempotency_key",
            name="uq_journal_entries_idempotency",
        ),
        Index("ix_journal_entries_branch_posted", "branch_id", "posted_at"),
        Index(
            "ix_journal_entries_source",
            "business_id",
            "source_type",
            "source_id",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    business_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False
    )
    branch_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False
    )
    entry_no: Mapped[str] = mapped_column(String(64), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    source_type: Mapped[str | None] = mapped_column(String(40))
    source_id: Mapped[UUID | None] = mapped_column(GUID())
    idempotency_key: Mapped[str | None] = mapped_column(String(255))
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16), default="posted", nullable=False
    )
    created_by: Mapped[UUID | None] = mapped_column(
        GUID(), ForeignKey("users.id", ondelete="SET NULL")
    )
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        UniqueConstraint(
            "entry_id", "line_no", name="uq_journal_lines_entry_line"
        ),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="journal_line_one_sided",
        ),
        Index("ix_journal_lines_account", "account_id", "entry_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    entry_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(
        GUID(), ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    line_no: Mapped[int] = mapped_column(nullable=False)
    description: Mapped[str | None] = mapped_column(String(240))
    debit: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), default=0, nullable=False
    )
    credit: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), default=0, nullable=False
    )
