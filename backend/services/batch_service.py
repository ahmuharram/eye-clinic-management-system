"""
Batches (lots) of inventory items.

Rules
-----
* InventoryItem.quantity is still the item's total, so billing, low-stock
  alerts and reports keep working.
* Stock going out is taken from the batch that expires first (FEFO).
  Expired batches are never used for sales: they have to be written off.
* InventoryItem.expiry_date always shows the nearest expiry of the stock
  that is left, so the lists and filters that read it stay correct.
* Stock that has no batch (items from before batches) is used last.

Nothing here commits: the callers decide, so stock, batch and invoice
changes are saved together.
"""

from datetime import date
from decimal import Decimal, InvalidOperation

from backend.models.inventory import InventoryItem
from backend.models.inventory_batch import InventoryBatch
from backend.models.supplier import Supplier
from backend.security.session import get_current_user


def _clean(text, limit):

    text = (text or "").strip()

    return text[:limit] or None


def _batch_order(batch):

    # soonest expiry first; no expiry date after the dated ones
    return (
        batch.expiry_date is None,
        batch.expiry_date or date.max,
        batch.id or 0,
    )


def _unit_cost(value):

    if value in (None, ""):
        return None

    try:
        cost = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise Exception("The cost is not a valid number.")

    if cost < 0:
        raise Exception("The cost cannot be negative.")

    return cost.quantize(Decimal("0.01"))


def _who():

    return getattr(get_current_user(), "username", None)


def _batches(db, item_id, lock_rows=False):

    query = db.query(InventoryBatch).filter(
        InventoryBatch.inventory_item_id == item_id
    )

    if lock_rows:
        query = query.with_for_update()

    return query.all()


def refresh_item_summary(db, item):

    """Keep the item's expiry date equal to its nearest expiry in stock."""

    batches = _batches(db, item.id)

    if not batches:
        return

    dates = [
        b.expiry_date for b in batches
        if (b.quantity_remaining or 0) > 0 and b.expiry_date
    ]

    item.expiry_date = min(dates) if dates else None


def add_batch(db, item, quantity, details=None):

    """Create a batch for stock that was just received (no commit)."""

    details = details or {}

    supplier_id = details.get("supplier_id")
    supplier = _clean(details.get("supplier"), 150)

    if supplier_id:

        chosen = db.get(Supplier, supplier_id)

        if not chosen:
            raise Exception("The chosen supplier no longer exists.")

        supplier = chosen.supplier_name

    else:
        supplier_id = None

    cost = _unit_cost(details.get("unit_cost"))

    batch = InventoryBatch(
        inventory_item_id=item.id,
        batch_number=_clean(details.get("batch_number"), 50),
        brand=_clean(details.get("brand"), 100),
        supplier_id=supplier_id,
        supplier=supplier,
        expiry_date=details.get("expiry_date"),
        quantity_received=quantity,
        quantity_remaining=quantity,
        unit_cost=cost,
        received_by=_who(),
        note=_clean(details.get("note"), 200),
    )

    db.add(batch)

    db.flush()

    # the newest price you paid is the item's purchase price
    if cost is not None and cost > 0:
        item.purchase_price = cost

    return batch


def return_to_latest_batch(db, item, quantity):

    """
    Stock coming back (a removed invoice line) goes into the batch that
    was received last. Items without batches just keep their total.
    """

    batches = _batches(db, item.id, lock_rows=True)

    if not batches:
        return None

    latest = max(batches, key=lambda b: b.id or 0)

    latest.quantity_remaining = (latest.quantity_remaining or 0) + quantity

    return latest


def take_stock(db, item, quantity):

    """
    Take `quantity` out of the batches, soonest expiry first.

    Returns a short text such as "LOT-7 x3, no batch x2" for the history.
    The caller has already checked item.quantity >= quantity.
    """

    today = date.today()

    batches = sorted(_batches(db, item.id, lock_rows=True), key=_batch_order)

    in_batches = sum(b.quantity_remaining or 0 for b in batches)

    expired = sum(
        b.quantity_remaining or 0 for b in batches
        if b.expiry_date and b.expiry_date < today
    )

    unbatched = max((item.quantity or 0) - in_batches, 0)

    usable = (
        sum(
            b.quantity_remaining or 0 for b in batches
            if not (b.expiry_date and b.expiry_date < today)
        )
        + unbatched
    )

    if usable < quantity:

        if expired:
            raise Exception(
                f"Insufficient stock: {expired} expired item(s) cannot be "
                "used. Write them off in the item's batch list."
            )

        raise Exception("Insufficient stock.")

    needed = quantity
    used = []

    for batch in batches:

        if needed <= 0:
            break

        if batch.expiry_date and batch.expiry_date < today:
            continue

        take = min(batch.quantity_remaining or 0, needed)

        if take <= 0:
            continue

        batch.quantity_remaining -= take
        needed -= take

        used.append(f"{batch.batch_number or 'batch ' + str(batch.id)} x{take}")

    if needed > 0:
        used.append(f"no batch x{needed}")

    return ", ".join(used)


def get_item_batches(db, item_id, include_empty=False):

    batches = _batches(db, item_id)

    if not include_empty:
        batches = [b for b in batches if (b.quantity_remaining or 0) > 0]

    return sorted(batches, key=_batch_order)


def get_expiring_batches(db, days=60, limit=8):

    """Batches with stock left that expire soon or already have."""

    from datetime import timedelta

    soon = date.today() + timedelta(days=days)

    rows = (
        db.query(InventoryBatch, InventoryItem)
        .join(InventoryItem,
              InventoryItem.id == InventoryBatch.inventory_item_id)
        .filter(
            InventoryBatch.expiry_date.isnot(None),
            InventoryBatch.expiry_date <= soon,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(InventoryBatch.expiry_date)
        .limit(limit)
        .all()
    )

    return [
        {
            "name": item.item_name,
            "batch": batch.batch_number or "",
            "expiry": batch.expiry_date,
            "quantity": batch.quantity_remaining or 0,
        }
        for batch, item in rows
    ]
