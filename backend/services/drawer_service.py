"""
The reception cash drawer.

* Cash payments stay "in the drawer" until they are handed over to the
  safe. Card, Instapay, wallet and bank transfers never enter the drawer.
* Cash refunds are negative payments, so they reduce the drawer.
* Doctors can be paid their share out of the drawer. That money is
  recorded on their account.
* Handing over needs the username and password of the person handing it
  over (not necessarily the one logged in). It records the totals and
  closes the drawer: everything in it is marked as handed over.
* One drawer is shared by all reception computers.
"""

from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.billing import Billing
from backend.models.doctor import Doctor
from backend.models.doctor_finance import DoctorPayout, Handover
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.models.user import User
from backend.security.authorization import require_permission, requires
from backend.security.passwords import verify_password
from backend.security.session import get_current_user
from backend.services.audit_service import log_action

ZERO = Decimal("0.00")


def _money(value):

    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _who():

    return getattr(get_current_user(), "username", None)


def _open_payments(db):

    return (
        db.query(Payment, Billing, Patient)
        .join(Billing, Billing.id == Payment.billing_id)
        .join(Patient, Patient.id == Billing.patient_id)
        .filter(Payment.method == "Cash", Payment.handover_id.is_(None))
        .order_by(Payment.id)
        .all()
    )


def _open_payouts(db):

    return (
        db.query(DoctorPayout, Doctor)
        .join(Doctor, Doctor.id == DoctorPayout.doctor_id)
        .filter(DoctorPayout.handover_id.is_(None))
        .order_by(DoctorPayout.id)
        .all()
    )


def get_drawer(db):

    """What is in the drawer now."""

    require_permission("drawer")

    payments = _open_payments(db)
    payouts = _open_payouts(db)

    collected = sum((_money(p.amount) for p, _b, _pt in payments), ZERO)
    paid = sum((_money(o.amount) for o, _d in payouts), ZERO)

    return {
        "payments": [
            {
                "id": p.id,
                "receipt": p.receipt_number,
                "invoice": b.invoice_number,
                "patient": f"{pt.first_name} {pt.last_name or ''}".strip(),
                "amount": _money(p.amount),
                "paid_at": p.paid_at,
                "by": p.received_by or "",
            }
            for p, b, pt in payments
        ],
        "payouts": [
            {
                "id": o.id,
                "doctor": f"Dr. {d.first_name} {d.last_name}",
                "amount": _money(o.amount),
                "paid_at": o.paid_at,
                "note": o.note or "",
            }
            for o, d in payouts
        ],
        "collected": collected,
        "paid": paid,
        "net": collected - paid,
    }


@requires("drawer.pay_doctor")
@db_write
def pay_doctor(db, doctor_id, amount, note=""):

    doctor = db.get(Doctor, doctor_id)

    if not doctor:
        raise Exception("Choose a doctor.")

    try:
        amount = _money(Decimal(str(amount).strip().replace(",", ".")))
    except (InvalidOperation, ValueError):
        raise Exception("The amount must be a number.")

    if amount <= 0:
        raise Exception("The amount must be more than 0.")

    lock(db, "drawer")

    state = get_drawer(db)

    if amount > state["net"]:
        raise Exception(
            f"There is only {state['net']:,.2f} EGP in the drawer."
        )

    payout = DoctorPayout(
        doctor_id=doctor_id,
        amount=amount,
        note=(note or "").strip()[:200]
        or f"Share of Dr. {doctor.first_name} {doctor.last_name}",
        created_by=_who(),
    )

    db.add(payout)
    db.flush()

    log_action(
        db, "DOCTOR_PAID", "doctor", doctor_id,
        f"{doctor.doctor_code}: {amount} from the drawer"
    )

    db.commit()
    db.refresh(payout)

    return payout


def _verify_person(db, username, password):

    """
    Check a username and password WITHOUT logging that person in: the
    person at the computer stays logged in.
    """

    username = (username or "").strip()

    user = (
        db.query(User)
        .filter(func.lower(User.username) == username.lower())
        .first()
    ) if username else None

    if (
        not user
        or not user.active
        or not verify_password(password or "", user.password_hash)
    ):
        log_action(
            db, "HANDOVER_LOGIN_FAILED", "user",
            details=f"handover attempt as '{username[:40]}'"
        )
        db.commit()
        return None

    return user


@requires("drawer.handover")
@db_write
def hand_over(db, username, password, note=""):

    lock(db, "drawer")

    state = get_drawer(db)

    if not state["payments"] and not state["payouts"]:
        raise Exception("The drawer is empty. There is nothing to hand over.")

    if state["net"] <= 0:
        raise Exception(
            "The drawer total is zero or less. Nothing can be handed over."
        )

    user = _verify_person(db, username, password)

    if not user:
        raise Exception(
            "The username or password is wrong. The person handing the "
            "drawer over must enter their own."
        )

    handover = Handover(
        username=user.username,
        full_name=getattr(user, "full_name", None) or user.username,
        collected=state["collected"],
        doctors_paid=state["paid"],
        net=state["net"],
        note=(note or "").strip()[:200] or None,
    )

    db.add(handover)
    db.flush()

    db.query(Payment).filter(
        Payment.method == "Cash", Payment.handover_id.is_(None)
    ).update({Payment.handover_id: handover.id}, synchronize_session=False)

    db.query(DoctorPayout).filter(
        DoctorPayout.handover_id.is_(None)
    ).update({DoctorPayout.handover_id: handover.id},
             synchronize_session=False)

    log_action(
        db, "DRAWER_HANDOVER", "handover", handover.id,
        f"net {state['net']} (collected {state['collected']}, doctors "
        f"{state['paid']}) by {user.username}"
    )

    db.commit()
    db.refresh(handover)

    return handover


def list_handovers(db, limit=30):

    require_permission("drawer")

    return (
        db.query(Handover).order_by(Handover.id.desc()).limit(limit).all()
    )


def get_handover_print_data(db, handover_id):

    require_permission("drawer")

    handover = db.get(Handover, handover_id)

    if not handover:
        raise ValueError("This handover no longer exists.")

    payments = (
        db.query(Payment, Billing, Patient)
        .join(Billing, Billing.id == Payment.billing_id)
        .join(Patient, Patient.id == Billing.patient_id)
        .filter(Payment.handover_id == handover_id)
        .order_by(Payment.id).all()
    )

    payouts = (
        db.query(DoctorPayout, Doctor)
        .join(Doctor, Doctor.id == DoctorPayout.doctor_id)
        .filter(DoctorPayout.handover_id == handover_id)
        .order_by(DoctorPayout.id).all()
    )

    when = handover.created_at

    return {
        "number": handover.id,
        "date": f"{when.astimezone():%d/%m/%Y  %H:%M}" if when else "",
        "by": handover.full_name or handover.username,
        "collected": float(handover.collected),
        "doctors_paid": float(handover.doctors_paid),
        "net": float(handover.net),
        "note": handover.note or "",
        "payments": [
            {
                "receipt": p.receipt_number,
                "invoice": b.invoice_number,
                "patient": f"{pt.first_name} {pt.last_name or ''}".strip(),
                "amount": float(p.amount),
            }
            for p, b, pt in payments
        ],
        "payouts": [
            {
                "doctor": f"Dr. {d.first_name} {d.last_name}",
                "amount": float(o.amount),
                "note": o.note or "",
            }
            for o, d in payouts
        ],
    }
