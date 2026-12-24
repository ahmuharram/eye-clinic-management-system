"""
What each doctor earns, and what the clinic owes or has paid them.

How a line earns money
----------------------
* A line is given to a doctor (Line Details on the invoice) and is either
  an exam (consultation) or an operation.
* exam:        the doctor gets the exam % of the line.
* operation:   the doctor gets the operation % of the line, or, if the
               operation has a package, the line price minus the package
               amount the centre keeps.
* Consumables used for the operation (inventory lines linked to it) are
  taken off first (packages always take them off).
* A doctor earns their share in proportion to the money really collected
  on the invoice: collected / invoice lines total. An unpaid or
  discounted invoice therefore lowers the share, and a refund lowers it
  again.

Rates are copied onto the line when it is assigned, so changing a
percentage later does not rewrite old invoices.
"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from backend.database.transaction import db_write
from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.doctor import Doctor
from backend.models.doctor_finance import (
    DoctorAdjustment,
    DoctorPackage,
    DoctorPayout,
    DoctorRate,
    LineDetail,
)
from backend.models.patient import Patient
from backend.models.service_price import ServicePrice
from backend.security.authorization import can, require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")

EYES = {"R": "Right eye", "L": "Left eye", "B": "Both eyes"}
KINDS = ("operation", "exam")

# Consumables are taken off the doctor's base. Set False to ignore them
# (packages still take them off).
DEDUCT_CONSUMABLES = True


def _money(value):

    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _percent(value, what):

    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise Exception(f"{what} must be a number.")

    if not number.is_finite() or number < 0 or number > 100:
        raise Exception(f"{what} must be between 0 and 100.")

    return number.quantize(Decimal("0.01"))


def _who():

    return getattr(get_current_user(), "username", None)


def doctor_name(doctor):

    return f"Dr. {doctor.first_name} {doctor.last_name}".strip()


# ----------------------------------------------------------
# Rates and packages
# ----------------------------------------------------------

def get_rates(db, doctor_id):

    """(operation %, exam %) of a doctor. (0, 0) when none is set."""

    rate = db.get(DoctorRate, doctor_id)

    if not rate:
        return ZERO, ZERO

    return _money(rate.share_pct), _money(rate.exam_share_pct)


@requires("doctors.rates")
@db_write
def set_rates(db, doctor_id, share_pct, exam_share_pct):

    doctor = db.get(Doctor, doctor_id)

    if not doctor:
        raise Exception("Doctor not found.")

    share_pct = _percent(share_pct, "The operation percentage")
    exam_share_pct = _percent(exam_share_pct, "The exam percentage")

    rate = db.get(DoctorRate, doctor_id)

    if not rate:
        rate = DoctorRate(doctor_id=doctor_id)
        db.add(rate)

    rate.share_pct = share_pct
    rate.exam_share_pct = exam_share_pct

    log_action(
        db, "DOCTOR_RATES_CHANGED", "doctor", doctor_id,
        f"{doctor.doctor_code}: operations {share_pct}%, exams "
        f"{exam_share_pct}%"
    )

    db.commit()

    return rate


def _find_package(db, doctor_id, service_price_id):

    """The doctor's own package for a service, else the general one."""

    packages = (
        db.query(DoctorPackage)
        .filter(DoctorPackage.service_price_id == service_price_id)
        .all()
    )

    own = [p for p in packages if p.doctor_id == doctor_id]
    general = [p for p in packages if p.doctor_id is None]

    return (own or general or [None])[0]


def list_packages(db):

    require_permission("doctors.earnings")

    rows = (
        db.query(DoctorPackage, ServicePrice, Doctor)
        .join(ServicePrice, ServicePrice.id == DoctorPackage.service_price_id)
        .outerjoin(Doctor, Doctor.id == DoctorPackage.doctor_id)
        .order_by(ServicePrice.name)
        .all()
    )

    return [
        {
            "id": package.id,
            "service": service.name,
            "doctor": doctor_name(doctor) if doctor else "Any doctor",
            "doctor_id": package.doctor_id,
            "fee": _money(package.fee),
        }
        for package, service, doctor in rows
    ]


