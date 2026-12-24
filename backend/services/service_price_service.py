from decimal import Decimal, InvalidOperation

from backend.database.transaction import db_write
from backend.models.service_price import ServicePrice
from backend.security.authorization import requires
from backend.services.audit_service import log_action

DEFAULT_CATEGORY = "General"


def _clean(name, category, price):

    name = (name or "").strip()

    if not name:
        raise ValueError("The service name is required.")

    if len(name) > 150:
        raise ValueError("The service name is too long (150 letters).")

    try:
        price = Decimal(str(price).strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError("The price must be a number.")

    if not price.is_finite() or price < 0 or price > Decimal("9999999"):
        raise ValueError("The price must be 0 or more.")

    category = (category or "").strip()[:80] or DEFAULT_CATEGORY

    return name, category, price.quantize(Decimal("0.01"))


@requires("billing.create", "billing.edit", "prices.manage")
def get_service_prices(db, include_inactive=False):

    query = db.query(ServicePrice)

    if not include_inactive:
        query = query.filter(ServicePrice.is_active.is_(True))

    return query.order_by(ServicePrice.category, ServicePrice.name).all()


@requires("prices.manage")
@db_write
def create_service_price(db, name, category, price):

    name, category, price = _clean(name, category, price)

    if db.query(ServicePrice).filter(
            ServicePrice.name.ilike(name)).first():
        raise ValueError(f'"{name}" is already in the price list.')

    row = ServicePrice(name=name, category=category, price=price)
    db.add(row)
    db.flush()

    log_action(db, "PRICE_CREATED", "service_price", row.id,
               f"{name} = {price}")

    db.commit()
    return row


@requires("prices.manage")
@db_write
def update_service_price(db, price_id, name, category, price,
                         is_active=True):

    row = db.query(ServicePrice).filter(ServicePrice.id == price_id).first()

    if not row:
        raise ValueError("The service no longer exists.")

    name, category, price = _clean(name, category, price)

    clash = (
        db.query(ServicePrice)
        .filter(ServicePrice.name.ilike(name), ServicePrice.id != price_id)
        .first()
    )

    if clash:
        raise ValueError(f'"{name}" is already in the price list.')

    old = f"{row.name} = {row.price}"

    row.name, row.category, row.price = name, category, price
    row.is_active = bool(is_active)

    log_action(db, "PRICE_UPDATED", "service_price", row.id,
               f"{old} -> {name} = {price}"
               + ("" if row.is_active else " (hidden)"))

    db.commit()
    return row
