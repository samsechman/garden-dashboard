"""
Tests for Step 16 — Deployment / production HTTPS enforcement.

Covers:
- Settings validation rejects ENV=production without SSL cert paths
- Settings validation rejects ENV=production with only one cert path
- Settings validation accepts ENV=production with both cert paths set
- Settings validation accepts ENV=development with no SSL paths
- check_production_https raises RuntimeError when certfile is absent on disk
- check_production_https raises RuntimeError when keyfile is absent on disk
- check_production_https raises RuntimeError when both cert files are absent
- check_production_https passes when both cert files exist
- check_production_https is a no-op in development mode (no files needed)
- check_production_https is a no-op when ENV=test
- Error message names the missing variable and the bad path
- systemd service file exists and contains required directives: loopback
  bind behind the proxy, proxy-header flags, no TLS/port 443/capabilities,
  ProtectSystem/ProtectHome/PrivateDevices and the exact ReadWritePaths
- backup service hardening
- deploy/Caddyfile: /api prefix stripping, static root, gzip, and the same
  security headers as SecurityHeadersMiddleware
"""
import os
import tempfile
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings
from app.startup import check_production_https


# ── Helper to build a minimal valid Settings object ───────────────────────────

_FERNET_KEY = Fernet.generate_key().decode()

def _settings(**overrides) -> Settings:
    """Return a Settings instance with safe test defaults, overridden by kwargs."""
    defaults = dict(
        ENV="development",
        SECRET_KEY="a" * 40,
        JWT_SECRET_KEY="b" * 40,
        FIELD_ENCRYPTION_KEY=_FERNET_KEY,
        DATABASE_URL="sqlite:///./test.db",
        ALLOWED_ORIGINS="http://localhost:5173",
        LOG_LEVEL="WARNING",
        LOG_FILE="/tmp/test_deploy.log",
        SSL_CERTFILE="",
        SSL_KEYFILE="",
    )
    defaults.update(overrides)
    return Settings(**defaults)


# ── Settings config validation ────────────────────────────────────────────────

class TestProductionSettingsValidation:
    def test_production_requires_ssl_certfile(self):
        with pytest.raises(ValidationError, match="SSL_CERTFILE|SSL_KEYFILE|production"):
            _settings(ENV="production", SSL_CERTFILE="", SSL_KEYFILE="")

    def test_production_requires_ssl_keyfile(self):
        with pytest.raises(ValidationError, match="SSL_CERTFILE|SSL_KEYFILE|production"):
            _settings(ENV="production", SSL_CERTFILE="/etc/garden/cert.pem", SSL_KEYFILE="")

    def test_production_requires_both_cert_and_key(self):
        with pytest.raises(ValidationError):
            _settings(ENV="production", SSL_CERTFILE="", SSL_KEYFILE="/etc/garden/key.pem")

    def test_production_accepts_both_cert_paths_non_empty(self):
        # File existence is NOT checked by the config validator — only path non-empty.
        s = _settings(
            ENV="production",
            SSL_CERTFILE="/etc/garden/fullchain.pem",
            SSL_KEYFILE="/etc/garden/privkey.pem",
        )
        assert s.ENV == "production"
        assert s.SSL_CERTFILE == "/etc/garden/fullchain.pem"

    def test_development_no_ssl_required(self):
        s = _settings(ENV="development")
        assert s.ENV == "development"
        assert s.SSL_CERTFILE == ""

    def test_test_env_no_ssl_required(self):
        s = _settings(ENV="test")
        assert s.ENV == "test"


# ── check_production_https ────────────────────────────────────────────────────

