from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.database.concurrency import lock
from backend.services.audit_service import log_action

from backend.models.inventory import InventoryItem
from backend.models.supplier import Supplier


def generate_supplier_code(db):
    """Next free code in the form SUP-0001."""

    # two computers adding a supplier at once take turns
    lock(db, "supplier_code")

    numbers = []

    for (code,) in db.query(Supplier.supplier_code).all():

        digits = "".join(ch for ch in (code or "") if ch.isdigit())

        if digits:
            numbers.append(int(digits))

    next_number = (max(numbers) if numbers else 0) + 1

    return f"SUP-{next_number:04d}"


def _clean(value):

    value = (value or "").strip()

    return value or None


def _check_contact(name, email):

    if not name:
        raise Exception("Supplier name is required.")

    if email and ("@" not in email or "." not in email.split("@")[-1]):
        raise Exception("Email address is not valid.")


@requires("suppliers.create")
@db_write
def create_supplier(
        db,
        supplier_name,
        phone=None,
        email=None,
        address=None
):
    """The code is generated here; callers do not choose it."""

    name = (supplier_name or "").strip()
    email = _clean(email)

    _check_contact(name, email)

    duplicate = (
        db.query(Supplier)
        .filter(Supplier.supplier_name.ilike(name))
        .first()
    )

    if duplicate:
        raise Exception("A supplier with this name already exists.")

    supplier = Supplier(
        supplier_code=generate_supplier_code(db),
        supplier_name=name,
        phone=_clean(phone),
        email=email,
        address=_clean(address)
    )

    db.add(supplier)

    db.flush()

    log_action(
        db, "SUPPLIER_CREATED", "supplier", supplier.id,
        supplier.supplier_code
    )

    db.commit()

    db.refresh(supplier)

    return supplier


@requires("suppliers.edit")
@db_write
def update_supplier(
        db,
        supplier_id,
        supplier_name,
        phone=None,
        email=None,
        address=None
):

    supplier = db.get(Supplier, supplier_id)

    if not supplier:
        raise Exception("Supplier not found.")

    name = (supplier_name or "").strip()
    email = _clean(email)

    _check_contact(name, email)

    duplicate = (
        db.query(Supplier)
        .filter(
            Supplier.supplier_name.ilike(name),
            Supplier.id != supplier.id
        )
        .first()
    )

    if duplicate:
        raise Exception("A supplier with this name already exists.")

    supplier.supplier_name = name

    # items linked to this supplier show the new name as well
    db.query(InventoryItem).filter(
        InventoryItem.supplier_id == supplier.id
    ).update({InventoryItem.supplier: name}, synchronize_session=False)

    supplier.phone = _clean(phone)
    supplier.email = email
    supplier.address = _clean(address)

    log_action(
        db, "SUPPLIER_UPDATED", "supplier", supplier.id,
        supplier.supplier_code
    )

    db.commit()

    db.refresh(supplier)

    return supplier


def get_all_suppliers(db):

    return (
        db.query(Supplier)
        .order_by(Supplier.supplier_name)
        .all()
    )


def search_suppliers(db, search_text):

    from sqlalchemy import or_

    search = f"%{(search_text or '').strip()}%"

    return (
        db.query(Supplier)
        .filter(
            or_(
                Supplier.supplier_code.ilike(search),
                Supplier.supplier_name.ilike(search),
                Supplier.phone.ilike(search),
                Supplier.email.ilike(search)
            )
        )
        .order_by(Supplier.supplier_name)
        .all()
    )


@requires(
    "inventory.create", "inventory.edit",
    "suppliers.create", "suppliers.edit"
)
def get_supplier_choices(db):

    """Plain dictionaries for the supplier drop-down of the item forms."""

    return [
        {
            "id": s.id,
            "code": s.supplier_code or "",
            "name": s.supplier_name or "",
            "phone": s.phone or "",
            "email": s.email or "",
        }
        for s in db.query(Supplier).order_by(Supplier.supplier_name).all()
    ]
