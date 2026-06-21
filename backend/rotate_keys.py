#!/usr/bin/env python3
"""
rotate_keys.py — Rotate FIELD_ENCRYPTION_KEY and re-encrypt all stored API keys.

Run from the backend directory with the virtualenv activated:

    cd backend
    source .venv/bin/activate
    python rotate_keys.py

The rotation proceeds in three phases designed so the app never reaches an
unrecoverable state:

  Phase 1 — Transition: The new key is prepended to .env alongside the old
             key(s) as a comma-separated list.  The running app (if any) can
             now decrypt ciphertext produced by any listed key and will use the
             new key for all new encryptions.

  Phase 2 — Re-encrypt: All stored API keys in the database are decrypted with
             the current MultiFernet and re-encrypted with the new key alone,
             inside a single transaction.  If this transaction fails the
             database is rolled back automatically and .env remains in the
             transition state — re-running the script is safe.

  Phase 3 — Finalise: The old key(s) are removed from .env, leaving only the
             new key.  If this file write fails the database is already correct
             and the app will continue to work; remove the old key from .env
             manually to complete.

See README.md for when and why to run this script.
"""
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet, MultiFernet
from dotenv import dotenv_values
from sqlalchemy import create_engine, text


_PREFIX = "[rotate_keys]"


# ── Internal helpers ──────────────────────────────────────────────────────────

def _log(msg: str, verbose: bool) -> None:
    if verbose:
        print(f"{_PREFIX} {msg}", flush=True)


