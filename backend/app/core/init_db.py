"""Database initialization, dialect-aware schema helpers, and ledger immutability triggers."""
import argparse
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.config import settings
from app.core.database import engine, migration_engine, Base, SessionLocal
from app.core.rls import ensure_row_level_security
# Import all models to ensure metadata registration
import app.models  # noqa: F401
from app.core.seed_data import seed_database, seed_system_roles
from app.core.bootstrap import bootstrap_chief_account, bootstrap_platform_owner


def _bool_default(is_postgres: bool, value: bool) -> str:
    if is_postgres:
        return "TRUE" if value else "FALSE"
    return "1" if value else "0"


def _ts_type(is_postgres: bool) -> str:
    return "TIMESTAMP WITH TIME ZONE" if is_postgres else "TIMESTAMP"


def _ensure_schema_columns(target_engine: Engine = engine) -> None:
    """Ensure newly introduced columns and tables exist idempotently across SQLite and PostgreSQL."""
    insp = inspect(target_engine)
    is_postgres = target_engine.dialect.name == "postgresql"
    bool_false = _bool_default(is_postgres, False)
    ts_col = _ts_type(is_postgres)

    if insp.has_table("community_consultations"):
        cons_cols = [c["name"] for c in insp.get_columns("community_consultations")]
        with target_engine.begin() as conn:
            if "patient_id" not in cons_cols:
                conn.execute(text("ALTER TABLE community_consultations ADD COLUMN patient_id VARCHAR(36)"))
            if "patient_name" not in cons_cols:
                conn.execute(text("ALTER TABLE community_consultations ADD COLUMN patient_name VARCHAR(150)"))
            if "medical_history_json" not in cons_cols:
                conn.execute(text("ALTER TABLE community_consultations ADD COLUMN medical_history_json TEXT DEFAULT '[]'"))
            if "diagnostic_tests_json" not in cons_cols:
                conn.execute(text("ALTER TABLE community_consultations ADD COLUMN diagnostic_tests_json TEXT DEFAULT '[]'"))

    if insp.has_table("community_findings"):
        existing_cols = [c["name"] for c in insp.get_columns("community_findings")]
        if "epistemic_status" not in existing_cols:
            with target_engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE community_findings ADD COLUMN epistemic_status VARCHAR(30) DEFAULT 'CONFIRMED_OBJECTIVE' NOT NULL")
                )

    if insp.has_table("community_prescription_scans"):
        scan_cols = [c["name"] for c in insp.get_columns("community_prescription_scans")]
        with target_engine.begin() as conn:
            if "patient_name" not in scan_cols:
                conn.execute(text("ALTER TABLE community_prescription_scans ADD COLUMN patient_name VARCHAR(100)"))
            if "patient_age" not in scan_cols:
                conn.execute(text("ALTER TABLE community_prescription_scans ADD COLUMN patient_age VARCHAR(50)"))
            if "prescription_date" not in scan_cols:
                conn.execute(text("ALTER TABLE community_prescription_scans ADD COLUMN prescription_date VARCHAR(50)"))

    if insp.has_table("community_prescription_scan_items"):
        item_cols = [c["name"] for c in insp.get_columns("community_prescription_scan_items")]
        with target_engine.begin() as conn:
            for bool_col in [
                "is_drug_name_confirmed",
                "is_strength_confirmed",
                "is_dosage_form_confirmed",
                "is_dose_confirmed",
                "is_route_confirmed",
                "is_frequency_confirmed",
                "is_duration_confirmed",
            ]:
                if bool_col not in item_cols:
                    conn.execute(
                        text(f"ALTER TABLE community_prescription_scan_items ADD COLUMN {bool_col} BOOLEAN DEFAULT {bool_false} NOT NULL")
                    )
            if "confirmed_by" not in item_cols:
                conn.execute(text("ALTER TABLE community_prescription_scan_items ADD COLUMN confirmed_by VARCHAR(100)"))
            if "confirmed_at" not in item_cols:
                conn.execute(text(f"ALTER TABLE community_prescription_scan_items ADD COLUMN confirmed_at {ts_col}"))

    if insp.has_table("dispensing_transactions"):
        transaction_cols = [c["name"] for c in insp.get_columns("dispensing_transactions")]
        if "prescription_scan_id" in transaction_cols:
            with target_engine.begin() as conn:
                conn.execute(text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_dispensing_transactions_scan_id "
                    "ON dispensing_transactions (prescription_scan_id) "
                    "WHERE prescription_scan_id IS NOT NULL"
                ))

    if insp.has_table("users"):
        user_cols = [c["name"] for c in insp.get_columns("users")]
        with target_engine.begin() as conn:
            if "phone_number" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN phone_number VARCHAR(30)"))
            if "professional_pin" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN professional_pin VARCHAR(50)"))
            if "qualification" not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN qualification VARCHAR(100)"))
            if "last_login_at" not in user_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN last_login_at {ts_col}"))
            if "is_platform_owner" not in user_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN is_platform_owner BOOLEAN DEFAULT {bool_false} NOT NULL"))
            if "must_change_password" not in user_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT {bool_false} NOT NULL"))
            if "is_demo" not in user_cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN is_demo BOOLEAN DEFAULT {bool_false} NOT NULL"))

    if insp.has_table("pharmacy_profile"):
        profile_cols = [c["name"] for c in insp.get_columns("pharmacy_profile")]
        if "customer_return_policy" not in profile_cols:
            with target_engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE pharmacy_profile ADD COLUMN customer_return_policy VARCHAR(30) DEFAULT 'QUARANTINE' NOT NULL")
                )

    for demo_table in [
        "pharmacy_profile",
        "patients",
        "inventory_suppliers",
        "inventory_medicines",
        "inventory_batches",
    ]:
        if insp.has_table(demo_table):
            cols = [c["name"] for c in insp.get_columns(demo_table)]
            if "is_demo" not in cols:
                with target_engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {demo_table} ADD COLUMN is_demo BOOLEAN DEFAULT {bool_false} NOT NULL"))

    if insp.has_table("patient_medication_records"):
        med_cols = [c["name"] for c in insp.get_columns("patient_medication_records")]
        with target_engine.begin() as conn:
            if "notes" not in med_cols:
                conn.execute(text("ALTER TABLE patient_medication_records ADD COLUMN notes VARCHAR(255)"))
            if "created_at" not in med_cols:
                conn.execute(text(f"ALTER TABLE patient_medication_records ADD COLUMN created_at {ts_col}"))
            if "epistemic_status" not in med_cols:
                conn.execute(text("ALTER TABLE patient_medication_records ADD COLUMN epistemic_status VARCHAR(30) DEFAULT 'REPORTED_UNVERIFIED'"))
            if "last_confirmed_at" not in med_cols:
                conn.execute(text(f"ALTER TABLE patient_medication_records ADD COLUMN last_confirmed_at {ts_col}"))
            if "recorded_by_name" not in med_cols:
                conn.execute(text("ALTER TABLE patient_medication_records ADD COLUMN recorded_by_name VARCHAR(100)"))

    # Normalize any legacy non-canonical epistemic states in patient facts/meds to REPORTED_UNVERIFIED
    legacy_states = ("'SUSPECTED_PATIENT_REPORTED'", "'PRESUMED_CLINICAL_SIGN'", "'HISTORICAL_UNVERIFIED'")
    in_clause = ", ".join(legacy_states)
    with target_engine.begin() as conn:
        if insp.has_table("patient_clinical_facts"):
            conn.execute(
                text(
                    f"UPDATE patient_clinical_facts SET epistemic_status = 'REPORTED_UNVERIFIED' "
                    f"WHERE epistemic_status IN ({in_clause})"
                )
            )
        if insp.has_table("patient_medication_records"):
            conn.execute(
                text(
                    f"UPDATE patient_medication_records SET epistemic_status = 'REPORTED_UNVERIFIED' "
                    f"WHERE epistemic_status IN ({in_clause})"
                )
            )

    from app.models.revoked_token import RevokedToken
    from app.models.pharmacy_profile import PharmacyProfile
    from app.models.patient_registry import Patient, PatientClinicalFact, PatientMedicationRecord
    from app.models.multi_batch_inventory import InventorySupplier, InventoryMedicine, InventoryBatch, InventoryMovement
    from app.models.dispensing import DispensingTransaction, DispensingItem
    from app.models.sequence import SequenceCounter

    for model_cls in [
        RevokedToken,
        PharmacyProfile,
        Patient,
        PatientClinicalFact,
        PatientMedicationRecord,
        InventorySupplier,
        InventoryMedicine,
        InventoryBatch,
        InventoryMovement,
        DispensingTransaction,
        DispensingItem,
        SequenceCounter,
    ]:
        if not insp.has_table(model_cls.__tablename__):
            model_cls.__table__.create(bind=target_engine, checkfirst=True)
    _ensure_tenant_schema(target_engine)


