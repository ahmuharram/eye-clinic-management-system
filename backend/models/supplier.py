from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime
)

from sqlalchemy.sql import func

from backend.database.db import Base


class Supplier(Base):

    __tablename__ = "suppliers"

    id = Column(
        Integer,
        primary_key=True
    )

    supplier_code = Column(
        String(50),
        unique=True,
        nullable=False
    )

    supplier_name = Column(
        String(200),
        nullable=False
    )

    phone = Column(
        String(50)
    )

    email = Column(
        String(200)
    )

    address = Column(
        String(500)
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )