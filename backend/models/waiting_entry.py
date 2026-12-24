from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.sql import func

from backend.database.db import Base

ACTIVE = "status IN ('Waiting', 'In Consultation')"


class WaitingEntry(Base):
    """One patient's place in today's waiting room."""

    __tablename__ = "waiting_room"

    __table_args__ = (
        UniqueConstraint("queue_date", "ticket_number",
                         name="uq_waiting_day_ticket"),
        # a patient can only be in the queue once at a time, even if two
        # receptionists check them in at the same second
        Index("uq_waiting_active_patient", "patient_id", unique=True,
              postgresql_where=text(ACTIVE), sqlite_where=text(ACTIVE)),
    )

    id = Column(Integer, primary_key=True)

    queue_date = Column(Date, nullable=False, index=True)
    ticket_number = Column(Integer, nullable=False)

    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    doctor_id = Column(
        Integer, ForeignKey("doctors.id", ondelete="SET NULL"), index=True
    )
    appointment_id = Column(
        Integer, ForeignKey("appointments.id", ondelete="SET NULL")
    )

    status = Column(String(20), nullable=False, default="Waiting",
                    index=True)
    urgent = Column(Boolean, nullable=False, default=False)
    reason = Column(String(30), default="Consultation")
    note = Column(String(200))

    arrived_at = Column(DateTime(timezone=True),
                        server_default=func.now(), nullable=False)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))

    created_by = Column(String(50))
