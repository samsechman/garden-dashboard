"""
Tests for rotate_keys.py (Step 15 — Fernet key rotation).

Covers:
- rotate() with no users having API keys (no-op on DB, new key written)
- rotate() with a single user API key — plaintext preserved after rotation
- rotate() with multiple users — all plaintexts preserved
- Old key(s) absent from .env after successful rotation
- New key in .env can decrypt re-encrypted values
- Source .env has comma-separated keys (MultiFernet) — all decryptable
- Repeated rotation — each run produces a fresh key, data still readable
- _replace_env_value() — correct substitution, missing key raises
- DB failure mid-rotation — .env in transition state, DB unchanged
- .env not found — script aborts cleanly (SystemExit)
- Missing FIELD_ENCRYPTION_KEY in .env — aborts cleanly
- rotate() leaves no .tmp file behind
"""
import os
import textwrap
from pathlib import Path
from typing import Generator
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet, MultiFernet
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import rotate_keys
from rotate_keys import _replace_env_value, rotate


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _make_env(tmp_path: Path, key_str: str, db_url: str) -> Path:
    """Write a minimal .env file and return its path."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        textwrap.dedent(f"""\
            ENV=test
            SECRET_KEY=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
            JWT_SECRET_KEY=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
            DATABASE_URL={db_url}
            FIELD_ENCRYPTION_KEY={key_str}
            ALLOWED_ORIGINS=http://localhost:5173
            LOG_LEVEL=WARNING
            LOG_FILE=/tmp/test_rotation.log
        """),
        encoding="utf-8",
    )
    return env_file


def _make_db(tmp_path: Path) -> tuple[str, "Engine"]:
    """Create a minimal SQLite DB with the users table.  Returns (url, engine)."""
    db_path = tmp_path / "test.db"
    db_url = f"sqlite:///{db_path}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    with engine.begin() as conn:
        conn.execute(text(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL DEFAULT '',
                hashed_password TEXT NOT NULL DEFAULT '',
                zone TEXT NOT NULL DEFAULT '6a',
                location TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                encrypted_api_key TEXT,
                failed_login_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT,
                created_at TEXT NOT NULL DEFAULT ''
            )
            """
        ))
    return db_url, engine


def _insert_user(engine, user_id: int, encrypted_key: str | None) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, username, hashed_password, encrypted_api_key, created_at)"
                " VALUES (:id, :u, 'x', :ek, '2026-01-01')"
            ),
            {"id": user_id, "u": f"user{user_id}", "ek": encrypted_key},
        )


def _read_encrypted_key(engine, user_id: int) -> str | None:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT encrypted_api_key FROM users WHERE id = :id"),
            {"id": user_id},
        ).fetchone()
    return row[0] if row else None


def _current_field_key(env_file: Path) -> str:
    """Return the raw FIELD_ENCRYPTION_KEY value from the .env file."""
    from dotenv import dotenv_values
    return dotenv_values(env_file)["FIELD_ENCRYPTION_KEY"]


# ── _replace_env_value unit tests ────────────────────────────────────────────

class TestReplaceEnvValue:
    def test_replaces_simple_key(self):
        content = "FOO=old\nBAR=other\n"
        result = _replace_env_value(content, "FOO", "new")
        assert "FOO=new\n" in result
        assert "old" not in result
        assert "BAR=other\n" in result

    def test_replaces_fernet_key_line(self):
        old_key = Fernet.generate_key().decode()
        new_key = Fernet.generate_key().decode()
        content = f"ENV=test\nFIELD_ENCRYPTION_KEY={old_key}\nOTHER=x\n"
        result = _replace_env_value(content, "FIELD_ENCRYPTION_KEY", new_key)
        assert f"FIELD_ENCRYPTION_KEY={new_key}\n" in result
        assert old_key not in result

    def test_preserves_surrounding_lines(self):
        content = "A=1\nB=2\nC=3\n"
        result = _replace_env_value(content, "B", "99")
        assert "A=1\n" in result
        assert "B=99\n" in result
        assert "C=3\n" in result

    def test_skips_commented_lines(self):
        key = Fernet.generate_key().decode()
        content = f"# FIELD_ENCRYPTION_KEY=commented\nFIELD_ENCRYPTION_KEY={key}\n"
        result = _replace_env_value(content, "FIELD_ENCRYPTION_KEY", "newval")
        assert "# FIELD_ENCRYPTION_KEY=commented\n" in result
        assert "FIELD_ENCRYPTION_KEY=newval\n" in result

    def test_raises_if_key_missing(self):
        with pytest.raises(KeyError, match="NOT_PRESENT"):
            _replace_env_value("FOO=bar\n", "NOT_PRESENT", "value")

    def test_handles_no_trailing_newline(self):
        content = "A=1\nFIELD_ENCRYPTION_KEY=old"
        result = _replace_env_value(content, "FIELD_ENCRYPTION_KEY", "new")
        assert "FIELD_ENCRYPTION_KEY=new" in result


# ── No-op: zero users with API keys ──────────────────────────────────────────

