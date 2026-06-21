"""
Set environment variables before any app module is imported.
pytest loads conftest.py before test files, so this runs first.
"""
import os

from cryptography.fernet import Fernet

# Use setdefault so values set in the shell environment take precedence (e.g. CI).
os.environ.setdefault("ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-placeholder-for-unit-tests-only-x")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-placeholder-for-unit-tests-y")
os.environ.setdefault("FIELD_ENCRYPTION_KEY", Fernet.generate_key().decode())
os.environ.setdefault("ALLOWED_ORIGINS", "http://localhost:5173")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("LOG_FILE", "/tmp/test_garden.log")
