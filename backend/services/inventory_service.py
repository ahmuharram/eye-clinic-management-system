from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.services.audit_service import log_action

from decimal import Decimal, InvalidOperation

import re

from sqlalchemy import or_

from backend.database.concurrency import lock

from backend.models.supplier import Supplier

from backend.models.inventory import (
    InventoryCategory,
    InventoryItem
)

from backend.models.inventory_transaction import (
    InventoryTransaction
)

from backend.services.inventory_transaction_service import (
    create_transaction
)

from backend.models.inventory_batch import InventoryBatch

from backend.services.batch_service import (
    add_batch,
    refresh_item_summary,
    return_to_latest_batch,
    take_stock,
)


# ============================================================
# CATEGORIES
# ============================================================

@requires("inventory.create")
@db_write
def create_category(
        db,
        name,
        description=None
):

    name = name.strip()

    if not name:
        raise Exception(
            "Category name is required."
        )

    existing = (
        db.query(InventoryCategory)
        .filter(
            InventoryCategory.name.ilike(name)
        )
        .first()
    )

    if existing:
        raise Exception(
            "Category already exists."
        )

    category = InventoryCategory(
        name=name,
        description=(
            description.strip()
            if description
            else None
        )
    )

    db.add(category)

    db.flush()

    log_action(
        db, "INVENTORY_CATEGORY_CREATED", "inventory_category",
        category.id, category.name
    )

    db.commit()

    db.refresh(category)

    return category


def get_all_categories(db):

    return (
        db.query(
            InventoryCategory
        )
        .order_by(
            InventoryCategory.name
        )
        .all()
    )


# ============================================================
# INVENTORY ITEMS
# ============================================================

def _resolve_supplier(db, supplier_text, supplier_id):

    """
    (name, id) to store on an item.

    A supplier chosen from the Suppliers list wins; otherwise the old
    free-text name (kept for items from before the link) or nothing.
    """

    if supplier_id:

        chosen = db.get(Supplier, supplier_id)

        if not chosen:
            raise Exception("The chosen supplier no longer exists.")

        return chosen.supplier_name, chosen.id

    text = (supplier_text or "").strip()

    return (text or None), None


CODE_PREFIX = "ITM-"

_CODE = re.compile(r"^ITM-(\d+)$")


def generate_item_code(db):

    """Next free item code: ITM-000001, ITM-000002..."""

    # two computers adding items at once take turns
    lock(db, "item_code")

    highest = 0

    for (code,) in db.query(InventoryItem.item_code).all():

        match = _CODE.match(code or "")

        if match:
            highest = max(highest, int(match.group(1)))

    return f"{CODE_PREFIX}{highest + 1:06d}"


def get_item_by_id(db, item_id):

    return (
        db.query(InventoryItem)
        .filter(InventoryItem.id == item_id)
        .first()
    )


@requires("inventory.create")
@db_write
def create_item(
        db,
        item_code,
        item_name,
        category_id,
        quantity,
        reorder_level,
        purchase_price,
        selling_price,
        expiry_date,
        supplier,
        supplier_id=None
):

    # The system numbers new items; a code is only given by imports.
    item_code = (item_code or "").strip().upper() or generate_item_code(db)
    item_name = item_name.strip()
    supplier = (
        supplier.strip()
        if supplier
        else None
    )

    if not item_name:
        raise Exception(
            "Item name is required."
        )

    # --------------------------------------------------------
    # Duplicate Code
    # --------------------------------------------------------

    existing = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.item_code
            == item_code
        )
        .first()
    )

    if existing:
        raise Exception(
            "Item code already exists."
        )

    # --------------------------------------------------------
    # Quantity Validation
    # --------------------------------------------------------

    if quantity is None:
        quantity = 0

    if quantity < 0:
        raise Exception(
            "Quantity cannot be negative."
        )

    # --------------------------------------------------------
    # Reorder Level
    # --------------------------------------------------------

    if reorder_level is None:
        reorder_level = 0

    if reorder_level < 0:
        raise Exception(
            "Reorder level cannot be negative."
        )

    # --------------------------------------------------------
    # Prices
    # --------------------------------------------------------

    try:

        purchase_price = Decimal(
            str(purchase_price or 0)
        )

        selling_price = Decimal(
            str(selling_price or 0)
        )

    except (InvalidOperation, ValueError):

        raise Exception(
            "Invalid price."
        )

    if purchase_price < 0:
        raise Exception(
            "Purchase price cannot be negative."
        )

    if selling_price < 0:
        raise Exception(
            "Selling price cannot be negative."
        )

    # --------------------------------------------------------
    # Create Item
    # --------------------------------------------------------

    supplier, supplier_id = _resolve_supplier(db, supplier, supplier_id)

    item = InventoryItem(
        item_code=item_code,
        item_name=item_name,
        category_id=category_id,
        quantity=quantity,
        reorder_level=reorder_level,
        purchase_price=purchase_price,
        selling_price=selling_price,
        expiry_date=expiry_date,
        supplier=supplier,
        supplier_id=supplier_id
    )

    db.add(item)

    db.flush()

    if quantity > 0:

        # the stock you start with is the item's first batch
        add_batch(
            db, item, quantity,
            {
                "batch_number": "OPENING",
                "expiry_date": expiry_date,
                "supplier_id": supplier_id,
                "supplier": supplier,
                "unit_cost": purchase_price,
                "note": "First stock",
            }
        )

        refresh_item_summary(db, item)

    log_action(
        db, "INVENTORY_ITEM_CREATED", "inventory_item",
        item.id, item.item_code
    )

    db.commit()

    db.refresh(item)

    return item


