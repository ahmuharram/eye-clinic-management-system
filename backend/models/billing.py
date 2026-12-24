from sqlalchemy import (
    Column,
    Integer,
    String,
    ForeignKey,
    Numeric,
    DateTime
)

from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from backend.database.db import Base


class Billing(Base):

    __tablename__ = "billing"

    id = Column(
        Integer,
        primary_key=True
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id")
    )

    visit_id = Column(
        Integer,
        ForeignKey("visits.id")
    )

    invoice_number = Column(
        String(50),
        unique=True
    )

    total_amount = Column(
        Numeric(10, 2),
        default=0
    )

    payment_status = Column(
        String(20),
        default="Unpaid"
    )

    paid_amount = Column(
        Numeric(10, 2),
        nullable=False,
        default=0,
        server_default="0"
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    patient = relationship("Patient")
    visit = relationship("Visit")