@requires("doctors.rates")
@db_write
def set_package(db, doctor_id, service_price_id, fee):

    """doctor_id None = every doctor that has no package of their own."""

    service = db.get(ServicePrice, service_price_id)

    if not service:
        raise Exception("Choose a service from the price list.")

    if doctor_id is not None and not db.get(Doctor, doctor_id):
        raise Exception("Doctor not found.")

    try:
        fee = _money(Decimal(str(fee).strip().replace(",", ".")))
    except (InvalidOperation, ValueError):
        raise Exception("The package amount must be a number.")

    if fee < 0:
        raise Exception("The package amount cannot be negative.")

    package = (
        db.query(DoctorPackage)
        .filter(
            DoctorPackage.service_price_id == service_price_id,
            DoctorPackage.doctor_id.is_(None) if doctor_id is None
            else DoctorPackage.doctor_id == doctor_id,
        )
        .first()
    )

    if not package:
        package = DoctorPackage(
            doctor_id=doctor_id, service_price_id=service_price_id
        )
        db.add(package)

    package.fee = fee

    log_action(
        db, "DOCTOR_PACKAGE_SET", "service_price", service_price_id,
        f"{service.name}: centre keeps {fee}"
    )

    db.commit()

    return package


@requires("doctors.rates")
@db_write
def delete_package(db, package_id):

    package = db.get(DoctorPackage, package_id)

    if package:
        db.delete(package)
        log_action(db, "DOCTOR_PACKAGE_DELETED", "doctor_package",
                   package_id, "")
        db.commit()


# ----------------------------------------------------------
# Giving invoice lines to doctors
# ----------------------------------------------------------

def _line(db, item_id):

    line = db.get(BillingItem, item_id)

    if not line:
        raise Exception("This line is no longer on the invoice.")

    return line


@requires("billing.edit")
@db_write
def assign_line(db, item_id, doctor_id, eye=None, kind="operation",
                for_item_id=None):

    """
    Say who did this line. For a consumable line (from the inventory) pass
    for_item_id: the procedure line it was used for.
    """

    line = _line(db, item_id)

    invoice = db.query(Billing).filter(
        Billing.id == line.billing_id).with_for_update().first()

    if invoice.payment_status == "Paid" and not can("doctors.rates"):
        raise Exception("A paid invoice cannot be changed.")

    if eye not in (None, "", "R", "L", "B"):
        raise Exception("Choose right, left or both eyes.")

    if kind not in KINDS:
        kind = "operation"

    detail = db.get(LineDetail, item_id)

    if not detail:
        detail = LineDetail(billing_item_id=item_id)
        db.add(detail)

    detail.eye = eye or None
    detail.kind = kind
    detail.doctor_id = None
    detail.share_pct = ZERO
    detail.package_fee = None
    detail.for_item_id = None

    if for_item_id is not None:

        target = _line(db, for_item_id)

        if target.billing_id != line.billing_id or target.id == line.id:
            raise Exception("Choose a procedure on the same invoice.")

        detail.for_item_id = for_item_id

    elif doctor_id is not None:

        doctor = db.get(Doctor, doctor_id)

        if not doctor:
            raise Exception("Doctor not found.")

        detail.doctor_id = doctor_id

        operation_pct, exam_pct = get_rates(db, doctor_id)

        detail.share_pct = exam_pct if kind == "exam" else operation_pct

        if kind == "operation":

            service = (
                db.query(ServicePrice)
                .filter(ServicePrice.name == line.description)
                .first()
            )

            package = (
                _find_package(db, doctor_id, service.id) if service else None
            )

            if package:
                detail.package_fee = _money(package.fee)

    log_action(
        db, "LINE_DOCTOR_SET", "invoice", invoice.id,
        f"{invoice.invoice_number}: {line.description} -> "
        f"{'doctor ' + str(doctor_id) if doctor_id else 'none'}"
    )

    db.commit()

    return detail


def auto_link_consumable(db, item_id):

    """
    A new inventory line is linked to the invoice's only procedure that has
    a doctor, if there is exactly one. Returns True when it was linked.
    """

    line = _line(db, item_id)

    candidates = (
        db.query(LineDetail)
        .join(BillingItem, BillingItem.id == LineDetail.billing_item_id)
        .filter(
            BillingItem.billing_id == line.billing_id,
            LineDetail.doctor_id.isnot(None),
            LineDetail.billing_item_id != item_id,
        )
        .all()
    )

    if len(candidates) != 1 or db.get(LineDetail, item_id):
        return False

    db.add(LineDetail(
        billing_item_id=item_id,
        for_item_id=candidates[0].billing_item_id,
        kind="operation",
        share_pct=ZERO,
    ))

    db.commit()

    return True


