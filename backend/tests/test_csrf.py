"""CSRFMiddleware: double-submit check on authenticated mutations.

A POST/PUT/PATCH/DELETE carrying an access_token cookie must send an
X-CSRF-Token header equal to the csrf_token cookie; otherwise 403. The
comparison is constant-time (hmac.compare_digest); these tests pin that the
accept/reject outcome is the same as a plain equality check in every case,
including missing values, different lengths and non-ASCII header bytes.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app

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
    Base.metadata.create_all(bind=_TEST_ENGINE)
    app.dependency_overrides[get_db] = _get_test_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)


client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def session() -> dict:
    client.post("/auth/register", json={"username": "alice", "password": "ValidPass1"})
    r = client.post("/auth/login", json={"username": "alice", "password": "ValidPass1"})
    tokens = {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]}
    # The client's jar keeps the login cookies; clear it so each test sends
    # exactly the cookies it names.
    client.cookies.clear()
    return tokens


def _patch_settings(cookies: dict, headers: dict | None = None):
    return client.patch("/settings", json={"location": "Faketown"}, cookies=cookies, headers=headers or {})


def _assert_csrf_rejected(r):
    assert r.status_code == 403
    assert r.json() == {"detail": "CSRF validation failed."}


def test_matching_token_is_accepted(session):
    r = _patch_settings(session, {"X-CSRF-Token": session["csrf_token"]})
    assert r.status_code == 200


def test_same_length_wrong_token_is_rejected(session):
    token = session["csrf_token"]
    wrong = ("A" if token[0] != "A" else "B") + token[1:]
    assert len(wrong) == len(token) and wrong != token
    _assert_csrf_rejected(_patch_settings(session, {"X-CSRF-Token": wrong}))


def test_missing_header_is_rejected(session):
    _assert_csrf_rejected(_patch_settings(session))


def test_empty_header_is_rejected(session):
    _assert_csrf_rejected(_patch_settings(session, {"X-CSRF-Token": ""}))


def test_different_length_token_is_rejected(session):
    _assert_csrf_rejected(_patch_settings(session, {"X-CSRF-Token": session["csrf_token"] + "x"}))
    _assert_csrf_rejected(_patch_settings(session, {"X-CSRF-Token": session["csrf_token"][:-1]}))


def test_missing_csrf_cookie_is_rejected_even_with_header(session):
    cookies = {"access_token": session["access_token"]}
    _assert_csrf_rejected(_patch_settings(cookies, {"X-CSRF-Token": session["csrf_token"]}))


def test_empty_csrf_cookie_and_empty_header_is_rejected(session):
    cookies = {"access_token": session["access_token"], "csrf_token": ""}
    _assert_csrf_rejected(_patch_settings(cookies, {"X-CSRF-Token": ""}))


def test_non_ascii_header_is_rejected_not_a_server_error(session):
    # hmac.compare_digest raises TypeError for non-ASCII str; the middleware
    # must still answer 403 (as the former `!=` check did), not 500.
    header = ("é" + session["csrf_token"][1:]).encode("latin-1")
    _assert_csrf_rejected(_patch_settings(session, {"X-CSRF-Token": header}))


def test_without_access_cookie_the_check_does_not_apply(session):
    # No session cookie: CSRF is not enforced, authentication fails instead.
    r = _patch_settings({"csrf_token": session["csrf_token"]})
    assert r.status_code == 401


def test_auth_paths_are_exempt(session):
    # /auth/ is exempt by design: logout with a session cookie and no header.
    r = client.post("/auth/logout", cookies=session)
    assert r.status_code == 200
