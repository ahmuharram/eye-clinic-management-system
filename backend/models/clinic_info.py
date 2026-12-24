from sqlalchemy import Column, String, Text

from backend.database.db import Base


class ClinicInfo(Base):
    """The clinic's name, address and so on, printed on every document."""

    __tablename__ = "clinic_info"

    key = Column(String(50), primary_key=True)

    value = Column(Text)
