from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    DateTime
)

from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from backend.database.db import Base


class InventoryTransaction(Base):

    __tablename__ = (
        "inventory_transactions"
    )

    id = Column(
        Integer,
        primary_key=True
    )

    inventory_item_id = Column(
        Integer,
        ForeignKey(
            "inventory_items.id"
        ),
        nullable=False
    )

    transaction_type = Column(
        String(20),
        nullable=False
    )

    quantity = Column(
        Integer,
        nullable=False
    )

    reference = Column(
        String(200)
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    item = relationship(
        "InventoryItem"
    )