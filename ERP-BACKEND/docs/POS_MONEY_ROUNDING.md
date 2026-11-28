# POS monetary rounding policy

## Authoritative scale
The current ERP03 invoice, invoice-item, payment and product sale-price columns use `NUMERIC(18, 2)`. POS ledger amounts therefore use a fixed two-decimal scale. Stock quantities remain at three decimals and are not rounded as money.

## Rounding rule
- Calculate each line's extended amount as unit price × quantity using Decimal arithmetic.
- Round the line subtotal to two decimal places with `ROUND_HALF_UP` (commercial half-up rounding).
- Apply the already two-decimal discount and tax amounts to that rounded line subtotal.
- Persist the rounded line total at two decimals.
- Invoice subtotal, discount, tax and total are sums of the persisted two-decimal line values; the invoice total is the sum of line totals, not a separately rounded aggregate of unrounded products.
- Payments and outstanding balance remain two-decimal values. Overpayment checks use the same rounded line totals that are persisted.

## Important boundaries
- Do not use binary floating-point for monetary calculations.
- Do not silently truncate or depend on database implicit rounding.
- This rule defines ledger precision only. Cash denomination rounding, tax-rate calculation, foreign-exchange conversion and refund rounding require separate explicit policies and must not be inferred from this rule.
- Any future currency-specific minor-unit support must be an explicit schema and domain change, not an implicit change to this POS contract.

## Reconciliation invariants
For every committed invoice:
1. `invoice.subtotal = SUM(invoice_item.line_subtotal)` (the line subtotal is derivable from the recorded price, quantity and the documented rounding rule).
2. `invoice.total = SUM(invoice_item.line_total)`.
3. `invoice.paid = SUM(payment.amount)`.
4. `invoice.balance = invoice.total - invoice.paid`.
5. Every invoice item and payment is committed or rolled back with the invoice, stock movements and operation outcome in the same PostgreSQL transaction.
