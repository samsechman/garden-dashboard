"""Characterization tests for JWT handling.

Written against the python-jose implementation BEFORE the move to PyJWT, and
kept unchanged afterwards: they pin the externally visible behaviour of
create_access_token / decode_access_token / get_current_user so the library
swap cannot change who is let in.

Tokens are built by hand (hmac + base64url + json) so these tests depend on
neither JWT library.
"""

import base64
import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import jwt_utils
from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.user import User

_TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=_TEST_ENGINE)

INVALID = "Invalid or expired token."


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


# ── Helpers ───────────────────────────────────────────────────────────────────

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64json(obj) -> str:
    return _b64(json.dumps(obj, separators=(",", ":")).encode())


def _unb64json(segment: str):
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


_HASHES = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}


def _make_token(payload, secret=None, alg="HS256") -> str:
    """Build a JWT by hand. alg='none' produces an unsigned token."""
    secret = settings.JWT_SECRET_KEY if secret is None else secret
    signing_input = f"{_b64json({'alg': alg, 'typ': 'JWT'})}.{_b64json(payload)}"
    if alg == "none":
        return signing_input + "."
    sig = hmac.new(secret.encode(), signing_input.encode(), _HASHES[alg]).digest()
    return f"{signing_input}.{_b64(sig)}"


def _register_and_login(username="alice", password="ValidPass1") -> tuple[TestClient, User]:
    c = TestClient(app, raise_server_exceptions=False)
    c.post("/auth/register", json={"username": username, "password": password})
    r = c.post("/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    db = _TestingSession()
    try:
        user = db.query(User).filter(User.username == username).first()
    finally:
        db.close()
    return c, user


def _register(username="alice", password="ValidPass1") -> User:
    c, user = _register_and_login(username, password)
    c.close()
    return user


def _claims(user: User, **overrides) -> dict:
    now = int(time.time())
    claims = {
        "sub": str(user.id),
        "ver": user.token_version,
        "exp": now + 3600,
        "iat": now,
        "type": "access",
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not _DROP}


_DROP = object()


def _me(token: str):
    with TestClient(app, raise_server_exceptions=False) as fresh:
        return fresh.get("/auth/me", cookies={"access_token": token})


def _assert_rejected(r):
    assert r.status_code == 401
    assert r.json() == {"detail": INVALID}


# ── (a) Valid tokens ──────────────────────────────────────────────────────────

class TestValidToken:
    def test_login_cookie_authenticates_me(self):
        c, _ = _register_and_login()
        r = c.get("/auth/me")
        assert r.status_code == 200
        assert r.json()["username"] == "alice"

    def test_issued_token_claims_and_header(self):
        c, user = _register_and_login()
        token = c.cookies.get("access_token")
        payload = jwt_utils.decode_access_token(token)
        assert set(payload) == {"sub", "ver", "exp", "iat", "type"}
        assert payload["sub"] == str(user.id)
        assert isinstance(payload["sub"], str)
        assert payload["ver"] == 0
        assert payload["type"] == "access"
        assert isinstance(payload["exp"], int) and isinstance(payload["iat"], int)
        assert payload["exp"] - payload["iat"] == settings.JWT_EXPIRY_MINUTES * 60
        assert abs(payload["iat"] - time.time()) < 60
        assert _unb64json(token.split(".")[0]) == {"alg": "HS256", "typ": "JWT"}

    def test_hand_built_hs256_token_authenticates(self):
        user = _register()
        r = _me(_make_token(_claims(user)))
        assert r.status_code == 200
        assert r.json()["username"] == "alice"

    def test_token_selects_the_right_user(self):
        _register("alice")
        bob = _register("bobby")
        r = _me(_make_token(_claims(bob)))
        assert r.status_code == 200
        assert r.json()["username"] == "bobby"


# ── (b) Expiry ────────────────────────────────────────────────────────────────

class TestExpiry:
    def test_expired_token_rejected(self):
        user = _register()
        now = int(time.time())
        _assert_rejected(_me(_make_token(_claims(user, exp=now - 60, iat=now - 3660))))

    def test_no_leeway_a_few_seconds_past_exp_is_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, exp=int(time.time()) - 5))))

    def test_decode_raises_jwterror_on_expired(self):
        user = _register()
        token = _make_token(_claims(user, exp=int(time.time()) - 60))
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(token)


# ── (c) Signature / malformed ─────────────────────────────────────────────────

class TestSignatureAndMalformed:
    def test_tampered_signature_rejected(self):
        c, _ = _register_and_login()
        token = c.cookies.get("access_token")
        head, body, sig = token.split(".")
        flipped = ("A" if sig[0] != "A" else "B") + sig[1:]
        _assert_rejected(_me(f"{head}.{body}.{flipped}"))

    def test_tampered_payload_rejected(self):
        # Keep bobby's valid signature but swap the payload to claim alice.
        alice = _register("alice")
        c, _ = _register_and_login("bobby")
        head, _, sig = c.cookies.get("access_token").split(".")
        forged_body = _b64json(_claims(alice))
        _assert_rejected(_me(f"{head}.{forged_body}.{sig}"))

    def test_other_secret_rejected(self):
        user = _register()
        token = _make_token(_claims(user), secret="a-completely-different-secret-of-sufficient-length")
        _assert_rejected(_me(token))
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(token)

    @pytest.mark.parametrize(
        "token",
        ["not.a.real.token", "garbage", "a.b", "a.b.c", "...", "eyJhbGciOiJIUzI1NiJ9"],
    )
    def test_malformed_rejected(self, token):
        _register()
        _assert_rejected(_me(token))
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(token)

    def test_payload_not_a_json_object_rejected(self):
        _register()
        _assert_rejected(_me(_make_token(["1", 0])))

    def test_missing_cookie_is_not_authenticated(self):
        with TestClient(app, raise_server_exceptions=False) as fresh:
            r = fresh.get("/auth/me")
        assert r.status_code == 401
        assert r.json() == {"detail": "Not authenticated."}


