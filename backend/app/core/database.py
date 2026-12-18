import sqlite3
from contextlib import contextmanager
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from app.config import settings


def _resolve_database_url(database_url: str | URL) -> URL:
    """Anchor relative SQLite files to the backend directory, not the launch directory."""
    url = make_url(database_url) if isinstance(database_url, str) else database_url
    database = url.database
    if (
        url.get_backend_name() != "sqlite"
        or not database
        or database in {":memory:", "file::memory:"}
        or database.startswith("file:")
    ):
        return url

    database_path = Path(database)
    if not database_path.is_absolute():
        backend_dir = Path(__file__).resolve().parents[2]
        url = url.set(database=str((backend_dir / database_path).resolve()))
    return url


# SQLite connection args for multi-threaded access
database_url = _resolve_database_url(settings.DATABASE_URL)


def _make_engine(url: URL) -> Engine:
    if url.get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"check_same_thread": False}, echo=False)
    # pool_pre_ping drops connections the Supabase pooler has closed while idle.
    return create_engine(url, pool_pre_ping=True, pool_recycle=1800, echo=False)


engine = _make_engine(database_url)

# Schema and RLS administration run on the owner connection when one is configured.
_migration_url = (
    _resolve_database_url(settings.MIGRATION_DATABASE_URL) if settings.MIGRATION_DATABASE_URL else None
)
migration_engine = _make_engine(_migration_url) if _migration_url is not None else engine

# Enforce SQLite foreign key constraints and WAL mode only when using SQLite
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency for yielding database sessions."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def get_db_context():
    """Context manager for standalone scripts, migrations, and test setups."""
    db: Session = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
