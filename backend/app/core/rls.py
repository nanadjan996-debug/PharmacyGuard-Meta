"""
PostgreSQL Row Level Security: the database-side copy of the pharmacy boundary.

The application connects as a restricted role (settings.DATABASE_APP_ROLE). That role is
not the table owner and does not have BYPASSRLS, so every row it reads or writes must
pass these policies:

* Tenant tables: visible and writable only when ``pharmacy_id`` equals the transaction's
  ``app.pharmacy_id`` setting, or when the transaction is explicitly marked unscoped
  (``app.unscoped = 'on'``; used only by login, token checks and provisioning, mirroring
  ``tenancy.unscoped()``). The settings are transaction-local and set by
  ``tenancy.sync_db_context``.
* ``pharmacy_profile``: the same rule applied to its ``id``.
* Shared reference tables: readable and writable by the application role.

RLS is also enabled on every table with no policy for Supabase's ``anon`` and
``authenticated`` roles, and their privileges are revoked, so the Supabase Data API
cannot read any of this data with the public anon key.
"""
import logging
import re

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.tenancy import PG_PHARMACY_SETTING, PG_UNSCOPED_SETTING, _tenant_classes

logger = logging.getLogger(__name__)

TENANT_POLICY = "pg_tenant_isolation"
SHARED_POLICY = "pg_app_shared_access"
SUPABASE_PUBLIC_ROLES = ("anon", "authenticated")
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


def _ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return name


def tenant_predicate(column: str) -> str:
    return (
        f"(current_setting('{PG_UNSCOPED_SETTING}', true) = 'on' "
        f"OR {_ident(column)} = NULLIF(current_setting('{PG_PHARMACY_SETTING}', true), ''))"
    )


def ensure_row_level_security(target_engine: Engine, app_role: str) -> bool:
    """Enable RLS and (re)create policies on every application table. Idempotent."""
    from app.core.database import Base

    if target_engine.dialect.name != "postgresql":
        return False
    role = _ident(app_role)
    tenant_specs = {cls.__tablename__: col for cls, (col, _optional) in _tenant_classes().items()}

    with target_engine.begin() as conn:
        role_exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
        if not role_exists:
            logger.warning("Application role %r does not exist; RLS policies not installed.", role)
            return False
        public_roles = [
            r
            for r in SUPABASE_PUBLIC_ROLES
            if conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": r}).first()
        ]

        conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {role}"))
        for table in sorted(Base.metadata.tables):
            t = _ident(table)
            exists = conn.execute(text("SELECT to_regclass(:t)"), {"t": f"public.{t}"}).scalar()
            if exists is None:
                continue
            conn.execute(text(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY"))
            conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO {role}"))
            for public_role in public_roles:
                conn.execute(text(f"REVOKE ALL ON {t} FROM {public_role}"))
            conn.execute(text(f"DROP POLICY IF EXISTS {TENANT_POLICY} ON {t}"))
            conn.execute(text(f"DROP POLICY IF EXISTS {SHARED_POLICY} ON {t}"))
            if table in tenant_specs:
                predicate = tenant_predicate(tenant_specs[table])
                conn.execute(
                    text(
                        f"CREATE POLICY {TENANT_POLICY} ON {t} AS PERMISSIVE FOR ALL TO {role} "
                        f"USING {predicate} WITH CHECK {predicate}"
                    )
                )
            else:
                conn.execute(
                    text(
                        f"CREATE POLICY {SHARED_POLICY} ON {t} AS PERMISSIVE FOR ALL TO {role} "
                        "USING (true) WITH CHECK (true)"
                    )
                )
        conn.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}"))
    return True


def rls_status(target_engine: Engine) -> list[tuple[str, bool, int]]:
    """(table, rls enabled, policy count) for every application table."""
    from app.core.database import Base

    with target_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, "
                "(SELECT count(*) FROM pg_policies p WHERE p.schemaname='public' AND p.tablename=c.relname) "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relkind='r'"
            )
        ).all()
    wanted = set(Base.metadata.tables)
    return sorted((r[0], bool(r[1]), int(r[2])) for r in rows if r[0] in wanted)
