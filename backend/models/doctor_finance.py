from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.sql import func

from backend.database.db import Base


class DoctorRate(Base):
    """What share of the money a doctor earns."""

    __tablename__ = "doctor_rates"

    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # operations and procedures, in percent of the line (after consumables)
    share_pct = Column(Numeric(5, 2), nullable=False, default=0)

    # consultations ("exam"), in percent
    exam_share_pct = Column(Numeric(5, 2), nullable=False, default=0)


class DoctorPackage(Base):
    """
    Package: for this operation the doctor's price is the invoice price
    minus a fixed amount the centre keeps (and minus the consumables).
    doctor_id empty = valid for any doctor without a package of their own.
    """

    __tablename__ = "doctor_packages"

    id = Column(Integer, primary_key=True)

    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="CASCADE"), index=True
    )
    service_price_id = Column(
        Integer, ForeignKey("service_prices.id", ondelete="CASCADE"),
        nullable=False,
    )

    fee = Column(Numeric(10, 2), nullable=False, default=0)


class LineDetail(Base):
    """
    Who did an invoice line, which eye, and how the doctor is paid for it.
    The rates are copied here when the line is assigned, so changing a
    doctor's percentage later does not rewrite old invoices.
    """

    __tablename__ = "invoice_line_details"

    billing_item_id = Column(
        Integer, ForeignKey("billing_items.id", ondelete="CASCADE"),
        primary_key=True,
    )

    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="SET NULL"), index=True
    )

    eye = Column(String(1))               # R / L / B
    kind = Column(String(10), default="operation")   # exam / operation

    share_pct = Column(Numeric(5, 2), nullable=False, default=0)
    package_fee = Column(Numeric(10, 2))  # set = this line is a package

    # a consumable line points at the procedure line it was used for
    for_item_id = Column(
        Integer, ForeignKey("billing_items.id", ondelete="SET NULL")
    )


class DoctorAdjustment(Base):
    """An extra amount added to (+) or taken from (-) a doctor's account."""

    __tablename__ = "doctor_adjustments"

    id = Column(Integer, primary_key=True)

    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    amount = Column(Numeric(10, 2), nullable=False)
    note = Column(String(200), nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    created_by = Column(String(50))


class Handover(Base):
    """The cash drawer handed over to the safe."""

    __tablename__ = "handovers"

    id = Column(Integer, primary_key=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    username = Column(String(50), nullable=False)
    full_name = Column(String(100))

    collected = Column(Numeric(10, 2), nullable=False, default=0)
    doctors_paid = Column(Numeric(10, 2), nullable=False, default=0)
    net = Column(Numeric(10, 2), nullable=False, default=0)

    note = Column(String(200))


class DoctorPayout(Base):
    """Money paid to a doctor out of the drawer."""

    __tablename__ = "doctor_payouts"

    id = Column(Integer, primary_key=True)

    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    amount = Column(Numeric(10, 2), nullable=False)

    paid_at = Column(DateTime(timezone=True), server_default=func.now())
    note = Column(String(200))

    handover_id = Column(
        Integer, ForeignKey("handovers.id", ondelete="SET NULL"), index=True
    )

    created_by = Column(String(50))
