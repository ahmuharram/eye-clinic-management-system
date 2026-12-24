from sqlalchemy import Boolean, Column, Integer, Numeric, String

from backend.database.db import Base


class ServicePrice(Base):
    """A fixed-price service the clinic sells (consultation, scan...)."""

    __tablename__ = "service_prices"

    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False, unique=True)
    category = Column(String(80), index=True)
    price = Column(Numeric(10, 2), nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
