"""Migrations and database initialisation at startup.

Every database here is a file in pytest's tmp_path. conftest's settings are
left alone: the app's lifespan is pointed at a temporary engine through
monkeypatch, and `alembic` runs in a subprocess with DATABASE_URL set to the
temporary file, the way an operator runs it. Alembic's command API is never
called in this process: migrations/env.py calls logging.config.fileConfig(),
which would disable the loggers of every later test.
"""
import logging
import logging.config
import logging.handlers
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.main as app_main
from app.database import Base
from app.db_init import DatabaseRevisionError
from app.logging_config import _SensitiveDataFilter

BACKEND_DIR = Path(__file__).resolve().parent.parent
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
SCRIPT = ScriptDirectory(str(BACKEND_DIR / "migrations"))
HEAD = SCRIPT.get_current_head()
PREVIOUS = "783b7eac7150"  # the revision before the two latest migrations


# ── helpers ───────────────────────────────────────────────────────────────────

def _url(db_path: Path) -> str:
    return f"sqlite:///{db_path}"


def _alembic(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["DATABASE_URL"] = _url(db_path)
    env["LOG_FILE"] = str(db_path.parent / "alembic-test.log")
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), *args],
        cwd=db_path.parent, env=env, capture_output=True, text=True, timeout=120,
    )


def _current(db_path: Path) -> tuple:
    engine = create_engine(_url(db_path))
    try:
        with engine.connect() as conn:
            return tuple(MigrationContext.configure(conn).get_current_heads())
    finally:
        engine.dispose()


def _differences(db_path: Path) -> list:
    engine = create_engine(_url(db_path))
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(
                conn, opts={"compare_type": True, "compare_server_default": True}
            )
            return compare_metadata(ctx, Base.metadata)
    finally:
        engine.dispose()


def _schema(db_path: Path) -> list:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall()


def _tables(db_path: Path) -> set:
    with sqlite3.connect(db_path) as conn:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


@pytest.fixture
def restore_root_logging():
    """The lifespan calls setup_logging(), which replaces the root handlers."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for h in root.handlers:
        if h not in handlers:
            h.close()
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture
def start_app(monkeypatch, restore_root_logging):
    """Run the app's lifespan (startup and shutdown) against a temp database file."""
    engines = []

    def _start(db_path: Path) -> None:
        engine = create_engine(_url(db_path), connect_args={"check_same_thread": False})
        engines.append(engine)
        monkeypatch.setattr(app_main, "engine", engine)
        monkeypatch.setattr(app_main, "SessionLocal", sessionmaker(bind=engine))
        with TestClient(app_main.app):
            pass

    yield _start
    for engine in engines:
        engine.dispose()


@pytest.fixture
def db_log():
    """Records logged to garden.db. caplog's handler sits on the root logger,
    which setup_logging() in the lifespan replaces, so it is not used here."""
    records = []

    class _Collect(logging.Handler):
        def emit(self, record):
            records.append((record.levelname, record.getMessage()))

    handler = _Collect(level=logging.DEBUG)
    logger = logging.getLogger("garden.db")
    logger.addHandler(handler)
    yield records
    logger.removeHandler(handler)


