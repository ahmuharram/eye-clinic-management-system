from sqlalchemy import (
    Column,
    Integer,
    String,
    Numeric
)

from backend.database.db import Base


class ClinicSettings(Base):

    __tablename__ = "clinic_settings"

    id = Column(
        Integer,
        primary_key=True
    )

    clinic_name = Column(
        String(200)
    )

    address = Column(
        String(500)
    )

    phone = Column(
        String(50)
    )

    email = Column(
        String(200)
    )

    currency = Column(
        String(20),
        default="EGP"
    )

    vat_percentage = Column(
        Numeric(5, 2),
        default=0
    )

    invoice_footer = Column(
        String(1000)
    )