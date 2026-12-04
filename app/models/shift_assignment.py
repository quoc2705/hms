from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    __table_args__ = (
        CheckConstraint(
            "duty_role IN ('RECEPTIONIST', 'ROOM_STAFF')",
            name="ck_shifts_duty_role",
        ),
        CheckConstraint(
            "shift_type IN ('MORNING', 'AFTERNOON', 'NIGHT')",
            name="ck_shifts_shift_type",
        ),
        CheckConstraint(
            "(duty_role = 'RECEPTIONIST' AND room_id IS NULL) OR (duty_role = 'ROOM_STAFF' AND room_id IS NOT NULL)",
            name="ck_shifts_duty_room_sync",
        ),
        UniqueConstraint(
            "room_id",
            "staff_id",
            "work_date",
            "shift_type",
            name="uq_shifts_room_staff_date_shift",
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_shifts_room_date_shift", "room_id", "work_date", "shift_type"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    room_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=True
    )
    staff_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    duty_role: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    work_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    shift_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    room = relationship("Room", back_populates="shift_assignments")
    staff = relationship("User", back_populates="shift_assignments")
