"""
Tests for Step 2 — Security Foundation.

Covers:
- All required security headers present on every response
- CORS blocks unknown origins; allows configured origins
- Global exception handler returns generic messages only
- Sensitive data never appears in error responses
"""
from fastapi.testclient import TestClient

# conftest.py has already set environment variables before this import.
from app.main import app

# raise_server_exceptions=False: 500s return as HTTP responses, not Python exceptions.
client = TestClient(app, raise_server_exceptions=False)

REQUIRED_HEADERS = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class TestSecurityHeaders:
    def test_xframe_options_on_health(self):
        r = client.get("/health")
        assert r.headers.get("X-Frame-Options") == "DENY"

    def test_xcontent_type_options_on_health(self):
        r = client.get("/health")
        assert r.headers.get("X-Content-Type-Options") == "nosniff"

    def test_csp_contains_self_on_health(self):
        r = client.get("/health")
        assert "default-src 'self'" in r.headers.get("Content-Security-Policy", "")

    def test_hsts_present_on_health(self):
        r = client.get("/health")
        hsts = r.headers.get("Strict-Transport-Security", "")
        assert "max-age=63072000" in hsts
        assert "includeSubDomains" in hsts

    def test_referrer_policy_on_health(self):
        r = client.get("/health")
        assert r.headers.get("Referrer-Policy") == "no-referrer"

    def test_security_headers_on_404(self):
        r = client.get("/nonexistent")
        for header, value in REQUIRED_HEADERS.items():
            assert r.headers.get(header) == value, f"Missing or wrong {header} on 404"

    def test_security_headers_on_500(self):
        r = client.get("/test-crash")
        assert r.status_code == 500
        for header, value in REQUIRED_HEADERS.items():
            assert r.headers.get(header) == value, f"Missing or wrong {header} on 500"


class TestGlobalErrorHandler:
    def test_crash_returns_500(self):
        r = client.get("/test-crash")
        assert r.status_code == 500

    def test_crash_response_is_generic(self):
        r = client.get("/test-crash")
        body = r.json()
        assert body["detail"] == "An internal error occurred."

    def test_crash_does_not_leak_exception_message(self):
        r = client.get("/test-crash")
        text = r.text.lower()
        assert "simulated unhandled" not in text
        assert "internal detail" not in text

    def test_crash_does_not_leak_traceback(self):
        r = client.get("/test-crash")
        text = r.text.lower()
        assert "traceback" not in text
        assert "runtimeerror" not in text

    def test_crash_does_not_leak_file_paths(self):
        r = client.get("/test-crash")
        text = r.text
        assert "/Users/" not in text
        assert "/home/" not in text


class TestCORS:
    def test_unknown_origin_not_reflected(self):
        r = client.get("/health", headers={"Origin": "http://evil.example.com"})
        acao = r.headers.get("access-control-allow-origin", "")
        assert acao != "http://evil.example.com"
        assert acao != "*"

    def test_allowed_origin_is_reflected(self):
        r = client.get("/health", headers={"Origin": "http://localhost:5173"})
        acao = r.headers.get("access-control-allow-origin", "")
        assert acao == "http://localhost:5173"

    def test_preflight_unknown_origin_blocked(self):
        r = client.options(
            "/health",
            headers={
                "Origin": "http://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        acao = r.headers.get("access-control-allow-origin", "")
        assert acao != "http://evil.example.com"
        assert acao != "*"
