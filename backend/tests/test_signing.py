"""
Tests for Step 10 — Request Signing Module.

Covers:
- RequestSigner.sign(): correct headers produced, timestamp is UTC epoch int,
  nonce is included, method is bound into the signature
- RequestSigner.verify(): accepts valid signatures
- Rejection reasons: expired (past), expired (future), wrong_key, bad_timestamp,
  invalid_signature (tampered sig), invalid_signature (wrong endpoint),
  invalid_signature (wrong secret), invalid_signature (wrong method),
  replay (nonce already seen)
- custom_timestamp / custom_nonce passthrough
- Boundary: exactly at max_age_seconds is accepted; one second over is rejected
- Constructor guards: empty key_id / empty secret raise ValueError
- Nonce store: replay of a valid request is rejected
- FastAPI dependency: accepts valid requests, rejects missing headers (including
  nonce), rejects expired, rejects tampered signature, rejects replay
- Anomaly logging: warnings emitted on every rejection including replay
"""
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dependencies.signing import require_signed_request
from app.signing import (
    KEY_ID_HEADER,
    MAX_AGE_SECONDS,
    NONCE_HEADER,
    SIGNATURE_HEADER,
    TIMESTAMP_HEADER,
    RequestSigner,
    SignatureResult,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _signer(key_id: str = "k", secret: str = "s") -> RequestSigner:
    return RequestSigner(key_id, secret)


def _signed_headers(
    method: str = "GET",
    endpoint: str = "/ep",
    key_id: str = "k",
    secret: str = "s",
    ts: int | None = None,
    nonce: str | None = None,
) -> dict[str, str]:
    return RequestSigner(key_id, secret).sign(method, endpoint, timestamp=ts, nonce=nonce)


# ── Constructor guards ────────────────────────────────────────────────────────

def test_empty_key_id_raises():
    with pytest.raises(ValueError, match="key_id"):
        RequestSigner("", "secret")


def test_empty_secret_raises():
    with pytest.raises(ValueError, match="secret"):
        RequestSigner("kid", "")


# ── sign() ────────────────────────────────────────────────────────────────────

def test_sign_includes_all_four_headers():
    headers = _signed_headers()
    assert TIMESTAMP_HEADER in headers
    assert KEY_ID_HEADER    in headers
    assert NONCE_HEADER     in headers
    assert SIGNATURE_HEADER in headers


def test_sign_key_id_matches():
    headers = RequestSigner("mykey", "sec").sign("GET", "/ep")
    assert headers[KEY_ID_HEADER] == "mykey"


def test_sign_timestamp_is_recent_epoch():
    headers = _signed_headers()
    ts = int(headers[TIMESTAMP_HEADER])
    assert abs(int(time.time()) - ts) < 5


def test_sign_custom_timestamp_used():
    ts = 1_700_000_000
    headers = _signed_headers(ts=ts)
    assert headers[TIMESTAMP_HEADER] == str(ts)


def test_sign_nonce_is_hex_string():
    headers = _signed_headers()
    nonce = headers[NONCE_HEADER]
    assert len(nonce) == 32  # secrets.token_hex(16) → 32 hex chars
    assert all(c in "0123456789abcdef" for c in nonce)


def test_sign_custom_nonce_used():
    headers = _signed_headers(nonce="fixed-nonce")
    assert headers[NONCE_HEADER] == "fixed-nonce"


def test_sign_signature_is_hex_string():
    headers = _signed_headers()
    sig = headers[SIGNATURE_HEADER]
    # SHA-256 hex digest is 64 lowercase hex characters
    assert len(sig) == 64
    assert all(c in "0123456789abcdef" for c in sig)


def test_sign_deterministic_with_same_timestamp_and_nonce():
    """With an explicit timestamp and nonce the signature is reproducible."""
    signer = _signer()
    ts = int(time.time())
    h1 = signer.sign("GET", "/ep", timestamp=ts, nonce="fixed")
    h2 = signer.sign("GET", "/ep", timestamp=ts, nonce="fixed")
    assert h1[SIGNATURE_HEADER] == h2[SIGNATURE_HEADER]


def test_sign_different_nonces_produce_different_signatures():
    signer = _signer()
    ts = int(time.time())
    h1 = signer.sign("GET", "/ep", timestamp=ts, nonce="nonce-1")
    h2 = signer.sign("GET", "/ep", timestamp=ts, nonce="nonce-2")
    assert h1[SIGNATURE_HEADER] != h2[SIGNATURE_HEADER]


def test_sign_different_endpoints_produce_different_signatures():
    signer = _signer()
    ts = int(time.time())
    n = "same-nonce"
    h1 = signer.sign("GET", "/ep1", timestamp=ts, nonce=n)
    h2 = signer.sign("GET", "/ep2", timestamp=ts, nonce=n)
    assert h1[SIGNATURE_HEADER] != h2[SIGNATURE_HEADER]


def test_sign_different_methods_produce_different_signatures():
    signer = _signer()
    ts = int(time.time())
    n = "same-nonce"
    h1 = signer.sign("GET",  "/ep", timestamp=ts, nonce=n)
    h2 = signer.sign("POST", "/ep", timestamp=ts, nonce=n)
    assert h1[SIGNATURE_HEADER] != h2[SIGNATURE_HEADER]


# ── verify() — accepted ───────────────────────────────────────────────────────

def test_verify_valid_signature_accepted():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert result.valid
    assert result.reason == "ok"


def test_verify_at_exactly_max_age_accepted():
    signer = RequestSigner("k", "s", max_age_seconds=60)
    ts = int(time.time()) - MAX_AGE_SECONDS  # exactly at the boundary
    h = signer.sign("GET", "/ep", timestamp=ts)
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert result.valid


# ── verify() — expired ────────────────────────────────────────────────────────

def test_verify_expired_past_rejected():
    signer = _signer()
    old_ts = int(time.time()) - (MAX_AGE_SECONDS + 1)
    h = signer.sign("GET", "/ep", timestamp=old_ts)
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "expired"


def test_verify_expired_future_rejected():
    signer = _signer()
    future_ts = int(time.time()) + (MAX_AGE_SECONDS + 1)
    h = signer.sign("GET", "/ep", timestamp=future_ts)
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "expired"


# ── verify() — wrong key ──────────────────────────────────────────────────────

def test_verify_wrong_key_id_rejected():
    signer_a = RequestSigner("key_a", "shared_secret")
    signer_b = RequestSigner("key_b", "shared_secret")
    h = signer_a.sign("GET", "/ep")
    result = signer_b.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "wrong_key"


# ── verify() — bad timestamp ──────────────────────────────────────────────────

def test_verify_non_numeric_timestamp_rejected():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("GET", "/ep", "not-a-number", h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "bad_timestamp"


def test_verify_empty_timestamp_rejected():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("GET", "/ep", "", h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "bad_timestamp"


def test_verify_float_string_timestamp_rejected():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("GET", "/ep", "1700000000.5", h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "bad_timestamp"


# ── verify() — invalid signature ──────────────────────────────────────────────

def test_verify_tampered_signature_rejected():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    tampered = h[SIGNATURE_HEADER][:-4] + "xxxx"
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], tampered)
    assert not result.valid
    assert result.reason == "invalid_signature"


def test_verify_wrong_endpoint_rejected():
    """Signature bound to /ep1 must not verify for /ep2."""
    signer = _signer()
    h = signer.sign("GET", "/ep1")
    result = signer.verify("GET", "/ep2", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "invalid_signature"


def test_verify_wrong_method_rejected():
    """Signature bound to GET must not verify for POST."""
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("POST", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "invalid_signature"


def test_verify_different_secrets_rejected():
    """Same key_id, different secret — sig produced by A must not verify with B."""
    signer_a = RequestSigner("shared_kid", "secret_a")
    signer_b = RequestSigner("shared_kid", "secret_b")
    h = signer_a.sign("GET", "/ep")
    result = signer_b.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "invalid_signature"


def test_verify_empty_signature_rejected():
    signer = _signer()
    h = signer.sign("GET", "/ep")
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], "")
    assert not result.valid
    assert result.reason == "invalid_signature"


# ── verify() — replay ─────────────────────────────────────────────────────────

def test_verify_replay_rejected():
    """Identical headers accepted on first use must be rejected on second use."""
    signer = _signer()
    h = signer.sign("GET", "/ep")
    r1 = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert r1.valid

    r2 = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not r2.valid
    assert r2.reason == "replay"


def test_verify_invalid_sig_does_not_consume_nonce():
    """
    A request with a bad signature must not store the nonce.  If it did, an
    attacker could pre-exhaust a valid nonce before the legitimate request arrives.
    """
    signer = _signer()
    h = signer.sign("GET", "/ep")

    # First call: valid nonce, bad signature — nonce NOT stored
    signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], "bad" + "a" * 61)

    # Second call: same nonce, correct signature — should still be accepted
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert result.valid


