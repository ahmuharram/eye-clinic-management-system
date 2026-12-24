from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    Text,
    Numeric,
    DateTime
)
from sqlalchemy.sql import func
from backend.database.db import Base


class Patient(Base):
    __tablename__ = "patients"

    id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    patient_code = Column(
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

    phone = Column(
        String(20),
        nullable=False
    )

    national_id = Column(
        String(20)
    )

    gender = Column(
        String(10)
    )

    date_of_birth = Column(
        Date
    )

    address = Column(
        Text
    )

    notes = Column(
        Text
    )

    weight_kg = Column(Numeric(5, 1), nullable=True)
    height_cm = Column(Numeric(5, 1), nullable=True)
    blood_type = Column(String(3), nullable=True)
    allergies = Column(Text, nullable=True)
    chronic_conditions = Column(Text, nullable=True)
    current_medications = Column(Text, nullable=True)
    emergency_contact_name = Column(String(100), nullable=True)
    emergency_contact_phone = Column(String(15), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )