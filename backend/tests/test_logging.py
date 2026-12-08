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
