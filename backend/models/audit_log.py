from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime
)
from sqlalchemy.sql import func

from backend.database.db import Base


class AuditLog(Base):
    """
    Record of who did what and when.

    user_id is a plain column, not a foreign key, so audit history is kept
    even if the user account is deleted. The username is stored too.
    """

    __tablename__ = "audit_log"

    id = Column(
        Integer,
        primary_key=True
    )

    user_id = Column(
        Integer,
        index=True
    )

    username = Column(
        String(50)
    )

    action = Column(
        String(50),
        nullable=False,
        index=True
    )

    entity = Column(
        String(50),
        index=True
    )

    entity_id = Column(
        Integer
    )

    details = Column(
        Text
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True
    )