def get_line_details(db, billing_id):

    """{line id: detail info} for the lines of one invoice."""

    rows = (
        db.query(LineDetail, Doctor)
        .join(BillingItem, BillingItem.id == LineDetail.billing_item_id)
        .outerjoin(Doctor, Doctor.id == LineDetail.doctor_id)
        .filter(BillingItem.billing_id == billing_id)
        .all()
    )

    return {
        detail.billing_item_id: {
            "doctor_id": detail.doctor_id,
            "doctor": doctor_name(doctor) if doctor else "",
            "eye": detail.eye or "",
            "kind": detail.kind or "operation",
            "package_fee": detail.package_fee,
            "for_item_id": detail.for_item_id,
        }
        for detail, doctor in rows
    }


# ----------------------------------------------------------
# Working out the shares
# ----------------------------------------------------------

def _collected_ratio(invoice, gross):

    if gross <= 0:
        return ZERO

    ratio = _money(invoice.paid_amount) / gross

    return min(max(ratio, ZERO), Decimal("1"))


def _invoice_gross(lines):

    return sum(
        (_money(line.total_price) for line in lines
         if _money(line.total_price) > 0),
        ZERO,
    )


def line_share(detail, line, consumables):

    """(base, full share, how) for one line, before the collected ratio."""

    price = _money(line.total_price)

    if detail.package_fee is not None and detail.kind != "exam":

        share = max(ZERO, price - _money(detail.package_fee) - consumables)

        return price - consumables, share.quantize(Decimal("0.01")), "package"

    base = price - (consumables if DEDUCT_CONSUMABLES else ZERO)

    pct = _money(detail.share_pct)

    share = (base * pct / HUNDRED).quantize(Decimal("0.01"))

    label = "exam" if detail.kind == "exam" else "operation"

    return base, share, f"{label} {pct.normalize():f}%"


def _day_bounds(d1, d2):

    start = datetime.combine(d1, time.min).astimezone()
    end = datetime.combine(d2, time.min).astimezone() + timedelta(days=1)

    return start, end


def doctor_lines(db, doctor_id, d1=None, d2=None):

    """
    The lines a doctor earned from, with the share they have really earned
    so far. d1/d2 limit the invoice dates.
    """

    require_permission("doctors.earnings")

    query = (
        db.query(LineDetail, BillingItem, Billing, Patient)
        .join(BillingItem, BillingItem.id == LineDetail.billing_item_id)
        .join(Billing, Billing.id == BillingItem.billing_id)
        .join(Patient, Patient.id == Billing.patient_id)
        .filter(LineDetail.doctor_id == doctor_id)
        .order_by(Billing.id, BillingItem.id)
    )

    if d1 and d2:
        start, end = _day_bounds(d1, d2)
        query = query.filter(Billing.created_at >= start,
                             Billing.created_at < end)

    rows = []
    invoice_cache = {}

    for detail, line, invoice, patient in query.all():

        if invoice.id not in invoice_cache:

            all_lines = (
                db.query(BillingItem)
                .filter(BillingItem.billing_id == invoice.id).all()
            )

            invoice_cache[invoice.id] = (
                all_lines, _collected_ratio(invoice, _invoice_gross(all_lines))
            )

        all_lines, ratio = invoice_cache[invoice.id]

        linked_ids = {
            d.billing_item_id for d in
            db.query(LineDetail).filter(
                LineDetail.for_item_id == line.id).all()
        }

        consumables = sum(
            (_money(item.total_price) for item in all_lines
             if item.id in linked_ids),
            ZERO,
        )

        base, share, how = line_share(detail, line, consumables)

        earned = (share * ratio).quantize(Decimal("0.01"))

        created = invoice.created_at

        rows.append({
            "date": created.astimezone().date() if created else None,
            "invoice": invoice.invoice_number,
            "patient": f"{patient.first_name} {patient.last_name or ''}".strip(),
            "service": line.description,
            "eye": EYES.get(detail.eye, ""),
            "price": _money(line.total_price),
            "consumables": consumables,
            "base": base,
            "how": how,
            "full_share": share,
            "collected": ratio,
            "earned": earned,
        })

    return rows


