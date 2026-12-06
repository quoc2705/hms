"""Initial 9-table HMS schema with PostgreSQL btree_gist exclusion constraint

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    pk_type = sa.BigInteger() if is_pg else sa.Integer()
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_pg else sa.JSON()

    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    # 1. users
    op.create_table(
        "users",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("email", sa.String(150), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("cccd_encrypted", sa.String(255), nullable=True),
        sa.Column("cccd_hash", sa.String(64), nullable=True),
        sa.Column("avatar_url", sa.String(500), nullable=True),
        sa.Column("role", sa.String(20), nullable=False, server_default="USER"),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("wallet_balance", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("member_tier", sa.String(20), nullable=False, server_default="STANDARD"),
        sa.Column("completed_stays_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tier_stays_counter", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("vip_reward_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('USER', 'STAFF', 'ADMIN')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('ACTIVE', 'LOCKED')", name="ck_users_status"),
        sa.CheckConstraint("wallet_balance >= 0", name="ck_users_wallet_balance_nonneg"),
        sa.CheckConstraint("member_tier IN ('STANDARD', 'SILVER', 'VIP')", name="ck_users_member_tier"),
        sa.CheckConstraint("completed_stays_count >= 0", name="ck_users_completed_stays_nonneg"),
        sa.CheckConstraint("tier_stays_counter >= 0", name="ck_users_tier_stays_nonneg"),
        sa.CheckConstraint("vip_reward_count >= 0", name="ck_users_vip_reward_nonneg"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_phone", "users", ["phone"])
    op.create_index(
        "uq_users_cccd_hash_not_null",
        "users",
        ["cccd_hash"],
        unique=True,
        postgresql_where=sa.text("cccd_hash IS NOT NULL"),
        sqlite_where=sa.text("cccd_hash IS NOT NULL"),
    )

    # 2. room_types
    op.create_table(
        "room_types",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("base_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("max_guests", sa.SmallInteger(), nullable=False),
        sa.Column("area_sqm", sa.Numeric(6, 2), nullable=True),
        sa.Column("required_staff_count", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("base_price > 0", name="ck_room_types_base_price_pos"),
        sa.CheckConstraint("max_guests >= 1", name="ck_room_types_max_guests_pos"),
        sa.CheckConstraint("area_sqm IS NULL OR area_sqm > 0", name="ck_room_types_area_sqm_pos"),
        sa.CheckConstraint("required_staff_count IN (1, 2)", name="ck_room_types_required_staff_count"),
    )
    op.create_index("ix_room_types_name", "room_types", ["name"], unique=True)
    op.create_index("ix_room_types_base_price", "room_types", ["base_price"])

    # 3. amenities
    op.create_table(
        "amenities",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
        sa.Column("icon", sa.String(100), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_amenities_name", "amenities", ["name"], unique=True)

    # 4. rooms
    op.create_table(
        "rooms",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("room_number", sa.String(20), nullable=False, unique=True),
        sa.Column("floor", sa.SmallInteger(), nullable=False),
        sa.Column("room_type_id", pk_type, sa.ForeignKey("room_types.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="AVAILABLE"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("image_urls", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("floor >= 1", name="ck_rooms_floor_pos"),
        sa.CheckConstraint("status IN ('AVAILABLE', 'MAINTENANCE')", name="ck_rooms_status"),
    )
    op.create_index("ix_rooms_room_number", "rooms", ["room_number"], unique=True)
    op.create_index("ix_rooms_room_type_id", "rooms", ["room_type_id"])
    op.create_index("ix_rooms_status", "rooms", ["status"])

    # 5. room_amenities
    op.create_table(
        "room_amenities",
        sa.Column("room_id", pk_type, sa.ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("amenity_id", pk_type, sa.ForeignKey("amenities.id", ondelete="CASCADE"), primary_key=True),
    )

    # 6. shift_assignments
    op.create_table(
        "shift_assignments",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("room_id", pk_type, sa.ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("staff_id", pk_type, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("duty_role", sa.String(20), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("shift_type", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("duty_role IN ('RECEPTIONIST', 'ROOM_STAFF')", name="ck_shifts_duty_role"),
        sa.CheckConstraint("shift_type IN ('MORNING', 'AFTERNOON', 'NIGHT')", name="ck_shifts_shift_type"),
        sa.CheckConstraint(
            "(duty_role = 'RECEPTIONIST' AND room_id IS NULL) OR (duty_role = 'ROOM_STAFF' AND room_id IS NOT NULL)",
            name="ck_shifts_duty_room_sync",
        ),
    )
    op.create_index("ix_shifts_staff_id", "shift_assignments", ["staff_id"])
    op.create_index("ix_shifts_room_date_shift", "shift_assignments", ["room_id", "work_date", "shift_type"])
    if is_pg:
        op.execute(
            "ALTER TABLE shift_assignments ADD CONSTRAINT uq_shifts_room_staff_date_shift "
            "UNIQUE NULLS NOT DISTINCT (room_id, staff_id, work_date, shift_type)"
        )
    else:
        op.create_index(
            "uq_shifts_room_staff_date_shift",
            "shift_assignments",
            ["room_id", "staff_id", "work_date", "shift_type"],
            unique=True,
        )

    # 7. bookings
    booking_checks = [
        sa.CheckConstraint("user_id IS NOT NULL OR guest_name IS NOT NULL", name="ck_bookings_owner_present"),
        sa.CheckConstraint("check_out > check_in", name="ck_bookings_checkout_after_checkin"),
        sa.CheckConstraint("unit_price > 0", name="ck_bookings_unit_price_pos"),
        sa.CheckConstraint("final_price >= 0", name="ck_bookings_final_price_nonneg"),
        sa.CheckConstraint("paid_amount >= 0", name="ck_bookings_paid_amount_nonneg"),
        sa.CheckConstraint("payment_source IN ('WALLET', 'PAY_AT_HOTEL')", name="ck_bookings_payment_source"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'CONFIRMED', 'CANCELLED', 'CHECKED_IN', 'CHECKED_OUT', 'NO_SHOW')",
            name="ck_bookings_status",
        ),
        sa.CheckConstraint(
            "status <> 'REJECTED' OR reject_reason IS NOT NULL",
            name="ck_bookings_reject_reason_required",
        ),
    ]
    if is_pg:
        booking_checks.append(
            sa.CheckConstraint("check_out - check_in BETWEEN 1 AND 30", name="ck_bookings_nights_range")
        )

    op.create_table(
        "bookings",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("booking_code", sa.String(20), nullable=False, unique=True),
        sa.Column("user_id", pk_type, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("room_id", pk_type, sa.ForeignKey("rooms.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("guest_name", sa.String(100), nullable=True),
        sa.Column("guest_phone", sa.String(20), nullable=True),
        sa.Column("guest_cccd_encrypted", sa.String(255), nullable=True),
        sa.Column("guest_cccd_hash", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("check_in", sa.Date(), nullable=False),
        sa.Column("check_out", sa.Date(), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_percent", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("is_vip_reward_applied", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("final_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("payment_source", sa.String(20), nullable=False, server_default="PAY_AT_HOTEL"),
        sa.Column("paid_amount", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column("checked_in_by", pk_type, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("checked_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        *booking_checks,
    )
    op.create_index("ix_bookings_booking_code", "bookings", ["booking_code"], unique=True)
    op.create_index("ix_bookings_user_id", "bookings", ["user_id"])
    op.create_index("ix_bookings_guest_cccd_hash", "bookings", ["guest_cccd_hash"])
    op.create_index("ix_bookings_status", "bookings", ["status"])
    op.create_index("ix_bookings_checked_out_at", "bookings", ["checked_out_at"])
    op.create_index(
        "ix_bookings_room_status_dates",
        "bookings",
        ["room_id", "status", "check_in", "check_out"],
    )
    if is_pg:
        op.execute(
            "ALTER TABLE bookings ADD CONSTRAINT excl_bookings_no_overlap "
            "EXCLUDE USING gist ("
            "  room_id WITH =, "
            "  daterange(check_in, check_out, '[)') WITH &&"
            ") WHERE (status IN ('APPROVED', 'CONFIRMED', 'CHECKED_IN'))"
        )

    # 8. wallet_transactions
    op.create_table(
        "wallet_transactions",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("tx_code", sa.String(30), nullable=False, unique=True),
        sa.Column("user_id", pk_type, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("booking_id", pk_type, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("type", sa.String(25), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("approved_by", pk_type, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('DEPOSIT', 'BOOKING_PAYMENT', 'REFUND')", name="ck_wallet_tx_type"),
        sa.CheckConstraint("amount > 0", name="ck_wallet_tx_amount_pos"),
        sa.CheckConstraint("status IN ('PENDING', 'COMPLETED', 'REJECTED')", name="ck_wallet_tx_status"),
    )
    op.create_index("ix_wallet_tx_code", "wallet_transactions", ["tx_code"], unique=True)
    op.create_index("ix_wallet_tx_user_id", "wallet_transactions", ["user_id"])
    op.create_index("ix_wallet_tx_booking_id", "wallet_transactions", ["booking_id"])
    op.create_index("ix_wallet_tx_type", "wallet_transactions", ["type"])
    op.create_index("ix_wallet_tx_status", "wallet_transactions", ["status"])

    # 9. complaints
    op.create_table(
        "complaints",
        sa.Column("id", pk_type, primary_key=True, autoincrement=True),
        sa.Column("booking_id", pk_type, sa.ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_staff_id", pk_type, sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("admin_response", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("target_type IN ('ROOM', 'RECEPTIONIST', 'STAFF')", name="ck_complaints_target_type"),
        sa.CheckConstraint(
            "(target_type = 'ROOM' AND target_staff_id IS NULL) OR (target_type IN ('RECEPTIONIST', 'STAFF') AND target_staff_id IS NOT NULL)",
            name="ck_complaints_target_staff_sync",
        ),
        sa.CheckConstraint("status IN ('OPEN', 'IN_PROGRESS', 'RESOLVED', 'REJECTED')", name="ck_complaints_status"),
    )
    op.create_index("ix_complaints_booking_id", "complaints", ["booking_id"])
    op.create_index("ix_complaints_target_type", "complaints", ["target_type"])
    op.create_index("ix_complaints_target_staff_id", "complaints", ["target_staff_id"])
    op.create_index("ix_complaints_status", "complaints", ["status"])


def downgrade() -> None:
    op.drop_table("complaints")
    op.drop_table("wallet_transactions")
    op.drop_table("bookings")
    op.drop_table("shift_assignments")
    op.drop_table("room_amenities")
    op.drop_table("rooms")
    op.drop_table("amenities")
    op.drop_table("room_types")
    op.drop_table("users")
