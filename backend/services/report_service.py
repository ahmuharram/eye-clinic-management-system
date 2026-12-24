"""
Reports.

Every report function returns a dict:
    {"columns": [...], "rows": [[...], ...], "summary": "text"}
Cells are plain values (text, int, Decimal, date); the page formats them.
"""

from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func

from backend.models.appointment import Appointment
from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.doctor import Doctor
from backend.models.inventory import InventoryItem
from backend.models.patient import Patient
from backend.models.visit import Visit

from backend.security.authorization import can, require_permission


# key -> what the page needs to show for it
REPORTS = {
    "revenue": {
        "title": "Revenue",
        "permission": "reports.revenue",
        "needs_dates": True,
        "needs_group": True
    },
    "low_stock": {
        "title": "Low Stock",
        "permission": "reports.inventory",
        "needs_dates": False,
        "needs_group": False
    },
    "top_items": {
        "title": "Top Selling Items",
        "permission": "reports.inventory",
        "needs_dates": True,
        "needs_group": False
    },
    "doctors": {
        "title": "Doctor Statistics",
        "permission": "reports.clinical",
        "needs_dates": True,
        "needs_group": False
    },
    "patients": {
        "title": "Patient Statistics",
        "permission": "reports.clinical",
        "needs_dates": True,
        "needs_group": False
    },
}


def available_reports():
    """The reports the signed-in user may run: [(key, title), ...]."""

    return [
        (key, info["title"])
        for key, info in REPORTS.items()
        if can(info["permission"])
    ]


def _range(start, end):

    if end < start:
        raise Exception("The end date is before the start date.")

    return (
        datetime.combine(start, time.min),
        datetime.combine(end + timedelta(days=1), time.min)
    )


def _local_date(value):

    if value.tzinfo is not None:
        value = value.astimezone()

    return value.date()


def _money(value):

    return Decimal(str(value or 0))


# ------------------------------------------------------------------

def revenue_report(db, start, end, group="day"):
    """
    Invoices per day (or per month) between two dates.

    Dates are invoice dates. "Paid" is the money received on those
    invoices, and "Unpaid" what is still owed on them.
    """

    require_permission("reports.revenue")

    first, last = _range(start, end)

    invoices = (
        db.query(
            Billing.created_at,
            Billing.total_amount,
            Billing.paid_amount
        )
        .filter(Billing.created_at >= first, Billing.created_at < last)
        .all()
    )

    buckets = defaultdict(
        lambda: {"count": 0, "paid": Decimal("0"), "unpaid": Decimal("0")}
    )

    for created, total, paid in invoices:

        day = _local_date(created)

        key = day.replace(day=1) if group == "month" else day

        bucket = buckets[key]

        bucket["count"] += 1

        # "Paid" is the money received, "Unpaid" what is still owed
        bucket["paid"] += _money(paid)
        bucket["unpaid"] += _money(total) - _money(paid)

    rows = []

    for key in sorted(buckets):

        bucket = buckets[key]

        rows.append(
            [
                key.strftime("%B %Y") if group == "month" else key,
                bucket["count"],
                bucket["paid"],
                bucket["unpaid"],
                bucket["paid"] + bucket["unpaid"]
            ]
        )

    paid_total = sum((r[2] for r in rows), Decimal("0"))
    unpaid_total = sum((r[3] for r in rows), Decimal("0"))

    return {
        "columns": [
            "Month" if group == "month" else "Date",
            "Invoices", "Paid", "Unpaid", "Total"
        ],
        "rows": rows,
        "summary": (
            f"{sum(r[1] for r in rows)} invoices   |   "
            f"Paid: {paid_total:.2f} EGP   |   "
            f"Unpaid: {unpaid_total:.2f} EGP"
        )
    }


