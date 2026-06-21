from fastapi import APIRouter, Depends

from ..dependencies.auth import get_current_user
from ..models.user import User
from ..schemas.weather import WeatherResponse
from ..weather.service import get_weather_for_user

router = APIRouter(prefix="/weather", tags=["weather"])


@router.get("", response_model=WeatherResponse)
async def get_weather(
    current_user: User = Depends(get_current_user),
) -> WeatherResponse:
    return await get_weather_for_user(current_user)
