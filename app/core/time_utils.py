from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings


def get_local_tz():
    try:
        return ZoneInfo(settings.TIMEZONE)
    except ZoneInfoNotFoundError:
        return timezone(timedelta(hours=7))


def now_local() -> datetime:
    """Return current timezone-aware datetime in Asia/Ho_Chi_Minh."""
    return datetime.now(get_local_tz())


def today_local() -> date:
    """Return current calendar date in Asia/Ho_Chi_Minh."""
    return now_local().date()


def ensure_aware(dt: datetime) -> datetime:
    """Ensure datetime is timezone-aware (needed when SQLite returns naive datetimes)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=get_local_tz())
    return dt.astimezone(get_local_tz())
