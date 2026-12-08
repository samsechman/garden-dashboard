"""Settings.JWT_ALGORITHM validation: only HMAC algorithms may be configured."""

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings

_FERNET_KEY = Fernet.generate_key().decode()


def _settings(**overrides) -> Settings:
    values = dict(
        ENV="development",
        SECRET_KEY="a" * 40,
        JWT_SECRET_KEY="b" * 40,
        FIELD_ENCRYPTION_KEY=_FERNET_KEY,
        DATABASE_URL="sqlite:///:memory:",
    )
    values.update(overrides)
    # _env_file=None: ignore any developer .env so only these values count.
    return Settings(_env_file=None, **values)


def test_default_is_hs256(monkeypatch):
    monkeypatch.delenv("JWT_ALGORITHM", raising=False)
    assert _settings().JWT_ALGORITHM == "HS256"


@pytest.mark.parametrize("alg", ["HS256", "HS384", "HS512"])
def test_hmac_algorithms_load(alg):
    assert _settings(JWT_ALGORITHM=alg).JWT_ALGORITHM == alg


@pytest.mark.parametrize(
    "alg",
    ["none", "None", "NONE", "RS256", "ES256", "PS256", "EdDSA", "", " ", "hs256", "HS256 ", "HS1024"],
)
def test_other_values_refuse_to_load(alg):
    with pytest.raises(ValidationError, match="JWT_ALGORITHM must be one of HS256, HS384, HS512"):
        _settings(JWT_ALGORITHM=alg)


def test_invalid_value_from_environment_refuses_to_load(monkeypatch):
    # The real startup path: the value comes from the environment / .env.
    monkeypatch.setenv("JWT_ALGORITHM", "none")
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        _settings()
