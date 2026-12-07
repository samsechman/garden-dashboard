import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { getDashboard, type DashboardData, type MoistureSummary } from '../../api/dashboard'
import { submitReading, type MoistureReading } from '../../api/moisture'
import DashboardPage from '../DashboardPage'

vi.mock('../../api/dashboard')
vi.mock('../../api/moisture')
vi.mock('../WeatherWidget', () => ({ default: () => <div data-testid="weather-stub" /> }))
// Each bed card renders one RainfallLogForm; the stub's button triggers the
// dashboard refresh it was given.
vi.mock('../RainfallLogForm', () => ({
  default: ({ onLogged }: { onLogged: () => void }) => (
    <button type="button" onClick={onLogged}>stub-log-rainfall</button>
  ),
}))

// A promise whose resolve/reject can be called from the test.
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const NOTE = "Couldn't refresh the dashboard. Showing the last loaded data."

// Dashboard data whose single recommendation message identifies the version.
// The one bed's moisture reading is optional.
function dashboard(recMessage: string, moisturePct: number | null = null): DashboardData {
  const moisture: MoistureSummary | null =
    moisturePct === null
      ? null
      : { moisture_pct: moisturePct, source: 'manual', read_at: '2026-06-15T15:00:00Z' }
  return {
    generated_at: '2026-06-15T16:00:00Z',
    recommendations: [
      {
        bed_id: 1,
        bed_name: 'North bed',
        placements: [
          {
            placement_id: 10,
            bed_id: 1,
            plant_id: 5,
            plant_name: 'Basil',
            recommendations: [{ kind: 'water', message: recMessage, priority: 'high' }],
          },
        ],
      },
    ],
    beds: [
      {
        id: 1,
        name: 'North bed',
        notes: null,
        created_at: '2026-01-01T00:00:00Z',
        moisture,
        placements: [
          {
            id: 10,
            bed_id: 1,
            plant_id: 5,
            plant_name: 'Basil',
            x_inches: 0,
            y_inches: 0,
            width_inches: 6,
            height_inches: 6,
            shape: 'rectangle',
            planted_date: '2026-05-01',
            notes: null,
            created_at: '2026-05-01T00:00:00Z',
          },
        ],
      },
    ],
  }
}

function renderPage() {
  return render(
    <MemoryRouter>
      <DashboardPage onLogout={() => {}} />
    </MemoryRouter>,
  )
}

async function triggerRefresh() {
  await act(async () => fireEvent.click(screen.getByText('stub-log-rainfall')))
}

function savedReading(pct: number): MoistureReading {
  return {
    id: 99,
    bed_id: 1,
    moisture_pct: pct,
    source: 'manual',
    read_at: '2026-06-15T16:00:00Z',
    created_at: '2026-06-15T16:00:00Z',
  }
}

