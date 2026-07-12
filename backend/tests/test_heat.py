"""
Pure unit tests for app.weather.heat — no DB/fixtures needed.

Covers:
- heat_threshold_f returns correct values for each zone tier
- "3a" vs "3b" (same zone number, different letter) map to the same threshold
- default-on-parse-failure case
"""
from app.weather.heat import heat_threshold_f


# ── Heat threshold unit tests ─────────────────────────────────────────────────

class TestHeatThreshold:
    def test_zone_3a_returns_85(self):
        assert heat_threshold_f("3a") == 85.0

    def test_zone_4b_returns_85(self):
        assert heat_threshold_f("4b") == 85.0

    def test_zone_5a_returns_88(self):
        assert heat_threshold_f("5a") == 88.0

    def test_zone_6b_returns_88(self):
        assert heat_threshold_f("6b") == 88.0

    def test_zone_7b_returns_92(self):
        assert heat_threshold_f("7b") == 92.0

    def test_zone_8a_returns_92(self):
        assert heat_threshold_f("8a") == 92.0

    def test_zone_9b_returns_97(self):
        assert heat_threshold_f("9b") == 97.0

    def test_zone_10a_returns_97(self):
        assert heat_threshold_f("10a") == 97.0

    def test_zone_11b_returns_100(self):
        assert heat_threshold_f("11b") == 100.0

    def test_zone_3a_and_3b_map_to_same_threshold(self):
        assert heat_threshold_f("3a") == heat_threshold_f("3b")

    def test_invalid_zone_returns_default(self):
        assert heat_threshold_f("") == 90.0
        assert heat_threshold_f("unknown") == 90.0
