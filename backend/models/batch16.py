from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from backend.database.db import Base


class ReminderLog(Base):

    """A WhatsApp reminder somebody sent for one appointment on one day."""

    __tablename__ = "reminder_log"
    __table_args__ = (
        UniqueConstraint("kind", "ref_id", "remind_for"),
        CheckConstraint("kind IN ('appointment')"),
    )

    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)
    ref_id = Column(Integer, nullable=False)
    remind_for = Column(Date, nullable=False)
    sent_by = Column(String(80), nullable=True)
    sent_at = Column(DateTime(timezone=True), server_default=func.now())


class ReminderSetting(Base):

    """The reminder wording the clinic chose (clinic name and message)."""

    __tablename__ = "reminder_settings"

    key = Column(String(60), primary_key=True)
    value = Column(Text, nullable=True)


class PatientArchive(Base):

    """An archived patient: hidden from the normal list, nothing deleted."""

    __tablename__ = "patient_archive"

    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"),
        primary_key=True)
    reason = Column(Text, nullable=True)
    archived_by = Column(String(80), nullable=True)
    archived_at = Column(DateTime(timezone=True), server_default=func.now())
