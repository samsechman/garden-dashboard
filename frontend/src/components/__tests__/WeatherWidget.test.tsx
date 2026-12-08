import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { getWeather, type WeatherData } from '../../api/weather'
import WeatherWidget from '../WeatherWidget'

vi.mock('../../api/weather')

// Fetch-on-mount pattern (see MoistureWidget.test.tsx): the mocked module is
// reset before each test, each test sets what getWeather resolves to, then
// awaits a findBy* query for the loaded state.
//
// Regression: both alerts rendered "(Zone  threshold for your zone)." with the
// zone missing, because a JSX comment stood where the zone should have been.

function weather(overrides: Partial<WeatherData> = {}): WeatherData {
  return {
    available: true,
    reason: null,
    location_name: 'Faketown, US',
    zone: '7a',
    current: { temp_f: 60, feels_like_f: 58, humidity: 50, description: 'Clear sky', icon: '01d' },
    forecast: [],
    frost_alert: false,
    frost_threshold_f: 36,
    heat_alert: false,
    heat_threshold_f: 92,
    cached_at: null,
    ...overrides,
  }
}

describe('WeatherWidget alerts', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('frost alert names the zone its threshold comes from', async () => {
    vi.mocked(getWeather).mockResolvedValue(weather({ frost_alert: true }))
    render(<WeatherWidget />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'Frost alert — temperatures near or below 36°F (Zone 7a threshold for your zone). Cover tender plants.',
      { normalizeWhitespace: false },
    )
  })

  it('heat alert names the zone its threshold comes from', async () => {
    vi.mocked(getWeather).mockResolvedValue(weather({ heat_alert: true }))
    render(<WeatherWidget />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(
      'Heat alert — temperatures near or above 92°F (Zone 7a threshold for your zone). Shade or water heat-sensitive plants.',
      { normalizeWhitespace: false },
    )
  })

  it('shows both alerts, each with the zone, when both are active', async () => {
    vi.mocked(getWeather).mockResolvedValue(weather({ frost_alert: true, heat_alert: true, zone: '10b' }))
    render(<WeatherWidget />)
    const alerts = await screen.findAllByRole('alert')
    expect(alerts).toHaveLength(2)
    for (const alert of alerts) {
      expect(alert).toHaveTextContent('(Zone 10b threshold for your zone).', { normalizeWhitespace: false })
    }
  })

  it('without a zone in the response, leaves no empty gap', async () => {
    vi.mocked(getWeather).mockResolvedValue(weather({ frost_alert: true, heat_alert: true, zone: null }))
    render(<WeatherWidget />)
    const alerts = await screen.findAllByRole('alert')
    for (const alert of alerts) {
      expect(alert).toHaveTextContent('(Threshold for your zone).', { normalizeWhitespace: false })
      expect(alert.textContent).not.toMatch(/Zone\s+threshold/)
    }
  })
})
