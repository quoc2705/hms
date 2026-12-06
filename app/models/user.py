from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.types import BigIntPK


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('USER', 'STAFF', 'ADMIN')", name="ck_users_role"),
        CheckConstraint("status IN ('ACTIVE', 'LOCKED')", name="ck_users_status"),
        CheckConstraint("wallet_balance >= 0", name="ck_users_wallet_balance_nonneg"),
        CheckConstraint("member_tier IN ('STANDARD', 'SILVER', 'VIP')", name="ck_users_member_tier"),
        CheckConstraint("completed_stays_count >= 0", name="ck_users_completed_stays_nonneg"),
        CheckConstraint("tier_stays_counter >= 0", name="ck_users_tier_stays_nonneg"),
        CheckConstraint("vip_reward_count >= 0", name="ck_users_vip_reward_nonneg"),
        Index(
            "uq_users_cccd_hash_not_null",
            "cccd_hash",
            unique=True,
            sqlite_where=text("cccd_hash IS NOT NULL"),
            postgresql_where=text("cccd_hash IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(150), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    cccd_encrypted: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cccd_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    role: Mapped[str] = mapped_column(String(20), nullable=False, default="USER")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    wallet_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    member_tier: Mapped[str] = mapped_column(String(20), nullable=False, default="STANDARD")
    completed_stays_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tier_stays_counter: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    vip_reward_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    wallet_transactions = relationship(
        "WalletTransaction",
        foreign_keys="WalletTransaction.user_id",
        back_populates="user",
    )
    bookings = relationship(
        "Booking",
        foreign_keys="Booking.user_id",
        back_populates="user",
    )
    shift_assignments = relationship("ShiftAssignment", back_populates="staff")
    complaints_against = relationship(
        "Complaint",
        foreign_keys="Complaint.target_staff_id",
        back_populates="target_staff",
    )
