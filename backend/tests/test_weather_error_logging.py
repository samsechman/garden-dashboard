"""Regression tests: a failed OpenWeatherMap call must not log the API key or
the user's location.

httpx's HTTPStatusError message carries the full request URL, and the OWM
URLs hold the key (appid=…) and the location (q=…). get_weather_for_user used
to log the caught exception with its traceback plus location=%r. For each
failure kind (401, 429, 500, timeout, connection error) these tests drive the
real fetch_weather through a mocked httpx transport and check:

- no captured log record's message, args or traceback text contains the key
  or the location (records are captured before any handler filter runs, so
  this tests what the code logs, not what the filter masks);
- the log file written through setup_logging contains neither;
- GET /weather still answers 200 with available=False, reason="api_error",
  and its body contains neither.
"""
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.logging_config import setup_logging
from app.main import app
from app.weather.cache import get_weather_cache

KEY = "SECRET123"
LOCATION = "Faketown"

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
    get_weather_cache().invalidate_all()
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)
    get_weather_cache().invalidate_all()


@pytest.fixture
def isolated_root_logging():
    """Snapshot and restore the root logger and the httpx logger levels."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    saved_levels = {name: logging.getLogger(name).level for name in ("httpx", "httpcore")}
    yield root
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    for name, level in saved_levels.items():
        logging.getLogger(name).setLevel(level)


client = TestClient(app, raise_server_exceptions=False)

FAILURES = ["401", "429", "500", "timeout", "connect_error"]


def _owm_failure(kind: str):
    def handler(request: httpx.Request) -> httpx.Response:
        if kind == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if kind == "connect_error":
            raise httpx.ConnectError("[Errno 61] Connection refused", request=request)
        return httpx.Response(int(kind), json={"cod": int(kind), "message": "error"})

    return handler


@pytest.fixture
def owm_fails(monkeypatch):
    """Route fetch_weather's httpx.AsyncClient through a failing mock transport."""
    real_client = httpx.AsyncClient

    def install(kind: str) -> None:
        transport = httpx.MockTransport(_owm_failure(kind))

        class _MockedAsyncClient(real_client):
            def __init__(self, **kwargs):
                super().__init__(transport=transport, **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", _MockedAsyncClient)

    monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", KEY)
    return install


def _login_with_location() -> dict:
    client.post("/auth/register", json={"username": "alice", "password": "ValidPass1"})
    r = client.post("/auth/login", json={"username": "alice", "password": "ValidPass1"})
    session = {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]}
    auth = {"cookies": session, "headers": {"X-CSRF-Token": session["csrf_token"]}}
    assert client.patch("/settings", json={"location": LOCATION}, **auth).status_code == 200
    return auth


def _record_texts(record: logging.LogRecord) -> list[str]:
    texts = [record.getMessage(), repr(record.args), record.exc_text or "", record.stack_info or ""]
    if record.exc_info:
        texts.append(logging.Formatter().formatException(record.exc_info))
    return texts


@pytest.mark.parametrize("kind", FAILURES)
def test_failed_fetch_logs_neither_key_nor_location(kind, owm_fails, caplog, isolated_root_logging):
    auth = _login_with_location()
    owm_fails(kind)
    # Capture records before any handler filter can rewrite them. httpx's own
    # request log is pinned to WARNING as setup_logging does in production
    # (covered by test_httpx_request_urls_with_api_key_are_not_logged), so
    # what remains is what the app itself logs.
    isolated_root_logging.handlers[:] = [caplog.handler]
    caplog.set_level(logging.DEBUG)
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)

    r = client.get("/weather", **auth)

    # Same graceful behavior as before: weather unavailable, no error status.
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is False
    assert body["reason"] == "api_error"
    assert KEY not in r.text
    assert LOCATION not in r.text

    failure_records = [rec for rec in caplog.records if "OWM fetch failed" in rec.getMessage()]
    assert len(failure_records) == 1, "the failure is still logged, once"
    for rec in caplog.records:
        for text in _record_texts(rec):
            assert KEY not in text, f"API key in log record from {rec.name}: {rec.getMessage()!r}"
            assert LOCATION not in text, f"location in log record from {rec.name}"


@pytest.mark.parametrize(
    "kind, expected",
    [
        ("401", ("HTTPStatusError", "401")),
        ("429", ("HTTPStatusError", "429")),
        ("500", ("HTTPStatusError", "500")),
        ("timeout", ("ReadTimeout", "n/a")),
        ("connect_error", ("ConnectError", "n/a")),
    ],
)
def test_failure_log_names_exception_class_and_status_without_traceback(
    kind, expected, owm_fails, caplog, isolated_root_logging
):
    auth = _login_with_location()
    owm_fails(kind)
    isolated_root_logging.handlers[:] = [caplog.handler]
    caplog.set_level(logging.DEBUG)

    client.get("/weather", **auth)

    [rec] = [rec for rec in caplog.records if "OWM fetch failed" in rec.getMessage()]
    class_name, status = expected
    assert class_name in rec.getMessage()
    assert f"HTTP status {status}" in rec.getMessage()
    assert rec.exc_info is None
    assert rec.levelno == logging.ERROR


@pytest.mark.parametrize("kind", FAILURES)
def test_failed_fetch_log_file_has_neither_key_nor_location(kind, owm_fails, tmp_path, isolated_root_logging):
    auth = _login_with_location()
    owm_fails(kind)
    log_file = tmp_path / "garden.log"
    setup_logging(log_file=str(log_file), log_level="DEBUG")

    r = client.get("/weather", **auth)
    assert r.json()["reason"] == "api_error"

    for handler in logging.getLogger().handlers:
        handler.flush()
    content = log_file.read_text(encoding="utf-8")
    assert "OWM fetch failed" in content  # positive control: the file is being written
    assert KEY not in content
    assert LOCATION not in content
