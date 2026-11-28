# POS monetary rounding policy

## Ledger precision
ERP03 currently stores invoice, invoice-item, payment and product sale-price money in `NUMERIC(18, 2)`. POS money is therefore calculated and persisted at two decimal places. Stock quantities remain at three decimal places and are not money.

## Deterministic rule
1. Use Python `Decimal`; never binary floating point.
2. Calculate each extended line subtotal as unit price × quantity.
3. Round that line subtotal to two decimal places using `ROUND_HALF_UP`.
4. Apply the two-decimal discount and tax amounts to the rounded subtotal.
5. Persist the resulting line total at two decimal places.
6. Sum the persisted rounded line subtotals, discounts, taxes and line totals for the invoice.
7. Apply overpayment validation to the same rounded line totals that are persisted.

## Reconciliation invariants
- Invoice subtotal equals the sum of rounded line subtotals.
- Invoice discount and tax equal the sums of their line amounts.
- Invoice total equals the sum of persisted line totals.
- Invoice paid equals the sum of committed payment rows.
- Balance equals invoice total minus paid.
- Invoice, invoice items, payments, stock balance/movements and the operation outcome commit or roll back together in PostgreSQL.

## Explicitly out of scope
Cash denomination rounding, tax-rate calculation, foreign-exchange conversion, refunds and currency-specific minor-unit overrides require separate explicit policies. This document does not infer cash rounding from ledger precision.
