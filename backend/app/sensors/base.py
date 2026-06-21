from abc import ABC, abstractmethod


class MoistureSensor(ABC):
    """
    Contract for any moisture data source.

    Implement this to add a hardware sensor (e.g. Xiaomi Mi Flora BLE).
    The router calls `source_name` to tag each stored reading; a background
    task would call `read()` for automatic polling.
    """

    @abstractmethod
    async def read(self, bed_id: int) -> float | None:
        """Return soil moisture [0.0–100.0], or None if the sensor is unavailable."""
        ...

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Short identifier stored in MoistureReading.source (e.g. 'manual', 'mi_flora')."""
        ...
