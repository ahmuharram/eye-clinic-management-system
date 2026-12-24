from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action

METHODS = ("Cash", "Card", "Instapay", "Wallet", "Bank transfer")

ZERO = Decimal("0.00")


def _money(value):

    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _parse_amount(value, what="Amount"):

    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise Exception(f"{what} must be a number.")

    if not amount.is_finite() or amount <= 0:
        raise Exception(f"{what} must be more than 0.")

    if amount > Decimal("99999999"):
        raise Exception(f"{what} is too large.")

    return amount.quantize(Decimal("0.01"))


def _lock_invoice(db, billing_id):

    # one cashier at a time per invoice, so two payments cannot together
    # pay more than the balance
    invoice = (
        db.query(Billing)
        .filter(Billing.id == billing_id)
        .with_for_update()
        .first()
    )

    if not invoice:
        raise Exception("Invoice not found.")

    return invoice


def _paid_sum(db, billing_id):

    return _money(
        db.query(func.sum(Payment.amount))
        .filter(Payment.billing_id == billing_id)
        .scalar()
    )


def status_for(total, paid):

    total, paid = _money(total), _money(paid)

    if total > 0 and paid >= total:
        return "Paid"

    if paid > 0:
        return "Partial"

    return "Unpaid"


def recalculate_invoice(db, invoice):

    """
    Bring paid_amount and the status in line with the payments.

    Call it after anything that changes the total or the payments.
    """

    db.flush()

    invoice.paid_amount = _paid_sum(db, invoice.id)

    invoice.payment_status = status_for(
        invoice.total_amount, invoice.paid_amount
    )

    return invoice


def generate_receipt_number(db):

    """Next free receipt number: RCT-000001..."""

    lock(db, "receipt_number")

    highest = 0

    for (number,) in db.query(Payment.receipt_number).all():

        digits = "".join(ch for ch in (number or "") if ch.isdigit())

        if digits:
            highest = max(highest, int(digits))

    return f"RCT-{highest + 1:06d}"


def _who():

    user = get_current_user()

    return getattr(user, "username", None)


def balance_of(invoice):

    return _money(invoice.total_amount) - _money(invoice.paid_amount)


# ----------------------------------------------------------
# Payments and refunds
# ----------------------------------------------------------

@requires("billing.pay")
@db_write
def add_payment(db, billing_id, amount, method, reference="", note=""):

    amount = _parse_amount(amount)

    if method not in METHODS:
        raise Exception("Choose how the money was paid.")

    invoice = _lock_invoice(db, billing_id)

    total = _money(invoice.total_amount)

    if total <= 0:
        raise Exception("The invoice has no items yet.")

    paid = _paid_sum(db, billing_id)
    balance = total - paid

    if balance <= 0:
        raise Exception("This invoice is already fully paid.")

    if amount > balance:
        raise Exception(
            f"The amount is more than what is left to pay "
            f"({balance:,.2f} EGP)."
        )

    payment = Payment(
        billing_id=billing_id,
        receipt_number=generate_receipt_number(db),
        amount=amount,
        method=method,
        received_by=_who(),
        reference=(reference or "").strip()[:100] or None,
        note=(note or "").strip()[:200] or None,
    )

    db.add(payment)

    recalculate_invoice(db, invoice)

    log_action(
        db, "PAYMENT_ADDED", "invoice", invoice.id,
        f"{invoice.invoice_number}: {amount} {method} "
        f"({payment.receipt_number})"
    )

    db.commit()

    db.refresh(payment)

    return payment


@requires("payments.refund")
@db_write
def refund_payment(db, billing_id, amount, method, reason):

    amount = _parse_amount(amount, "The refund")

    if method not in METHODS:
        raise Exception("Choose how the money was returned.")

    reason = (reason or "").strip()

    if not reason:
        raise Exception("Please write the reason for the refund.")

    invoice = _lock_invoice(db, billing_id)

    paid = _paid_sum(db, billing_id)

    if amount > paid:
        raise Exception(
            f"Only {paid:,.2f} EGP was paid on this invoice."
        )

    refund = Payment(
        billing_id=billing_id,
        receipt_number=generate_receipt_number(db),
        amount=-amount,
        method=method,
        received_by=_who(),
        note=reason[:200],
    )

    db.add(refund)

    recalculate_invoice(db, invoice)

    log_action(
        db, "PAYMENT_REFUNDED", "invoice", invoice.id,
        f"{invoice.invoice_number}: -{amount} {method} - {reason[:80]}"
    )

    db.commit()

    db.refresh(refund)

    return refund


