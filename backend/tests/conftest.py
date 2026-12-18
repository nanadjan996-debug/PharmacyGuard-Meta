import os
import tempfile

# Must run before any app module is imported: the app builds its database engine at import
# time and the startup routine (run by TestClient) migrates whatever DATABASE_URL points at.
# A fresh file per test session also means data left by an interrupted run is never reused.
TEST_DB_FILE = os.path.join(tempfile.mkdtemp(prefix="pharmacyguard-tests-"), "test_pharmacyguard.db")
TEST_DATABASE_URL = f"sqlite:///{TEST_DB_FILE}"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# Schema administration must also stay on the throwaway database, never the real one in .env.
os.environ["MIGRATION_DATABASE_URL"] = TEST_DATABASE_URL
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.core.database import Base, get_db
from app.core.init_db import _ensure_ledger_immutability_triggers
from app.core.seed_data import DEMO_PHARMACY_ID, seed_database
from app.core.tenancy import PHARMACY_KEY, set_pharmacy
from app.main import app as fastapi_app
from app import models as _models  # noqa: F401


test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(test_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Create isolated test database and seed benchmark cases once per test session."""
    if os.path.exists(TEST_DB_FILE):
        try:
            os.remove(TEST_DB_FILE)
        except Exception:
            pass

    Base.metadata.create_all(bind=test_engine)
    _ensure_ledger_immutability_triggers(test_engine)
    with TestingSessionLocal() as session:
        seed_database(session)

    yield

    test_engine.dispose()
    if os.path.exists(TEST_DB_FILE):
        try:
            os.remove(TEST_DB_FILE)
        except Exception:
            pass


@pytest.fixture
def db_session():
    """Yield a database session bound to the isolated test database."""
    session = TestingSessionLocal()
    # Direct test access acts inside the demonstration pharmacy unless a test says otherwise.
    set_pharmacy(session, DEMO_PHARMACY_ID)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(db_session):
    """TestClient configured with dependency override pointing to isolated test DB."""
    def override_get_db():
        # Like production, every request starts with no pharmacy context; authentication sets it.
        db_session.info.pop(PHARMACY_KEY, None)
        try:
            yield db_session
        finally:
            set_pharmacy(db_session, DEMO_PHARMACY_ID)

    fastapi_app.dependency_overrides[get_db] = override_get_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()
