"""Guard: the test suite must never open the developer's real database."""
from pathlib import Path

from app.config import settings
from app.core.database import engine, migration_engine
from tests.conftest import TEST_DB_FILE

REAL_DB = (Path(__file__).resolve().parents[1] / "pharmacyguard.db").resolve()


def test_app_engine_points_at_the_temporary_test_database():
    assert settings.DATABASE_URL.endswith(Path(TEST_DB_FILE).name)
    assert Path(engine.url.database).resolve() == Path(TEST_DB_FILE).resolve()
    assert Path(engine.url.database).resolve() != REAL_DB


def test_schema_admin_engine_also_points_at_the_temporary_test_database():
    assert migration_engine.dialect.name == "sqlite"
    assert Path(migration_engine.url.database).resolve() == Path(TEST_DB_FILE).resolve()