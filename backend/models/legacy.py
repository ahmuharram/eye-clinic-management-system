from sqlalchemy import Column, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from backend.database.db import Base


class LegacyMap(Base):

    """Which new record an old-system record became, so importing the same
    old file twice never creates anything twice."""

    __tablename__ = "legacy_import_map"
    __table_args__ = (UniqueConstraint("kind", "old_id"),)

    id = Column(Integer, primary_key=True)
    kind = Column(String(20), nullable=False)
    old_id = Column(Integer, nullable=False)
    new_id = Column(Integer, nullable=False)
    imported_at = Column(DateTime(timezone=True), server_default=func.now())