class TestRotateNoKeys:
    def test_no_users_no_keys(self, tmp_path):
        fernet_key = Fernet.generate_key().decode()
        db_url, engine = _make_db(tmp_path)
        env_file = _make_env(tmp_path, fernet_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_key_str = _current_field_key(env_file)
        assert new_key_str != fernet_key
        assert fernet_key not in new_key_str  # old key gone from .env

    def test_users_without_api_keys_untouched(self, tmp_path):
        fernet_key = Fernet.generate_key().decode()
        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=None)  # no API key
        env_file = _make_env(tmp_path, fernet_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        assert _read_encrypted_key(engine, 1) is None
        new_key_str = _current_field_key(env_file)
        assert new_key_str != fernet_key


# ── Single user key ───────────────────────────────────────────────────────────

class TestRotateSingleKey:
    def test_plaintext_preserved(self, tmp_path):
        fernet_key = Fernet.generate_key().decode()
        f = Fernet(fernet_key.encode())
        plaintext = "my-secret-owm-key-12345"
        ciphertext = f.encrypt(plaintext.encode()).decode()

        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        env_file = _make_env(tmp_path, fernet_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_key_str = _current_field_key(env_file)
        new_ct = _read_encrypted_key(engine, 1)
        assert new_ct is not None
        assert new_ct != ciphertext  # ciphertext has changed
        recovered = Fernet(new_key_str.encode()).decrypt(new_ct.encode()).decode()
        assert recovered == plaintext

    def test_old_key_cannot_decrypt_new_ciphertext(self, tmp_path):
        old_key = Fernet.generate_key().decode()
        plaintext = "secret"
        ciphertext = Fernet(old_key.encode()).encrypt(plaintext.encode()).decode()

        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        env_file = _make_env(tmp_path, old_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_ct = _read_encrypted_key(engine, 1)
        with pytest.raises(Exception):
            Fernet(old_key.encode()).decrypt(new_ct.encode())

    def test_old_key_absent_from_env(self, tmp_path):
        old_key = Fernet.generate_key().decode()
        db_url, engine = _make_db(tmp_path)
        env_file = _make_env(tmp_path, old_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        env_content = env_file.read_text()
        assert old_key not in env_content

    def test_no_tmp_file_left_behind(self, tmp_path):
        old_key = Fernet.generate_key().decode()
        db_url, engine = _make_db(tmp_path)
        env_file = _make_env(tmp_path, old_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        tmp_file = env_file.parent / (env_file.name + ".tmp")
        assert not tmp_file.exists()


# ── Multiple users ────────────────────────────────────────────────────────────

class TestRotateMultipleKeys:
    def test_all_plaintexts_preserved(self, tmp_path):
        old_key = Fernet.generate_key().decode()
        f = Fernet(old_key.encode())
        plaintexts = {1: "key-for-alice", 2: "key-for-bob", 3: "key-for-carol"}

        db_url, engine = _make_db(tmp_path)
        for uid, pt in plaintexts.items():
            _insert_user(engine, uid, f.encrypt(pt.encode()).decode())
        env_file = _make_env(tmp_path, old_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_key_str = _current_field_key(env_file)
        new_f = Fernet(new_key_str.encode())
        for uid, expected_pt in plaintexts.items():
            new_ct = _read_encrypted_key(engine, uid)
            recovered = new_f.decrypt(new_ct.encode()).decode()
            assert recovered == expected_pt, f"Mismatch for user {uid}"

    def test_mix_of_users_with_and_without_keys(self, tmp_path):
        old_key = Fernet.generate_key().decode()
        f = Fernet(old_key.encode())
        ciphertext = f.encrypt(b"some-api-key").decode()

        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        _insert_user(engine, user_id=2, encrypted_key=None)  # no key

        env_file = _make_env(tmp_path, old_key, db_url)
        rotate(env_path=env_file, db_url=db_url, verbose=False)

        assert _read_encrypted_key(engine, 2) is None  # untouched
        new_key_str = _current_field_key(env_file)
        new_ct = _read_encrypted_key(engine, 1)
        recovered = Fernet(new_key_str.encode()).decrypt(new_ct.encode()).decode()
        assert recovered == "some-api-key"


# ── MultiFernet: comma-separated current keys ─────────────────────────────────

class TestRotateMultiFernet:
    def test_rotates_key_encrypted_by_second_key_in_chain(self, tmp_path):
        """Key was encrypted by the second (older) key in a MultiFernet chain."""
        primary_key = Fernet.generate_key().decode()
        secondary_key = Fernet.generate_key().decode()
        # Encrypt using the secondary (older) key only
        plaintext = "owm-key-encrypted-with-old"
        ciphertext = Fernet(secondary_key.encode()).encrypt(plaintext.encode()).decode()

        # .env lists both keys; secondary is the one that produced the ciphertext
        combined = f"{primary_key},{secondary_key}"
        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        env_file = _make_env(tmp_path, combined, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_key_str = _current_field_key(env_file)
        new_ct = _read_encrypted_key(engine, 1)
        recovered = Fernet(new_key_str.encode()).decrypt(new_ct.encode()).decode()
        assert recovered == plaintext

    def test_all_old_keys_removed_from_env(self, tmp_path):
        key1 = Fernet.generate_key().decode()
        key2 = Fernet.generate_key().decode()
        combined = f"{key1},{key2}"
        db_url, engine = _make_db(tmp_path)
        env_file = _make_env(tmp_path, combined, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        env_content = env_file.read_text()
        assert key1 not in env_content
        assert key2 not in env_content

    def test_only_new_single_key_in_env(self, tmp_path):
        key1 = Fernet.generate_key().decode()
        key2 = Fernet.generate_key().decode()
        db_url, engine = _make_db(tmp_path)
        env_file = _make_env(tmp_path, f"{key1},{key2}", db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)

        new_key_str = _current_field_key(env_file)
        # Must be a single valid Fernet key (no comma)
        assert "," not in new_key_str
        Fernet(new_key_str.encode())  # raises if invalid


# ── Repeated rotation ─────────────────────────────────────────────────────────

class TestRepeatedRotation:
    def test_double_rotation_preserves_plaintext(self, tmp_path):
        original_key = Fernet.generate_key().decode()
        f = Fernet(original_key.encode())
        plaintext = "persistent-api-key"
        ciphertext = f.encrypt(plaintext.encode()).decode()

        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        env_file = _make_env(tmp_path, original_key, db_url)

        rotate(env_path=env_file, db_url=db_url, verbose=False)
        first_key = _current_field_key(env_file)

        rotate(env_path=env_file, db_url=db_url, verbose=False)
        second_key = _current_field_key(env_file)

        assert second_key != first_key
        assert second_key != original_key
        new_ct = _read_encrypted_key(engine, 1)
        recovered = Fernet(second_key.encode()).decrypt(new_ct.encode()).decode()
        assert recovered == plaintext


# ── Error paths ───────────────────────────────────────────────────────────────

class TestRotateErrors:
    def test_missing_env_file_exits(self, tmp_path):
        missing = tmp_path / "no_such.env"
        with pytest.raises(SystemExit) as exc_info:
            rotate(env_path=missing, db_url="sqlite:///:memory:", verbose=False)
        assert exc_info.value.code != 0

    def test_missing_field_encryption_key_exits(self, tmp_path):
        env_file = tmp_path / ".env"
        env_file.write_text("DATABASE_URL=sqlite:///:memory:\n")
        with pytest.raises(SystemExit) as exc_info:
            rotate(env_path=env_file, db_url="sqlite:///:memory:", verbose=False)
        assert exc_info.value.code != 0

    def test_db_failure_leaves_env_in_transition_state(self, tmp_path):
        """If the DB transaction fails, .env has NEW,OLD so both keys work."""
        old_key = Fernet.generate_key().decode()
        f = Fernet(old_key.encode())
        plaintext = "key-that-should-survive"
        ciphertext = f.encrypt(plaintext.encode()).decode()

        db_url, engine = _make_db(tmp_path)
        _insert_user(engine, user_id=1, encrypted_key=ciphertext)
        env_file = _make_env(tmp_path, old_key, db_url)

        # Patch engine.begin() to raise after Phase 1 has written the .env.
        # We do this by patching create_engine inside rotate_keys to return
        # a mock whose .begin() raises.
        real_engine = create_engine(db_url, connect_args={"check_same_thread": False})

        call_count = {"n": 0}

        class _FailingEngine:
            def connect(self):
                # First call (SELECT) goes through so Phase 1 fires.
                return real_engine.connect()

            def begin(self):
                raise RuntimeError("Simulated DB failure")

        with patch("rotate_keys.create_engine", return_value=_FailingEngine()):
            with pytest.raises(SystemExit) as exc_info:
                rotate(env_path=env_file, db_url=db_url, verbose=False)

        assert exc_info.value.code != 0

        # .env must be in the transition state: NEW_KEY,OLD_KEY
        transition = _current_field_key(env_file)
        assert "," in transition
        parts = [p.strip() for p in transition.split(",")]
        assert old_key in parts  # old key still present for backward compat

        # The old key must still decrypt the DB value (DB was not changed)
        db_ct = _read_encrypted_key(engine, 1)
        assert db_ct == ciphertext  # unchanged
        recovered = Fernet(old_key.encode()).decrypt(db_ct.encode()).decode()
        assert recovered == plaintext

        # The transition-state MultiFernet must also work
        multi = MultiFernet([Fernet(k.encode()) for k in parts])
        assert multi.decrypt(db_ct.encode()).decode() == plaintext

    def test_invalid_fernet_key_in_env_exits(self, tmp_path):
        db_url = "sqlite:///:memory:"
        env_file = tmp_path / ".env"
        env_file.write_text(
            f"DATABASE_URL={db_url}\nFIELD_ENCRYPTION_KEY=not-a-valid-fernet-key\n"
        )
        with pytest.raises(SystemExit) as exc_info:
            rotate(env_path=env_file, db_url=db_url, verbose=False)
        assert exc_info.value.code != 0
