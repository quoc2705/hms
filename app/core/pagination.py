import math
from fastapi import Query


class PaginationParams:
    def __init__(
        self,
        page: int = Query(default=1, ge=1, description="Số trang (bắt đầu từ 1)"),
        size: int = Query(default=20, ge=1, le=100, description="Số bản ghi mỗi trang (tối đa 100)"),
    ):
        self.page = page
        self.size = size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size


def build_meta(page: int, size: int, total: int) -> dict:
    total_pages = math.ceil(total / size) if total > 0 else 0
    return {
        "page": page,
        "size": size,
        "total": total,
        "totalPages": total_pages,
    }


def parse_sort(sort: str | None, allowed_fields: dict, default_col):
    """Parse sort=<field>,<asc|desc> safely against an allowlist of SQLAlchemy columns."""
    if not sort:
        return default_col
    parts = [p.strip() for p in sort.split(",")]
    field = parts[0]
    direction = parts[1].lower() if len(parts) > 1 else "asc"
    col = allowed_fields.get(field)
    if col is None:
        return default_col
    return col.desc() if direction == "desc" else col.asc()
