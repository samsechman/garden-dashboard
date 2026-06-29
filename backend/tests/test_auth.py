"""
Tests for Step 3 — Auth System.

Covers:
- User registration (success, duplicate username, invalid inputs)
- Login (success, wrong password, non-existent user)
- Logout (clears cookies, session ends)
- Account lockout (5 failures → lock, lock blocks correct password, counter resets)
- Lockout-before-password-check invariant (counter must not increment while locked)
- Lockout expiry (past locked_until clears on next login attempt)
- Protected routes (valid cookie, missing cookie, invalid cookie, expired cookie)
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# conftest.py sets environment variables before any app import.
from app.database import Base, get_db
from app.main import app
from app.models.user import User

# ── Isolated in-memory test database ─────────────────────────────────────────
# StaticPool ensures all connections share one in-memory SQLite database so
# that tables created in setup are visible to the request handlers.
_TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=_TEST_ENGINE)


def _get_test_db():
    db = _TestingSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _fresh_db():
    """Create all tables before each test, drop them afterwards."""
    Base.metadata.create_all(bind=_TEST_ENGINE)
    app.dependency_overrides[get_db] = _get_test_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)


client = TestClient(app, raise_server_exceptions=False)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _register(username: str = "alice", password: str = "ValidPass1") -> dict:
    r = client.post("/auth/register", json={"username": username, "password": password})
    return r


def _login(username: str = "alice", password: str = "ValidPass1") -> dict:
    r = client.post("/auth/login", json={"username": username, "password": password})
    return r


def _token(username: str = "alice", password: str = "ValidPass1") -> None:
    """Register, login, and store session cookies in the module-level client."""
    _register(username, password)
    _login(username, password)


def _db_user(username: str = "alice") -> User:
    db = _TestingSession()
    try:
        return db.query(User).filter(User.username == username).first()
    finally:
        db.close()


def _set_locked_until(username: str, dt: datetime) -> None:
    db = _TestingSession()
    try:
        user = db.query(User).filter(User.username == username).first()
        user.locked_until = dt
        db.commit()
    finally:
        db.close()


# ── Registration ──────────────────────────────────────────────────────────────

class TestRegistration:
    def test_success_returns_201(self):
        r = _register()
        assert r.status_code == 201

    def test_success_response_contains_username(self):
        r = _register()
        assert r.json()["username"] == "alice"

    def test_success_response_contains_default_zone(self):
        r = _register()
        assert r.json()["zone"] == "6a"

    def test_hashed_password_not_in_response(self):
        r = _register()
        assert "password" not in r.json()
        assert "hashed" not in r.json()

    def test_duplicate_username_returns_400(self):
        _register("bob")
        r = _register("bob")
        assert r.status_code == 400

    def test_username_too_short_returns_422(self):
        r = client.post("/auth/register", json={"username": "ab", "password": "ValidPass1"})
        assert r.status_code == 422

    def test_username_too_long_returns_422(self):
        r = client.post("/auth/register", json={"username": "a" * 51, "password": "ValidPass1"})
        assert r.status_code == 422

    def test_username_invalid_chars_returns_422(self):
        r = client.post("/auth/register", json={"username": "bad name!", "password": "ValidPass1"})
        assert r.status_code == 422

    def test_password_too_short_returns_422(self):
        r = client.post("/auth/register", json={"username": "alice", "password": "short"})
        assert r.status_code == 422

    def test_password_too_long_returns_422(self):
        r = client.post("/auth/register", json={"username": "alice", "password": "x" * 129})
        assert r.status_code == 422

    def test_validation_error_body_is_generic(self):
        r = client.post("/auth/register", json={"username": "ab", "password": "ValidPass1"})
        # The validation error handler returns a generic message
        assert r.json()["detail"] == "Invalid request data."


# ── Login ─────────────────────────────────────────────────────────────────────

class TestLogin:
    def test_correct_credentials_returns_200(self):
        _register()
        r = _login()
        assert r.status_code == 200

    def test_correct_credentials_sets_httponly_access_token_cookie(self):
        _register()
        r = _login()
        assert "access_token" in r.cookies
        # httpOnly cookies are not accessible via JS; verify the Set-Cookie header
        set_cookie = r.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie

    def test_correct_credentials_sets_csrf_token_cookie(self):
        _register()
        r = _login()
        assert "csrf_token" in r.cookies

    def test_correct_credentials_returns_user_response(self):
        _register()
        r = _login()
        data = r.json()
        assert data["username"] == "alice"
        assert "id" in data
        assert "zone" in data
        assert "created_at" in data
        # access_token must NOT appear in the body
        assert "access_token" not in data
        assert "token_type" not in data

    def test_wrong_password_returns_401(self):
        _register()
        r = _login(password="WrongPass!")
        assert r.status_code == 401

    def test_nonexistent_user_returns_401(self):
        r = _login(username="nobody")
        assert r.status_code == 401

    def test_wrong_password_and_nonexistent_same_error(self):
        _register()
        r_wrong = _login(password="WrongPass!")
        r_none = _login(username="nobody")
        assert r_wrong.json()["detail"] == r_none.json()["detail"]

    def test_error_message_is_generic(self):
        r = _login(username="nobody")
        assert r.json()["detail"] == "Invalid credentials."


# ── Logout ────────────────────────────────────────────────────────────────────

class TestLogout:
    def test_logout_without_auth_returns_401(self):
        # logout now requires a valid session — unauthenticated calls are rejected
        r = client.post("/auth/logout")
        assert r.status_code == 401

    def test_logout_returns_correct_body(self):
        _register()
        _login()
        r = client.post("/auth/logout")
        assert r.json() == {"detail": "Logged out."}

    def test_logout_clears_access_token_cookie(self):
        _register()
        _login()
        r = client.post("/auth/logout")
        # Server instructs browser to clear the cookie (Max-Age=0 or expires in past)
        set_cookie_headers = r.headers.get_list("set-cookie") if hasattr(r.headers, "get_list") else [r.headers.get("set-cookie", "")]
        # The cookie jar on the client should be cleared after delete_cookie
        assert client.cookies.get("access_token") in (None, "")

    def test_logout_ends_session(self):
        _register()
        _login()
        client.post("/auth/logout")
        # After logout the protected endpoint must return 401
        r = client.get("/auth/me")
        assert r.status_code == 401


# ── Lockout ───────────────────────────────────────────────────────────────────

class TestLockout:
    def _fail_n_times(self, username: str, n: int) -> None:
        for _ in range(n):
            client.post("/auth/login", json={"username": username, "password": "BadPass!"})

    def test_five_failures_lock_account(self):
        _register()
        self._fail_n_times("alice", 5)
        # Sixth attempt with WRONG password — should still be 401 (locked)
        r = _login(password="BadPass!")
        assert r.status_code == 401
        # Verify lock is set in DB
        user = _db_user()
        assert user.locked_until is not None

    def test_lock_blocks_correct_password(self):
        _register()
        self._fail_n_times("alice", 5)
        # Correct password should STILL fail while locked
        r = _login(password="ValidPass1")
        assert r.status_code == 401

    def test_lock_error_same_as_wrong_password(self):
        """Locked and wrong-password errors must be indistinguishable."""
        _register()
        self._fail_n_times("alice", 5)
        r_locked = _login(password="ValidPass1")
        _register("bob")
        r_wrong = _login("bob", password="WrongPass!")
        assert r_locked.json()["detail"] == r_wrong.json()["detail"]

    def test_lockout_check_before_password_counter_does_not_increment(self):
        """
        While locked, the attempt counter must NOT increase.
        This confirms the code returns before reaching the password-check branch
        (and its counter-increment logic).
        """
        _register()
        self._fail_n_times("alice", 5)
        attempts_after_lock = _db_user().failed_login_attempts

        # Another attempt while locked (wrong password)
        _login(password="BadPass!")

        attempts_after_attempt_while_locked = _db_user().failed_login_attempts
        assert attempts_after_attempt_while_locked == attempts_after_lock

    def test_fewer_than_five_failures_do_not_lock(self):
        _register()
        self._fail_n_times("alice", 4)
        r = _login(password="ValidPass1")
        assert r.status_code == 200

    def test_successful_login_resets_failure_counter(self):
        _register()
        self._fail_n_times("alice", 4)
        _login(password="ValidPass1")  # correct — resets counter
        user = _db_user()
        assert user.failed_login_attempts == 0
        assert user.locked_until is None

    def test_counter_resets_then_can_fail_again(self):
        """After a successful login, the account can absorb another 4 failures."""
        _register()
        self._fail_n_times("alice", 4)
        _login(password="ValidPass1")  # resets counter
        self._fail_n_times("alice", 4)
        # 4 more failures should NOT lock
        r = _login(password="ValidPass1")
        assert r.status_code == 200

    def test_lock_expires_and_login_succeeds(self):
        """Set locked_until to the past; next login should clear the lock and succeed."""
        _register()
        self._fail_n_times("alice", 5)
        # Backdate the lock expiry
        _set_locked_until("alice", datetime.now(timezone.utc) - timedelta(minutes=20))
        r = _login(password="ValidPass1")
        assert r.status_code == 200

    def test_lock_expires_resets_db_fields(self):
        _register()
        self._fail_n_times("alice", 5)
        _set_locked_until("alice", datetime.now(timezone.utc) - timedelta(minutes=20))
        _login(password="ValidPass1")
        user = _db_user()
        assert user.failed_login_attempts == 0
        assert user.locked_until is None


# ── Protected routes ──────────────────────────────────────────────────────────

class TestProtectedRoutes:
    def test_valid_cookie_returns_200(self):
        _token()  # registers, logs in — stores cookies in client.cookies
        r = client.get("/auth/me")
        assert r.status_code == 200

    def test_me_returns_correct_username(self):
        _token()
        r = client.get("/auth/me")
        assert r.json()["username"] == "alice"

    def test_missing_cookie_returns_401(self):
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me")
        assert r.status_code == 401

    def test_invalid_cookie_returns_401(self):
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me", cookies={"access_token": "not.a.real.token"})
        assert r.status_code == 401

    def test_wrong_signature_returns_401(self):
        _token()
        token = client.cookies.get("access_token")
        tampered = token[:-4] + "xxxx"
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me", cookies={"access_token": tampered})
        assert r.status_code == 401

    def test_expired_cookie_returns_401(self):
        import os
        _register()
        expired_payload = {
            "sub": "1",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
            "iat": datetime.now(timezone.utc) - timedelta(minutes=61),
            "type": "access",
        }
        expired_token = jwt.encode(
            expired_payload,
            os.environ["JWT_SECRET_KEY"],
            algorithm=os.environ.get("JWT_ALGORITHM", "HS256"),
        )
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me", cookies={"access_token": expired_token})
        assert r.status_code == 401

    def test_error_response_is_generic(self):
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me", cookies={"access_token": "bad.token.here"})
        assert "traceback" not in r.text.lower()
        assert "jose" not in r.text.lower()


# ── Session revocation ────────────────────────────────────────────────────────

class TestSessionRevocation:
    def test_new_user_has_token_version_zero(self):
        _register()
        user = _db_user()
        assert user.token_version == 0

    def test_token_from_before_logout_is_rejected(self):
        """Token issued at login is invalidated after logout."""
        _register()
        _login()
        pre_logout_token = client.cookies.get("access_token")
        client.post("/auth/logout")

        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me", cookies={"access_token": pre_logout_token})
        assert r.status_code == 401

    def test_fresh_login_after_logout_works(self):
        """After logout, a new login issues a valid token."""
        _register()
        _login()
        client.post("/auth/logout")
        _login()
        r = client.get("/auth/me")
        assert r.status_code == 200
        assert r.json()["username"] == "alice"

    def test_logout_without_session_returns_401(self):
        """POST /auth/logout with no cookie present must return 401."""
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.post("/auth/logout")
        assert r.status_code == 401
