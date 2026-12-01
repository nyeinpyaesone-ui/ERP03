"""Finance chart-of-accounts and journal contracts."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

AccountType = Literal["asset", "liability", "equity", "revenue", "expense"]


class AccountCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    name: str = Field(min_length=1, max_length=160)
    account_type: AccountType
    allow_posting: bool = True


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    code: str
    name: str
    account_type: str
    active: bool
    allow_posting: bool


class JournalLineCreate(BaseModel):
    account_id: UUID
    description: str | None = Field(default=None, max_length=240)
    debit: Decimal = Field(default=Decimal("0"), ge=0)
    credit: Decimal = Field(default=Decimal("0"), ge=0)

    @model_validator(mode="after")
    def one_sided_amount(self):
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError("Each journal line must have either a debit or a credit, not both")
        if self.debit.as_tuple().exponent < -2 or self.credit.as_tuple().exponent < -2:
            raise ValueError("Journal amounts support at most two decimal places")
        return self


class JournalCreate(BaseModel):
    branch_id: UUID
    currency: str = Field(default="MMK", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    description: str = Field(min_length=1, max_length=500)
    source_type: str | None = Field(default=None, max_length=40)
    source_id: UUID | None = None
    lines: list[JournalLineCreate] = Field(min_length=2, max_length=200)

    @model_validator(mode="after")
    def balanced(self):
        debit = sum((line.debit for line in self.lines), Decimal("0"))
        credit = sum((line.credit for line in self.lines), Decimal("0"))
        if debit <= 0 or debit != credit:
            raise ValueError("Journal entry debits and credits must be equal and greater than zero")
        return self


class JournalLineResponse(BaseModel):
    account_id: UUID
    account_code: str
    account_name: str
    description: str | None
    debit: str
    credit: str


class JournalResponse(BaseModel):
    id: UUID
    entry_no: str
    branch_id: UUID
    currency: str
    description: str
    status: str
    posted_at: datetime
    lines: list[JournalLineResponse]


class TrialBalanceRow(BaseModel):
    account_id: UUID
    code: str
    name: str
    account_type: str
    debit: str
    credit: str
    net_debit: str
    net_credit: str


class TrialBalanceResponse(BaseModel):
    branch_id: UUID
    currency: str
    rows: list[TrialBalanceRow]
    total_debit: str
    total_credit: str
