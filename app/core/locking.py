"""Cross-dialect row locking helper (PostgreSQL uses FOR UPDATE; SQLite uses per-key mutex)."""
from contextlib import contextmanager
import threading

from sqlalchemy.orm import Session


_registry_guard = threading.Lock()
_locks: dict[tuple[str, int], threading.Lock] = {}


def _is_sqlite_session(db: Session) -> bool:
    try:
        bind = db.get_bind()
        return bind is not None and bind.dialect.name == "sqlite"
    except Exception:
        return False


@contextmanager
def resource_lock(db: Session, namespace: str, resource_id: int):
    """Serialize critical sections per (namespace, resource_id) on SQLite; no-op on PostgreSQL."""
    if not _is_sqlite_session(db):
        yield
        return

    key = (namespace, int(resource_id))
    with _registry_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _locks[key] = lock

    with lock:
        # Refresh SQLite WAL read snapshot if transaction started with a prior SELECT
        if db.in_transaction() and not (db.new or db.dirty or db.deleted):
            db.rollback()
        yield
