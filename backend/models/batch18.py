from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.sql import func

from backend.database.db import Base


class EmployeePin(Base):

    """Optional PIN an employee types on the shared reception screen."""

    __tablename__ = "employee_pins"

    employee_id = Column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"),
        primary_key=True)
    pin_hash = Column(String(200), nullable=False)
    changed_at = Column(DateTime(timezone=True), server_default=func.now())
