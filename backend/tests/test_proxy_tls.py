"""
TLS terminated by a reverse proxy (TLS_TERMINATED_BY_PROXY).

The supported Pi setup puts Caddy in front of uvicorn: Caddy terminates HTTPS
and forwards /api/* to the app on 127.0.0.1:8000 over plain HTTP. The flag
lets ENV=production start without the app's own cert/key files. Everything
that exists because the browser talks HTTPS (Secure cookies, HSTS, SameSite)
must stay on in production whatever the flag says.

Covers:
- the config matrix: ENV x flag x cert paths
- the flag read from the environment as a boolean
- check_production_https with the flag
- the real app, started in a subprocess with ENV=production, the flag and no
  cert files: it starts, cookies are Secure + SameSite=strict + HttpOnly
  (access_token), HSTS is sent, /docs is absent
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings
from app.startup import check_production_https

_FERNET_KEY = Fernet.generate_key().decode()
_BACKEND_DIR = Path(__file__).resolve().parent.parent


def _settings(**overrides) -> Settings:
    defaults = dict(
        ENV="development",
        SECRET_KEY="a" * 40,
        JWT_SECRET_KEY="b" * 40,
        FIELD_ENCRYPTION_KEY=_FERNET_KEY,
        DATABASE_URL="sqlite:///:memory:",
        ALLOWED_ORIGINS="",
        LOG_LEVEL="WARNING",
        LOG_FILE="/tmp/test_proxy_tls.log",
        SSL_CERTFILE="",
        SSL_KEYFILE="",
    )
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


_CERTS = dict(SSL_CERTFILE="/etc/garden/fullchain.pem", SSL_KEYFILE="/etc/garden/privkey.pem")
_NO_CERTS = dict(SSL_CERTFILE="", SSL_KEYFILE="")


# ── Config matrix ─────────────────────────────────────────────────────────────

class TestConfigMatrix:
    def test_flag_defaults_to_false(self):
        assert _settings().TLS_TERMINATED_BY_PROXY is False

    def test_production_without_certs_and_without_flag_fails(self):
        # Match the validator's message, not just the field name: an unknown
        # field would also be named in pydantic's "extra_forbidden" error.
        with pytest.raises(ValidationError, match="unless TLS_TERMINATED_BY_PROXY=true"):
            _settings(ENV="production", TLS_TERMINATED_BY_PROXY=False, **_NO_CERTS)

    def test_production_with_only_one_cert_and_without_flag_fails(self):
        with pytest.raises(ValidationError, match="unless TLS_TERMINATED_BY_PROXY=true"):
            _settings(
                ENV="production", TLS_TERMINATED_BY_PROXY=False,
                SSL_CERTFILE="/etc/garden/fullchain.pem", SSL_KEYFILE="",
            )

    def test_production_without_certs_with_flag_passes(self):
        s = _settings(ENV="production", TLS_TERMINATED_BY_PROXY=True, **_NO_CERTS)
        assert s.ENV == "production"
        assert s.TLS_TERMINATED_BY_PROXY is True

    def test_production_with_certs_without_flag_passes(self):
        s = _settings(ENV="production", TLS_TERMINATED_BY_PROXY=False, **_CERTS)
        assert s.SSL_CERTFILE == "/etc/garden/fullchain.pem"

    def test_production_with_certs_and_flag_passes(self):
        s = _settings(ENV="production", TLS_TERMINATED_BY_PROXY=True, **_CERTS)
        assert s.TLS_TERMINATED_BY_PROXY is True

    @pytest.mark.parametrize("env", ["development", "test"])
    @pytest.mark.parametrize("flag", [False, True])
    @pytest.mark.parametrize("certs", [_NO_CERTS, _CERTS], ids=["no-certs", "certs"])
    def test_non_production_unaffected_by_flag(self, env, flag, certs):
        s = _settings(ENV=env, TLS_TERMINATED_BY_PROXY=flag, **certs)
        assert s.ENV == env
        check_production_https(s)  # never checks files outside production

    @pytest.mark.parametrize("raw, expected", [
        ("true", True), ("True", True), ("1", True),
        ("false", False), ("0", False),
    ])
    def test_flag_read_from_environment(self, monkeypatch, raw, expected):
        monkeypatch.setenv("TLS_TERMINATED_BY_PROXY", raw)
        s = _settings(ENV="production", **_CERTS)
        assert s.TLS_TERMINATED_BY_PROXY is expected

    def test_flag_from_environment_lets_production_start_without_certs(self, monkeypatch):
        monkeypatch.setenv("TLS_TERMINATED_BY_PROXY", "true")
        s = _settings(ENV="production", **_NO_CERTS)
        assert s.TLS_TERMINATED_BY_PROXY is True

    def test_invalid_flag_value_rejected(self, monkeypatch):
        monkeypatch.setenv("TLS_TERMINATED_BY_PROXY", "maybe")
        with pytest.raises(ValidationError, match="TLS_TERMINATED_BY_PROXY"):
            _settings(ENV="production", **_NO_CERTS)


# ── check_production_https ────────────────────────────────────────────────────

class TestCheckProductionHttpsWithFlag:
    def test_flag_skips_cert_file_check(self):
        s = _settings(ENV="production", TLS_TERMINATED_BY_PROXY=True, **_NO_CERTS)
        check_production_https(s)  # must not raise

    def test_flag_skips_check_even_if_cert_paths_point_nowhere(self, tmp_path):
        s = _settings(
            ENV="production", TLS_TERMINATED_BY_PROXY=True,
            SSL_CERTFILE=str(tmp_path / "missing.pem"),
            SSL_KEYFILE=str(tmp_path / "missing-key.pem"),
        )
        check_production_https(s)  # the files are unused behind the proxy

    def test_without_flag_missing_files_still_refused(self, tmp_path):
        s = _settings(
            ENV="production", TLS_TERMINATED_BY_PROXY=False,
            SSL_CERTFILE=str(tmp_path / "missing.pem"),
            SSL_KEYFILE=str(tmp_path / "missing-key.pem"),
        )
        with pytest.raises(RuntimeError, match="TLS_TERMINATED_BY_PROXY"):
            check_production_https(s)


# ── The real app in production behind a proxy ─────────────────────────────────

_APP_PROBE = textwrap.dedent("""
    import json
    from fastapi.testclient import TestClient
    from app.main import app

    out = {}
    with TestClient(app) as client:  # runs the lifespan: check_production_https
        r = client.post("/auth/register", json={"username": "proxyuser", "password": "proxy-pass-123"})
        out["register_status"] = r.status_code
        r = client.post("/auth/login", json={"username": "proxyuser", "password": "proxy-pass-123"})
        out["login_status"] = r.status_code
        out["set_cookie"] = r.headers.get_list("set-cookie")
        out["login_hsts"] = r.headers.get("strict-transport-security")
        r = client.get("/health")
        out["health_status"] = r.status_code
        out["health_hsts"] = r.headers.get("strict-transport-security")
        out["docs_status"] = client.get("/docs").status_code
    print("PROBE" + json.dumps(out))