def get_all_items(db):

    return (
        db.query(
            InventoryItem
        )
        .order_by(
            InventoryItem.item_name
        )
        .all()
    )


def search_items(
        db,
        search_text
):

    search = (
        f"%{search_text.strip()}%"
    )

    return (
        db.query(
            InventoryItem
        )
        .outerjoin(
            InventoryCategory
        )
        .filter(
            or_(
                InventoryItem.item_code.ilike(
                    search
                ),

                InventoryItem.item_name.ilike(
                    search
                ),

                InventoryItem.supplier.ilike(
                    search
                ),

                InventoryCategory.name.ilike(
                    search
                )
            )
        )
        .order_by(
            InventoryItem.item_name
        )
        .all()
    )


def get_item_by_code(
        db,
        item_code
):

    return (
        db.query(
            InventoryItem
        )
        .filter(
            InventoryItem.item_code
            == item_code
        )
        .first()
    )


@requires("inventory.edit")
@db_write
def update_item(
        db,
        item,
        item_name,
        category_id,
        reorder_level,
        purchase_price,
        selling_price,
        expiry_date,
        supplier,
        supplier_id=None,
        item_code=None
):

    item_name = item_name.strip()

    if not item_name:
        raise Exception(
            "Item name is required."
        )

    if reorder_level is None:
        reorder_level = 0

    if reorder_level < 0:
        raise Exception(
            "Reorder level cannot be negative."
        )

    try:

        purchase_price = Decimal(
            str(purchase_price or 0)
        )

        selling_price = Decimal(
            str(selling_price or 0)
        )

    except (InvalidOperation, ValueError):

        raise Exception(
            "Invalid price."
        )

    if purchase_price < 0:
        raise Exception(
            "Purchase price cannot be negative."
        )

    if selling_price < 0:
        raise Exception(
            "Selling price cannot be negative."
        )

    old_code = item.item_code

    new_code = (item_code or old_code or "").strip().upper()

    if not new_code:
        raise Exception("Item code is required.")

    if new_code != old_code:

        clash = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.item_code == new_code,
                InventoryItem.id != item.id
            )
            .first()
        )

        if clash:
            raise Exception("Item code already exists.")

        # Everything else (stock history, invoices) points to the item by
        # its id, so renaming the code does not break any record.
        item.item_code = new_code

    supplier, supplier_id = _resolve_supplier(db, supplier, supplier_id)

    item.supplier_id = supplier_id

    item.item_name = item_name
    item.category_id = category_id
    item.reorder_level = reorder_level
    item.purchase_price = purchase_price
    item.selling_price = selling_price
    item.supplier = supplier

    # With batches the expiry date belongs to each batch, so it is not set
    # here. Only an item that has no batch yet can still be given one.
    has_batches = (
        db.query(InventoryBatch.id)
        .filter(InventoryBatch.inventory_item_id == item.id)
        .first()
    )

    if not has_batches:
        item.expiry_date = expiry_date

    log_action(
        db, "INVENTORY_ITEM_UPDATED", "inventory_item",
        item.id,
        item.item_code if new_code == old_code
        else f"{old_code} -> {new_code}"
    )

    db.commit()

    db.refresh(item)

    return item


# ============================================================
# STOCK
# ============================================================

def _get_item_for_update(db, item_id):
    """Load the item and lock the row so concurrent stock changes queue up."""

    item = (
        db.query(
            InventoryItem
        )
        .filter(
            InventoryItem.id == item_id
        )
        .with_for_update()
        .first()
    )

    if not item:

        raise Exception(
            "Item not found."
        )

    return item


