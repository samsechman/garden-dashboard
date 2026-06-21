from datetime import datetime, timezone
from threading import Lock
from typing import Any, Optional

_TTL_SECONDS = 3600  # 1 hour


class WeatherCache:
    def __init__(self) -> None:
        self._store: dict[int, tuple[datetime, Any]] = {}
        self._lock = Lock()

    def get(self, user_id: int) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(user_id)
            if entry is None:
                return None
            cached_at, data = entry
            age = (datetime.now(timezone.utc) - cached_at).total_seconds()
            if age > _TTL_SECONDS:
                del self._store[user_id]
                return None
            return data

    def set(self, user_id: int, data: Any) -> None:
        with self._lock:
            self._store[user_id] = (datetime.now(timezone.utc), data)

    def invalidate(self, user_id: int) -> None:
        with self._lock:
            self._store.pop(user_id, None)

    def invalidate_all(self) -> None:
        with self._lock:
            self._store.clear()


_weather_cache = WeatherCache()


def get_weather_cache() -> WeatherCache:
    return _weather_cache
