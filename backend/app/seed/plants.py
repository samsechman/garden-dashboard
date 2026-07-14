"""
Idempotent seed for the plants catalog.
Call seed_plants(db) from the app lifespan (and from test fixtures).
Each plant entry uses only zone strings present in VALID_ZONES (3a–11b).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.plant import Plant

# ---------------------------------------------------------------------------
# Catalog data
# ---------------------------------------------------------------------------
# fertilizer_type values: "balanced" | "nitrogen-rich" | "phosphorus-rich" |
#                         "light" | "none"
# fertilizer_interval_days: 0 when fertilizer_type is "none"
# moisture_threshold: soil moisture % below which watering should trigger
# frost_sensitive: True = killed/damaged by frost during the growing season
#                  False = cool-season or frost-hardy plant
# heat_sensitive: True = bolts, stresses, or performs poorly in hot weather
#                 False = heat-tolerant or heat-loving plant
#                 AUTHOR-DEFINED judgment call per plant (mirrors the threshold
#                 tables in weather/frost.py and weather/heat.py) — not sourced
#                 from a horticultural authority, tunable later.
# ---------------------------------------------------------------------------

_PLANTS: list[dict] = [
    {
        "name": "Spinach",
        "days_between_watering": 3,
        "moisture_threshold": 50,
        "fertilizer_type": "nitrogen-rich",
        "fertilizer_interval_days": 14,
        "zone_min": "3a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": True,  # AUTHOR-DEFINED: bolts in heat, per notes
        "notes": (
            "Cool-season crop; bolts in heat above 75°F. "
            "Plant in early spring or fall for best yield."
        ),
    },
    {
        "name": "Lettuce",
        "days_between_watering": 2,
        "moisture_threshold": 50,
        "fertilizer_type": "nitrogen-rich",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": True,  # AUTHOR-DEFINED: bolts/turns bitter in heat
        "notes": (
            "Prefers cool temps 60–70°F. "
            "Shade cloth extends the season in warm climates."
        ),
    },
    {
        "name": "Strawberries",
        "days_between_watering": 3,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "10b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: moderate heat tolerance, grown to zone 10b
        "notes": (
            "Water at the base to prevent fruit rot. "
            "Fertilize after first harvest; runners spread readily."
        ),
    },
    {
        "name": "Peppers",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "phosphorus-rich",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": True,  # AUTHOR-DEFINED: blossom drop above ~90°F despite loving warm soil
        "notes": (
            "Need warm soil (65°F+). "
            "Switch from nitrogen to phosphorus fertilizer once flowering begins."
        ),
    },
    {
        "name": "Tomatoes",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "phosphorus-rich",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": True,  # AUTHOR-DEFINED: classic blossom drop above ~90°F day / 75°F night
        "notes": (
            "Consistent moisture prevents blossom end rot. "
            "Reduce nitrogen once fruiting begins."
        ),
    },
    {
        "name": "Cucumbers",
        "days_between_watering": 3,
        "moisture_threshold": 45,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season, heat-loving
        "notes": (
            "Heavy drinkers. "
            "Trellising improves air circulation and yields."
        ),
    },
    {
        "name": "Beets",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "phosphorus-rich",
        "fertilizer_interval_days": 21,
        "zone_min": "3a",
        "zone_max": "10b",
        "frost_sensitive": False,
        "heat_sensitive": True,  # AUTHOR-DEFINED: cool-season root crop, toughens/bolts in sustained heat
        "notes": (
            "Thin to 3–4 inches apart. "
            "Greens are edible; harvest roots at 1.5–3 inches diameter."
        ),
    },
    {
        "name": "Runner Beans",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": True,  # AUTHOR-DEFINED: notably heat-sensitive, blossom drop above ~90°F
        "notes": (
            "Fix nitrogen; avoid heavy fertilizing. "
            "Needs a sturdy trellis 6–8 ft tall."
        ),
    },
    {
        "name": "Basil",
        "days_between_watering": 3,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 21,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season herb, thrives in heat
        "notes": (
            "Pinch flowers to maintain leaf production. "
            "Sensitive to cold; plant after last frost."
        ),
    },
    {
        "name": "Rosemary",
        "days_between_watering": 10,
        "moisture_threshold": 25,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 60,
        "zone_min": "7a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: Mediterranean herb, heat/drought tolerant
        "notes": (
            "Drought-tolerant once established. "
            "Overwatering is the primary cause of failure."
        ),
    },
    {
        "name": "Lavender",
        "days_between_watering": 14,
        "moisture_threshold": 20,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 90,
        "zone_min": "5a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: Mediterranean, heat/drought tolerant
        "notes": (
            "Excellent drainage is critical; avoid clay soils. "
            "Prune after flowering to maintain shape."
        ),
    },
    {
        "name": "Thyme",
        "days_between_watering": 10,
        "moisture_threshold": 25,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 60,
        "zone_min": "4a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: Mediterranean, heat/drought tolerant
        "notes": (
            "Drought-tolerant. "
            "Trim after flowering to prevent woodiness."
        ),
    },
    {
        "name": "Green Beans",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "10b",
        "frost_sensitive": True,
        "heat_sensitive": True,  # AUTHOR-DEFINED: poor pod set/blossom drop above ~90°F
        "notes": (
            "Bush varieties need no support. "
            "Keep consistent moisture during pod formation."
        ),
    },
    {
        "name": "Carrots",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "phosphorus-rich",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "10b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: moderate heat tolerance, grown to zone 10b
        "notes": (
            "Avoid nitrogen-rich fertilizer — causes forking. "
            "Loose, deep, rock-free soil is essential."
        ),
    },
    {
        "name": "Radish",
        "days_between_watering": 3,
        "moisture_threshold": 45,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "10b",
        "frost_sensitive": False,
        "heat_sensitive": True,  # AUTHOR-DEFINED: bolts and turns pithy/hot-flavored in warm weather
        "notes": (
            "Fast-maturing (25–30 days). "
            "Consistent moisture prevents pithiness."
        ),
    },
    {
        "name": "Parsley",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "nitrogen-rich",
        "fertilizer_interval_days": 21,
        "zone_min": "4a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: biennial, reasonably heat tolerant through summer
        "notes": (
            "Biennial grown as annual. "
            "Slow to germinate (3 weeks). Overwintering possible in Zone 6+."
        ),
    },
    {
        "name": "Winter Savory",
        "days_between_watering": 7,
        "moisture_threshold": 30,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 60,
        "zone_min": "5a",
        "zone_max": "8b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: Mediterranean-type semi-evergreen, heat tolerant
        "notes": (
            "Semi-evergreen perennial. "
            "More intense flavor than summer savory. Prune to prevent woodiness."
        ),
    },
    {
        "name": "Mint",
        "days_between_watering": 3,
        "moisture_threshold": 45,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "11b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: vigorous grower even to zone 11b; shade preference is about leaf quality, not survival stress
        "notes": (
            "Highly invasive; grow in containers or with root barriers. "
            "Prefers partial shade."
        ),
    },
    {
        "name": "Chives",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: allium, reasonably heat tolerant
        "notes": (
            "Cut to 2 inches from base to encourage regrowth. "
            "Edible flowers; repels aphids."
        ),
    },
    {
        "name": "Summer Squash",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season, heat-loving
        "notes": (
            "Harvest frequently when small (6–8 inches) "
            "for best flavor and to encourage continued production."
        ),
    },
    {
        "name": "Honey Nut Squash",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 21,
        "zone_min": "4a",
        "zone_max": "10b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season squash, heat tolerant during growing
        "notes": (
            "Miniature butternut type; 100 days to maturity. "
            "Cure at room temp 10–14 days after harvest."
        ),
    },
    {
        "name": "Zucchini",
        "days_between_watering": 4,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season, heat-loving cucurbit
        "notes": (
            "Prolific producer; water at base to prevent powdery mildew. "
            "Hand-pollinate if fruit drops early."
        ),
    },
    {
        "name": "Marigolds",
        "days_between_watering": 5,
        "moisture_threshold": 30,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 45,
        "zone_min": "3a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: classic heat/drought-tolerant full-sun annual
        "notes": (
            "Repel pests and nematodes; deadhead to extend bloom. "
            "Excellent companion for tomatoes and peppers."
        ),
    },
    {
        "name": "Nasturtiums",
        "days_between_watering": 5,
        "moisture_threshold": 30,
        "fertilizer_type": "none",
        "fertilizer_interval_days": 0,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": True,  # AUTHOR-DEFINED: flowering commonly declines/stops in intense summer heat
        "notes": (
            "Rich soil reduces flowering. "
            "Edible flowers and leaves; attract aphids away from vegetables."
        ),
    },
    {
        "name": "Dyer's Coreopsis",
        "days_between_watering": 7,
        "moisture_threshold": 25,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 60,
        "zone_min": "4a",
        "zone_max": "9b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: prairie/meadow plant, drought- and heat-tolerant
        "notes": (
            "Drought-tolerant once established. "
            "Flowers yield golden-yellow natural dye; deadhead for longer bloom."
        ),
    },
    {
        "name": "Pumpkins",
        "days_between_watering": 5,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 21,
        "zone_min": "3a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season vine crop, heat tolerant through summer
        "notes": (
            "Needs 90–120 days to maturity. "
            "Reduce water as fruit matures for sweeter flavor. Large space required."
        ),
    },
    {
        "name": "Onions",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "nitrogen-rich",
        "fertilizer_interval_days": 21,
        "zone_min": "3a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: allium, heat tolerant through the growing season
        "notes": (
            "Day-length sensitive; choose short-, long-, or intermediate-day "
            "varieties for your latitude."
        ),
    },
    {
        "name": "Leeks",
        "days_between_watering": 5,
        "moisture_threshold": 40,
        "fertilizer_type": "nitrogen-rich",
        "fertilizer_interval_days": 21,
        "zone_min": "3a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": False,  # AUTHOR-DEFINED: allium, heat tolerant, long season through summer
        "notes": (
            "Mound soil around stalks (blanching) for white shanks. "
            "Long growing season (100–120 days)."
        ),
    },
    {
        "name": "Peas",
        "days_between_watering": 4,
        "moisture_threshold": 45,
        "fertilizer_type": "light",
        "fertilizer_interval_days": 30,
        "zone_min": "3a",
        "zone_max": "9b",
        "frost_sensitive": False,
        "heat_sensitive": True,  # AUTHOR-DEFINED: notoriously heat-intolerant, production stops once heat arrives
        "notes": (
            "Fix nitrogen; avoid heavy fertilizing. "
            "Plant 4–6 weeks before last frost. Trellis for climbing varieties."
        ),
    },
    {
        "name": "Butternut Squash",
        "days_between_watering": 5,
        "moisture_threshold": 35,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 21,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: warm-season winter squash, heat-loving during growing/curing
        "notes": (
            "Cure 10–14 days after harvest in a warm, dry location. "
            "Stores up to 6 months in cool conditions."
        ),
    },
    {
        "name": "Watermelon",
        "days_between_watering": 5,
        "moisture_threshold": 40,
        "fertilizer_type": "balanced",
        "fertilizer_interval_days": 14,
        "zone_min": "4a",
        "zone_max": "11b",
        "frost_sensitive": True,
        "heat_sensitive": False,  # AUTHOR-DEFINED: quintessential heat-loving warm-season crop
        "notes": (
            "Reduce watering as fruit ripens for sweeter flavor. "
            "Thump test: hollow sound indicates ripeness."
        ),
    },
]

EXPECTED_PLANT_NAMES: list[str] = [p["name"] for p in _PLANTS]


# ---------------------------------------------------------------------------
# Seed function
# ---------------------------------------------------------------------------

def seed_plants(db: Session) -> None:
    """Insert any plants not yet in the database (idempotent by name)."""
    existing = {
        row[0]
        for row in db.execute(select(Plant.name)).all()
    }
    new_plants = [Plant(**data) for data in _PLANTS if data["name"] not in existing]
    if new_plants:
        db.add_all(new_plants)
        db.commit()
