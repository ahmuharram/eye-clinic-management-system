from sqlalchemy import Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func

from backend.database.db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    username = Column(String(50), unique=True, nullable=False)

    password_hash = Column(String, nullable=False)

    role = Column(String(30), nullable=False)

    active = Column(Boolean, default=True)

    created_at = Column(DateTime(timezone=True),
                        server_default=func.now())

    # Login lockout (see auth_service)
    failed_attempts = Column(Integer, nullable=False, default=0)

    locked_until = Column(DateTime(timezone=True), nullable=True)
