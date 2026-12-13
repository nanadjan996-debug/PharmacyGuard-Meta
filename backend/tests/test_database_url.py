from pathlib import Path

from app.core.database import _resolve_database_url


def test_relative_sqlite_url_is_anchored_to_backend_directory():
    resolved = _resolve_database_url("sqlite:///./pharmacyguard.db")
    expected = (Path(__file__).resolve().parents[1] / "pharmacyguard.db").resolve()
    assert Path(resolved.database) == expected


def test_memory_and_non_sqlite_database_urls_are_unchanged():
    memory_url = _resolve_database_url("sqlite:///:memory:")
    postgres_url = _resolve_database_url("postgresql://user:pass@localhost/pharmacyguard")
    assert memory_url.database == ":memory:"
    assert postgres_url.database == "pharmacyguard"
