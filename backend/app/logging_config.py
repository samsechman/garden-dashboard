import logging
import logging.handlers
from pathlib import Path

SECURITY_LOGGER_NAME = "garden.security"

# Keywords whose presence in a log record's extra dict signals sensitive data.
_SENSITIVE_KEYS = frozenset(
    {"password", "api_key", "token", "secret", "fernet", "jwt", "key", "credential"}
)


class _SensitiveDataFilter(logging.Filter):
    """Redact fields that could contain credentials before any handler writes them."""

    def filter(self, record: logging.LogRecord) -> bool:
        for attr in list(record.__dict__):
            if any(s in attr.lower() for s in _SENSITIVE_KEYS):
                setattr(record, attr, "[REDACTED]")
        # Also scrub the formatted message if it accidentally contains markers.
        # We only sanitize the args dict, not free-form strings, to avoid
        # breaking legitimate log messages that happen to contain these words.
        if isinstance(record.args, dict):
            record.args = {
                k: "[REDACTED]" if any(s in k.lower() for s in _SENSITIVE_KEYS) else v
                for k, v in record.args.items()
            }
        return True


def setup_logging(log_file: str = "", log_level: str = "") -> None:
    from .config import settings  # imported here to avoid circular import at module load

    effective_file = log_file or settings.LOG_FILE
    effective_level = log_level or settings.LOG_LEVEL

    log_path = Path(effective_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )

    sensitive_filter = _SensitiveDataFilter()

    # Rotating file: 10 MB max, 5 backups — safe for Pi SD card
    file_handler = logging.handlers.RotatingFileHandler(
        filename=log_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(sensitive_filter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(sensitive_filter)

    level = getattr(logging, effective_level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)
    # Avoid duplicate handlers if setup_logging is called more than once
    root.handlers.clear()
    root.addHandler(file_handler)
    root.addHandler(console_handler)

    # httpx/httpcore log every request URL at INFO, and OpenWeatherMap URLs
    # carry the appid (API key) and the location query string. Pin these
    # third-party loggers to WARNING regardless of LOG_LEVEL so the key never
    # reaches the log file or the journal.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_security_logger() -> logging.Logger:
    return logging.getLogger(SECURITY_LOGGER_NAME)
