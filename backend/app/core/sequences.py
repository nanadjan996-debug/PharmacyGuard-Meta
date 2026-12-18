"""Concurrency-safe database sequence generator compatible with SQLite (>=3.35) and PostgreSQL."""
from datetime import datetime, timezone
from sqlalchemy import text, desc
from sqlalchemy.orm import Session
from app.core.tenancy import require_pharmacy_id


def _get_existing_max_suffix(db: Session, model_cls, column_attr, prefix: str) -> int:
    """Inspect existing table rows to initialize sequence past any pre-existing records."""
    latest = (
        db.query(column_attr)
        .filter(column_attr.like(f"{prefix}%"))
        .order_by(desc(column_attr))
        .first()
    )
    if latest and latest[0]:
        try:
            return int(str(latest[0]).split("-")[-1])
        except (ValueError, IndexError):
            return 0
    return 0


def next_sequence_number(
    db: Session,
    prefix: str,
    model_cls=None,
    column_attr=None,
    padding: int = 4,
) -> str:
    """
    Atomically increment and return a unique formatted identifier (`{prefix}{val:0{padding}d}`).
    Uses single-statement UPSERT + RETURNING so concurrent transactions cannot collide.
    """
    pharmacy_id = require_pharmacy_id(db)
    existing_max = 0
    if model_cls is not None and column_attr is not None:
        existing_max = _get_existing_max_suffix(db, model_cls, column_attr, prefix)

    start_value = existing_max + 1
    now = datetime.now(timezone.utc)

    stmt = text(
        """
        INSERT INTO id_sequences (pharmacy_id, prefix, last_value, updated_at)
        VALUES (:pharmacy_id, :prefix, :start_value, :updated_at)
        ON CONFLICT (pharmacy_id, prefix)
        DO UPDATE SET
            last_value = CASE
                WHEN id_sequences.last_value < :existing_max THEN :existing_max + 1
                ELSE id_sequences.last_value + 1
            END,
            updated_at = :updated_at
        RETURNING last_value
        """
    )
    next_val = db.execute(
        stmt,
        {
            "pharmacy_id": pharmacy_id,
            "prefix": prefix,
            "start_value": start_value,
            "existing_max": existing_max,
            "updated_at": now,
        },
    ).scalar_one()

    return f"{prefix}{int(next_val):0{padding}d}"

