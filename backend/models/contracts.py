from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.sql import func

from backend.database.db import Base


class Contract(Base):

    """A contract type: an insurer, a company, the state..."""

    __tablename__ = "contracts"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False, unique=True)
    active = Column(Boolean, nullable=False, default=True)


class ContractPrice(Base):

    """The price of one price-list service under one contract."""

    __tablename__ = "contract_prices"

    contract_id = Column(
        Integer, ForeignKey("contracts.id", ondelete="CASCADE"),
        primary_key=True
    )

    service_price_id = Column(
        Integer, ForeignKey("service_prices.id", ondelete="CASCADE"),
        primary_key=True
    )

    price = Column(Numeric(10, 2), nullable=False)


class Claim(Base):

    """Several unpaid invoices of one contract collected together."""

    __tablename__ = "claims"

    id = Column(Integer, primary_key=True)

    contract_id = Column(
        Integer, ForeignKey("contracts.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )

    claim_no = Column(String(30), nullable=False, unique=True)
    created_on = Column(Date, nullable=False)
    status = Column(String(10), nullable=False, default="open")
    notes = Column(String(200))
    created_by = Column(String(50))
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class InvoiceContract(Base):

    """Which contract an invoice belongs to, and which claim holds it."""

    __tablename__ = "invoice_contracts"

    billing_id = Column(
        Integer, ForeignKey("billing.id", ondelete="CASCADE"),
        primary_key=True
    )

    contract_id = Column(
        Integer, ForeignKey("contracts.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )

    claim_id = Column(
        Integer, ForeignKey("claims.id", ondelete="SET NULL"), index=True
    )


class ClaimPayment(Base):

    """A payment that came in through a claim."""

    __tablename__ = "claim_payments"

    payment_id = Column(
        Integer, ForeignKey("payments.id", ondelete="CASCADE"),
        primary_key=True
    )

    claim_id = Column(
        Integer, ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False, index=True
    )
