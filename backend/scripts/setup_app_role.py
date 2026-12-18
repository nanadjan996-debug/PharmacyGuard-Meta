"""
Create (or rotate the password of) the restricted PostgreSQL role the app runs as.

Run with the OWNER connection string in DATABASE_URL (for Supabase: the `postgres` user via
the Session pooler). The script:

1. creates role ``pharmacyguard_app`` (LOGIN, NOSUPERUSER, NOBYPASSRLS, no create rights),
   or rotates its password if it exists;
2. with ``--write-env``, updates backend/.env so that
   MIGRATION_DATABASE_URL = the owner URL (schema + RLS administration only)
   DATABASE_URL           = the restricted app-role URL (what the app runs as).

It never prints passwords or connection strings.

    python -m scripts.setup_app_role --write-env
"""
import argparse
import re
import secrets
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"
ROLE = "pharmacyguard_app"


def _read_env_url(key: str) -> str | None:
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        m = re.match(rf"^\s*{key}\s*=\s*(.+?)\s*$", line)
        if m:
            return m.group(1)
    return None


def _set_env(key: str, value: str) -> None:
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    out, done = [], False
    for line in lines:
        if re.match(rf"^\s*{key}\s*=", line):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-env", action="store_true", help="Update backend/.env with both URLs.")
    args = parser.parse_args()

    owner_raw = _read_env_url("MIGRATION_DATABASE_URL") or _read_env_url("DATABASE_URL")
    if not owner_raw:
        print("No DATABASE_URL found in backend/.env")
        return 1
    owner = make_url(owner_raw)
    if owner.get_backend_name() != "postgresql":
        print("DATABASE_URL is not PostgreSQL; nothing to do.")
        return 1
    if owner.username and owner.username.split(".")[0] == ROLE:
        print("DATABASE_URL already uses the app role; put the owner URL in MIGRATION_DATABASE_URL first.")
        return 1

    password = secrets.token_urlsafe(32)  # URL-safe: letters, digits, '-' and '_'
    engine = create_engine(owner, connect_args={"connect_timeout": 15}, hide_parameters=True)
    try:
        with engine.begin() as conn:
            exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}).first()
            if exists:
                # Supabase only lets superusers name SUPERUSER/NOSUPERUSER in ALTER ROLE, so a
                # rotation changes only the password; the attributes are verified below.
                template = "ALTER ROLE " + ROLE + " WITH LOGIN PASSWORD %L"
            else:
                template = (
                    "CREATE ROLE " + ROLE + " WITH LOGIN NOSUPERUSER NOBYPASSRLS "
                    "NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L"
                )
            stmt = conn.execute(
                text("SELECT format(CAST(:tpl AS text), CAST(:pw AS text))"), {"tpl": template, "pw": password}
            ).scalar_one()
            conn.exec_driver_sql(stmt)
            attrs = conn.execute(
                text("SELECT rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname = :r"), {"r": ROLE}
            ).one()
    except Exception as exc:  # never echo SQL: it contains the new password
        print(f"Role setup failed: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
        return 1
    if attrs[0] or attrs[1]:
        print(f"Refusing: {ROLE} is superuser={attrs[0]} bypassrls={attrs[1]}; RLS would not apply.")
        return 1    engine.dispose()
    print(f"Role {ROLE}: {'password rotated' if exists else 'created'}; "
          f"superuser={attrs[0]} bypassrls={attrs[1]} login={attrs[2]}")

    # Supabase's pooler identifies the project from the username suffix (role.projectref).
    suffix = owner.username.split(".", 1)[1] if owner.username and "." in owner.username else None
    app_user = f"{ROLE}.{suffix}" if suffix else ROLE
    app_url = owner.set(username=app_user, password=password)

    check = create_engine(app_url, connect_args={"connect_timeout": 15}, hide_parameters=True)
    with check.connect() as conn:
        who = conn.execute(text("SELECT current_user")).scalar_one()
    check.dispose()
    print(f"Login as app role verified (current_user={who}).")

    if args.write_env:
        _set_env("MIGRATION_DATABASE_URL", owner.render_as_string(hide_password=False))
        _set_env("DATABASE_URL", app_url.render_as_string(hide_password=False))
        print("backend/.env updated: DATABASE_URL -> app role, MIGRATION_DATABASE_URL -> owner.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
