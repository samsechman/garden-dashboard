# Importing all models here ensures they are registered with Base before
# Base.metadata.create_all() is called from the app lifespan or test fixtures.
from .bed import Bed
from .container import Container
from .fertilizer_log import FertilizerLog
from .moisture_reading import MoistureReading
from .plant import Plant
from .plant_placement import PlantPlacement
from .rainfall_log import RainfallLog
from .user import User

__all__ = ["Bed", "Container", "FertilizerLog", "MoistureReading", "Plant", "PlantPlacement", "RainfallLog", "User"]
