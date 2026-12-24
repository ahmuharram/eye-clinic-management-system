from sqlalchemy import (
    Column,
    Integer,
    ForeignKey,
    String,
    Numeric
)
from sqlalchemy.orm import relationship
from backend.database.db import Base

class BillingItem(Base):

    __tablename__ = "billing_items"

    id = Column(
        Integer,
        primary_key=True
    )

    billing_id = Column(
        Integer,
        ForeignKey("billing.id")
    )

    description = Column(
        String(200)
    )

    quantity = Column(
        Integer
    )

    unit_price = Column(
        Numeric(10, 2)
    )

    total_price = Column(
        Numeric(10, 2)
    )

    billing = relationship(
        "Billing"
    )

    inventory_item_id = Column(
        Integer,
        ForeignKey(
            "inventory_items.id"
        ),
        nullable=True
    )

    inventory_item = relationship(
        "InventoryItem"
    )