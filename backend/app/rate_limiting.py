from slowapi import Limiter
from slowapi.util import get_remote_address

from .config import settings

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[] if settings.ENV == "test" else ["120/minute"],
)


def rate_limit(limit_string: str):
    """No-op in test mode; applies slowapi per-route limit otherwise."""
    if settings.ENV == "test":
        return lambda func: func
    return limiter.limit(limit_string)
