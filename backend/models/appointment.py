from sqlalchemy import (
    Column,
    Integer,
    ForeignKey,
    String,
    Text,
    DateTime
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from backend.database.db import Base


class Appointment(Base):

    __tablename__ = "appointments"

    id = Column(
        Integer,
        primary_key=True
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.id"),
        nullable=False
    )

    doctor_id = Column(
        Integer,
        ForeignKey("doctors.id"),
        nullable=False
    )

    appointment_date = Column(
        DateTime,
        nullable=False
    )

    appointment_type = Column(
        String(20),
        nullable=False,
        default="Consultation",
        server_default="Consultation"
    )

    duration_minutes = Column(
        Integer,
        nullable=False,
        default=30
    )

    status = Column(
        String(30),
        default="Scheduled"
    )

    notes = Column(Text)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    patient = relationship("Patient")

    doctor = relationship("Doctor")