from backend.models.billing import Billing
from backend.models.patient import Patient
from backend.models.payment import Payment
from backend.security.authorization import require_permission
from backend.services.billing_service import get_invoice_items


def get_invoice_print_data(db, invoice_number):

    """Everything the invoice PDF needs, as plain dictionaries."""

    require_permission("billing")

    invoice = (
        db.query(Billing)
        .filter(Billing.invoice_number == invoice_number)
        .first()
    )

    if not invoice:
        raise ValueError("Invoice not found.")

    patient = db.query(Patient).filter(
        Patient.id == invoice.patient_id).first()

    items = get_invoice_items(db, invoice.id)

    total = float(invoice.total_amount or 0)
    paid = float(invoice.paid_amount or 0)

    payments = (
        db.query(Payment)
        .filter(Payment.billing_id == invoice.id)
        .order_by(Payment.id)
        .all()
    )

    return {
        "number": invoice.invoice_number,
        "date": f"{invoice.created_at:%d/%m/%Y}" if invoice.created_at else "",
        "status": invoice.payment_status,
        "patient": {
            "name": (
                f"{patient.first_name} {patient.last_name or ''}".strip()
                if patient else ""
            ),
            "code": getattr(patient, "patient_code", "") if patient else "",
        },
        "items": [
            {
                "description": i.description,
                "quantity": i.quantity,
                "unit_price": float(i.unit_price or 0),
                "total_price": float(i.total_price or 0),
            }
            for i in items
        ],
        "total": total,
        "paid": paid,
        "balance": total - paid,
        "payments": [
            {
                "date": f"{p.paid_at.astimezone():%d/%m/%Y}"
                if p.paid_at else "",
                "method": p.method + (" (refund)" if p.amount < 0 else ""),
                "amount": float(p.amount),
            }
            for p in payments
        ],
    }