# The schema at revision 783b7eac7150, written out by hand (it is what that
# revision's models and the migration chain both produced), without the
# heat_sensitive column and the rainfall_logs table added by 4db54b5f92e1.
_PREVIOUS_SCHEMA = """
CREATE TABLE plants (
    id INTEGER NOT NULL, name VARCHAR(100) NOT NULL,
    days_between_watering INTEGER NOT NULL, moisture_threshold INTEGER NOT NULL,
    fertilizer_type VARCHAR(50) NOT NULL, fertilizer_interval_days INTEGER NOT NULL,
    zone_min VARCHAR(10) NOT NULL, zone_max VARCHAR(10) NOT NULL,
    frost_sensitive BOOLEAN DEFAULT 0 NOT NULL, notes TEXT NOT NULL,
    PRIMARY KEY (id)
);
CREATE UNIQUE INDEX ix_plants_name ON plants (name);
CREATE INDEX ix_plants_id ON plants (id);
CREATE TABLE users (
    id INTEGER NOT NULL, username VARCHAR(50) NOT NULL,
    hashed_password VARCHAR(255) NOT NULL, zone VARCHAR(10) NOT NULL,
    location VARCHAR(200), is_active BOOLEAN NOT NULL, token_version INTEGER NOT NULL,
    encrypted_api_key TEXT, failed_login_attempts INTEGER NOT NULL,
    locked_until DATETIME, created_at DATETIME NOT NULL,
    PRIMARY KEY (id)
);
CREATE INDEX ix_users_id ON users (id);
CREATE UNIQUE INDEX ix_users_username ON users (username);
CREATE TABLE beds (
    id INTEGER NOT NULL, user_id INTEGER NOT NULL, name VARCHAR(200) NOT NULL,
    width_inches FLOAT NOT NULL, height_inches FLOAT NOT NULL,
    x_inches FLOAT NOT NULL, y_inches FLOAT NOT NULL, notes TEXT,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_bed_width_positive CHECK (width_inches > 0),
    CONSTRAINT ck_bed_height_positive CHECK (height_inches > 0),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE INDEX ix_beds_id ON beds (id);
CREATE INDEX ix_beds_user_id ON beds (user_id);
CREATE TABLE containers (
    id INTEGER NOT NULL, user_id INTEGER NOT NULL, name VARCHAR(200) NOT NULL,
    plant_id INTEGER, planted_date DATE, shape VARCHAR(20) NOT NULL,
    x_inches FLOAT NOT NULL, y_inches FLOAT NOT NULL,
    width_inches FLOAT NOT NULL, height_inches FLOAT NOT NULL, notes TEXT,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_container_shape CHECK (shape IN ('rectangle', 'circle')),
    CONSTRAINT ck_container_width_positive CHECK (width_inches > 0),
    CONSTRAINT ck_container_height_positive CHECK (height_inches > 0),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
    FOREIGN KEY(plant_id) REFERENCES plants (id)
);
CREATE INDEX ix_containers_user_id ON containers (user_id);
CREATE INDEX ix_containers_id ON containers (id);
CREATE TABLE moisture_readings (
    id INTEGER NOT NULL, bed_id INTEGER NOT NULL, moisture_pct FLOAT NOT NULL,
    source VARCHAR(50) DEFAULT 'manual' NOT NULL,
    read_at DATETIME NOT NULL, created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(bed_id) REFERENCES beds (id) ON DELETE CASCADE
);
CREATE INDEX ix_moisture_readings_id ON moisture_readings (id);
CREATE INDEX ix_moisture_readings_bed_id ON moisture_readings (bed_id);
CREATE TABLE plant_placements (
    id INTEGER NOT NULL, bed_id INTEGER NOT NULL, plant_id INTEGER NOT NULL,
    x_inches FLOAT NOT NULL, y_inches FLOAT NOT NULL,
    width_inches FLOAT NOT NULL, height_inches FLOAT NOT NULL,
    shape VARCHAR(20) NOT NULL, planted_date DATE NOT NULL, notes TEXT,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_placement_shape CHECK (shape IN ('rectangle', 'circle')),
    CONSTRAINT ck_placement_width_positive CHECK (width_inches > 0),
    CONSTRAINT ck_placement_height_positive CHECK (height_inches > 0),
    FOREIGN KEY(bed_id) REFERENCES beds (id) ON DELETE CASCADE,
    FOREIGN KEY(plant_id) REFERENCES plants (id)
);
CREATE INDEX ix_plant_placements_bed_id ON plant_placements (bed_id);
CREATE INDEX ix_plant_placements_id ON plant_placements (id);
CREATE TABLE fertilizer_logs (
    id INTEGER NOT NULL, placement_id INTEGER NOT NULL, applied_date DATE NOT NULL,
    product_name VARCHAR(200) NOT NULL, quantity FLOAT, unit VARCHAR(20), notes TEXT,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(placement_id) REFERENCES plant_placements (id) ON DELETE CASCADE
);
CREATE INDEX ix_fertilizer_logs_placement_id ON fertilizer_logs (placement_id);
CREATE INDEX ix_fertilizer_logs_id ON fertilizer_logs (id);
CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);
"""

