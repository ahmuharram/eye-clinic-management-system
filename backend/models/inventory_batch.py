from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.sql import func

from backend.database.db import Base


class InventoryBatch(Base):
    """
    One delivery of an item: its own expiry date, supplier, brand and cost.

    InventoryItem.quantity stays the total of the item; the batches say
    where that stock came from and when it expires.
    """

    __tablename__ = "inventory_batches"

    __table_args__ = (
        CheckConstraint("quantity_remaining >= 0",
                        name="ck_batch_remaining_not_negative"),
    )

    id = Column(Integer, primary_key=True)

    inventory_item_id = Column(
        Integer,
        ForeignKey("inventory_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    batch_number = Column(String(50))
    brand = Column(String(100))

    supplier_id = Column(
        Integer, ForeignKey("suppliers.id", ondelete="SET NULL")
    )
    supplier = Column(String(150))

    expiry_date = Column(Date, index=True)

    quantity_received = Column(Integer, nullable=False)
    quantity_remaining = Column(Integer, nullable=False)

    unit_cost = Column(Numeric(10, 2))

    received_at = Column(DateTime(timezone=True), server_default=func.now())
    received_by = Column(String(50))
    note = Column(String(200))