# Tables whose rows are protected by immutability triggers; the triggers are dropped only
# for the one-off backfill below and are recreated by _ensure_ledger_immutability_triggers.
_TRIGGER_GUARDED = {
    "audit_events": ("trg_audit_events_no_update", "trg_audit_events_no_delete"),
    "inventory_movements": ("trg_inventory_movements_no_update", "trg_inventory_movements_no_delete"),
}


def _ensure_tenant_schema(target_engine: Engine = engine) -> None:
    """
    Upgrade a single-pharmacy database to the multi-pharmacy layout.

    Adds pharmacy_id to every tenant table and assigns all existing rows to the
    installation's existing pharmacy (the first pharmacy_profile row, created if absent).
    Idempotent: does nothing once every tenant table has the column.
    NOTE: databases created before multi-tenancy keep their old global UNIQUE constraints
    (for example on prescription_number). New databases get per-pharmacy constraints.
    """
    from sqlalchemy.orm import Session as OrmSession
    from app.core.tenancy import tenant_table_names, unscoped
    from app.models.pharmacy_profile import PharmacyProfile
    from app.models.sequence import SequenceCounter

    insp = inspect(target_engine)
    if not insp.has_table("pharmacy_profile"):
        return

    # Counters are re-derived from existing rows, so the legacy table can simply be rebuilt.
    if insp.has_table("id_sequences"):
        seq_cols = [c["name"] for c in insp.get_columns("id_sequences")]
        if "pharmacy_id" not in seq_cols:
            with target_engine.begin() as conn:
                conn.execute(text("DROP TABLE id_sequences"))
            SequenceCounter.__table__.create(bind=target_engine, checkfirst=True)

    pending = [
        table
        for table in tenant_table_names()
        if insp.has_table(table) and "pharmacy_id" not in [c["name"] for c in insp.get_columns(table)]
    ]
    if not pending:
        return

    with OrmSession(target_engine) as session, unscoped(session):
        default = session.query(PharmacyProfile).order_by(PharmacyProfile.created_at).first()
        if default is None:
            default = PharmacyProfile(
                name="Default Pharmacy",
                license_number="PENDING",
                superintendent_pharmacist_name="PENDING",
                superintendent_pharmacist_pin="PENDING",
                address="PENDING",
                locality="PENDING",
                phone="PENDING",
                email="pending@example.invalid",
            )
            session.add(default)
            session.commit()
        default_id = default.id

    is_postgres = target_engine.dialect.name == "postgresql"
    with target_engine.begin() as conn:
        for table in pending:
            conn.execute(
                text(f"ALTER TABLE {table} ADD COLUMN pharmacy_id VARCHAR(36) REFERENCES pharmacy_profile(id)")
            )
            for trigger in _TRIGGER_GUARDED.get(table, ()):
                suffix = f" ON {table}" if is_postgres else ""
                conn.execute(text(f"DROP TRIGGER IF EXISTS {trigger}{suffix}"))
            conn.execute(
                text(f"UPDATE {table} SET pharmacy_id = :pid WHERE pharmacy_id IS NULL"),
                {"pid": default_id},
            )
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_pharmacy_id ON {table} (pharmacy_id)"))


