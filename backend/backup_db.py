#!/usr/bin/env python3
"""
backup_db.py — Create a timestamped, gzipped backup of the SQLite database and .env.

Run from the backend directory with the virtualenv activated:

    cd backend
    source .venv/bin/activate
    python backup_db.py

Each archive stored in BACKUP_DIR contains:
  - A consistent DB snapshot created via VACUUM INTO (safe while the app is
    running — no service restart required).
  - A copy of .env (includes encryption + JWT keys needed for full restore).

Archives are named garden-backup-YYYYMMDD-HHMMSS.tar.gz.  The 14 most recent
are retained; older ones are pruned automatically after a successful run.

BACKUP_DIR defaults to ./backups (see app/config.py).  This directory is on
the same SD card as the live database — for real disaster-recovery protection
point BACKUP_DIR at a mounted USB drive or network share, or copy the folder
to a separate machine periodically.

See README.md for the restore procedure.
"""
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path


_PREFIX = "[backup_db]"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log(msg: str) -> None:
    print(f"{_PREFIX} {msg}", flush=True)


def _abort(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def _db_file_from_url(db_url: str) -> Path:
    """Extract and resolve the file path from a SQLite URL (sqlite:///...)."""
    if not db_url.startswith("sqlite:///"):
        _abort(
            f"backup_db.py only supports SQLite databases "
            f"(unexpected URL: {db_url!r})"
        )
    raw_path = db_url[len("sqlite:///"):]
    if raw_path == ":memory:":
        _abort("Cannot back up an in-memory database.")
    return Path(raw_path).resolve()


def _verify_snapshot(db_path: Path) -> bool:
    """Open the staged DB and run PRAGMA integrity_check. Returns True if clean."""
    try:
        conn = sqlite3.connect(str(db_path))
        result = conn.execute("PRAGMA integrity_check").fetchone()
        conn.close()
        return result is not None and result[0] == "ok"
    except Exception:
        return False


# ── Public API ────────────────────────────────────────────────────────────────

def backup(
    env_path: "str | Path" = ".env",
    db_url: "str | None" = None,
    backup_dir: "str | Path | None" = None,
    keep: int = 14,
) -> None:
    """Run a full backup cycle: snapshot → verify → archive → prune.

    Exits non-zero on any failure.  Pruning only runs after a successful,
    verified backup in the same invocation.

    Args:
        env_path:   Path to the .env file.  Defaults to ``.env`` in the
                    current working directory.
        db_url:     SQLAlchemy database URL.  If None, read from settings.
        backup_dir: Directory for output archives.  If None, read from settings.
        keep:       Number of most-recent backups to retain (default 14).
    """
    if db_url is None or backup_dir is None:
        from app.config import settings
        if db_url is None:
            db_url = settings.DATABASE_URL
        if backup_dir is None:
            backup_dir = Path(settings.BACKUP_DIR)

    env_path = Path(env_path)
    backup_dir = Path(backup_dir)

    db_file = _db_file_from_url(db_url)

    if not db_file.is_file():
        _abort(f"Database file not found: {db_file}")

    if not env_path.is_file():
        _abort(f".env file not found at {env_path}")

    _log(f"Source DB:   {db_file}")
    _log(f"Backup dir:  {backup_dir}")

    # ── Create staging directory ──────────────────────────────────────────────
    staging = Path(tempfile.mkdtemp(prefix="garden-backup-staging-"))
    staged_db = staging / "garden.db"
    staged_env = staging / ".env"

    try:
        # ── Step c: VACUUM INTO for a live-safe, consistent snapshot ─────────
        _log("Creating DB snapshot via VACUUM INTO …")
        conn = sqlite3.connect(str(db_file))
        try:
            conn.execute(f"VACUUM INTO '{staged_db}'")
        except Exception as exc:
            _log(f"FAILED at snapshot step: {exc}")
            sys.exit(1)
        finally:
            conn.close()

        # ── Step d: Verify snapshot before doing anything else ───────────────
        _log("Verifying snapshot integrity …")
        if not _verify_snapshot(staged_db):
            _log(
                "FAILED: integrity_check did not return 'ok' — "
                "backup aborted, no files written"
            )
            sys.exit(1)
        _log("Integrity check passed.")

        # ── Step e: Copy .env into staging with restricted permissions ───────
        try: 
            shutil.copy2(str(env_path), str(staged_env))
            staged_env.chmod(0o600)
        except Exception as exc:
            _log(f"FAILED at .env copy step: {exc}")
            sys.exit(1)

        

        # ── Step f: Create BACKUP_DIR and write archive ───────────────────────
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_dir.chmod(0o700)

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        archive_name = f"garden-backup-{timestamp}.tar.gz"
        archive_path = backup_dir / archive_name

        _log(f"Writing {archive_name} …")
        try:
            with tarfile.open(archive_path, "w:gz") as tar:
                tar.add(staged_db, arcname="garden.db")
                tar.add(staged_env, arcname=".env")
            archive_path.chmod(0o600)
        except Exception as exc:
            archive_path.unlink(missing_ok=True)
            _log(f"FAILED: could not write archive: {exc}")
            sys.exit(1)

        size_kb = archive_path.stat().st_size // 1024
        _log(f"Archive written: {archive_name} ({size_kb} KB)")

    finally:
        shutil.rmtree(staging, ignore_errors=True)

    # ── Step g: Prune (only reached after a successful backup) ───────────────
    existing = sorted(backup_dir.glob("garden-backup-*.tar.gz"))
    to_delete = existing[:-keep] if len(existing) > keep else []
    for old_archive in to_delete:
        old_archive.unlink()
        _log(f"Pruned: {old_archive.name}")

    remaining = len(existing) - len(to_delete)
    _log(f"Done. {remaining} backup(s) retained in {backup_dir}.")


# ── CLI entry point ───────────────────────────────────────────────────────────

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Back up the Garden Dashboard SQLite database and .env. "
            "Run from the backend directory with the virtualenv activated."
        )
    )
    parser.add_argument(
        "--env",
        default=".env",
        help="Path to the .env file (default: .env in the current directory)",
    )
    args = parser.parse_args()
    backup(env_path=args.env)


if __name__ == "__main__":
    main()
