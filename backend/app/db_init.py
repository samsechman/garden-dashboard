"""Database initialisation at app startup.

Keeps the alembic_version row in step with the schema the app creates, so that
`alembic upgrade head` works on every database this app produces:

* No app tables yet (new install, or an empty file): create the schema from the
  models and record the head revision. The models are the head schema (the
  migration chain on an older database produces the same schema), so the
  database is at head. Recording head here is what makes a later
  `alembic upgrade head` start from the right place.
* App tables and an alembic_version row: the schema belongs to migrations.
  Nothing is created or changed here; if the row is not head, a warning says to
  back up and run `alembic upgrade head`. No migration runs at startup.
* App tables but no alembic_version row (a database created by
  `Base.metadata.create_all()` before this module existed): which revision it
  matches cannot be known from the row, so it is compared with the models. If
  they match exactly it is at head and head is recorded; otherwise it is left
  untouched and an error explains the manual steps.

The version row is written with alembic's MigrationContext directly. Alembic's
command API is not used in-process: it runs migrations/env.py, which calls
logging.config.fileConfig() and would disable the app's loggers and drop the
handlers that carry the sensitive-data filter.
"""
import logging
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Connection, Engine

from . import models as _models  # noqa: F401 — registers every table with Base
from .database import Base

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"

_log = logging.getLogger("garden.db")


def head_revision() -> str:
    """The single head of the migration chain."""
    heads = ScriptDirectory(str(MIGRATIONS_DIR)).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"expected one migration head, found {len(heads)}: {heads}")
    return heads[0]


def _stamp_head(connection: Connection) -> None:
    MigrationContext.configure(connection).stamp(ScriptDirectory(str(MIGRATIONS_DIR)), "head")


def schema_differences(connection: Connection) -> list:
    """alembic's autogenerate comparison of the database with the models."""
    context = MigrationContext.configure(
        connection, opts={"compare_type": True, "compare_server_default": True}
    )
    return compare_metadata(context, Base.metadata)


def init_database(engine: Engine) -> str:
    """Prepare the database at startup; returns what was done (for tests and logs).

    "created", "stamped", "current", "behind", "unversioned_mismatch".
    """
    head = head_revision()
    with engine.begin() as connection:
        existing = set(inspect(connection).get_table_names())
        app_tables = existing & set(Base.metadata.tables)
        current = MigrationContext.configure(connection).get_current_heads()

        if not app_tables:
            Base.metadata.create_all(bind=connection)
            _stamp_head(connection)
            _log.info("Created a new database schema at revision %s", head)
            return "created"

        if current:
            if tuple(current) == (head,):
                return "current"
            _log.warning(
                "Database is at revision %s but this code expects %s. Back up the "
                "database (python backup_db.py) and run `alembic upgrade head`.",
                ", ".join(current), head,
            )
            return "behind"

        differences = schema_differences(connection)
        if not differences:
            _stamp_head(connection)
            _log.info(
                "Database had no alembic_version row and matches the models; "
                "recorded revision %s", head,
            )
            return "stamped"
        _log.error(
            "Database has no alembic_version row and its schema does not match "
            "revision %s (%d difference(s)); left unchanged. Its revision cannot be "
            "determined automatically: see README, 'Databases without a migration "
            "version'.", head, len(differences),
        )
        return "unversioned_mismatch"
