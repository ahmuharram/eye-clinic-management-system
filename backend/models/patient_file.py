from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
)
from sqlalchemy.orm import deferred
from sqlalchemy.sql import func

from backend.database.db import Base


class PatientFile(Base):

    """
    A scan, photo or PDF of a patient (ID card, X-ray, lab result...).

    The file itself is kept in the database, not on one computer's disk,
    so every computer sees it and the backup contains it. The content is
    `deferred`: lists of files never load it.
    """

    __tablename__ = "patient_files"

    id = Column(Integer, primary_key=True)

    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False, index=True
    )

    kind = Column(String(30), nullable=False)
    eye = Column(String(1))
    filename = Column(String(200), nullable=False)
    mime = Column(String(50), nullable=False)
    size = Column(Integer, nullable=False)
    note = Column(String(200))
    uploaded_by = Column(String(50))
    uploaded_at = Column(DateTime(timezone=True), server_default=func.now())

    data = deferred(Column(LargeBinary, nullable=False))