def _ensure_ledger_immutability_triggers(target_engine: Engine = engine) -> None:
    """
    Create database-level triggers enforcing append-only immutability on inventory_movements
    and audit_events so direct SQL updates/deletes outside the ORM are rejected by the DB engine.
    """
    insp = inspect(target_engine)
    dialect = target_engine.dialect.name

    with target_engine.begin() as conn:
        if dialect == "sqlite":
            if insp.has_table("inventory_movements"):
                conn.execute(text("""
                    CREATE TRIGGER IF NOT EXISTS trg_inventory_movements_no_update
                    BEFORE UPDATE ON inventory_movements
                    BEGIN
                        SELECT RAISE(ABORT, 'Inventory stock movements are immutable and cannot be updated');
                    END;
                """))
                conn.execute(text("""
                    CREATE TRIGGER IF NOT EXISTS trg_inventory_movements_no_delete
                    BEFORE DELETE ON inventory_movements
                    BEGIN
                        SELECT RAISE(ABORT, 'Inventory stock movements are immutable and cannot be deleted');
                    END;
                """))
            if insp.has_table("audit_events"):
                conn.execute(text("""
                    CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
                    BEFORE UPDATE ON audit_events
                    BEGIN
                        SELECT RAISE(ABORT, 'Audit events are immutable and cannot be updated');
                    END;
                """))
                conn.execute(text("""
                    CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
                    BEFORE DELETE ON audit_events
                    BEGIN
                        SELECT RAISE(ABORT, 'Audit events are immutable and cannot be deleted');
                    END;
                """))
        elif dialect == "postgresql":
            if insp.has_table("inventory_movements"):
                conn.execute(text("""
                    CREATE OR REPLACE FUNCTION prevent_inventory_movement_mutation()
                    RETURNS TRIGGER AS $$
                    BEGIN
                        RAISE EXCEPTION 'Inventory stock movements are immutable and cannot be updated or deleted';
                    END;
                    $$ LANGUAGE plpgsql;
                """))
                conn.execute(text("DROP TRIGGER IF EXISTS trg_inventory_movements_no_update ON inventory_movements;"))
                conn.execute(text("""
                    CREATE TRIGGER trg_inventory_movements_no_update
                    BEFORE UPDATE ON inventory_movements
                    FOR EACH ROW EXECUTE FUNCTION prevent_inventory_movement_mutation();
                """))
                conn.execute(text("DROP TRIGGER IF EXISTS trg_inventory_movements_no_delete ON inventory_movements;"))
                conn.execute(text("""
                    CREATE TRIGGER trg_inventory_movements_no_delete
                    BEFORE DELETE ON inventory_movements
                    FOR EACH ROW EXECUTE FUNCTION prevent_inventory_movement_mutation();
                """))
            if insp.has_table("audit_events"):
                conn.execute(text("""
                    CREATE OR REPLACE FUNCTION prevent_audit_event_mutation()
                    RETURNS TRIGGER AS $$
                    BEGIN
                        RAISE EXCEPTION 'Audit events are immutable and cannot be updated or deleted';
                    END;
                    $$ LANGUAGE plpgsql;
                """))
                conn.execute(text("DROP TRIGGER IF EXISTS trg_audit_events_no_update ON audit_events;"))
                conn.execute(text("""
                    CREATE TRIGGER trg_audit_events_no_update
                    BEFORE UPDATE ON audit_events
                    FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();
                """))
                conn.execute(text("DROP TRIGGER IF EXISTS trg_audit_events_no_delete ON audit_events;"))
                conn.execute(text("""
                    CREATE TRIGGER trg_audit_events_no_delete
                    BEFORE DELETE ON audit_events
                    FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();
                """))