// Logs a moisture reading through the bed card's inline MoistureCell.
async function logMoisture(pct: number) {
  fireEvent.click(screen.getByRole('button', { name: 'Log' }))
  fireEvent.change(screen.getByLabelText('Moisture percentage'), { target: { value: String(pct) } })
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Save' })))
}

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('shows "Loading dashboard…", then recommendations and beds', async () => {
    vi.mocked(getDashboard).mockResolvedValue(dashboard('Water the basil'))
    renderPage()

    expect(screen.getByText('Loading dashboard…')).toBeInTheDocument()

    expect(await screen.findByText('Water the basil')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'North bed' })).toBeInTheDocument()
    expect(screen.queryByText('Loading dashboard…')).not.toBeInTheDocument()
  })

  it('an initial failure shows the fixed alert, no beds, and still renders the weather widget', async () => {
    vi.mocked(getDashboard).mockRejectedValue(new Error('network down'))
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent('Failed to load dashboard. Please refresh.')
    expect(screen.getByTestId('weather-stub')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Beds' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'North bed' })).not.toBeInTheDocument()
    expect(screen.queryByText('Loading dashboard…')).not.toBeInTheDocument()
  })

  it('a logged rainfall refetches the dashboard and renders the new recommendations', async () => {
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard('Water the basil'))
      .mockResolvedValueOnce(dashboard('Rain covered the basil'))
    renderPage()
    await screen.findByText('Water the basil')

    await triggerRefresh()

    expect(getDashboard).toHaveBeenCalledTimes(2)
    expect(await screen.findByText('Rain covered the basil')).toBeInTheDocument()
    expect(screen.queryByText('Water the basil')).not.toBeInTheDocument()
  })

  it('while a refresh is pending, shows no loading screen and keeps the beds visible', async () => {
    const refresh = deferred<DashboardData>()
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard('Water the basil'))
      .mockReturnValueOnce(refresh.promise)
    renderPage()
    await screen.findByText('Water the basil')

    await triggerRefresh()

    expect(getDashboard).toHaveBeenCalledTimes(2)
    expect(screen.queryByText('Loading dashboard…')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'North bed' })).toBeInTheDocument()
    expect(screen.getByText('Water the basil')).toBeInTheDocument()

    await act(async () => refresh.resolve(dashboard('Rain covered the basil')))
    expect(screen.getByText('Rain covered the basil')).toBeInTheDocument()
  })

  it('a failed refresh keeps the old data on screen with a non-alert note; the note hides during a retry and stays gone after it succeeds', async () => {
    const failing = deferred<DashboardData>()
    const retry = deferred<DashboardData>()
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard('Water the basil'))
      .mockReturnValueOnce(failing.promise)
      .mockReturnValueOnce(retry.promise)
    renderPage()
    await screen.findByText('Water the basil')

    await triggerRefresh()
    await act(async () => failing.reject(new Error('network down')))

    expect(screen.getByText('Water the basil')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'North bed' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText('Loading dashboard…')).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(NOTE)

    // useAsync clears the error when a refetch starts: no note while retrying.
    await triggerRefresh()
    expect(screen.queryByText(NOTE)).not.toBeInTheDocument()

    await act(async () => retry.resolve(dashboard('Rain covered the basil')))
    expect(screen.getByText('Rain covered the basil')).toBeInTheDocument()
    expect(screen.queryByText(NOTE)).not.toBeInTheDocument()
  })

  it('shows no refresh note on a clean load or on the initial-failure screen', async () => {
    vi.mocked(getDashboard).mockResolvedValueOnce(dashboard('Water the basil'))
    const { unmount } = renderPage()
    await screen.findByText('Water the basil')
    expect(screen.queryByText(NOTE)).not.toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    unmount()

    vi.mocked(getDashboard).mockRejectedValueOnce(new Error('network down'))
    renderPage()
    await screen.findByRole('alert')
    expect(screen.queryByText(NOTE)).not.toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  describe('logging moisture', () => {
    it('refetches the dashboard', async () => {
      vi.mocked(getDashboard)
        .mockResolvedValueOnce(dashboard('Water the basil', 20))
        .mockResolvedValueOnce(dashboard('Basil is fine', 60))
      vi.mocked(submitReading).mockResolvedValue(savedReading(60))
      renderPage()
      await screen.findByText('Water the basil')

      await logMoisture(60)

      expect(submitReading).toHaveBeenCalledWith(1, 60)
      expect(getDashboard).toHaveBeenCalledTimes(2)
      expect(await screen.findByText('Basil is fine')).toBeInTheDocument()
    })

    it('shows the logged reading at once, then the server value once the refetch returns', async () => {
      const refresh = deferred<DashboardData>()
      vi.mocked(getDashboard)
        .mockResolvedValueOnce(dashboard('Water the basil', 62))
        .mockReturnValueOnce(refresh.promise)
      vi.mocked(submitReading).mockResolvedValue(savedReading(30))
      renderPage()
      expect(await screen.findByText('62% — Good')).toBeInTheDocument()

      await logMoisture(30)
      expect(screen.getByText('30% — Low')).toBeInTheDocument()
      expect(screen.queryByText('62% — Good')).not.toBeInTheDocument()

      await act(async () => refresh.resolve(dashboard('Too wet', 80)))
      expect(screen.getByText('80% — Wet')).toBeInTheDocument()
      expect(screen.queryByText('30% — Low')).not.toBeInTheDocument()
    })

    it('keeps the logged reading and shows the note when the refetch fails', async () => {
      const refresh = deferred<DashboardData>()
      vi.mocked(getDashboard)
        .mockResolvedValueOnce(dashboard('Water the basil', 62))
        .mockReturnValueOnce(refresh.promise)
      vi.mocked(submitReading).mockResolvedValue(savedReading(30))
      renderPage()
      await screen.findByText('62% — Good')

      await logMoisture(30)
      await act(async () => refresh.reject(new Error('network down')))

      expect(screen.getByText('30% — Low')).toBeInTheDocument()
      expect(screen.queryByText('62% — Good')).not.toBeInTheDocument()
      expect(screen.getByRole('status')).toHaveTextContent(NOTE)
    })
  })

  it('out-of-order refreshes: the newer response wins even if the older one lands last', async () => {
    const first = deferred<DashboardData>()
    const second = deferred<DashboardData>()
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard('Initial'))
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)
    renderPage()
    await screen.findByText('Initial')

    await triggerRefresh()
    await triggerRefresh()
    expect(getDashboard).toHaveBeenCalledTimes(3)

    await act(async () => second.resolve(dashboard('Newer')))
    expect(screen.getByText('Newer')).toBeInTheDocument()

    await act(async () => first.resolve(dashboard('Older')))
    expect(screen.getByText('Newer')).toBeInTheDocument()
    expect(screen.queryByText('Older')).not.toBeInTheDocument()
  })
})
