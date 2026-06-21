"""
Zone-derived frost alert thresholds.

The threshold is the temperature (°F) at or below which gardeners in that zone
should protect tender plants.  Warmer zones get a higher threshold because their
plants are less cold-hardy and frost events are less expected, so an earlier
warning is more useful.
"""

# USDA zone number → alert threshold in °F
_THRESHOLDS: dict[int, float] = {
    3: 28.0,   # Very cold climate; only alert for hard freeze
    4: 28.0,
    5: 32.0,   # Standard freezing-point frost
    6: 36.0,   # Light-frost warning gives time to cover tender plants
    7: 36.0,
    8: 40.0,   # Frost is rare; alert well above freezing
    9: 40.0,
    10: 45.0,  # Near-tropical; protect at 45 °F
    11: 45.0,
}
_DEFAULT_THRESHOLD = 32.0


def frost_threshold_f(zone: str) -> float:
    """Return the frost alert threshold in °F for the given USDA zone string."""
    try:
        zone_num = int(zone[:-1])  # "6a" → 6, "10b" → 10
    except (ValueError, IndexError):
        return _DEFAULT_THRESHOLD
    return _THRESHOLDS.get(zone_num, _DEFAULT_THRESHOLD)
