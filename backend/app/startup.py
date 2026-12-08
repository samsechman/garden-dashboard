"""
startup.py — Pre-flight checks that run before the ASGI app begins serving.

Keeping these in a separate module makes them independently testable without
importing the full FastAPI application object.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import Settings


def check_production_https(settings: "Settings") -> None:
    """Refuse to start if ENV=production and TLS certificate files are missing.

    Skipped when TLS_TERMINATED_BY_PROXY is true: the reverse proxy holds the
    certificate and the app serves plain HTTP behind it, so no cert files are
    needed here.

    The pydantic Settings validator already ensures that SSL_CERTFILE and
    SSL_KEYFILE are non-empty strings when ENV=production.  This function
    provides a second layer of defence: it verifies the files actually exist
    as readable paths on the filesystem so the operator gets a clear error
    message instead of a cryptic uvicorn TLS failure.

    Raises:
        RuntimeError: if ENV=production and either cert file is not found.
    """
    if settings.ENV != "production" or settings.TLS_TERMINATED_BY_PROXY:
        return

    for path_str, var_name in (
        (settings.SSL_CERTFILE, "SSL_CERTFILE"),
        (settings.SSL_KEYFILE, "SSL_KEYFILE"),
    ):
        if not Path(path_str).is_file():
            raise RuntimeError(
                f"Cannot start in production mode: {var_name} file not found at "
                f"{path_str!r}.  Ensure the file exists and is readable by the "
                "service user.  See README.md for HTTPS setup instructions.  "
                "Set TLS_TERMINATED_BY_PROXY=true if a reverse proxy terminates "
                "HTTPS, or ENV=development to start without TLS (local "
                "development only)."
            )