# ── (d) Token version / revocation ────────────────────────────────────────────

class TestTokenVersion:
    def test_token_rejected_after_logout(self):
        c, _ = _register_and_login()
        old = c.cookies.get("access_token")
        assert c.post("/auth/logout").status_code == 200
        _assert_rejected(_me(old))

    def test_version_mismatch_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, ver=user.token_version + 1))))

    @pytest.mark.parametrize("bad_ver", [None, []], ids=["null", "list"])
    def test_non_scalar_version_rejected_not_500(self, bad_ver):
        # int(None) / int([]) raise TypeError; this used to escape as a 500.
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, ver=bad_ver))))

    def test_numeric_string_version_is_accepted(self):
        # Current behaviour: ver is passed through int(), so "0" matches 0.
        user = _register()
        assert _me(_make_token(_claims(user, ver="0"))).status_code == 200


# ── (e) Algorithm confusion ───────────────────────────────────────────────────

class TestAlgorithm:
    @pytest.mark.parametrize("alg", ["HS384", "HS512"])
    def test_other_hmac_algorithm_with_same_secret_rejected(self, alg):
        user = _register()
        token = _make_token(_claims(user), alg=alg)
        _assert_rejected(_me(token))
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(token)

    def test_unsigned_alg_none_rejected(self):
        user = _register()
        token = _make_token(_claims(user), alg="none")
        _assert_rejected(_me(token))
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(token)


# ── (f) Missing / odd claims ──────────────────────────────────────────────────

class TestClaims:
    def test_missing_exp_rejected(self):
        # Changed deliberately after the PyJWT migration: python-jose accepted
        # a token without exp (it never expired). exp is now required.
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, exp=_DROP))))

    def test_null_exp_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, exp=None))))

    def test_missing_sub_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, sub=_DROP))))

    def test_missing_ver_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, ver=_DROP))))

    def test_integer_sub_rejected(self):
        # python-jose already required sub to be a string, so no int-sub
        # tokens can exist in the wild.
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, sub=user.id))))

    def test_non_numeric_sub_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, sub="alice"))))

    def test_unknown_user_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, sub="999"))))

    def test_non_numeric_exp_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, exp="soon"))))

    def test_future_nbf_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, nbf=int(time.time()) + 3600))))

    def test_future_iat_is_accepted(self):
        # python-jose only checks iat is numeric; it does not reject a future
        # iat (relevant if the Pi's clock steps backwards after a token is issued).
        user = _register()
        assert _me(_make_token(_claims(user, iat=int(time.time()) + 3600))).status_code == 200

    def test_non_numeric_iat_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, iat="yesterday"))))

    def test_audience_claim_rejected(self):
        user = _register()
        _assert_rejected(_me(_make_token(_claims(user, aud="someone-else"))))


# ── (g) Legacy token fixture ──────────────────────────────────────────────────
# Generated on 2026-12-08 by the OLD code (python-jose 3.5.0) via
# app.auth.jwt_utils.create_access_token(user(id=1, token_version=0)) with the
# secret below and JWT_EXPIRY_MINUTES stretched so exp lands just after
# 2100-01-01T00:00:00Z. Valid until 2100-01-01T00:00:53Z (exp=4102444853);
# issued 2026-12-08T02:29:53Z (iat=1796696993). If this stops decoding,
# every session issued before the PyJWT migration would be logged out.

LEGACY_SECRET = "legacy-fixture-jwt-secret-used-only-by-this-test-0001"
LEGACY_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJzdWIiOiIxIiwidmVyIjowLCJleHAiOjQxMDI0NDQ4NTMsImlhdCI6MTc5NjY5Njk5MywidHlwZSI6ImFjY2VzcyJ9"
    ".bUJCENILH7QbbFLR8MrIuGM-V3nzn9RgcPlyUsm7h9Q"
)
LEGACY_CLAIMS = {"sub": "1", "ver": 0, "exp": 4102444853, "iat": 1796696993, "type": "access"}


class TestLegacyToken:
    def test_legacy_token_decodes(self, monkeypatch):
        monkeypatch.setattr(settings, "JWT_SECRET_KEY", LEGACY_SECRET)
        assert jwt_utils.decode_access_token(LEGACY_TOKEN) == LEGACY_CLAIMS

    def test_legacy_token_authenticates_user_1(self, monkeypatch):
        user = _register()
        assert user.id == 1 and user.token_version == 0
        monkeypatch.setattr(settings, "JWT_SECRET_KEY", LEGACY_SECRET)
        r = _me(LEGACY_TOKEN)
        assert r.status_code == 200
        assert r.json()["username"] == "alice"

    def test_legacy_token_rejected_with_wrong_secret(self):
        with pytest.raises(jwt_utils.JWTError):
            jwt_utils.decode_access_token(LEGACY_TOKEN)
