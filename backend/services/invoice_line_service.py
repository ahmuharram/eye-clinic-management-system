from backend.database.transaction import db_write
from backend.models.billing_item import BillingItem
from backend.models.doctor_finance import LineDetail
from backend.security.authorization import requires
from backend.services.audit_service import log_action
from backend.services.billing_service import _load_invoice
from backend.services.inventory_service import apply_stock_in
from backend.services.payment_service import recalculate_invoice


@requires("billing.edit")
@db_write
def remove_invoice_item(db, billing_id, item_id):

    """
    Take a line off an unpaid invoice.

    A line that came from the inventory gives its quantity back to the
    stock, in the same transaction, so the stock stays correct.
    """

    # locks the invoice and refuses if it is paid
    invoice = _load_invoice(db, billing_id)

    line = (
        db.query(BillingItem)
        .filter(BillingItem.id == item_id,
                BillingItem.billing_id == billing_id)
        .first()
    )

    if line is None:
        raise Exception("This line is no longer on the invoice.")

    from_stock = line.inventory_item_id is not None

    if from_stock:
        apply_stock_in(
            db,
            line.inventory_item_id,
            line.quantity,
            reference=f"Invoice {invoice.invoice_number} (line removed)"
        )

    new_total = (invoice.total_amount or 0) - (line.total_price or 0)

    if new_total < (invoice.paid_amount or 0):
        raise Exception(
            "Removing this line would take the total below what was "
            "already paid. Refund the difference first."
        )

    invoice.total_amount = new_total

    description, quantity = line.description, line.quantity

    # the doctor / eye details of the line go with it, and consumables that
    # were used for it are no longer linked
    db.query(LineDetail).filter(
        LineDetail.for_item_id == line.id
    ).update({LineDetail.for_item_id: None}, synchronize_session=False)

    detail = db.get(LineDetail, line.id)

    if detail:
        db.delete(detail)

    db.delete(line)

    recalculate_invoice(db, invoice)

    log_action(
        db, "INVOICE_ITEM_REMOVED", "invoice", invoice.id,
        f"{invoice.invoice_number}: {description} x{quantity}"
        + (" (stock returned)" if from_stock else "")
    )

    db.commit()