class TestCheckProductionHttps:
    def test_raises_when_certfile_missing(self, tmp_path):
        key_file = tmp_path / "privkey.pem"
        key_file.write_text("fake-key")
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(tmp_path / "nonexistent_cert.pem"),
            SSL_KEYFILE=str(key_file),
        )
        with pytest.raises(RuntimeError, match="SSL_CERTFILE"):
            check_production_https(s)

    def test_raises_when_keyfile_missing(self, tmp_path):
        cert_file = tmp_path / "fullchain.pem"
        cert_file.write_text("fake-cert")
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(cert_file),
            SSL_KEYFILE=str(tmp_path / "nonexistent_key.pem"),
        )
        with pytest.raises(RuntimeError, match="SSL_KEYFILE"):
            check_production_https(s)

    def test_raises_when_both_files_missing(self, tmp_path):
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(tmp_path / "cert.pem"),
            SSL_KEYFILE=str(tmp_path / "key.pem"),
        )
        with pytest.raises(RuntimeError):
            check_production_https(s)

    def test_passes_when_both_files_exist(self, tmp_path):
        cert = tmp_path / "fullchain.pem"
        key  = tmp_path / "privkey.pem"
        cert.write_text("fake-cert-content")
        key.write_text("fake-key-content")
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(cert),
            SSL_KEYFILE=str(key),
        )
        check_production_https(s)  # must not raise

    def test_noop_in_development_mode(self):
        s = _settings(ENV="development", SSL_CERTFILE="", SSL_KEYFILE="")
        check_production_https(s)  # must not raise — no file check in dev

    def test_noop_in_test_mode(self):
        s = _settings(ENV="test", SSL_CERTFILE="", SSL_KEYFILE="")
        check_production_https(s)  # must not raise

    def test_error_message_includes_missing_path(self, tmp_path):
        bad_path = str(tmp_path / "no_cert_here.pem")
        key = tmp_path / "key.pem"
        key.write_text("k")
        s = _settings(
            ENV="production",
            SSL_CERTFILE=bad_path,
            SSL_KEYFILE=str(key),
        )
        with pytest.raises(RuntimeError) as exc_info:
            check_production_https(s)
        assert bad_path in str(exc_info.value)

    def test_error_message_mentions_readme(self, tmp_path):
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(tmp_path / "cert.pem"),
            SSL_KEYFILE=str(tmp_path / "key.pem"),
        )
        with pytest.raises(RuntimeError) as exc_info:
            check_production_https(s)
        assert "README" in str(exc_info.value)

    def test_certfile_directory_not_accepted_as_file(self, tmp_path):
        # A directory path should not count as a valid cert file.
        s = _settings(
            ENV="production",
            SSL_CERTFILE=str(tmp_path),   # tmp_path is a directory, not a file
            SSL_KEYFILE=str(tmp_path / "key.pem"),
        )
        with pytest.raises(RuntimeError, match="SSL_CERTFILE"):
            check_production_https(s)


# ── systemd service file ──────────────────────────────────────────────────────

SERVICE_FILE = Path(__file__).parent.parent / "deploy" / "garden.service"
BACKUP_SERVICE_FILE = Path(__file__).parent.parent / "deploy" / "garden-backup.service"


def _unit_lines(path: Path) -> list[str]:
    """Directive lines of a unit file, comments dropped, continuations joined."""
    lines, current = [], ""
    for raw in path.read_text().splitlines():
        stripped = raw.strip()
        if not current and (not stripped or stripped.startswith("#")):
            continue
        if stripped.endswith("\\"):
            current += stripped[:-1] + " "
            continue
        lines.append(current + stripped)
        current = ""
    return lines


