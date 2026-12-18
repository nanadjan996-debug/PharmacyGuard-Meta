"""
Verify PostgreSQL Row Level Security against the real database. Leaves no data behind:
every write happens inside a transaction that is rolled back.

Checks:
1. Every application table has RLS enabled and a policy; Supabase's anon/authenticated
   roles hold no privileges on them and cannot read them.
2. As the restricted app role, using RAW SQL (bypassing the app's ORM filters), a
   transaction scoped to pharmacy A cannot read, update, delete or insert pharmacy B's rows,
   and a transaction with no pharmacy context sees nothing.

    python -m scripts.verify_rls
"""
import os
import sys
import uuid

os.environ.pop("DATABASE_URL", None)  # always use backend/.env, never a stale shell variable

from sqlalchemy import create_engine, text  # noqa: E402

import app.models  # noqa: E402,F401
from app.config import settings  # noqa: E402
from app.core.rls import rls_status  # noqa: E402
from app.core.tenancy import PG_PHARMACY_SETTING, PG_UNSCOPED_SETTING, tenant_table_names  # noqa: E402

failures: list[str] = []


def check(ok: bool, label: str) -> None:
    print(("PASS " if ok else "FAIL ") + label)
    if not ok:
        failures.append(label)


def ctx(conn, pharmacy: str = "", unscoped: str = "off") -> None:
    conn.execute(
        text("SELECT set_config(:k1, :v1, true), set_config(:k2, :v2, true)"),
        {"k1": PG_PHARMACY_SETTING, "v1": pharmacy, "k2": PG_UNSCOPED_SETTING, "v2": unscoped},
    )


def expect_error(conn, sql: str, params: dict) -> bool:
    sp = conn.begin_nested()
    try:
        conn.execute(text(sql), params)
    except Exception:
        sp.rollback()
        return True
    sp.rollback()
    return False


