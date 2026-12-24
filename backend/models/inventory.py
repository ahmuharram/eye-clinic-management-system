from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    Date,
    Numeric,
    DateTime
)

from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from backend.database.db import Base


class InventoryCategory(Base):

    __tablename__ = "inventory_categories"

    id = Column(
        Integer,
        primary_key=True
    )

    name = Column(
        String(100),
        unique=True,
        nullable=False
    )

    description = Column(
        String(500)
    )


class InventoryItem(Base):

    __tablename__ = "inventory_items"

    id = Column(
        Integer,
        primary_key=True
    )

    item_code = Column(
        String(50),
        unique=True,
        nullable=False
    )

    item_name = Column(
        String(200),
        nullable=False
    )

    category_id = Column(
        Integer,
        ForeignKey(
            "inventory_categories.id"
        )
    )

    quantity = Column(
        Integer,
        default=0
    )

    supplier_id = Column(
        Integer,
        ForeignKey("suppliers.id", ondelete="SET NULL"),
        index=True
    )

    reorder_level = Column(
        Integer,
        default=0
    )

    purchase_price = Column(
        Numeric(10, 2)
    )

    selling_price = Column(
        Numeric(10, 2)
    )

    expiry_date = Column(
        Date
    )

    supplier = Column(
        String(200)
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    category = relationship(
        "InventoryCategory"
    )