def _adjustments(db, doctor_id, d1=None, d2=None):

    query = db.query(DoctorAdjustment).filter(
        DoctorAdjustment.doctor_id == doctor_id)

    if d1 and d2:
        start, end = _day_bounds(d1, d2)
        query = query.filter(DoctorAdjustment.created_at >= start,
                             DoctorAdjustment.created_at < end)

    return query.order_by(DoctorAdjustment.id).all()


def _payouts(db, doctor_id, d1=None, d2=None):

    query = db.query(DoctorPayout).filter(DoctorPayout.doctor_id == doctor_id)

    if d1 and d2:
        start, end = _day_bounds(d1, d2)
        query = query.filter(DoctorPayout.paid_at >= start,
                             DoctorPayout.paid_at < end)

    return query.order_by(DoctorPayout.id).all()


def doctor_balance(db, doctor_id):

    """(earned incl. adjustments, paid, still owed) over all time."""

    earned = sum((r["earned"] for r in doctor_lines(db, doctor_id)), ZERO)

    earned += sum(
        (_money(a.amount) for a in _adjustments(db, doctor_id)), ZERO)

    paid = sum((_money(p.amount) for p in _payouts(db, doctor_id)), ZERO)

    return earned, paid, earned - paid


def doctor_statement(db, doctor_id, d1, d2):

    """Everything the statement window and PDF show."""

    doctor = db.get(Doctor, doctor_id)

    if not doctor:
        raise Exception("Doctor not found.")

    lines = doctor_lines(db, doctor_id, d1, d2)

    adjustments = [
        {
            "date": a.created_at.astimezone().date() if a.created_at else None,
            "note": a.note,
            "amount": _money(a.amount),
        }
        for a in _adjustments(db, doctor_id, d1, d2)
    ]

    payouts = [
        {
            "date": p.paid_at.astimezone().date() if p.paid_at else None,
            "note": p.note or "",
            "amount": _money(p.amount),
        }
        for p in _payouts(db, doctor_id, d1, d2)
    ]

    earned_lines = sum((r["earned"] for r in lines), ZERO)
    adjustments_total = sum((a["amount"] for a in adjustments), ZERO)
    paid_total = sum((p["amount"] for p in payouts), ZERO)

    all_earned, all_paid, owed = doctor_balance(db, doctor_id)

    return {
        "doctor": doctor_name(doctor),
        "code": doctor.doctor_code,
        "from": d1,
        "to": d2,
        "lines": lines,
        "adjustments": adjustments,
        "payouts": payouts,
        "earned_lines": earned_lines,
        "adjustments_total": adjustments_total,
        "period_earned": earned_lines + adjustments_total,
        "period_paid": paid_total,
        "balance": owed,
    }


@requires("doctors.adjust")
@db_write
def add_adjustment(db, doctor_id, amount, note):

    """amount > 0 adds to the doctor's account, < 0 takes from it."""

    doctor = db.get(Doctor, doctor_id)

    if not doctor:
        raise Exception("Doctor not found.")

    note = (note or "").strip()

    if not note:
        raise Exception("Please write what this amount is for.")

    try:
        amount = _money(Decimal(str(amount).strip().replace(",", ".")))
    except (InvalidOperation, ValueError):
        raise Exception("The amount must be a number.")

    if amount == 0 or abs(amount) > Decimal("99999999"):
        raise Exception("Enter an amount more or less than 0.")

    db.add(DoctorAdjustment(
        doctor_id=doctor_id, amount=amount, note=note[:200],
        created_by=_who()))

    log_action(
        db, "DOCTOR_ADJUSTMENT", "doctor", doctor_id,
        f"{doctor.doctor_code}: {amount} {note[:80]}"
    )

    db.commit()


def all_doctor_balances(db):

    """For the drawer screen: every active doctor with earned/paid/owed."""

    require_permission("doctors.earnings")

    result = []

    for doctor in (
        db.query(Doctor).filter(Doctor.active.is_(True))
        .order_by(Doctor.first_name).all()
    ):

        earned, paid, owed = doctor_balance(db, doctor.id)

        result.append({
            "doctor_id": doctor.id,
            "name": doctor_name(doctor),
            "earned": earned,
            "paid": paid,
            "owed": owed,
        })

    return result
