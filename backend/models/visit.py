from sqlalchemy import (
    Column,
    Integer,
    ForeignKey,
    Text,
    Numeric,
    Date,
    String,
    DateTime
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from backend.database.db import Base


class Visit(Base):
    __tablename__ = "visits"

    id = Column(
        Integer,
        primary_key=True
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False
    )

    visit_date = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    doctor_id = Column(
        Integer,
        ForeignKey("doctors.id", ondelete="SET NULL"),
        index=True
    )

    history = Column(Text)
    examination = Column(Text)

    va_od = Column(String(40))
    va_os = Column(String(40))
    bcva_od = Column(String(40))
    bcva_os = Column(String(40))

    iop_od = Column(Numeric(4, 1))
    iop_os = Column(Numeric(4, 1))

    ref_od = Column(String(60))
    ref_os = Column(String(60))

    follow_up_date = Column(Date)

    complaint = Column(Text)

    diagnosis = Column(Text)

    treatment = Column(Text)

    notes = Column(Text)

    patient = relationship(
        "Patient"
    )