_SAMPLE_ROWS = f"""
INSERT INTO alembic_version VALUES ('{PREVIOUS}');
INSERT INTO users VALUES (1, 'sample', 'not-a-real-hash', '6a', NULL, 1, 0, NULL, 0, NULL, '2026-01-01 00:00:00');
INSERT INTO plants VALUES
    (1, 'Tomatoes', 2, 40, 'balanced', 14, '3a', '11b', 1, ''),
    (2, 'Kale', 3, 35, 'nitrogen', 21, '3a', '9b', 0, ''),
    (3, 'Lettuce', 2, 45, 'nitrogen', 21, '3a', '10b', 0, ''),
    (4, 'Custom Plant', 4, 30, 'balanced', 30, '5a', '8b', 0, 'added by a user');
INSERT INTO beds VALUES (1, 1, 'Bed A', 48, 96, 0, 0, NULL, '2026-01-01 00:00:00');
INSERT INTO plant_placements VALUES
    (1, 1, 1, 0, 0, 12, 12, 'rectangle', '2026-04-01', NULL, '2026-04-01 00:00:00'),
    (2, 1, 3, 24, 24, 8, 8, 'circle', '2026-04-01', 'row two', '2026-04-01 00:00:00');
INSERT INTO containers VALUES (1, 1, 'Pot', 2, '2026-04-01', 'circle', 60, 0, 12, 12, NULL, '2026-04-01 00:00:00');
INSERT INTO moisture_readings VALUES (1, 1, 41.5, 'manual', '2026-05-01 08:00:00', '2026-05-01 08:00:00');
INSERT INTO fertilizer_logs VALUES (1, 2, '2026-05-02', 'Fish emulsion', 1.5, 'tbsp', NULL, '2026-05-02 00:00:00');
"""


def _previous_revision_db(db_path: Path) -> Path:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(_PREVIOUS_SCHEMA + _SAMPLE_ROWS)
    return db_path


def _create_all_only_db(db_path: Path) -> Path:
    """What the README's fresh install produced before the fix: no alembic_version."""
    engine = create_engine(_url(db_path))
    Base.metadata.create_all(engine)
    engine.dispose()
    return db_path


# ── (a) fresh database: created by the app, stamped at head ──────────────────

