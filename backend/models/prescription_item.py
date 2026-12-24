from sqlalchemy import Column, ForeignKey, Integer, String

from backend.database.db import Base


class PrescriptionItem(Base):
    """One medicine on a visit's prescription."""

    __tablename__ = "prescription_items"

    id = Column(Integer, primary_key=True)

    visit_id = Column(
        Integer,
        ForeignKey("visits.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    position = Column(Integer, default=0)

    medication = Column(String(150), nullable=False)
    dose = Column(String(80))
    frequency = Column(String(80))
    duration = Column(String(80))
    notes = Column(String(200))
