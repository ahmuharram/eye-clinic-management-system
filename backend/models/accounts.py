from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.database.db import Base


class Expense(Base):

    """Money the clinic spent: rent, electricity, cleaning..."""

    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True)
    spent_on = Column(Date, nullable=False, index=True)
    category = Column(String(60), nullable=False, index=True)
    amount = Column(Numeric(10, 2), nullable=False)
    method = Column(String(10), nullable=False, default="Cash")  # Cash / Bank
    note = Column(String(200))
    created_by = Column(String(50))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Employee(Base):

    """Staff paid a monthly salary (not the same thing as a login user)."""

    __tablename__ = "employees"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    job = Column(String(60))
    salary = Column(Numeric(10, 2), nullable=False, default=0)
    active = Column(Boolean, nullable=False, default=True)


class SalaryPayment(Base):

    __tablename__ = "salary_payments"
    __table_args__ = (
        UniqueConstraint("employee_id", "month", name="uq_salary_month"),
    )

    id = Column(Integer, primary_key=True)

    employee_id = Column(
        Integer, ForeignKey("employees.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )

    month = Column(String(7), nullable=False, index=True)  # YYYY-MM
    amount = Column(Numeric(10, 2), nullable=False)        # net paid
    bonus = Column(Numeric(10, 2), nullable=False, default=0)
    deductions = Column(Numeric(10, 2), nullable=False, default=0)
    method = Column(String(10), nullable=False, default="Cash")
    paid_on = Column(Date, nullable=False, index=True)
    created_by = Column(String(50))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Attendance(Base):

    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True)

    employee_id = Column(
        Integer, ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False, index=True
    )

    check_in = Column(DateTime(timezone=True), nullable=False, index=True)
    check_out = Column(DateTime(timezone=True))
    note = Column(String(200))


class AccountOpening(Base):

    """One row: the cash and bank balance the books start from."""

    __tablename__ = "account_opening"

    id = Column(Integer, primary_key=True)
    as_of = Column(Date, nullable=False)
    cash = Column(Numeric(12, 2), nullable=False, default=0)
    bank = Column(Numeric(12, 2), nullable=False, default=0)
