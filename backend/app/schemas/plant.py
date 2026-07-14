from pydantic import BaseModel, ConfigDict


class PlantResponse(BaseModel):
    id: int
    name: str
    days_between_watering: int
    moisture_threshold: int
    fertilizer_type: str
    fertilizer_interval_days: int
    zone_min: str
    zone_max: str
    frost_sensitive: bool
    heat_sensitive: bool
    notes: str

    model_config = ConfigDict(from_attributes=True)
