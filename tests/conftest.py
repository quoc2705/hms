from decimal import Decimal
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, encrypt_cccd, hash_cccd, hash_password
from app.main import app
from app.models import User


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def make_user(
    db,
    *,
    email: str,
    role: str = "USER",
    status: str = "ACTIVE",
    tier: str = "STANDARD",
    wallet: str = "0.00",
    cccd: str | None = "079200000001",
    phone: str | None = "0901234567",
    full_name: str = "Test User",
    password: str = "Secret@123",
) -> User:
    u = User(
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        phone=phone,
        cccd_encrypted=encrypt_cccd(cccd) if cccd else None,
        cccd_hash=hash_cccd(cccd) if cccd else None,
        role=role,
        status=status,
        wallet_balance=Decimal(wallet),
        member_tier=tier,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}
