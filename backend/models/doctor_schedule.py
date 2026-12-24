from sqlalchemy import (
    Column,
    Integer,
    SmallInteger,
    Boolean,
    String,
    Date,
    Time,
    DateTime,
    ForeignKey
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from backend.database.db import Base


class DoctorSchedule(Base):

    __tablename__ = "doctor_schedules"

    id = Column(
        Integer,
        primary_key=True
    )

    doctor_id = Column(
        Integer,
        ForeignKey("doctors.id", ondelete="CASCADE"),
        nullable=False
    )

    # 0 = Monday ... 6 = Sunday
    weekday = Column(
        SmallInteger,
        nullable=False
    )

    is_working = Column(
        Boolean,
        nullable=False,
        default=True
    )

    start_time = Column(
        Time,
        nullable=False
    )

    end_time = Column(
        Time,
        nullable=False
    )

    break_start = Column(Time)

    break_end = Column(Time)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    doctor = relationship("Doctor")


class DoctorTimeOff(Base):

    __tablename__ = "doctor_time_off"

    id = Column(
        Integer,
        primary_key=True
    )

    doctor_id = Column(
        Integer,
        ForeignKey("doctors.id", ondelete="CASCADE"),
        nullable=False
    )

    start_date = Column(
        Date,
        nullable=False
    )

    end_date = Column(
        Date,
        nullable=False
    )

    reason = Column(String(200))

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    doctor = relationship("Doctor")