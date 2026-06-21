"""
Tests for Step 4 — User Settings.

Covers:
- GET /settings returns zone and has_api_key (never the key itself)
- Default zone is 6a on registration
- PATCH /settings updates zone (all 18 valid zones accepted)
- Invalid zone is rejected with 422
- Zone change persists and is returned on subsequent GETs
- Saving an API key sets has_api_key = True
- The API key plaintext is NEVER present in any HTTP response
- The DB stores the encrypted value, not the plaintext
- Clearing the API key (api_key = "") sets has_api_key = False
- Sending no fields in PATCH changes nothing
- Both endpoints require authentication
- One user cannot see or change another user's settings
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.user import User
from app.schemas.settings import VALID_ZONES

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

_PASSWORD = "GardenPass1"


def _register_and_login(username: str = "gardener") -> dict:
    client.post("/auth/register", json={"username": username, "password": _PASSWORD})
    r = client.post("/auth/login", json={"username": username, "password": _PASSWORD})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _db_user(username: str = "gardener") -> User:
    db = _TestingSession()
    try:
        return db.query(User).filter(User.username == username).first()
    finally:
        db.close()


# ── GET /settings ─────────────────────────────────────────────────────────────

class TestGetSettings:
    def test_requires_auth(self):
        assert client.get("/settings").status_code == 401

    def test_returns_200(self):
        h = _register_and_login()
        assert client.get("/settings", headers=h).status_code == 200

    def test_default_zone_is_6a(self):
        h = _register_and_login()
        r = client.get("/settings", headers=h)
        assert r.json()["zone"] == "6a"

    def test_has_api_key_false_initially(self):
        h = _register_and_login()
        r = client.get("/settings", headers=h)
        assert r.json()["has_api_key"] is False

    def test_returns_username(self):
        h = _register_and_login()
        r = client.get("/settings", headers=h)
        assert r.json()["username"] == "gardener"

    def test_api_key_not_in_response(self):
        h = _register_and_login()
        r = client.get("/settings", headers=h)
        body = r.json()
        assert "api_key" not in body
        assert "encrypted_api_key" not in body
        assert "password" not in body


# ── PATCH /settings ───────────────────────────────────────────────────────────

class TestPatchSettings:
    def test_requires_auth(self):
        r = client.patch("/settings", json={"zone": "7a"})
        assert r.status_code == 401

    def test_update_zone(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"zone": "7b"}, headers=h)
        assert r.status_code == 200
        assert r.json()["zone"] == "7b"

    def test_zone_change_persists(self):
        h = _register_and_login()
        client.patch("/settings", json={"zone": "5a"}, headers=h)
        r = client.get("/settings", headers=h)
        assert r.json()["zone"] == "5a"

    def test_all_valid_zones_accepted(self):
        h = _register_and_login()
        for zone in VALID_ZONES:
            r = client.patch("/settings", json={"zone": zone}, headers=h)
            assert r.status_code == 200, f"Zone {zone!r} was unexpectedly rejected"
            assert r.json()["zone"] == zone

    def test_invalid_zone_rejected(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"zone": "12a"}, headers=h)
        assert r.status_code == 422

    def test_zone_empty_string_rejected(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"zone": ""}, headers=h)
        assert r.status_code == 422

    def test_no_fields_changes_nothing(self):
        h = _register_and_login()
        r = client.patch("/settings", json={}, headers=h)
        assert r.status_code == 200
        assert r.json()["zone"] == "6a"
        assert r.json()["has_api_key"] is False


# ── API key storage ───────────────────────────────────────────────────────────

class TestApiKeyStorage:
    _PLAINTEXT_KEY = "owm_abc123testkey"

    def test_set_api_key_returns_200(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        assert r.status_code == 200

    def test_set_api_key_sets_has_api_key_true(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        r = client.get("/settings", headers=h)
        assert r.json()["has_api_key"] is True

    def test_api_key_never_in_patch_response(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        assert self._PLAINTEXT_KEY not in r.text
        assert "api_key" not in r.json()
        assert "encrypted_api_key" not in r.json()

    def test_api_key_never_in_get_response(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        r = client.get("/settings", headers=h)
        assert self._PLAINTEXT_KEY not in r.text
        assert "api_key" not in r.json()
        assert "encrypted_api_key" not in r.json()

    def test_api_key_never_in_me_endpoint(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        r = client.get("/auth/me", headers=h)
        assert self._PLAINTEXT_KEY not in r.text
        assert "encrypted_api_key" not in r.text

    def test_db_stores_encrypted_value(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        user = _db_user()
        assert user.encrypted_api_key is not None
        assert user.encrypted_api_key != self._PLAINTEXT_KEY

    def test_db_encrypted_value_is_fernet_format(self):
        """Fernet tokens start with 'gAAA' (version byte 0x80 in base64)."""
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        user = _db_user()
        assert user.encrypted_api_key.startswith("gAAA")

    def test_clear_api_key(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        r = client.patch("/settings", json={"api_key": ""}, headers=h)
        assert r.json()["has_api_key"] is False

    def test_clear_api_key_removes_from_db(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        client.patch("/settings", json={"api_key": ""}, headers=h)
        user = _db_user()
        assert user.encrypted_api_key is None

    def test_replace_api_key(self):
        h = _register_and_login()
        client.patch("/settings", json={"api_key": "first_key_abc"}, headers=h)
        client.patch("/settings", json={"api_key": "second_key_xyz"}, headers=h)
        user = _db_user()
        assert user.encrypted_api_key is not None
        # The stored encrypted value should NOT contain either plaintext
        assert "first_key_abc" not in user.encrypted_api_key
        assert "second_key_xyz" not in user.encrypted_api_key

    def test_api_key_too_long_rejected(self):
        h = _register_and_login()
        r = client.patch("/settings", json={"api_key": "x" * 257}, headers=h)
        assert r.status_code == 422

    def test_sending_no_api_key_field_keeps_existing(self):
        """Omitting api_key from PATCH must not clear a stored key."""
        h = _register_and_login()
        client.patch("/settings", json={"api_key": self._PLAINTEXT_KEY}, headers=h)
        client.patch("/settings", json={"zone": "8a"}, headers=h)
        r = client.get("/settings", headers=h)
        assert r.json()["has_api_key"] is True


# ── User isolation ────────────────────────────────────────────────────────────

class TestUserIsolation:
    def test_users_see_own_settings(self):
        h1 = _register_and_login("alice")
        h2 = _register_and_login("bob")
        client.patch("/settings", json={"zone": "9a"}, headers=h1)
        client.patch("/settings", json={"zone": "4b"}, headers=h2)
        assert client.get("/settings", headers=h1).json()["zone"] == "9a"
        assert client.get("/settings", headers=h2).json()["zone"] == "4b"

    def test_api_key_isolated_between_users(self):
        h1 = _register_and_login("alice")
        h2 = _register_and_login("bob")
        client.patch("/settings", json={"api_key": "alice_secret_key"}, headers=h1)
        r = client.get("/settings", headers=h2)
        assert r.json()["has_api_key"] is False
        assert "alice_secret_key" not in r.text
