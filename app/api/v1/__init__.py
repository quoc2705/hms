from fastapi import APIRouter

from app.api.v1 import (
    amenities,
    auth,
    bookings,
    bookings_admin,
    complaints,
    room_types,
    rooms,
    rooms_admin,
    shifts,
    staff_bookings,
    statistics,
    users,
    users_admin,
    wallet,
    wallet_admin,
)

api_v1_router = APIRouter(prefix="/api/v1")

api_v1_router.include_router(auth.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(users_admin.router)
api_v1_router.include_router(wallet.router)
api_v1_router.include_router(wallet_admin.router)
api_v1_router.include_router(room_types.router)
api_v1_router.include_router(amenities.router)
api_v1_router.include_router(rooms.router)
api_v1_router.include_router(rooms_admin.router)
api_v1_router.include_router(bookings.router)
api_v1_router.include_router(bookings_admin.router)
api_v1_router.include_router(shifts.router)
api_v1_router.include_router(staff_bookings.router)
api_v1_router.include_router(complaints.router)
api_v1_router.include_router(statistics.router)
