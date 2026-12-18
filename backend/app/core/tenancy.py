"""
Multi-tenant isolation: every pharmacy's data is invisible to every other pharmacy.

How it works (defence in depth):

1. Tenant-owned tables carry ``pharmacy_id`` (see ``TenantMixin``).
2. The authenticated request sets ``session.info["pharmacy_id"]`` from the *server-side*
   user record (never from client input).
3. A global ``do_orm_execute`` hook appends ``pharmacy_id = <current>`` to every ORM
   SELECT / UPDATE / DELETE that touches a tenant table, including relationship loads.
   With no pharmacy context (and no explicit ``unscoped`` block) the query is refused.
4. A global ``before_flush`` hook stamps new rows with the current pharmacy and refuses
   writes that name a different pharmacy or try to move a row between pharmacies.
5. PostgreSQL Row Level Security (installed separately) repeats the same rule inside the
   database so a bug in layers 3-4 cannot leak rows.

Code that legitimately works across pharmacies (login, startup provisioning, platform
administration) must opt in explicitly with ``unscoped(session)``.
"""
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import ForeignKey, String, Table, event, inspect
from sqlalchemy.sql import visitors
from sqlalchemy.sql.selectable import Alias
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

PHARMACY_KEY = "pharmacy_id"
UNSCOPED_KEY = "tenant_unscoped"
PHARMACY_TABLE = "pharmacy_profile"


class TenantContextError(RuntimeError):
    """A tenant table was queried with no pharmacy context."""


class TenantViolation(RuntimeError):
    """A write tried to create or move data across pharmacies."""


