from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class Complaint(Base):
    __tablename__ = "complaints"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('ROOM', 'RECEPTIONIST', 'STAFF')",
            name="ck_complaints_target_type",
        ),
        CheckConstraint(
            "(target_type = 'ROOM' AND target_staff_id IS NULL) OR (target_type IN ('RECEPTIONIST', 'STAFF') AND target_staff_id IS NOT NULL)",
            name="ck_complaints_target_staff_sync",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED', 'REJECTED')",
            name="ck_complaints_status",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    booking_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    target_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    target_staff_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", index=True)
    admin_response: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    booking = relationship("Booking", back_populates="complaints")
    target_staff = relationship(
        "User", foreign_keys=[target_staff_id], back_populates="complaints_against"
    )
