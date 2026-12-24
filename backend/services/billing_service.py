from decimal import Decimal

from sqlalchemy import or_

from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.inventory import InventoryItem
from backend.models.patient import Patient
from backend.models.visit import Visit
from backend.services.inventory_service import apply_stock_out
from backend.database.transaction import db_write
from backend.security.authorization import requires, require_permission
from backend.database.concurrency import lock
from backend.services.audit_service import log_action


def generate_invoice_number(db):
    """Next free invoice number in the form INV-000001."""

    # Two computers creating an invoice at the same moment take turns,
    # so they never get the same number.
    lock(db, "invoice_number")

    numbers = []

    for (number,) in db.query(Billing.invoice_number).all():

        digits = "".join(ch for ch in (number or "") if ch.isdigit())

        if digits:
            numbers.append(int(digits))

    return f"INV-{(max(numbers) if numbers else 0) + 1:06d}"


@requires("billing.create")
@db_write
def create_invoice(
        db,
        patient_id,
        visit_id=None
):
    """The invoice number is generated here; callers do not choose it."""

    if not patient_id:
        raise Exception("Please choose a patient.")

    invoice = Billing(
        patient_id=patient_id,
        visit_id=visit_id,
        invoice_number=generate_invoice_number(db)
    )

    db.add(invoice)

    db.flush()

    log_action(
        db, "INVOICE_CREATED", "invoice", invoice.id,
        invoice.invoice_number
    )

    db.commit()

    db.refresh(invoice)

    return invoice


def get_all_invoices(db):

    return (
        db.query(Billing)
        .order_by(Billing.id.desc())
        .all()
    )


def search_invoices(db, search_text):

    search = f"%{(search_text or '').strip()}%"

    return (
        db.query(Billing)
        .outerjoin(Patient, Billing.patient_id == Patient.id)
        .filter(
            or_(
                Billing.invoice_number.ilike(search),
                Billing.payment_status.ilike(search),
                Patient.first_name.ilike(search),
                Patient.last_name.ilike(search),
                Patient.patient_code.ilike(search)
            )
        )
        .order_by(Billing.id.desc())
        .all()
    )


def get_patient_visits_for_billing(db, patient_id):
    """
    The visits of a patient that an invoice can be attached to.

    Billing staff only need the visit number and date, NOT the diagnosis
    or treatment, so this does not require the visits.view permission.
    """

    require_permission("billing")

    return (
        db.query(Visit)
        .filter(Visit.patient_id == patient_id)
        .order_by(Visit.visit_date.desc())
        .all()
    )


def _load_invoice(db, billing_id):

    # with_for_update: two people adding lines to the same invoice take
    # turns, so neither one's total overwrites the other's.
    invoice = (
        db.query(Billing)
        .filter(Billing.id == billing_id)
        .with_for_update()
        .first()
    )

    if not invoice:
        raise Exception("Invoice not found.")

    if invoice.payment_status == "Paid":
        raise Exception("A paid invoice cannot be changed.")

    return invoice


def _add_item_no_commit(
        db,
        billing_id,
        description,
        quantity,
        unit_price,
        inventory_item_id=None
):

    if quantity is None or quantity <= 0:
        raise Exception("Quantity must be greater than zero.")

    description = (description or "").strip()

    if not description:
        raise Exception("Description is required.")

    unit_price = Decimal(str(unit_price))

    if unit_price < 0:
        raise Exception("Unit price cannot be negative.")

    invoice = _load_invoice(db, billing_id)

    total_price = Decimal(str(quantity)) * unit_price

    item = BillingItem(
        billing_id=billing_id,
        description=description,
        quantity=quantity,
        unit_price=unit_price,
        total_price=total_price,
        inventory_item_id=inventory_item_id
    )

    db.add(item)

    invoice.total_amount = (
        invoice.total_amount or Decimal("0.00")
    ) + total_price

    db.flush()

    return item, invoice


@requires("billing.edit")
@db_write
def add_invoice_item(
        db,
        billing_id,
        description,
        quantity,
        unit_price
):

    item, invoice = _add_item_no_commit(
        db, billing_id, description, quantity, unit_price
    )

    log_action(
        db, "INVOICE_ITEM_ADDED", "invoice", invoice.id,
        f"{invoice.invoice_number}: {description} x{quantity}"
    )

    db.commit()

    db.refresh(item)

    return item


def get_invoice_items(db, billing_id):

    return (
        db.query(BillingItem)
        .filter(BillingItem.billing_id == billing_id)
        .all()
    )


def get_invoice_by_number(db, invoice_number):

    return (
        db.query(Billing)
        .filter(Billing.invoice_number == invoice_number)
        .first()
    )


@requires("billing.pay")
@db_write
def update_payment_status(db, invoice_id, status):

    status = (status or "").strip()

    if not status or len(status) > 20:
        raise Exception("Payment status is not valid.")

    invoice = (
        db.query(Billing)
        .filter(Billing.id == invoice_id)
        .with_for_update()
        .first()
    )

    if not invoice:
        raise Exception("Invoice not found.")

    old_status = invoice.payment_status

    invoice.payment_status = status

    log_action(
        db, "INVOICE_STATUS_CHANGED", "invoice", invoice.id,
        f"{invoice.invoice_number}: {old_status}->{status}"
    )

    db.commit()

    db.refresh(invoice)

    return invoice


@requires("billing.edit")
@db_write
def add_inventory_item_to_invoice(
        db,
        billing_id,
        inventory_item_id,
        quantity
):
    """
    Add a stock item to an invoice and deduct it from inventory.

    Both happen in ONE transaction: if either step fails nothing is saved,
    so stock can never be removed without the invoice line (or the
    other way round).
    """

    item = (
        db.query(InventoryItem)
        .filter(InventoryItem.id == inventory_item_id)
        .first()
    )

    if not item:
        raise Exception("Inventory item not found.")

    # Check the invoice BEFORE touching stock.
    invoice = _load_invoice(db, billing_id)

    apply_stock_out(
        db,
        item.id,
        quantity,
        reference=f"Invoice {invoice.invoice_number}"
    )

    line, invoice = _add_item_no_commit(
        db=db,
        billing_id=billing_id,
        description=item.item_name,
        quantity=quantity,
        unit_price=item.selling_price or 0,
        inventory_item_id=item.id
    )

    log_action(
        db, "INVOICE_ITEM_ADDED", "invoice", invoice.id,
        f"{invoice.invoice_number}: {item.item_name} x{quantity} "
        "(from stock)"
    )

    db.commit()

    db.refresh(line)

    return line
