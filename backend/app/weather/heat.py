"""
Zone-derived heat stress alert thresholds.

The threshold is the temperature (°F) at or above which gardeners in that zone
should protect heat-sensitive plants.  This is the mirror image of the frost
logic: cooler zones get a *lower* threshold because their plants are not
heat-acclimated — a 90 °F day is a genuine stress event for a zone 4 garden, so
an earlier warning is useful.  Hotter zones get a *higher* threshold because
their plants are grown in climates that regularly see high heat, so an alert
should only fire for genuinely extreme heat (a 90 °F day is unremarkable in
zone 10).

AUTHOR-DEFINED starting values: these are reasonable defaults chosen for this
project, not sourced from a horticultural authority, and can be tuned later.
"""

# USDA zone number → alert threshold in °F  (AUTHOR-DEFINED, see module docstring)
_THRESHOLDS: dict[int, float] = {
    3: 85.0,   # Cool climate; plants not heat-acclimated, alert early
    4: 85.0,
    5: 88.0,
    6: 88.0,
    7: 92.0,   # Warm climate; higher tolerance before stress
    8: 92.0,
    9: 97.0,
    10: 97.0,  # Hot climate; only alert for genuinely extreme heat
    11: 100.0,
}
_DEFAULT_THRESHOLD = 90.0


def heat_threshold_f(zone: str) -> float:
    """Return the heat stress alert threshold in °F for the given USDA zone string."""
    try:
        zone_num = int(zone[:-1])  # "6a" → 6, "10b" → 10
    except (ValueError, IndexError):
        return _DEFAULT_THRESHOLD
    return _THRESHOLDS.get(zone_num, _DEFAULT_THRESHOLD)