""")


def _run_app_in_production(tmp_path: Path, **extra_env: str) -> subprocess.CompletedProcess:
    env = {
        k: v for k, v in os.environ.items()
        # Start from a clean slate: conftest sets ENV=test etc. in this process.
        if k not in {
            "ENV", "SECRET_KEY", "JWT_SECRET_KEY", "FIELD_ENCRYPTION_KEY",
            "ALLOWED_ORIGINS", "DATABASE_URL", "LOG_LEVEL", "LOG_FILE",
            "SSL_CERTFILE", "SSL_KEYFILE", "TLS_TERMINATED_BY_PROXY", "BACKUP_DIR",
        }
    }
    env.update(
        ENV="production",
        SECRET_KEY="s" * 40,
        JWT_SECRET_KEY="j" * 40,
        FIELD_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        ALLOWED_ORIGINS="",
        # Temporary database and log in tmp_path; never backend/garden.db.
        DATABASE_URL=f"sqlite:///{tmp_path / 'proxy.db'}",
        LOG_LEVEL="WARNING",
        LOG_FILE=str(tmp_path / "logs" / "garden.log"),
        PYTHONPATH=str(_BACKEND_DIR),
    )
    env.update(extra_env)
    # cwd=tmp_path: no .env file there, so only the variables above apply.
    return subprocess.run(
        [sys.executable, "-c", _APP_PROBE],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )


def _probe_result(proc: subprocess.CompletedProcess) -> dict:
    assert proc.returncode == 0, proc.stderr[-3000:]
    line = next(l for l in proc.stdout.splitlines() if l.startswith("PROBE"))
    return json.loads(line[len("PROBE"):])


@pytest.fixture(scope="module")
def probe(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("proxy_prod")
    return _probe_result(_run_app_in_production(tmp_path, TLS_TERMINATED_BY_PROXY="true"))


class TestProductionBehindProxy:

    def test_app_starts_in_production_without_cert_files(self, probe):
        assert probe["health_status"] == 200
        assert probe["register_status"] == 201
        assert probe["login_status"] == 200

    def test_session_cookies_still_secure(self, probe):
        cookies = {c.split("=", 1)[0]: c for c in probe["set_cookie"]}
        assert set(cookies) == {"access_token", "csrf_token"}
        for name, header in cookies.items():
            attrs = [a.strip().lower() for a in header.split(";")]
            assert "secure" in attrs, f"{name} lost Secure: {header}"
            assert "samesite=strict" in attrs, f"{name} lost SameSite=strict: {header}"
        assert "httponly" in [a.strip().lower() for a in cookies["access_token"].split(";")]

    def test_hsts_still_sent(self, probe):
        assert probe["health_hsts"] == "max-age=63072000; includeSubDomains"
        assert probe["login_hsts"] == "max-age=63072000; includeSubDomains"

    def test_docs_still_disabled(self, probe):
        assert probe["docs_status"] == 404

    def test_production_without_flag_or_certs_refuses_to_start(self, tmp_path):
        proc = _run_app_in_production(tmp_path)
        assert proc.returncode != 0
        assert "TLS_TERMINATED_BY_PROXY" in proc.stderr
        assert not (tmp_path / "proxy.db").exists()
