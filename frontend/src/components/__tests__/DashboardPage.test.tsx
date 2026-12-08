import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act, fireEvent, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { getDashboard, type DashboardData, type MoistureSummary, type Recommendation } from '../../api/dashboard'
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
      <DashboardPage />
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
  fireEvent.click(screen.getByRole('button', { name: 'Log moisture for North bed' }))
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
    expect(screen.queryByRole('heading', { name: 'Soil moisture' })).not.toBeInTheDocument()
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
  describe('Today layout', () => {
    // The fixture's one placement, carrying the given recommendations.
    function withRecs(recs: Recommendation[]): DashboardData {
      const data = dashboard('unused')
      data.recommendations[0].placements[0].recommendations = recs
      return data
    }

    const rec = (kind: Recommendation['kind'], message: string, priority: Recommendation['priority'] = 'high'): Recommendation =>
      ({ kind, message, priority })

    function toDo() {
      return screen.getByRole('region', { name: 'To do' })
    }

    it('has the h1 "Today"', async () => {
      vi.mocked(getDashboard).mockResolvedValue(dashboard('Water the basil'))
      renderPage()
      await screen.findByText('Water the basil')
      expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/^Today$/)
    })

    it('shows To do, then weather, then rainfall, then Soil moisture', async () => {
      vi.mocked(getDashboard).mockResolvedValue(dashboard('Water the basil'))
      renderPage()
      await screen.findByText('Water the basil')

      const inOrder = [
        screen.getByRole('heading', { name: 'To do' }),
        screen.getByTestId('weather-stub'),
        screen.getByRole('heading', { name: 'Rainfall' }),
        screen.getByText('stub-log-rainfall'),
        screen.getByRole('heading', { name: 'Soil moisture' }),
        screen.getByRole('heading', { name: 'North bed' }),
      ]
      for (let i = 1; i < inOrder.length; i++) {
        expect(
          inOrder[i - 1].compareDocumentPosition(inOrder[i]) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy()
      }
    })

    it.each([
      [0, 'No tasks today'],
      [1, '1 thing for the garden'],
      [3, '3 things for the garden'],
    ])('shows the count line for %i recommendations', async (n, text) => {
      const recs = Array.from({ length: n }, (_, i) => rec('water', `Task ${i}`))
      vi.mocked(getDashboard).mockResolvedValue(withRecs(recs))
      renderPage()
      expect(await screen.findByText(text)).toBeInTheDocument()
    })

    it('shows each recommendation with its message, bed and plant, priority and kind tag', async () => {
      vi.mocked(getDashboard).mockResolvedValue(withRecs([
        rec('water', 'Water the basil'),
        rec('no_water_rain', 'Rain covered it'),
        rec('cover_frost', 'Cover the basil tonight'),
        rec('heat_stress', 'Shade the basil'),
        rec('zone_warning', 'Basil is tender in your zone'),
        rec('fertilize', 'Feed the basil', 'low'),
      ]))
      renderPage()
      await screen.findByText('Water the basil')

      const cards = within(toDo()).getAllByRole('listitem')
      const expected: [string, string][] = [
        ['Water the basil', 'Water'],
        ['Rain covered it', 'Rain'],
        ['Cover the basil tonight', 'Frost'],
        ['Shade the basil', 'Heat'],
        ['Basil is tender in your zone', 'Zone'],
        ['Feed the basil', 'Fertilize'],
      ]
      expect(cards).toHaveLength(expected.length)
      expected.forEach(([message, tag], i) => {
        expect(within(cards[i]).getByText(message)).toBeInTheDocument()
        expect(within(cards[i]).getByText(tag)).toBeInTheDocument()
        expect(within(cards[i]).getByText('North bed · Basil')).toBeInTheDocument()
      })
      expect(within(cards[0]).getByText('Action needed')).toBeInTheDocument()
      expect(within(cards[5]).getByText('Notes')).toBeInTheDocument()
    })

    it('lists the most urgent recommendations first', async () => {
      vi.mocked(getDashboard).mockResolvedValue(withRecs([
        rec('fertilize', 'Low one', 'low'),
        rec('water', 'High one', 'high'),
        rec('cover_frost', 'Medium one', 'medium'),
      ]))
      renderPage()
      await screen.findByText('High one')
      const messages = within(toDo()).getAllByRole('listitem').map(li => li.querySelector('.rec-message')?.textContent)
      expect(messages).toEqual(['High one', 'Medium one', 'Low one'])
      expect(within(toDo()).getByText('Upcoming')).toBeInTheDocument()
    })

    it('shows the empty state when there are no recommendations', async () => {
      vi.mocked(getDashboard).mockResolvedValue(withRecs([]))
      renderPage()
      expect(await screen.findByText('Nothing to do today.')).toBeInTheDocument()
      expect(within(toDo()).queryAllByRole('listitem')).toHaveLength(0)
    })
  })
})