class TenantMixin:
    """Adds a required ``pharmacy_id`` owner column to a model."""

    @declared_attr
    def pharmacy_id(cls) -> Mapped[str]:  # noqa: N805
        return mapped_column(
            String(36),
            ForeignKey(f"{PHARMACY_TABLE}.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )


def tenant_fk_column() -> Mapped[str | None]:
    """Optional owner column for tables that may also hold platform-level rows (users, audit)."""
    return mapped_column(
        String(36),
        ForeignKey(f"{PHARMACY_TABLE}.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )


# --------------------------------------------------------------------------- context


def set_pharmacy(session: Session, pharmacy_id: str | None) -> None:
    if pharmacy_id is None:
        session.info.pop(PHARMACY_KEY, None)
    else:
        session.info[PHARMACY_KEY] = pharmacy_id


def current_pharmacy_id(session: Session) -> str | None:
    return session.info.get(PHARMACY_KEY)


def require_pharmacy_id(session: Session) -> str:
    pid = current_pharmacy_id(session)
    if pid is None:
        raise TenantContextError("No pharmacy context is set for this database session.")
    return pid


@contextmanager
def unscoped(session: Session) -> Iterator[Session]:
    """Explicitly run cross-pharmacy work. Any current pharmacy context is suspended inside."""
    previous_pid = session.info.pop(PHARMACY_KEY, None)
    previous_flag = session.info.get(UNSCOPED_KEY, False)
    session.info[UNSCOPED_KEY] = True
    try:
        yield session
    finally:
        session.info[UNSCOPED_KEY] = previous_flag
        if previous_pid is not None:
            session.info[PHARMACY_KEY] = previous_pid


@contextmanager
def pharmacy_scope(session: Session, pharmacy_id: str) -> Iterator[Session]:
    """Temporarily act inside one pharmacy (used by seeding and tests)."""
    previous_pid = session.info.get(PHARMACY_KEY)
    previous_flag = session.info.get(UNSCOPED_KEY, False)
    session.info[PHARMACY_KEY] = pharmacy_id
    session.info[UNSCOPED_KEY] = False
    try:
        yield session
    finally:
        session.info[UNSCOPED_KEY] = previous_flag
        set_pharmacy(session, previous_pid)


# ------------------------------------------------------------------- model registry

_cache: tuple[int, dict[type, tuple[str, bool]]] | None = None


def _tenant_classes() -> dict[type, tuple[str, bool]]:
    """Map each tenant class to (owner column name, owner column optional)."""
    global _cache
    from app.core.database import Base
    from app.models.pharmacy_profile import PharmacyProfile

    mappers = list(Base.registry.mappers)
    if _cache is None or _cache[0] != len(mappers):
        result: dict[type, tuple[str, bool]] = {PharmacyProfile: ("id", False)}
        for mapper in mappers:
            cls = mapper.class_
            if cls is PharmacyProfile or "pharmacy_id" not in mapper.columns:
                continue
            result[cls] = ("pharmacy_id", bool(mapper.columns["pharmacy_id"].nullable))
        _cache = (len(mappers), result)
    return _cache[1]


def tenant_table_names() -> list[str]:
    """Names of every tenant-owned table (excluding the pharmacy record itself)."""
    return sorted(cls.__tablename__ for cls, (col, _) in _tenant_classes().items() if col == "pharmacy_id")

# ------------------------------------------------- database-side context (Row Level Security)

DB_CTX_KEY = "_tenant_db_ctx"
PG_PHARMACY_SETTING = "app.pharmacy_id"
PG_UNSCOPED_SETTING = "app.unscoped"


def _desired_db_ctx(session: Session) -> tuple[str, str]:
    pid = session.info.get(PHARMACY_KEY)
    if pid is not None:
        return pid, "off"
    return "", "on" if session.info.get(UNSCOPED_KEY) else "off"


def sync_db_context(session: Session) -> None:
    """
    Mirror the session's pharmacy context into PostgreSQL so Row Level Security policies
    enforce the same boundary inside the database. Settings are transaction-local
    (set_config(..., true)), so they can never carry over to another request that reuses
    the pooled connection. No-op on SQLite.
    """
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        return
    desired = _desired_db_ctx(session)
    if session.info.get(DB_CTX_KEY) == desired:
        return
    session.connection().exec_driver_sql(
        "SELECT set_config(%(k1)s, %(v1)s, true), set_config(%(k2)s, %(v2)s, true)",
        {"k1": PG_PHARMACY_SETTING, "v1": desired[0], "k2": PG_UNSCOPED_SETTING, "v2": desired[1]},
    )
    session.info[DB_CTX_KEY] = desired


@event.listens_for(Session, "after_begin")
def _reset_db_context_on_begin(session: Session, transaction, connection) -> None:
    # A new transaction starts with no transaction-local settings.
    session.info.pop(DB_CTX_KEY, None)


@event.listens_for(Session, "after_transaction_end")
def _forget_db_context(session: Session, transaction) -> None:
    if transaction.parent is None:
        session.info.pop(DB_CTX_KEY, None)

# ----------------------------------------------------------------------- read scope


def _tenant_tables() -> dict[str, tuple[str, bool]]:
    """Map tenant table name to (owner column name, optional)."""
    return {cls.__tablename__: spec for cls, spec in _tenant_classes().items()}


def _tenant_tables_in(statement, names) -> set[str]:
    found: set[str] = set()
    for element in visitors.iterate(statement):
        if isinstance(element, Table) and element.name in names:
            found.add(element.name)
    return found


def _owner_criterion(from_clause, tables, pid):
    """WHERE criterion for a tenant table (or an alias of one) appearing as a FROM element."""
    base = from_clause.element if isinstance(from_clause, Alias) else from_clause
    if not isinstance(base, Table) or base.name not in tables:
        return None
    return from_clause.c[tables[base.name][0]] == pid


def _confine_core(statement, tables, pid):
    """
    Add the owner criterion to every SELECT/UPDATE/DELETE that reads a tenant table directly,
    including subqueries, counts over select_from(), aliases and plain Core table selects.
    Complements with_loader_criteria, which does not reach entities that appear only in FROM.
    """

    def visit_select(select_stmt):
        for from_clause in select_stmt.get_final_froms():
            criterion = _owner_criterion(from_clause, tables, pid)
            if criterion is not None:
                select_stmt.where.non_generative(select_stmt, criterion)

    def visit_write(write_stmt):
        criterion = _owner_criterion(write_stmt.table, tables, pid)
        if criterion is not None:
            write_stmt.where.non_generative(write_stmt, criterion)

    # Loader options (e.g. tenant criteria carried into selectin/lazy loads) are not
    # clonable; set them aside during the traversal and re-attach them afterwards.
    options = getattr(statement, "_with_options", ())
    if options:
        statement = statement._generate()
        statement._with_options = ()
    confined = visitors.cloned_traverse(
        statement, {}, {"select": visit_select, "update": visit_write, "delete": visit_write}
    )
    if options:
        confined._with_options = options
    return confined


@event.listens_for(Session, "do_orm_execute")
def _scope_reads_and_bulk_writes(state) -> None:
    sync_db_context(state.session)
    if not (state.is_select or state.is_update or state.is_delete):
        return
    classes = _tenant_classes()
    tables = _tenant_tables()
    touched = _tenant_tables_in(state.statement, set(tables))
    if not touched and not any(m.class_ in classes for m in state.all_mappers):
        return
    info = state.session.info
    pid = info.get(PHARMACY_KEY)
    if pid is None:
        if info.get(UNSCOPED_KEY):
            return
        raise TenantContextError(
            f"Query on tenant table(s) [{', '.join(sorted(touched)) or 'unknown'}] without a pharmacy context. "
            "Authenticate the request or wrap the call in unscoped()."
        )
    statement = _confine_core(state.statement, tables, pid)
    for mapper in state.all_mappers:
        cls = mapper.class_
        if cls in classes:
            statement = statement.options(
                with_loader_criteria(cls, getattr(cls, classes[cls][0]) == pid, include_aliases=True)
            )
    state.statement = statement

# ---------------------------------------------------------------------- write guard


@event.listens_for(Session, "before_flush")
def _guard_writes(session: Session, flush_context, instances) -> None:
    sync_db_context(session)
    tenants = _tenant_classes()
    pid = session.info.get(PHARMACY_KEY)
    unscoped_ok = bool(session.info.get(UNSCOPED_KEY))

    for obj in list(session.new):
        spec = tenants.get(type(obj))
        if spec is None:
            continue
        column, optional = spec
        if column == "id":  # a pharmacy record itself
            continue
        owner = getattr(obj, column)
        if owner is None:
            if pid is not None:
                setattr(obj, column, pid)
            elif not optional:
                raise TenantContextError(
                    f"Cannot create {type(obj).__name__} without a pharmacy context or explicit pharmacy_id."
                )
        elif pid is not None and owner != pid:
            raise TenantViolation(
                f"Refusing to create {type(obj).__name__} for another pharmacy."
            )
        elif pid is None and not unscoped_ok:
            raise TenantContextError(
                f"Cannot create {type(obj).__name__} without a pharmacy context."
            )

    for obj in list(session.dirty):
        spec = tenants.get(type(obj))
        if spec is None or spec[0] == "id":
            continue
        history = inspect(obj).attrs[spec[0]].history
        if history.has_changes() and history.deleted:
            raise TenantViolation(f"Refusing to move {type(obj).__name__} between pharmacies.")
        if pid is not None and getattr(obj, spec[0]) not in (None, pid):
            raise TenantViolation(f"Refusing to modify {type(obj).__name__} of another pharmacy.")

    if pid is not None:
        for obj in list(session.deleted):
            spec = tenants.get(type(obj))
            if spec is None:
                continue
            if getattr(obj, spec[0]) not in (None, pid):
                raise TenantViolation(f"Refusing to delete {type(obj).__name__} of another pharmacy.")