def low_stock_report(db):

    require_permission("reports.inventory")

    items = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity <= InventoryItem.reorder_level)
        .order_by(InventoryItem.quantity)
        .all()
    )

    rows = [
        [
            item.item_code,
            item.item_name,
            item.quantity or 0,
            item.reorder_level or 0,
            max((item.reorder_level or 0) - (item.quantity or 0), 0)
        ]
        for item in items
    ]

    return {
        "columns": [
            "Code", "Item", "In Stock", "Reorder Level", "Below Level By"
        ],
        "rows": rows,
        "summary": f"{len(rows)} item(s) at or below their reorder level"
    }


def top_items_report(db, start, end):

    require_permission("reports.inventory")

    first, last = _range(start, end)

    data = (
        db.query(
            BillingItem.description,
            func.sum(BillingItem.quantity),
            func.sum(BillingItem.total_price)
        )
        .join(Billing, Billing.id == BillingItem.billing_id)
        .filter(
            Billing.created_at >= first,
            Billing.created_at < last,
            BillingItem.inventory_item_id.isnot(None)
        )
        .group_by(BillingItem.description)
        .order_by(func.sum(BillingItem.quantity).desc())
        .limit(50)
        .all()
    )

    rows = [
        [description, int(quantity or 0), _money(total)]
        for description, quantity, total in data
    ]

    return {
        "columns": ["Item", "Quantity Sold", "Sales"],
        "rows": rows,
        "summary": (
            f"{len(rows)} item(s) sold from stock on invoices "
            "in this period"
        )
    }


def doctor_report(db, start, end):

    require_permission("reports.clinical")

    first, last = _range(start, end)

    appointments = (
        db.query(Appointment.doctor_id, Appointment.status)
        .filter(
            Appointment.appointment_date >= first,
            Appointment.appointment_date < last
        )
        .all()
    )

    counts = defaultdict(lambda: defaultdict(int))

    for doctor_id, status in appointments:
        counts[doctor_id][status or ""] += 1

    rows = []

    for doctor in db.query(Doctor).order_by(Doctor.first_name).all():

        c = counts.get(doctor.id, {})

        rows.append(
            [
                f"Dr. {doctor.first_name} {doctor.last_name}",
                doctor.specialty or "",
                sum(c.values()),
                c.get("Scheduled", 0),
                c.get("Completed", 0),
                c.get("Cancelled", 0),
                c.get("No Show", 0)
            ]
        )

    return {
        "columns": [
            "Doctor", "Specialty", "Appointments",
            "Scheduled", "Completed", "Cancelled", "No Show"
        ],
        "rows": rows,
        "summary": (
            f"{sum(r[2] for r in rows)} appointments in this period"
        )
    }


def patient_report(db, start, end):

    require_permission("reports.clinical")

    first, last = _range(start, end)

    total = db.query(Patient).count()

    new_patients = (
        db.query(Patient)
        .filter(Patient.created_at >= first, Patient.created_at < last)
        .count()
    )

    visits = (
        db.query(Visit)
        .filter(Visit.visit_date >= first, Visit.visit_date < last)
        .count()
    )

    rows = [
        ["All patients", total],
        ["New patients in this period", new_patients],
        ["Visits in this period", visits]
    ]

    by_gender = (
        db.query(Patient.gender, func.count(Patient.id))
        .group_by(Patient.gender)
        .all()
    )

    for gender, count in sorted(
            by_gender, key=lambda g: (g[0] or "~")):

        rows.append([f"Gender: {gender or 'Not recorded'}", count])

    return {
        "columns": ["Measure", "Value"],
        "rows": rows,
        "summary": f"{total} patients registered in total"
    }


def run_report(db, key, start=None, end=None, group="day"):

    info = REPORTS.get(key)

    if not info:
        raise Exception("Unknown report.")

    require_permission(info["permission"])

    if key == "revenue":
        return revenue_report(db, start, end, group)

    if key == "low_stock":
        return low_stock_report(db)

    if key == "top_items":
        return top_items_report(db, start, end)

    if key == "doctors":
        return doctor_report(db, start, end)

    return patient_report(db, start, end)
