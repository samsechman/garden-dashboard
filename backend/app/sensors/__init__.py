from .base import MoistureSensor
from .manual import ManualSensor

_active: MoistureSensor = ManualSensor()


def get_sensor() -> MoistureSensor:
    return _active


def set_sensor(sensor: MoistureSensor) -> None:
    """Swap in a hardware sensor at startup (e.g. MiFloraBleSensor)."""
    global _active
    _active = sensor