def main() -> int:
    if not settings.MIGRATION_DATABASE_URL:
        print("MIGRATION_DATABASE_URL is not set")
        return 1
    owner = create_engine(settings.MIGRATION_DATABASE_URL, hide_parameters=True)
    app_engine = create_engine(settings.DATABASE_URL, hide_parameters=True)

    # ---- 1. structure
    status = rls_status(owner)
    check(len(status) >= 41, f"all application tables present ({len(status)})")
    check(all(enabled for _, enabled, _ in status), "RLS enabled on every application table")
    check(all(n >= 1 for _, _, n in status), "every application table has a policy")
    with owner.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :r"), {"r": settings.DATABASE_APP_ROLE}
        ).one()
        check(not role[0] and not role[1], "app role is not superuser and does not bypass RLS")
        grants = c.execute(text(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_schema='public' AND grantee IN ('anon','authenticated')"
        )).scalar_one()
        check(grants == 0, f"anon/authenticated have no table privileges (found {grants})")
        c.rollback()  # end the implicit transaction opened by the queries above
        trans = c.begin()
        try:
            c.execute(text("SET LOCAL ROLE anon"))
            check(expect_error(c, "SELECT count(*) FROM patients", {}), "Supabase anon role cannot read patients")
        finally:
            trans.rollback()

    # ---- 2. behaviour, as the app role, raw SQL only
    a, b = f"rls-a-{uuid.uuid4().hex[:8]}", f"rls-b-{uuid.uuid4().hex[:8]}"
    with app_engine.connect() as c:
        who = c.execute(text("SELECT current_user")).scalar_one()
        check(who == settings.DATABASE_APP_ROLE, f"runtime connection is the app role ({who})")
        c.rollback()  # end the implicit transaction opened by the queries above
        trans = c.begin()
        try:
            ctx(c, unscoped="on")  # provisioning, as the platform does
            for pid in (a, b):
                c.execute(text(
                    "INSERT INTO pharmacy_profile (id, name, license_number, superintendent_pharmacist_name, "
                    "superintendent_pharmacist_pin, address, locality, phone, email, is_active, "
                    "customer_return_policy, is_demo, created_at, updated_at) VALUES (:id, :id, 'L', 'S', 'P', "
                    "'A', 'L', '0', 'e@x', true, 'QUARANTINE', false, now(), now())"
                ), {"id": pid})
                c.execute(text(
                    "INSERT INTO patients (id, pharmacy_id, patient_identifier, first_name, last_name, gender, "
                    "is_active, is_demo, created_at, updated_at) VALUES (:id, :p, 'PT-RLS-1', :p, 'X', 'UNKNOWN', "
                    "true, false, now(), now())"
                ), {"id": str(uuid.uuid4()), "p": pid})

            ctx(c, pharmacy=a)
            visible = c.execute(text("SELECT pharmacy_id FROM patients WHERE first_name IN (:a, :b)"),
                                {"a": a, "b": b}).scalars().all()
            check(visible == [a], "raw SELECT as pharmacy A returns only A's patient")
            profiles = c.execute(text("SELECT id FROM pharmacy_profile WHERE id IN (:a, :b)"),
                                 {"a": a, "b": b}).scalars().all()
            check(profiles == [a], "pharmacy A sees only its own pharmacy record")
            n = c.execute(text("UPDATE patients SET first_name='HACKED' WHERE pharmacy_id=:b"), {"b": b}).rowcount
            check(n == 0, "pharmacy A cannot UPDATE pharmacy B's patient")
            n = c.execute(text("DELETE FROM patients WHERE pharmacy_id=:b"), {"b": b}).rowcount
            check(n == 0, "pharmacy A cannot DELETE pharmacy B's patient")
            check(expect_error(c,
                "INSERT INTO patients (id, pharmacy_id, patient_identifier, first_name, last_name, gender, "
                "is_active, is_demo, created_at, updated_at) VALUES (:id, :b, 'PT-RLS-2', 'x', 'x', 'UNKNOWN', "
                "true, false, now(), now())", {"id": str(uuid.uuid4()), "b": b}),
                "pharmacy A cannot INSERT a row owned by pharmacy B")
            check(expect_error(c, "UPDATE patients SET pharmacy_id=:b WHERE pharmacy_id=:a", {"a": a, "b": b}),
                  "pharmacy A cannot move its row to pharmacy B")

            ctx(c)  # no pharmacy, not unscoped
            n = c.execute(text("SELECT count(*) FROM patients WHERE first_name IN (:a, :b)"),
                          {"a": a, "b": b}).scalar_one()
            check(n == 0, "no pharmacy context: patients are invisible")
            empty = [t for t in tenant_table_names()
                     if c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0]
            check(len(empty) == len(tenant_table_names()),
                  f"no pharmacy context: all {len(tenant_table_names())} tenant tables read as empty")

            ctx(c, pharmacy=b)
            check(c.execute(text("SELECT count(*) FROM patients WHERE first_name=:b"), {"b": b}).scalar_one() == 1,
                  "pharmacy B still has its patient, unchanged")
        finally:
            trans.rollback()

    with app_engine.connect() as c:
        trans = c.begin()
        ctx(c, unscoped="on")
        left = c.execute(text("SELECT count(*) FROM pharmacy_profile WHERE id IN (:a, :b)"),
                         {"a": a, "b": b}).scalar_one()
        trans.rollback()
    check(left == 0, "verification left no data behind")

    # ---- 3. the application's own path: ORM session + automatic context sync
    from sqlalchemy.orm import Session

    from app.core.sequences import next_sequence_number
    from app.core.tenancy import pharmacy_scope, unscoped
    from app.models.patient_registry import Patient
    from app.models.pharmacy_profile import PharmacyProfile

    with app_engine.connect() as conn:
        trans = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint")
        try:
            with unscoped(session):
                for pid in (a, b):
                    session.add(PharmacyProfile(
                        id=pid, name=pid, license_number="L", superintendent_pharmacist_name="S",
                        superintendent_pharmacist_pin="P", address="A", locality="L", phone="0", email="e@x",
                    ))
                session.flush()
            for pid in (a, b):
                with pharmacy_scope(session, pid):
                    number = next_sequence_number(session, prefix="PT-RLS-", model_cls=Patient,
                                                  column_attr=Patient.patient_identifier)
                    session.add(Patient(first_name=pid, last_name="X", patient_identifier=number))
                    session.flush()
            with pharmacy_scope(session, a):
                names = sorted(p.first_name for p in session.query(Patient).filter(Patient.first_name.in_([a, b])))
                raw = session.execute(text("SELECT count(*) FROM patients WHERE first_name IN (:a, :b)"),
                                      {"a": a, "b": b}).scalar_one()
            check(names == [a], "ORM session scoped to A sees only A's patient")
            check(raw == 1, "raw SQL inside the app session is confined by RLS")
            with pharmacy_scope(session, b):
                nums = [p.patient_identifier for p in session.query(Patient).filter(Patient.first_name == b)]
            check(nums == ["PT-RLS-0001"], f"per-pharmacy numbering starts at 0001 for B ({nums})")
        finally:
            session.close()
            trans.rollback()

    owner.dispose()
    app_engine.dispose()
    print(f"\n{'ALL CHECKS PASSED' if not failures else f'{len(failures)} CHECK(S) FAILED'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
