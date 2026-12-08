"""Logging configuration tests.

httpx logs every request URL at INFO ("HTTP Request: GET <url> ..."), and the
OpenWeatherMap URLs carry the appid API key. setup_logging must keep the
httpx/httpcore loggers at WARNING whatever LOG_LEVEL is set to.
"""

import logging

import httpx
import pytest

from app.logging_config import setup_logging


@pytest.fixture
def restore_logging():
    """Snapshot and restore global logging state that setup_logging mutates."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    saved_levels = {name: logging.getLogger(name).level for name in ("httpx", "httpcore")}
    yield
    for handler in root.handlers:
        if handler not in saved_handlers:
            handler.close()
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    for name, level in saved_levels.items():
        logging.getLogger(name).setLevel(level)


@pytest.mark.parametrize("log_level", ["INFO", "DEBUG"])
def test_httpx_request_urls_with_api_key_are_not_logged(
    log_level, tmp_path, caplog, restore_logging
):
    setup_logging(log_file=str(tmp_path / "app.log"), log_level=log_level)
    # setup_logging clears root handlers, which detaches caplog's handler too.
    logging.getLogger().addHandler(caplog.handler)
    caplog.set_level(logging.INFO)

    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING
    # The app's own loggers still follow LOG_LEVEL.
    assert logging.getLogger("app.weather").getEffectiveLevel() <= logging.INFO

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        client.get(
            "https://api.openweathermap.org/data/3.0/onecall",
            params={"lat": "51.5", "lon": "-0.1", "appid": "SECRET123"},
        )

    # Positive control: capture is live, so an empty result below is meaningful.
    logging.getLogger("app.weather").info("control record")
    assert any(r.getMessage() == "control record" for r in caplog.records)

    leaked = [r for r in caplog.records if "SECRET123" in r.getMessage()]
    assert leaked == []
    assert "SECRET123" not in (tmp_path / "app.log").read_text(encoding="utf-8")


# ── Defense in depth: the sensitive-data filter scrubs OWM URLs ──────────────
# Even if a future log call includes an OpenWeatherMap URL (in the message, its
# args or a traceback), the file handler must not write the appid value, nor
# the q/lat/lon location values of an OWM URL.

GEO_URL = "https://api.openweathermap.org/geo/1.0/direct?q=Faketown&limit=1&appid=SECRET123"
ONECALL_URL = (
    "https://api.openweathermap.org/data/3.0/onecall"
    "?lat=12.345&lon=-67.891&appid=SECRET123&units=imperial"
)


def _file_logging(tmp_path, caplog):
    log_file = tmp_path / "app.log"
    setup_logging(log_file=str(log_file), log_level="DEBUG")
    logging.getLogger().addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG)
    return log_file


def _flushed_text(log_file) -> str:
    for handler in logging.getLogger().handlers:
        handler.flush()
    return log_file.read_text(encoding="utf-8")


def test_scrubs_owm_url_passed_as_message_arg(tmp_path, caplog, restore_logging):
    log_file = _file_logging(tmp_path, caplog)
    logging.getLogger("app.weather").warning("GET %s failed", GEO_URL)
    content = _flushed_text(log_file)
    assert "SECRET123" not in content
    assert "Faketown" not in content
    # The rest of the URL and message survive, so the log stays useful.
    assert "GET https://api.openweathermap.org/geo/1.0/direct?q=[REDACTED]&limit=1&appid=[REDACTED] failed" in content


def test_scrubs_owm_url_inside_a_traceback(tmp_path, caplog, restore_logging):
    log_file = _file_logging(tmp_path, caplog)
    request = httpx.Request("GET", ONECALL_URL)
    response = httpx.Response(401, request=request)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError:
        logging.getLogger("app.weather").exception("fetch failed")
    content = _flushed_text(log_file)
    assert "HTTPStatusError" in content  # the traceback itself is still written
    assert "SECRET123" not in content
    assert "12.345" not in content
    assert "-67.891" not in content
    assert "lat=[REDACTED]&lon=[REDACTED]&appid=[REDACTED]&units=imperial" in content


def test_scrubs_appid_outside_an_owm_url(tmp_path, caplog, restore_logging):
    log_file = _file_logging(tmp_path, caplog)
    logging.getLogger("app").info("query was appid=SECRET123&x=1")
    content = _flushed_text(log_file)
    assert "SECRET123" not in content
    assert "appid=[REDACTED]&x=1" in content


def test_leaves_unrelated_messages_and_args_alone(tmp_path, caplog, restore_logging):
    log_file = _file_logging(tmp_path, caplog)
    # q= outside an OWM URL is not location data and is kept.
    logging.getLogger("app").info("search %s returned %d rows", "https://example.org/?q=tomato", 3)
    content = _flushed_text(log_file)
    assert "search https://example.org/?q=tomato returned 3 rows" in content


def test_scrub_sensitive_text_unit():
    from app.logging_config import scrub_sensitive_text

    assert scrub_sensitive_text(GEO_URL) == (
        "https://api.openweathermap.org/geo/1.0/direct?q=[REDACTED]&limit=1&appid=[REDACTED]"
    )
    assert scrub_sensitive_text("for url 'http://API.OpenWeatherMap.org/x?APPID=k1&lat=1&lon=2'") == (
        "for url 'http://API.OpenWeatherMap.org/x?APPID=[REDACTED]&lat=[REDACTED]&lon=[REDACTED]'"
    )
    assert scrub_sensitive_text("nothing sensitive here") == "nothing sensitive here"