class TestFreshDatabase:
    def test_app_start_on_empty_file_ends_at_head(self, tmp_path, start_app):
        db = tmp_path / "garden.db"
        db.touch()
        start_app(db)
        assert _current(db) == (HEAD,)
        result = _alembic(db, "current")
        assert result.returncode == 0, result.stderr
        assert f"{HEAD} (head)" in result.stdout

    def test_app_start_on_missing_file_ends_at_head(self, tmp_path, start_app):
        db = tmp_path / "new.db"
        start_app(db)
        assert _current(db) == (HEAD,)

    def test_upgrade_head_after_fresh_start_is_a_no_op(self, tmp_path, start_app):
        db = tmp_path / "garden.db"
        db.touch()
        start_app(db)
        before = _schema(db)
        result = _alembic(db, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert "Running upgrade" not in result.stderr + result.stdout
        assert _schema(db) == before
        assert _current(db) == (HEAD,)

    def test_fresh_schema_matches_models(self, tmp_path, start_app):
        db = tmp_path / "garden.db"
        db.touch()
        start_app(db)
        # The recorded revision describes the schema: head, and no drift from the models.
        assert _current(db) == (HEAD,)
        assert _differences(db) == []

    def test_restart_keeps_database_at_head(self, tmp_path, start_app):
        db = tmp_path / "garden.db"
        start_app(db)
        start_app(db)
        assert _current(db) == (HEAD,)

    def test_create_all_only_database_matching_models_is_stamped_at_head(self, tmp_path, start_app):
        db = _create_all_only_db(tmp_path / "garden.db")
        assert _current(db) == ()
        start_app(db)
        assert _current(db) == (HEAD,)
        result = _alembic(db, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert "Running upgrade" not in result.stderr + result.stdout

    def test_create_all_only_database_that_differs_is_left_alone(self, tmp_path, start_app):
        db = _create_all_only_db(tmp_path / "garden.db")
        with sqlite3.connect(db) as conn:
            conn.execute("ALTER TABLE users ADD COLUMN unknown_column TEXT")
        before = _schema(db)
        start_app(db)
        assert _current(db) == ()
        assert _schema(db) == before

    def test_older_versioned_database_refuses_to_start_unchanged(self, tmp_path, start_app, db_log):
        # Before the fix, create_all() at startup added the new rainfall_logs
        # table to a database at an older revision, and the later
        # `alembic upgrade head` then failed with "table rainfall_logs already exists".
        # Later, startup only logged a warning and went on, then failed in
        # seed_plants on the missing heat_sensitive column. Now it refuses to
        # start with one error that says what to do.
        db = _previous_revision_db(tmp_path / "garden.db")
        before = _schema(db)
        with pytest.raises(DatabaseRevisionError) as excinfo:
            start_app(db)
        message = str(excinfo.value)
        assert f"revision {PREVIOUS}, older than this code's revision {HEAD}" in message
        assert "Refusing to start" in message
        assert "Back up the database" in message
        assert "README section 'Updating'" in message
        assert "alembic upgrade head" not in message  # the commands live in the README
        assert db_log == [("ERROR", message)]
        assert _schema(db) == before
        assert "rainfall_logs" not in _tables(db)
        assert _current(db) == (PREVIOUS,)
        result = _alembic(db, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert _current(db) == (HEAD,)
        start_app(db)  # after the upgrade it starts
        assert _current(db) == (HEAD,)

    def test_database_from_other_code_refuses_to_start_unchanged(self, tmp_path, start_app, db_log):
        # A revision this code's chain does not contain, e.g. the code was
        # rolled back after `alembic upgrade head` ran with newer code.
        unknown = "0123456789ab"
        assert unknown not in {rev.revision for rev in SCRIPT.walk_revisions()}
        db = tmp_path / "garden.db"
        db.touch()
        start_app(db)
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE alembic_version SET version_num = ?", (unknown,))
        before = _schema(db)
        with pytest.raises(DatabaseRevisionError) as excinfo:
            start_app(db)
        message = str(excinfo.value)
        assert f"revision {unknown}, which is not in this code's migration chain" in message
        assert "newer or different code" in message
        assert "`alembic upgrade head` will not work" in message
        assert "Check out the version of the code that matches the database" in message
        assert "restore a backup" in message
        assert "Refusing to start" in message
        assert db_log == [("ERROR", message)]
        assert _schema(db) == before
        assert _current(db) == (unknown,)


# ── (b) the two latest migrations on a database at the previous revision ─────

class TestUpgradeFromPreviousRevision:
    @pytest.fixture
    def upgraded(self, tmp_path):
        db = _previous_revision_db(tmp_path / "garden.db")
        result = _alembic(db, "upgrade", "head")
        assert result.returncode == 0, result.stderr
        assert f"{PREVIOUS} -> 4db54b5f92e1" in result.stderr
        assert f"4db54b5f92e1 -> {HEAD}" in result.stderr
        return db

    def test_ends_at_head(self, upgraded):
        assert _current(upgraded) == (HEAD,)

    def test_rows_survive(self, upgraded):
        with sqlite3.connect(upgraded) as conn:
            counts = {
                t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("users", "plants", "beds", "plant_placements", "containers",
                          "moisture_readings", "fertilizer_logs", "rainfall_logs")
            }
            placement = conn.execute(
                "SELECT bed_id, plant_id, x_inches, y_inches, shape, notes FROM plant_placements WHERE id = 2"
            ).fetchone()
            reading = conn.execute("SELECT moisture_pct, source FROM moisture_readings").fetchone()
            log = conn.execute("SELECT placement_id, product_name, quantity, unit FROM fertilizer_logs").fetchone()
            custom = conn.execute("SELECT notes, frost_sensitive FROM plants WHERE name = 'Custom Plant'").fetchone()
        assert counts == {
            "users": 1, "plants": 4, "beds": 1, "plant_placements": 2, "containers": 1,
            "moisture_readings": 1, "fertilizer_logs": 1, "rainfall_logs": 0,
        }
        assert placement == (1, 3, 24.0, 24.0, "circle", "row two")
        assert reading == (41.5, "manual")
        assert log == (2, "Fish emulsion", 1.5, "tbsp")
        assert custom == ("added by a user", 0)

    def test_heat_sensitive_backfill(self, upgraded):
        with sqlite3.connect(upgraded) as conn:
            flags = dict(conn.execute("SELECT name, heat_sensitive FROM plants"))
        assert flags == {"Tomatoes": 1, "Lettuce": 1, "Kale": 0, "Custom Plant": 0}

    def test_foreign_keys_are_clean(self, upgraded):
        with sqlite3.connect(upgraded) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

    def test_upgraded_schema_matches_models(self, upgraded):
        assert _differences(upgraded) == []


# ── (c) the chain ─────────────────────────────────────────────────────────────

class TestMigrationChain:
    def test_exactly_one_head(self):
        assert len(SCRIPT.get_heads()) == 1

    def test_exactly_one_base(self):
        assert len(SCRIPT.get_bases()) == 1

    def test_every_revision_is_on_the_line_from_base_to_head(self):
        line = [rev.revision for rev in SCRIPT.walk_revisions("base", "heads")]
        assert len(line) == len(list(SCRIPT.walk_revisions()))
        assert line[0] == HEAD
        assert PREVIOUS in line


# ── (d) the init path leaves the app's logging intact ─────────────────────────

def test_app_logging_survives_database_init(tmp_path, start_app, monkeypatch):
    # migrations/env.py calls logging.config.fileConfig(), which disables the
    # app's loggers and replaces the root handlers that carry the
    # sensitive-data filter. The init path must never reach it.
    def _fail(*args, **kwargs):
        raise AssertionError("logging.config.fileConfig was called during startup")

    monkeypatch.setattr(logging.config, "fileConfig", _fail)
    db = tmp_path / "garden.db"
    db.touch()
    start_app(db)  # create + stamp
    start_app(db)  # already at head
    assert _current(db) == (HEAD,)

    root = logging.getLogger()
    assert root.handlers, "setup_logging installed no handlers"
    assert all(
        any(isinstance(f, _SensitiveDataFilter) for f in h.filters) for h in root.handlers
    ), "a root handler lost the sensitive-data filter"
    for name in ("garden", "garden.security", "garden.db"):
        assert not logging.getLogger(name).disabled, f"logger {name} was disabled"

    # A record logged after startup reaches the app's own file handler, redacted.
    file_handler = next(
        h for h in root.handlers if isinstance(h, logging.handlers.RotatingFileHandler)
    )
    marker = f"probe-{uuid.uuid4().hex}"
    logging.getLogger("garden.security").warning("%s appid=SECRET123", marker)
    file_handler.flush()
    lines = [
        line for line in Path(file_handler.baseFilename).read_text(encoding="utf-8").splitlines()
        if marker in line
    ]
    assert len(lines) == 1
    assert lines[0].endswith(f"{marker} appid=[REDACTED]")
