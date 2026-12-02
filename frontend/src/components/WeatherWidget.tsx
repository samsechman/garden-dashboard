import { useState, useEffect } from 'react'
import { getWeather, type WeatherData, type ForecastDay } from '../api/weather'

const OWM_ICON = (icon: string) =>
  `https://openweathermap.org/img/wn/${icon}@2x.png`

function fmtDate(iso: string): string {
  const d = new Date(iso + 'T12:00:00Z')
  return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })
}

function fmtTemp(f: number): string {
  return `${Math.round(f)}°F`
}

function ForecastCard({ day, thresholdF, heatThresholdF }: { day: ForecastDay; thresholdF: number; heatThresholdF: number }) {
  const showPrecip = day.precip_mm > 0 || day.pop >= 0.2
  return (
    <div className={`forecast-card${day.frost_risk ? ' forecast-card-frost' : ''}${day.heat_risk ? ' forecast-card-heat' : ''}`}>
      <span className="forecast-date">{fmtDate(day.date)}</span>
      <img
        className="forecast-icon"
        src={OWM_ICON(day.icon)}
        alt={day.description}
        width={40}
        height={40}
      />
      <span className="forecast-desc">{day.description}</span>
      <span className="forecast-temps">
        <span className="forecast-high">{fmtTemp(day.max_f)}</span>
        <span className="forecast-sep"> / </span>
        <span className={`forecast-low${day.min_f < thresholdF ? ' forecast-low-cold' : ''}`}>
          {fmtTemp(day.min_f)}
        </span>
      </span>
      {showPrecip && (
        <span className="forecast-precip">
          {(day.precip_mm / 25.4).toFixed(2)}" · {Math.round(day.pop * 100)}%
        </span>
      )}
      {day.frost_risk && (
        <span className="forecast-frost-badge" title={`Below ${Math.round(thresholdF)}°F frost threshold`}>
          frost risk
        </span>
      )}
      {day.heat_risk && (
        <span className="forecast-heat-badge" title={`At or above ${Math.round(heatThresholdF)}°F heat threshold`}>
          heat risk
        </span>
      )}
    </div>
  )
}

export default function WeatherWidget() {
  const [weather, setWeather] = useState<WeatherData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getWeather()
      .then(setWeather)
      .catch(() => setError('Could not load weather.'))
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return <div className="weather-widget weather-loading">Loading weather…</div>
  }

  if (error) {
    return <div className="weather-widget weather-error">{error}</div>
  }

  if (!weather) return null

  // ── Graceful fallback ──────────────────────────────────────────────────────
  if (!weather.available) {
    const messages: Record<string, string> = {
      no_location:
        'Set your location in Settings to see local weather.',
      no_key:
        'Add an OpenWeatherMap API key in Settings to enable weather.',
      api_error:
        'Weather data is temporarily unavailable.',
    }
    return (
      <section className="card weather-widget">
        <h2>Weather</h2>
        <p className="hint">{messages[weather.reason ?? 'api_error'] ?? messages.api_error}</p>
      </section>
    )
  }

  // ── Full display ───────────────────────────────────────────────────────────
  const { current, forecast, frost_alert, frost_threshold_f, heat_alert, heat_threshold_f, location_name, cached_at } = weather
  const cachedLabel = cached_at
    ? `Updated ${new Date(cached_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}`
    : null

  return (
    <section className="card weather-widget">
      <div className="weather-header">
        <h2>
          Weather
          {location_name && <span className="weather-location"> — {location_name}</span>}
        </h2>
        {cachedLabel && <span className="weather-cached">{cachedLabel}</span>}
      </div>

      {frost_alert && (
        <div className="weather-frost-alert" role="alert">
          Frost alert — temperatures near or below {Math.round(frost_threshold_f)}°F
          (Zone {/* derive display from threshold */} threshold for your zone).
          Cover tender plants.
        </div>
      )}

      {heat_alert && (
        <div className="weather-heat-alert" role="alert">
          Heat alert — temperatures near or above {Math.round(heat_threshold_f)}°F
          (Zone {/* derive display from threshold */} threshold for your zone).
          Shade or water heat-sensitive plants.
        </div>
      )}

      {current && (
        <div className="weather-current">
          <img
            src={OWM_ICON(current.icon)}
            alt={current.description}
            className="weather-current-icon"
            width={64}
            height={64}
          />
          <div className="weather-current-main">
            <span className="weather-temp">{fmtTemp(current.temp_f)}</span>
            <span className="weather-desc">{current.description}</span>
          </div>
          <div className="weather-current-detail">
            <span>Feels like {fmtTemp(current.feels_like_f)}</span>
            <span>Humidity {current.humidity}%</span>
          </div>
        </div>
      )}

      {forecast.length > 0 && (
        <div className="weather-forecast">
          {forecast.map(day => (
            <ForecastCard key={day.date} day={day} thresholdF={frost_threshold_f} heatThresholdF={heat_threshold_f} />
          ))}
        </div>
      )}
    </section>
  )
}