# ----------------------------------------------------------
# Discounts
# ----------------------------------------------------------

@requires("billing.discount")
@db_write
def add_discount(db, billing_id, reason, amount=None, percent=None):

    """A discount is a negative line, so it shows on the invoice."""

    reason = (reason or "").strip()

    if not reason:
        raise Exception("Please write the reason for the discount.")

    invoice = _lock_invoice(db, billing_id)

    if invoice.payment_status == "Paid":
        raise Exception("A paid invoice cannot be changed.")

    total = _money(invoice.total_amount)

    if percent not in (None, ""):

        percent = _parse_amount(percent, "The percentage")

        if percent > 100:
            raise Exception("The percentage cannot be more than 100.")

        amount = (total * percent / Decimal("100")).quantize(Decimal("0.01"))

        label = f"Discount {percent.normalize():f}% - {reason}"

    else:

        amount = _parse_amount(amount, "The discount")

        label = f"Discount - {reason}"

    paid = _paid_sum(db, billing_id)

    if total - amount < paid:
        raise Exception(
            "The discount would take the total below what was already "
            "paid. Refund the difference first."
        )

    if amount > total:
        raise Exception("The discount is more than the invoice total.")

    db.add(
        BillingItem(
            billing_id=billing_id,
            description=label[:120],
            quantity=1,
            unit_price=-amount,
            total_price=-amount,
        )
    )

    invoice.total_amount = total - amount

    recalculate_invoice(db, invoice)

    log_action(
        db, "INVOICE_DISCOUNT", "invoice", invoice.id,
        f"{invoice.invoice_number}: -{amount} ({reason[:80]})"
    )

    db.commit()

    return invoice


# ----------------------------------------------------------
# Reading
# ----------------------------------------------------------

def get_invoice_payments(db, billing_id):

    require_permission("billing")

    return (
        db.query(Payment)
        .filter(Payment.billing_id == billing_id)
        .order_by(Payment.id)
        .all()
    )


def get_receipt_data(db, payment_id):

    """What the receipt PDF needs, as plain values."""

    require_permission("billing")

    payment = db.query(Payment).filter(Payment.id == payment_id).first()

    if not payment:
        raise ValueError("The payment no longer exists.")

    invoice = db.query(Billing).filter(
        Billing.id == payment.billing_id).first()

    patient = db.query(Patient).filter(
        Patient.id == invoice.patient_id).first()

    paid_total = _paid_sum(db, invoice.id)

    when = payment.paid_at

    return {
        "number": payment.receipt_number,
        "date": f"{when.astimezone():%d/%m/%Y  %H:%M}" if when else "",
        "patient": {
            "name": (
                f"{patient.first_name} {patient.last_name or ''}".strip()
                if patient else ""
            ),
        },
        "invoice_number": invoice.invoice_number,
        "amount": float(payment.amount),
        "method": payment.method + (" (refund)" if payment.amount < 0 else ""),
        "received_by": payment.received_by or "",
        "total": float(_money(invoice.total_amount)),
        "paid_total": float(paid_total),
        "balance": float(_money(invoice.total_amount) - paid_total),
    }


@requires("cash.close")
def get_cash_closing(db, day):

    """
    Everything received on one day: totals per payment method and per
    cashier, plus the list. Refunds count as negative money.
    """

    start = datetime.combine(day, time.min).astimezone()
    end = start + timedelta(days=1)

    rows = (
        db.query(Payment, Billing.invoice_number)
        .join(Billing, Billing.id == Payment.billing_id)
        .filter(Payment.paid_at >= start, Payment.paid_at < end)
        .order_by(Payment.id)
        .all()
    )

    by_method, by_user = {}, {}
    received = refunded = ZERO

    items = []

    for payment, invoice_number in rows:

        amount = _money(payment.amount)

        by_method[payment.method] = by_method.get(payment.method, ZERO) \
            + amount

        user = payment.received_by or "-"
        by_user[user] = by_user.get(user, ZERO) + amount

        if amount >= 0:
            received += amount
        else:
            refunded += -amount

        items.append({
            "time": f"{payment.paid_at.astimezone():%H:%M}",
            "receipt": payment.receipt_number,
            "invoice": invoice_number,
            "method": payment.method,
            "amount": float(amount),
            "by": user,
            "note": payment.note or "",
        })

    return {
        "date": f"{day:%d/%m/%Y}",
        "received": float(received),
        "refunded": float(refunded),
        "net": float(received - refunded),
        "by_method": {k: float(v) for k, v in sorted(by_method.items())},
        "by_user": {k: float(v) for k, v in sorted(by_user.items())},
        "payments": items,
    }
