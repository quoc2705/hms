from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint(
            "user_id IS NOT NULL OR guest_name IS NOT NULL",
            name="ck_bookings_owner_present",
        ),
        CheckConstraint("check_out > check_in", name="ck_bookings_checkout_after_checkin"),
        CheckConstraint("unit_price > 0", name="ck_bookings_unit_price_pos"),
        CheckConstraint("final_price >= 0", name="ck_bookings_final_price_nonneg"),
        CheckConstraint("paid_amount >= 0", name="ck_bookings_paid_amount_nonneg"),
        CheckConstraint(
            "payment_source IN ('WALLET', 'PAY_AT_HOTEL')",
            name="ck_bookings_payment_source",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'CONFIRMED', 'CANCELLED', 'CHECKED_IN', 'CHECKED_OUT', 'NO_SHOW')",
            name="ck_bookings_status",
        ),
        CheckConstraint(
            "status <> 'REJECTED' OR reject_reason IS NOT NULL",
            name="ck_bookings_reject_reason_required",
        ),
        Index("ix_bookings_room_status_dates", "room_id", "status", "check_in", "check_out"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    booking_code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    room_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    guest_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    guest_phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    guest_cccd_encrypted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    guest_cccd_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    check_in: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    check_out: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_percent: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    is_vip_reward_applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    final_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_source: Mapped[str] = mapped_column(String(20), nullable=False, default="PAY_AT_HOTEL")
    paid_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING", index=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    checked_in_by: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    checked_out_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    user = relationship("User", foreign_keys=[user_id], back_populates="bookings")
    checker = relationship("User", foreign_keys=[checked_in_by])
    room = relationship("Room", back_populates="bookings")
    wallet_transactions = relationship("WalletTransaction", back_populates="booking")
    complaints = relationship("Complaint", back_populates="booking")
