from datetime import datetime, time, timedelta, date

from sqlalchemy import func

from backend.models.patient import Patient
from backend.models.doctor import Doctor
from backend.models.billing import Billing
from backend.models.inventory import InventoryItem
from backend.models.appointment import Appointment
from backend.models.payment import Payment
from backend.services.batch_service import get_expiring_batches
from backend.services.waiting_service import count_waiting
from backend.models.visit import Visit

from backend.security.authorization import can, require_permission

from backend.services.inventory_service import get_low_stock_items


def get_dashboard_low_stock(db):

    require_permission("dashboard.inventory")

    return get_low_stock_items(db)


def get_recent_patients(db):

    require_permission("dashboard.clinical")

    return (
        db.query(Patient)
        .order_by(Patient.created_at.desc())
        .limit(10)
        .all()
    )


def _today_start():

    return datetime.combine(date.today(), time.min)


def _collected_today(db):

    """Money received today (refunds count as negative)."""

    return (
        db.query(func.sum(Payment.amount))
        .filter(Payment.paid_at >= _today_start().astimezone())
        .scalar()
        or 0
    )


def get_dashboard_details(db, limit=8):

    """
    The lists under the figures: only what this role may see.

    Keys: appointments, follow_ups, unpaid, low_stock, expiring.
    """

    require_permission("dashboard")

    details = {}

    if can("dashboard.clinical"):

        day_start = _today_start()
        day_end = day_start + timedelta(days=1)

        rows = (
            db.query(Appointment)
            .filter(
                Appointment.appointment_date >= day_start,
                Appointment.appointment_date < day_end,
                Appointment.status != "Cancelled",
            )
            .order_by(Appointment.appointment_date)
            .limit(30)
            .all()
        )

        details["appointments"] = [
            {
                "time": f"{a.appointment_date:%H:%M}",
                "patient": f"{a.patient.first_name} "
                           f"{a.patient.last_name or ''}".strip(),
                "doctor": f"Dr. {a.doctor.first_name} "
                          f"{a.doctor.last_name or ''}".strip(),
                "status": a.status or "",
            }
            for a in rows
        ]

        if can("visits.view"):

            today = date.today()

            visits = (
                db.query(Visit)
                .filter(
                    Visit.follow_up_date >= today,
                    Visit.follow_up_date <= today + timedelta(days=7),
                )
                .order_by(Visit.follow_up_date)
                .limit(limit * 3)
                .all()
            )

            names = {
                p.id: f"{p.first_name} {p.last_name or ''}".strip()
                for p in db.query(Patient).filter(
                    Patient.id.in_({v.patient_id for v in visits})
                ).all()
            } if visits else {}

            details["follow_ups"] = [
                {
                    "date": v.follow_up_date,
                    "patient": names.get(v.patient_id, ""),
                    "diagnosis": v.diagnosis or "",
                }
                for v in visits
            ]

    if can("dashboard.finance"):

        invoices = (
            db.query(Billing)
            .filter(Billing.payment_status.in_(("Unpaid", "Partial")),
                    Billing.total_amount > 0)
            .order_by(Billing.id)
            .limit(limit)
            .all()
        )

        details["unpaid"] = [
            {
                "number": b.invoice_number,
                "patient": f"{b.patient.first_name} "
                           f"{b.patient.last_name or ''}".strip()
                if b.patient else "",
                "date": b.created_at,
                "total": float(b.total_amount or 0),
                "balance": float(
                    (b.total_amount or 0) - (b.paid_amount or 0)
                ),
                "status": b.payment_status,
            }
            for b in invoices
        ]

    if can("dashboard.inventory"):

        details["low_stock"] = [
            {
                "name": i.item_name,
                "quantity": i.quantity or 0,
                "reorder": i.reorder_level or 0,
            }
            for i in get_low_stock_items(db)[:limit]
        ]

        # per batch: two deliveries of one item can expire on different days
        details["expiring"] = get_expiring_batches(db, 60, limit)

    return details


def get_dashboard_statistics(db):
    """
    The figures this user is allowed to see, and only those.

    The keys present depend on the role:
      clinical  -> patients, doctors, appointments
      finance   -> revenue, unpaid
      inventory -> low_stock
    """

    require_permission("dashboard")

    stats = {}

    if can("dashboard.clinical"):

        stats["patients"] = db.query(Patient).count()

        stats["doctors"] = (
            db.query(Doctor)
            .filter(Doctor.active.is_(True))
            .count()
        )

        day_start = datetime.combine(date.today(), time.min)
        day_end = day_start + timedelta(days=1)

        # Cancelled bookings are not real work for the day.
        month_start = datetime.combine(date.today().replace(day=1), time.min)

        stats["new_patients"] = (
            db.query(Patient)
            .filter(Patient.created_at >= month_start)
            .count()
        )

        stats["waiting"] = count_waiting(db)

        stats["appointments"] = (
            db.query(Appointment)
            .filter(
                Appointment.appointment_date >= day_start,
                Appointment.appointment_date < day_end,
                Appointment.status != "Cancelled"
            )
            .count()
        )

    if can("dashboard.inventory"):

        stats["low_stock"] = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.quantity <= InventoryItem.reorder_level
            )
            .count()
        )

    if can("dashboard.finance"):

        stats["collected_today"] = _collected_today(db)

        stats["unpaid"] = (
            db.query(Billing)
            .filter(Billing.payment_status.in_(("Unpaid", "Partial")),
                    Billing.total_amount > 0)
            .count()
        )

        stats["revenue"] = (
            db.query(func.sum(Payment.amount)).scalar() or 0
        )

    return stats
