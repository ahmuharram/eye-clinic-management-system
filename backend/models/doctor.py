from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime
)

from sqlalchemy.sql import func

from backend.database.db import Base


class Doctor(Base):

    __tablename__ = "doctors"

    id = Column(
        Integer,
        primary_key=True
    )

    doctor_code = Column(
        String(20),
        unique=True,
        nullable=False
    )

    first_name = Column(
        String(100),
        nullable=False
    )

    last_name = Column(
        String(100),
        nullable=False
    )

    specialty = Column(
        String(100)
    )

    phone = Column(
        String(20)
    )

    email = Column(
        String(200)
    )

    active = Column(
        Boolean,
        default=True
    )

    slot_minutes = Column(
        Integer,
        nullable=False,
        default=30
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )