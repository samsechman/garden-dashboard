from typing import List

from cryptography.fernet import Fernet, MultiFernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    # Application
    ENV: str = "development"

    # Security keys
    SECRET_KEY: str
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_MINUTES: int = 60

    # Database
    DATABASE_URL: str = "sqlite:///./garden.db"

    # Field encryption — comma-separated Fernet keys; first key encrypts new data,
    # all keys can decrypt (enables zero-downtime rotation in step 15).
    # Generate a key: python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    FIELD_ENCRYPTION_KEY: str

    # Weather
    OPENWEATHER_API_KEY: str = ""

    # CORS — stored as a comma-separated string, parsed into a list via property
    ALLOWED_ORIGINS: str = "http://localhost:5173"

    # HTTPS (production only). Either uvicorn serves TLS itself with these
    # files, or TLS_TERMINATED_BY_PROXY=true says a reverse proxy in front
    # (Caddy, see deploy/Caddyfile) terminates HTTPS and the app serves plain
    # HTTP on loopback. The flag changes only which of the two is required at
    # startup: the Secure cookie flag, HSTS and SameSite depend on ENV alone,
    # because the browser still talks HTTPS.
    SSL_CERTFILE: str = ""
    SSL_KEYFILE: str = ""
    TLS_TERMINATED_BY_PROXY: bool = False

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FILE: str = "logs/garden.log"

    # Backup storage directory (relative to backend/). Daily archives contain a
    # consistent DB snapshot and a copy of .env (encryption + JWT keys) — apply
    # the same access controls here that you use for .env itself. For real
    # disaster-recovery protection, point this at storage on a separate physical
    # device from the SD card (USB drive, network share, etc.) — the default is
    # a safe working starting point but does NOT protect against the SD card itself
    # failing.
    BACKUP_DIR: str = "./backups"

    @field_validator("SECRET_KEY", "JWT_SECRET_KEY")
    @classmethod
    def validate_key_length(cls, v: str, info) -> str:
        if len(v) < 32:
            raise ValueError(f"{info.field_name} must be at least 32 characters")
        return v

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, v: str) -> str:
        # HMAC only: the app signs and verifies with the shared JWT_SECRET_KEY.
        # Anything else ("none", RS256/ES256 with an HMAC secret, typos, empty)
        # must stop startup rather than produce unverifiable or unsigned tokens.
        allowed = ("HS256", "HS384", "HS512")
        if v not in allowed:
            raise ValueError(
                f"JWT_ALGORITHM must be one of {', '.join(allowed)} (got {v!r}). "
                "The default and recommended value is HS256."
            )
        return v

    @field_validator("FIELD_ENCRYPTION_KEY")
    @classmethod
    def validate_fernet_key(cls, v: str) -> str:
        keys = [k.strip() for k in v.split(",") if k.strip()]
        if not keys:
            raise ValueError("FIELD_ENCRYPTION_KEY must contain at least one Fernet key.")
        for raw in keys:
            try:
                Fernet(raw.encode())
            except Exception:
                raise ValueError(
                    f"Invalid Fernet key in FIELD_ENCRYPTION_KEY: {raw[:8]}... "
                    "Generate one with: python3 -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
                )
        return v

    @model_validator(mode="after")
    def validate_production_requirements(self) -> "Settings":
        if (
            self.ENV == "production"
            and not self.TLS_TERMINATED_BY_PROXY
            and not (self.SSL_CERTFILE and self.SSL_KEYFILE)
        ):
            raise ValueError(
                "SSL_CERTFILE and SSL_KEYFILE must be set when ENV=production, "
                "unless TLS_TERMINATED_BY_PROXY=true (HTTPS terminated by a "
                "reverse proxy in front of the app). "
                "See README.md for HTTPS setup instructions."
            )
        return self

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def fernet(self) -> MultiFernet:
        keys = [Fernet(k.strip().encode()) for k in self.FIELD_ENCRYPTION_KEY.split(",") if k.strip()]
        return MultiFernet(keys)


settings = Settings()