def _abort(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


def _read_env_file(env_path: Path) -> str:
    try:
        return env_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        _abort(f".env file not found at {env_path}")


def _get_env_value(env_path: Path, key: str) -> str:
    """Return the value of *key* from the .env file using python-dotenv."""
    values = dotenv_values(env_path)
    value = (values.get(key) or "").strip()
    if not value:
        _abort(f"{key} not found or empty in {env_path}")
    return value


def _replace_env_value(content: str, key: str, new_value: str) -> str:
    """Return *content* with the assignment for *key* replaced by *new_value*.

    Raises KeyError if *key* is not present as a non-commented assignment.
    """
    lines = content.splitlines(keepends=True)
    result = []
    found = False
    for line in lines:
        stripped = line.strip()
        # Match "KEY=..." lines that are not commented out.
        if stripped.startswith(f"{key}=") and not stripped.startswith("#"):
            result.append(f"{key}={new_value}\n")
            found = True
        else:
            result.append(line)
    if not found:
        raise KeyError(f"{key} not found in .env")
    return "".join(result)


def _write_atomic(path: Path, content: str) -> None:
    """Write *content* to a sibling .tmp file, then atomically rename it."""
    tmp = path.parent / (path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


# ── Public API ────────────────────────────────────────────────────────────────

def rotate(
    env_path: "str | Path" = ".env",
    db_url: "str | None" = None,
    verbose: bool = True,
) -> None:
    """Rotate FIELD_ENCRYPTION_KEY and re-encrypt all stored per-user API keys.

    Args:
        env_path: Path to the .env file.  Defaults to ``.env`` in the current
                  working directory.
        db_url:   SQLAlchemy database URL.  If *None* the value of
                  ``DATABASE_URL`` in *env_path* is used.
        verbose:  Whether to print step-by-step progress.
    """
    env_path = Path(env_path)

    # ── Read current configuration ────────────────────────────────────────────
    raw_env = _read_env_file(env_path)
    current_key_str = _get_env_value(env_path, "FIELD_ENCRYPTION_KEY")
    if db_url is None:
        db_url = _get_env_value(env_path, "DATABASE_URL")

    current_parts = [k.strip() for k in current_key_str.split(",") if k.strip()]
    try:
        multi = MultiFernet([Fernet(k.encode()) for k in current_parts])
    except Exception as exc:
        _abort(f"Invalid key in FIELD_ENCRYPTION_KEY — {exc}")

    _log(f"Current key chain: {len(current_parts)} key(s)", verbose)

    # ── Decrypt all stored API keys ───────────────────────────────────────────
    connect_args = {"check_same_thread": False} if "sqlite" in db_url else {}
    engine = create_engine(db_url, connect_args=connect_args)

    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, encrypted_api_key FROM users WHERE encrypted_api_key IS NOT NULL")
        ).fetchall()

    total = len(rows)
    _log(f"Found {total} user(s) with a stored API key", verbose)

    plaintext_map: dict[int, bytes] = {}
    for user_id, ciphertext in rows:
        try:
            plaintext_map[user_id] = multi.decrypt(ciphertext.encode())
        except Exception as exc:
            _abort(
                f"Could not decrypt API key for user id={user_id}. "
                f"Is FIELD_ENCRYPTION_KEY correct in {env_path}? ({exc})"
            )

    # ── Generate new key ──────────────────────────────────────────────────────
    new_key_bytes = Fernet.generate_key()
    new_key_str = new_key_bytes.decode()
    new_fernet = Fernet(new_key_bytes)
    _log("Generated new Fernet key", verbose)

    # ── Pre-compute all new ciphertexts ───────────────────────────────────────
    # Do this before touching .env or the DB so a bad encrypt is caught early.
    new_ciphertexts: dict[int, str] = {
        uid: new_fernet.encrypt(pt).decode()
        for uid, pt in plaintext_map.items()
    }

    # ── Phase 1: transition .env to "new_key,old_key(s)" ─────────────────────
    transition_str = new_key_str + "," + current_key_str
    try:
        _write_atomic(env_path, _replace_env_value(raw_env, "FIELD_ENCRYPTION_KEY", transition_str))
    except Exception as exc:
        _abort(f"Could not update .env in Phase 1 — {exc}  (no changes made)")

    _log("Phase 1 complete — transition key written to .env", verbose)

    # ── Phase 2: re-encrypt all keys in a single DB transaction ──────────────
    try:
        with engine.begin() as conn:
            for user_id, new_ct in new_ciphertexts.items():
                conn.execute(
                    text("UPDATE users SET encrypted_api_key = :ct WHERE id = :id"),
                    {"ct": new_ct, "id": user_id},
                )
    except Exception as exc:
        print(
            f"\n{_PREFIX} ERROR: Database transaction failed — {exc}\n"
            f"{_PREFIX} The database is unchanged (transaction was rolled back).\n"
            f"{_PREFIX} .env is in the transition state (new key + old key) — re-running is safe.",
            file=sys.stderr,
        )
        sys.exit(1)

    _log(f"Phase 2 complete — {total} key(s) re-encrypted in the database", verbose)

    # ── Phase 3: write final .env with only the new key ──────────────────────
    try:
        _write_atomic(env_path, _replace_env_value(raw_env, "FIELD_ENCRYPTION_KEY", new_key_str))
    except Exception as exc:
        print(
            f"\n{_PREFIX} WARNING: Could not finalise .env in Phase 3 — {exc}\n"
            f"{_PREFIX} The database has been re-encrypted with the new key.\n"
            f"{_PREFIX} Manually set FIELD_ENCRYPTION_KEY={new_key_str} in {env_path} to complete.",
            file=sys.stderr,
        )
        return  # Data is safe — don't sys.exit.

    _log("Phase 3 complete — old key removed from .env", verbose)
    _log(f"Rotation complete.  New FIELD_ENCRYPTION_KEY written to {env_path}.", verbose)


# ── CLI entry point ───────────────────────────────────────────────────────────

def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Rotate FIELD_ENCRYPTION_KEY and re-encrypt all stored API keys.  "
            "Run from the backend directory with the virtualenv activated."
        )
    )
    parser.add_argument(
        "--env",
        default=".env",
        help="Path to the .env file (default: .env in the current directory)",
    )
    args = parser.parse_args()
    rotate(env_path=args.env, verbose=True)


if __name__ == "__main__":
    main()