# ── Anomaly logging ───────────────────────────────────────────────────────────

def test_anomalies_emit_warnings(caplog):
    import logging
    signer = _signer()
    h = signer.sign("GET", "/ep")

    with caplog.at_level(logging.WARNING, logger="signing"):
        # expired
        old_ts = int(time.time()) - (MAX_AGE_SECONDS + 5)
        signer.verify("GET", "/ep", str(old_ts), "k", "any_nonce", "badsig")

        # wrong key
        signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], "wrong_key", h[NONCE_HEADER], h[SIGNATURE_HEADER])

        # invalid signature (nonce not yet consumed — HMAC check fails first)
        signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], "badsig" + "a" * 58)

    assert len(caplog.records) == 3
    reasons = [r.message for r in caplog.records]
    assert any("expired"           in m for m in reasons)
    assert any("wrong_key"         in m for m in reasons)
    assert any("invalid_signature" in m for m in reasons)


def test_replay_emits_warning(caplog):
    import logging
    signer = _signer()
    h = signer.sign("GET", "/ep")
    # Consume the nonce
    signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])

    with caplog.at_level(logging.WARNING, logger="signing"):
        signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])

    assert any("replay" in r.message for r in caplog.records)


def test_valid_request_emits_no_warnings(caplog):
    import logging
    signer = _signer()
    h = signer.sign("GET", "/ep")
    with caplog.at_level(logging.WARNING, logger="signing"):
        result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert result.valid
    assert len(caplog.records) == 0


