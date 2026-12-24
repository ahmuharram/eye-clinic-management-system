from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.sql import func

from backend.database.db import Base

# the handovers table must be known before payments refer to it
import backend.models.doctor_finance  # noqa: F401


class Payment(Base):
    """
    Money received for an invoice. A refund is a payment with a negative
    amount, so the list is a complete history and nothing is overwritten.
    """

    __tablename__ = "payments"

    id = Column(Integer, primary_key=True)

    billing_id = Column(
        Integer,
        ForeignKey("billing.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    receipt_number = Column(String(20), nullable=False, unique=True)

    amount = Column(Numeric(10, 2), nullable=False)
    method = Column(String(30), nullable=False)

    paid_at = Column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    received_by = Column(String(50))
    reference = Column(String(100))
    note = Column(String(200))

    # set when this cash was handed over to the safe (see Handover)
    handover_id = Column(Integer, ForeignKey("handovers.id", ondelete="SET NULL"), index=True)