def apply_stock_in(
        db,
        item_id,
        quantity,
        reference="Stock In",
        batch=None
):
    """
    Add stock and record the movement WITHOUT committing.

    batch: a dict (batch_number, expiry_date, supplier_id, supplier, brand,
    unit_cost, note) makes a new batch for this delivery. Without it the
    stock is a return (a removed invoice line) and goes back into the
    batch received last.

    No permission check here: it is an internal building block. Public
    callers use stock_in(), which checks the role and commits.
    """

    if quantity is None or quantity <= 0:

        raise Exception(
            "Stock-in quantity must be greater than zero."
        )

    item = _get_item_for_update(db, item_id)

    item.quantity = (item.quantity or 0) + quantity

    if batch is not None:

        new_batch = add_batch(db, item, quantity, batch)

        if new_batch.batch_number:
            reference = f"{reference} - lot {new_batch.batch_number}"[:100]

    else:

        return_to_latest_batch(db, item, quantity)

    refresh_item_summary(db, item)

    create_transaction(
        db=db,
        inventory_item_id=item.id,
        transaction_type="IN",
        quantity=quantity,
        reference=reference,
        commit=False
    )

    return item


def apply_stock_out(
        db,
        item_id,
        quantity,
        reference="Stock Out"
):
    """
    Remove stock and record the movement WITHOUT committing.

    Used by billing so the stock change and the invoice line are saved
    in one transaction.
    """

    if quantity is None or quantity <= 0:

        raise Exception(
            "Stock-out quantity must be greater than zero."
        )

    item = _get_item_for_update(db, item_id)

    if (item.quantity or 0) < quantity:

        raise Exception(
            "Insufficient stock."
        )

    # soonest expiry first; expired stock is refused
    take_stock(db, item, quantity)

    item.quantity -= quantity

    refresh_item_summary(db, item)

    create_transaction(
        db=db,
        inventory_item_id=item.id,
        transaction_type="OUT",
        quantity=quantity,
        reference=reference,
        commit=False
    )

    return item


@requires("inventory.stock_in")
@db_write
def stock_in(
        db,
        item_id,
        quantity,
        batch=None
):

    # every delivery is a batch, even when no details were typed
    item = apply_stock_in(
        db, item_id, quantity, batch=batch if batch is not None else {}
    )

    log_action(
        db, "STOCK_IN", "inventory_item", item.id,
        f"{item.item_code} +{quantity}"
    )

    db.commit()

    db.refresh(item)

    return item


@requires("inventory.stock_out")
@db_write
def stock_out(
        db,
        item_id,
        quantity
):

    item = apply_stock_out(db, item_id, quantity)

    log_action(
        db, "STOCK_OUT", "inventory_item", item.id,
        f"{item.item_code} -{quantity}"
    )

    db.commit()

    db.refresh(item)

    return item


@requires("inventory.stock_out")
@db_write
def write_off_batch(db, batch_id, quantity, reason):

    """Remove stock of one batch (expired, damaged, lost)."""

    reason = (reason or "").strip()

    if not reason:
        raise Exception("Please write the reason.")

    if quantity is None or quantity <= 0:
        raise Exception("The quantity must be greater than zero.")

    batch = (
        db.query(InventoryBatch)
        .filter(InventoryBatch.id == batch_id)
        .with_for_update()
        .first()
    )

    if not batch:
        raise Exception("Batch not found.")

    item = _get_item_for_update(db, batch.inventory_item_id)

    if quantity > (batch.quantity_remaining or 0):
        raise Exception(
            f"Only {batch.quantity_remaining} left in this batch."
        )

    batch.quantity_remaining -= quantity
    item.quantity = (item.quantity or 0) - quantity

    refresh_item_summary(db, item)

    lot = batch.batch_number or f"batch {batch.id}"

    create_transaction(
        db=db,
        inventory_item_id=item.id,
        transaction_type="OUT",
        quantity=quantity,
        reference=f"Write-off ({lot}): {reason}"[:100],
        commit=False
    )

    log_action(
        db, "STOCK_WRITE_OFF", "inventory_item", item.id,
        f"{item.item_code} -{quantity} {lot}: {reason[:80]}"
    )

    db.commit()

    db.refresh(item)

    return item


# ============================================================
# STOCK QUERIES
# ============================================================

def get_low_stock_items(db):

    return (
        db.query(
            InventoryItem
        )
        .filter(
            InventoryItem.quantity
            <= InventoryItem.reorder_level
        )
        .order_by(
            InventoryItem.quantity
        )
        .all()
    )


def get_item_transactions(
        db,
        item_id
):

    return (
        db.query(
            InventoryTransaction
        )
        .filter(
            InventoryTransaction.inventory_item_id
            == item_id
        )
        .order_by(
            InventoryTransaction.created_at.desc()
        )
        .all()
    )