# ── Custom max_age ────────────────────────────────────────────────────────────

def test_custom_max_age_respected():
    signer = RequestSigner("k", "s", max_age_seconds=10)
    ts = int(time.time()) - 11
    h = signer.sign("GET", "/ep", timestamp=ts)
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert not result.valid
    assert result.reason == "expired"


def test_custom_max_age_within_window_accepted():
    signer = RequestSigner("k", "s", max_age_seconds=120)
    ts = int(time.time()) - 90  # 90s old, well within 120s window
    h = signer.sign("GET", "/ep", timestamp=ts)
    result = signer.verify("GET", "/ep", h[TIMESTAMP_HEADER], h[KEY_ID_HEADER], h[NONCE_HEADER], h[SIGNATURE_HEADER])
    assert result.valid


# ── SignatureResult dataclass ─────────────────────────────────────────────────

def test_signature_result_is_frozen():
    r = SignatureResult(valid=True, reason="ok")
    with pytest.raises((AttributeError, TypeError)):
        r.valid = False  # type: ignore[misc]


# ── FastAPI dependency ────────────────────────────────────────────────────────

def _make_test_app(signer: RequestSigner) -> TestClient:
    """Build a minimal FastAPI app with one signed-protected GET endpoint."""
    _app = FastAPI()

    @_app.get("/protected", dependencies=[require_signed_request(signer)])
    def protected():
        return {"ok": True}

    return TestClient(_app, raise_server_exceptions=False)


def test_dependency_accepts_valid_request():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    r = tc.get("/protected", headers=h)
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_dependency_rejects_missing_all_headers():
    tc = _make_test_app(RequestSigner("dep_key", "dep_secret"))
    r = tc.get("/protected")
    assert r.status_code == 401


def test_dependency_rejects_missing_timestamp():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    del h[TIMESTAMP_HEADER]
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_missing_nonce():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    del h[NONCE_HEADER]
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_missing_signature():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    del h[SIGNATURE_HEADER]
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_expired_timestamp():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    old_ts = int(time.time()) - (MAX_AGE_SECONDS + 5)
    h = signer.sign("GET", "/protected", timestamp=old_ts)
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_tampered_signature():
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    h[SIGNATURE_HEADER] = "a" * 64
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_wrong_endpoint_signature():
    """Sig generated for /other must not pass the /protected route."""
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/other")
    r = tc.get("/protected", headers=h)
    assert r.status_code == 401


def test_dependency_rejects_replay():
    """The same signed request submitted twice must be rejected on the second attempt."""
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    h = signer.sign("GET", "/protected")
    r1 = tc.get("/protected", headers=h)
    assert r1.status_code == 200
    r2 = tc.get("/protected", headers=h)
    assert r2.status_code == 401


def test_dependency_missing_headers_logs_warning(caplog):
    import logging
    signer = RequestSigner("dep_key", "dep_secret")
    tc = _make_test_app(signer)
    with caplog.at_level(logging.WARNING, logger="signing"):
        tc.get("/protected")
    assert any("missing_headers" in r.message for r in caplog.records)
