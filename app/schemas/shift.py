from datetime import date, datetime
from typing import Literal
from app.schemas.common import CamelModel, MetaSchema

from pydantic import Field


ShiftType = Literal["MORNING", "AFTERNOON", "NIGHT"]

class ShiftAssignRequest(CamelModel):
    room_id: int | None = Field(default=None, gt=0)
    staff_id: int = Field(..., gt=0)
    work_date: date
    shift_type: ShiftType

class ShiftAssignmentResponse(CamelModel):
    id: int
    room_id: int | None = None
    room_number: str | None = None
    staff_id: int
    staff_full_name: str | None = None
    staff_avatar_url: str | None = None
    duty_role: str
    work_date: date
    shift_type: str
    created_at: datetime | None = None

class ShiftAssignmentListResponse(CamelModel):
    data: list[ShiftAssignmentResponse]
    meta: MetaSchema
