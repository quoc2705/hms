from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Numeric, SmallInteger, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class RoomType(Base):
    __tablename__ = "room_types"
    __table_args__ = (
        CheckConstraint("base_price > 0", name="ck_room_types_base_price_pos"),
        CheckConstraint("max_guests >= 1", name="ck_room_types_max_guests_pos"),
        CheckConstraint(
            "area_sqm IS NULL OR area_sqm > 0",
            name="ck_room_types_area_sqm_pos",
        ),
        CheckConstraint(
            "required_staff_count IN (1, 2)",
            name="ck_room_types_required_staff_count",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    base_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, index=True)
    max_guests: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    area_sqm: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    required_staff_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    rooms = relationship("Room", back_populates="room_type")
