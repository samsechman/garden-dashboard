import { apiFetch, ApiError } from './client'

export interface CurrentConditions {
  temp_f: number
  feels_like_f: number
  humidity: number
  description: string
  icon: string
}

export interface ForecastDay {
  date: string        // ISO date, e.g. "2026-06-20"
  min_f: number
  max_f: number
  description: string
  icon: string
  frost_risk: boolean
  heat_risk: boolean
  precip_mm: number
  pop: number
}

export interface WeatherData {
  available: boolean
  reason: 'no_key' | 'no_location' | 'api_error' | null
  location_name: string | null
  zone: string | null  // the user's USDA zone the thresholds come from, e.g. "6a"
  current: CurrentConditions | null
  forecast: ForecastDay[]
  frost_alert: boolean
  frost_threshold_f: number
  heat_alert: boolean
  heat_threshold_f: number
  cached_at: string | null
}

export async function getWeather(): Promise<WeatherData> {
  const r = await apiFetch('/weather')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load weather.')
  return r.json()
}
