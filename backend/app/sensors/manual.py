from .base import MoistureSensor


class ManualSensor(MoistureSensor):
    """
    Stub sensor for manual entry mode.

    `read()` returns None — values come from user submissions via the API,
    not from hardware polling. `source_name` is used to tag those submissions.
    """

    async def read(self, bed_id: int) -> float | None:
        return None

    @property
    def source_name(self) -> str:
        return "manual"
