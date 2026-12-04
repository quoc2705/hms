from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, JSON, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class RoomAmenity(Base):
    __tablename__ = "room_amenities"

    room_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True
    )
    amenity_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("amenities.id", ondelete="CASCADE"), primary_key=True
    )

    room = relationship("Room", back_populates="amenity_links")
    amenity = relationship("Amenity", back_populates="room_links")


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (
        CheckConstraint("floor >= 1", name="ck_rooms_floor_pos"),
        CheckConstraint("status IN ('AVAILABLE', 'MAINTENANCE')", name="ck_rooms_status"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    room_number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    floor: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    room_type_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("room_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="AVAILABLE", index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_urls: Mapped[list] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=list,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    room_type = relationship("RoomType", back_populates="rooms")
    amenity_links = relationship(
        "RoomAmenity", back_populates="room", cascade="all, delete-orphan"
    )
    bookings = relationship("Booking", back_populates="room")
    shift_assignments = relationship("ShiftAssignment", back_populates="room")

    @property
    def amenities(self):
        return [link.amenity for link in self.amenity_links]