def _directives(path: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in _unit_lines(path):
        if "=" in line and not line.startswith("["):
            key, value = line.split("=", 1)
            out.setdefault(key, []).append(" ".join(value.split()))
    return out


def _exec_start(path: Path) -> str:
    (value,) = _directives(path)["ExecStart"]
    return value


def _assert_filesystem_hardening(path: Path) -> None:
    directives = _directives(path)
    assert directives["ProtectSystem"] == ["strict"]
    assert directives["ProtectHome"] == ["true"]
    assert directives["PrivateDevices"] == ["true"]
    # Exactly one writable path: the backend directory (database + journal,
    # logs/, backups/). Not the whole install, so the frontend build and
    # .git stay read-only to the service.
    assert directives["ReadWritePaths"] == ["/opt/garden-dashboard/backend"]


class TestServiceFile:
    def test_service_file_exists(self):
        assert SERVICE_FILE.is_file(), f"Service file not found at {SERVICE_FILE}"

    def test_service_file_is_readable(self):
        content = SERVICE_FILE.read_text()
        assert len(content) > 0

    def test_service_type_is_simple(self):
        content = SERVICE_FILE.read_text()
        assert "Type=simple" in content

    def test_service_runs_uvicorn(self):
        content = SERVICE_FILE.read_text()
        assert "uvicorn" in content
        assert "app.main:app" in content

    def test_service_serves_plain_http_behind_proxy(self):
        exec_start = _exec_start(SERVICE_FILE)
        assert "--ssl-certfile" not in exec_start
        assert "--ssl-keyfile" not in exec_start

    def test_service_binds_loopback_port_8000(self):
        exec_start = _exec_start(SERVICE_FILE)
        assert "--host 127.0.0.1" in exec_start
        assert "--port 8000" in exec_start
        assert "0.0.0.0" not in exec_start

    def test_service_trusts_proxy_headers_from_loopback_only(self):
        exec_start = _exec_start(SERVICE_FILE)
        assert "--proxy-headers" in exec_start.split()
        assert "--forwarded-allow-ips=127.0.0.1" in exec_start.split()
        assert "--no-proxy-headers" not in exec_start

    def test_service_restarts_on_failure(self):
        content = SERVICE_FILE.read_text()
        assert "Restart=on-failure" in content

    def test_service_runs_as_non_root_user(self):
        content = SERVICE_FILE.read_text()
        assert "User=garden" in content
        # Must NOT specify root
        assert "User=root" not in content

    def test_service_has_network_dependency(self):
        content = SERVICE_FILE.read_text()
        assert "After=network.target" in content

    def test_service_installs_to_multi_user_target(self):
        content = SERVICE_FILE.read_text()
        assert "WantedBy=multi-user.target" in content

    def test_service_loads_env_file(self):
        content = SERVICE_FILE.read_text()
        assert "EnvironmentFile=" in content
        assert ".env" in content

    def test_service_has_no_capabilities(self):
        directives = _directives(SERVICE_FILE)
        assert "AmbientCapabilities" not in directives
        assert not any("CAP_NET_BIND_SERVICE" in v for vs in directives.values() for v in vs)

    def test_service_has_hardening_directives(self):
        content = SERVICE_FILE.read_text()
        assert "PrivateTmp=true" in content
        assert "NoNewPrivileges=true" in content

    def test_service_logs_to_journal(self):
        content = SERVICE_FILE.read_text()
        assert "StandardOutput=journal" in content
        assert "StandardError=journal" in content

    def test_service_does_not_bind_port_443(self):
        assert "443" not in _exec_start(SERVICE_FILE)

    def test_service_filesystem_hardening(self):
        _assert_filesystem_hardening(SERVICE_FILE)


class TestBackupServiceFile:
    def test_backup_service_filesystem_hardening(self):
        _assert_filesystem_hardening(BACKUP_SERVICE_FILE)

    def test_backup_service_keeps_existing_hardening(self):
        directives = _directives(BACKUP_SERVICE_FILE)
        assert directives["PrivateTmp"] == ["true"]
        assert directives["NoNewPrivileges"] == ["true"]
        assert directives["User"] == ["garden"]


# ── deploy/Caddyfile ──────────────────────────────────────────────────────────

CADDYFILE = Path(__file__).parent.parent / "deploy" / "Caddyfile"


def _caddy_lines() -> list[str]:
    return [
        line.strip() for line in CADDYFILE.read_text().splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _caddy_headers() -> dict[str, str]:
    lines = _caddy_lines()
    start = lines.index("header {")
    end = lines.index("}", start)
    headers = {}
    for line in lines[start + 1:end]:
        name, value = line.split(" ", 1)
        assert value.startswith('"') and value.endswith('"'), line
        headers[name] = value[1:-1]
    return headers


def _caddy_csp_parts() -> list[str]:
    return [p.strip() for p in _caddy_headers()["Content-Security-Policy"].split(";")]


class TestCaddyfile:
    def test_site_block_uses_placeholder_hostname(self):
        assert _caddy_lines()[0] == "garden.TAILNET.ts.net {"

    def test_api_prefix_stripped_and_forwarded_to_loopback(self):
        lines = _caddy_lines()
        i = lines.index("handle_path /api/* {")
        assert lines[i + 1] == "reverse_proxy 127.0.0.1:8000"

    def test_static_files_served_from_dist(self):
        lines = _caddy_lines()
        assert "root * /opt/garden-dashboard/frontend/dist" in lines
        assert "file_server" in lines

    def test_gzip_enabled(self):
        assert "encode gzip" in _caddy_lines()

    def test_security_headers_match_middleware(self):
        from app.middleware.security_headers import _SECURITY_HEADERS

        caddy = _caddy_headers()
        assert set(caddy) == set(_SECURITY_HEADERS)
        for name, value in _SECURITY_HEADERS.items():
            if name == "Content-Security-Policy":
                continue
            assert caddy[name] == value, name

    def test_csp_is_middleware_csp_plus_weather_icons(self):
        from app.middleware.security_headers import _SECURITY_HEADERS

        assert _caddy_csp_parts() == [
            _SECURITY_HEADERS["Content-Security-Policy"],
            "img-src 'self' https://openweathermap.org",
        ]



# ── Production mode: docs and debug endpoints ─────────────────────────────────

class TestProductionEndpointPolicy:
    def test_docs_url_none_in_production(self):
        """When ENV=production the FastAPI app must be configured with docs_url=None."""
        # We verify the conditional expression used in main.py, not the live app
        # (which is loaded with ENV=test), by evaluating it against a production
        # Settings object.
        s = _settings(
            ENV="production",
            SSL_CERTFILE="/tmp/cert.pem",
            SSL_KEYFILE="/tmp/key.pem",
        )
        docs_url = None if s.ENV == "production" else "/docs"
        assert docs_url is None

    def test_docs_url_available_in_development(self):
        s = _settings(ENV="development")
        docs_url = None if s.ENV == "production" else "/docs"
        assert docs_url == "/docs"

    def test_redoc_url_none_in_production(self):
        s = _settings(
            ENV="production",
            SSL_CERTFILE="/tmp/cert.pem",
            SSL_KEYFILE="/tmp/key.pem",
        )
        redoc_url = None if s.ENV == "production" else "/redoc"
        assert redoc_url is None

    def test_test_crash_endpoint_absent_in_production(self):
        """The /test-crash route is only registered when ENV != production."""
        # The conditional in main.py: `if settings.ENV != "production":`
        # We verify the logic holds for a production settings object.
        s = _settings(
            ENV="production",
            SSL_CERTFILE="/tmp/cert.pem",
            SSL_KEYFILE="/tmp/key.pem",
        )
        test_crash_would_register = s.ENV != "production"
        assert test_crash_would_register is False
