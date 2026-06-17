from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Store(Base):
    __tablename__ = "stores"

    id:Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    store_type: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(50), index=True)
    latitude: Mapped[float] = mapped_column(Float, index=True)
    longitude: Mapped[float] = mapped_column(Float, index=True)
    address_street: Mapped[str] = mapped_column(String(255))
    address_city: Mapped[str] = mapped_column(String(100))
    address_state: Mapped[str] = mapped_column(String(2))
    address_postal_code: Mapped[str] = mapped_column(String(10), index=True)
    address_country: Mapped[str] = mapped_column(String(3))
    phone: Mapped[str] = mapped_column(String(20))
    hours_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    services: Mapped[list["StoreService"]] = relationship("StoreService",
                                                          back_populates="store",
                                                          cascade="all, delete-orphan")

class StoreService(Base):
    __tablename__ = "store_services"
    __table_args__ = (UniqueConstraint("store_id_fk", "service_name", name="uq_store_service"),)

    id:Mapped[int] = mapped_column(Integer, primary_key=True)
    store_id_fk: Mapped[int] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"))
    service_name: Mapped[str] = mapped_column(String(50), index=True)

    store: Mapped["Store"] = relationship("Store", back_populates="services")