def _prepare_schema() -> None:
    """Create/upgrade tables, triggers and RLS policies using the owner connection."""
    Base.metadata.create_all(bind=migration_engine)
    _ensure_schema_columns(migration_engine)
    _ensure_ledger_immutability_triggers(migration_engine)
    if migration_engine.dialect.name == "postgresql":
        if not ensure_row_level_security(migration_engine, settings.DATABASE_APP_ROLE):
            raise RuntimeError(
                f"Row Level Security could not be installed: database role "
                f"{settings.DATABASE_APP_ROLE!r} does not exist. Refusing to start without it."
            )


def ensure_runtime_schema() -> None:
    """Verify schema columns, DB triggers, and system roles on application startup without seeding demo data."""
    _prepare_schema()
    db = SessionLocal()
    try:
        seed_system_roles(db)
        bootstrap_chief_account(db)
        bootstrap_platform_owner(db)
    finally:
        db.close()


def init_database(seed_demo: bool | None = None) -> dict[str, int]:
    """
    Create all tables, apply schema checks & DB triggers, seed system roles,
    and optionally seed synthetic demonstration data when allowed by environment/flag.
    """
    print("Creating database tables and enforcing constraints...")
    _prepare_schema()

    should_seed = seed_demo if seed_demo is not None else settings.should_seed_demo_data()
    db = SessionLocal()
    try:
        roles_added = seed_system_roles(db)
        bootstrap_chief_account(db)
        bootstrap_platform_owner(db)
        if should_seed:
            print("Seeding controlled demonstration dataset (is_demo=True)...")
            stats = seed_database(db)
            print(f"Database initialization complete (with demo data): {stats}")
            return stats
        print(f"Operational database initialized (demo seeding skipped). Roles added: {roles_added}")
        return {"roles": roles_added, "demo_seeded": 0}
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize PharmacyGuard database.")
    parser.add_argument(
        "--seed-demo",
        action="store_true",
        help="Explicitly seed demonstration records (disabled by default in production).",
    )
    parser.add_argument(
        "--no-demo",
        action="store_true",
        help="Initialize operational schema and roles only, skipping all demo data.",
    )
    args = parser.parse_args()
    demo_flag = True if args.seed_demo else (False if args.no_demo else None)
    init_database(seed_demo=demo_flag)
