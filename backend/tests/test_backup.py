"""
Tests for backup_db.py.

All tests are fully isolated — tmp_path provides throwaway directories for
the test DB, .env, and backup archives.  The real garden.db and .env are
never touched.

Covers:
- Successful run produces a valid tarball containing a queryable DB and .env.
- When integrity verification fails, no new backup is kept and pruning does not run.
- After 14+ backups exist, pruning retains only the 14 most recent.
- BACKUP_DIR ends up with 700 permissions; each tarball with 600.
"""
import sqlite3
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

import backup_db
from backup_db import backup


# ── Fixtures / helpers ────────────────────────────────────────────────────────

def _make_db(tmp_path: Path) -> tuple[Path, str]:
    """Create a minimal SQLite DB with one table and one row."""
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE plants (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"
    )
    conn.execute("INSERT INTO plants VALUES (1, 'tomato')")
    conn.commit()
    conn.close()
    return db_path, f"sqlite:///{db_path}"


def _make_env(tmp_path: Path, content: str = "ENV=test\nSECRET_KEY=test\n") -> Path:
    """Write a minimal .env file and return its path."""
    env_path = tmp_path / ".env"
    env_path.write_text(content, encoding="utf-8")
    return env_path


def _pre_populate(backup_dir: Path, count: int, prefix: str = "20250101") -> list[Path]:
    """Create *count* fake backup archives in backup_dir."""
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    fakes = []
    for i in range(count):
        p = backup_dir / f"garden-backup-{prefix}-{i:06d}.tar.gz"
        p.write_bytes(b"fake")
        fakes.append(p)
    return fakes


# ── Successful backup ─────────────────────────────────────────────────────────

class TestSuccessfulBackup:
    def test_produces_one_tarball(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        archives = list(backup_dir.glob("garden-backup-*.tar.gz"))
        assert len(archives) == 1

    def test_tarball_contains_db_and_env(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        archive = next(backup_dir.glob("*.tar.gz"))
        with tarfile.open(archive, "r:gz") as tar:
            names = tar.getnames()
        assert "garden.db" in names
        assert ".env" in names

    def test_archived_db_is_queryable(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        archive = next(backup_dir.glob("*.tar.gz"))
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(extract_dir)

        extracted_db = extract_dir / "garden.db"
        conn = sqlite3.connect(str(extracted_db))
        rows = conn.execute("SELECT id, name FROM plants").fetchall()
        conn.close()
        assert rows == [(1, "tomato")]

    def test_archived_db_passes_integrity_check(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        archive = next(backup_dir.glob("*.tar.gz"))
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(extract_dir)

        conn = sqlite3.connect(str(extract_dir / "garden.db"))
        result = conn.execute("PRAGMA integrity_check").fetchone()
        conn.close()
        assert result[0] == "ok"

    def test_archived_env_matches_source(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_content = "ENV=test\nSECRET_KEY=supersecret\n"
        env_path = _make_env(tmp_path, env_content)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        extract_dir = tmp_path / "extract"
        extract_dir.mkdir()
        archive = next(backup_dir.glob("*.tar.gz"))
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(extract_dir)

        assert (extract_dir / ".env").read_text() == env_content


# ── Integrity verification failure ───────────────────────────────────────────

class TestIntegrityFailure:
    def test_exits_nonzero_on_integrity_failure(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        with patch("backup_db._verify_snapshot", return_value=False):
            with pytest.raises(SystemExit) as exc_info:
                backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        assert exc_info.value.code != 0

    def test_no_archive_written_on_integrity_failure(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        with patch("backup_db._verify_snapshot", return_value=False):
            with pytest.raises(SystemExit):
                backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        # backup_dir may not exist at all, or if it does there must be no archives
        assert (
            not backup_dir.exists()
            or not list(backup_dir.glob("garden-backup-*.tar.gz"))
        )

    def test_no_pruning_on_integrity_failure(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"
        fakes = _pre_populate(backup_dir, count=20)

        with patch("backup_db._verify_snapshot", return_value=False):
            with pytest.raises(SystemExit):
                backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        remaining = list(backup_dir.glob("garden-backup-*.tar.gz"))
        assert len(remaining) == 20, "Pruning must not run after a failed backup"


# ── Pruning ───────────────────────────────────────────────────────────────────

class TestPruning:
    def test_keeps_only_14_most_recent(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"
        # 16 old fakes (timestamps in the past, lexicographically earlier)
        _pre_populate(backup_dir, count=16, prefix="20250101")

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir, keep=14)

        remaining = sorted(backup_dir.glob("garden-backup-*.tar.gz"))
        assert len(remaining) == 14

    def test_oldest_deleted_newest_kept(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"
        fakes = _pre_populate(backup_dir, count=16, prefix="20250101")

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir, keep=14)

        remaining_names = {f.name for f in backup_dir.glob("garden-backup-*.tar.gz")}
        # The two oldest fakes should have been deleted
        assert fakes[0].name not in remaining_names
        assert fakes[1].name not in remaining_names
        # The newest real backup (today's timestamp) must be present
        today_archives = [
            n for n in remaining_names if "20250101" not in n
        ]
        assert len(today_archives) == 1

    def test_no_pruning_when_below_keep_count(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"
        _pre_populate(backup_dir, count=5, prefix="20250101")

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir, keep=14)

        remaining = list(backup_dir.glob("garden-backup-*.tar.gz"))
        # 5 pre-populated + 1 new = 6, well under 14 — none deleted
        assert len(remaining) == 6

    def test_exactly_keep_count_no_deletion(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"
        _pre_populate(backup_dir, count=13, prefix="20250101")

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir, keep=14)

        remaining = list(backup_dir.glob("garden-backup-*.tar.gz"))
        # 13 old + 1 new = exactly 14 — nothing deleted
        assert len(remaining) == 14


# ── Permissions ───────────────────────────────────────────────────────────────

class TestPermissions:
    def test_backup_dir_has_700_permissions(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        mode_bits = oct(backup_dir.stat().st_mode)[-3:]
        assert mode_bits == "700"

    def test_tarball_has_600_permissions(self, tmp_path):
        _, db_url = _make_db(tmp_path)
        env_path = _make_env(tmp_path)
        backup_dir = tmp_path / "backups"

        backup(env_path=env_path, db_url=db_url, backup_dir=backup_dir)

        archive = next(backup_dir.glob("*.tar.gz"))
        mode_bits = oct(archive.stat().st_mode)[-3:]
        assert mode_bits == "600"
