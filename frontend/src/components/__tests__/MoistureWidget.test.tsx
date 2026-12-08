import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { getLatestReading, submitReading, type MoistureReading } from '../../api/moisture'
import { ApiError } from '../../api/client'
import MoistureWidget from '../MoistureWidget'

vi.mock('../../api/moisture')

// Fetch-on-mount pattern: the mocked module is reset before each test, each
// test sets what getLatestReading resolves to, then awaits a findBy* query for
// the loaded state so no update lands outside act().
//
// Only Date is faked (fixed "now" for the relative-age label); user-event's
// timers stay real.
const NOW = new Date('2026-06-15T16:00:00Z')
const BED_ID = 3
const BED_NAME = 'North bed'

function reading(overrides: Partial<MoistureReading> = {}): MoistureReading {
  return {
    id: 1,
    bed_id: BED_ID,
    moisture_pct: 62,
    source: 'manual',
    read_at: new Date(NOW.getTime() - 5 * 60_000).toISOString(), // 5 minutes ago
    created_at: new Date(NOW.getTime() - 5 * 60_000).toISOString(),
    ...overrides,
  }
}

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

describe('MoistureWidget', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(NOW)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows a loading marker, then the latest reading with its level label and age', async () => {
    vi.mocked(getLatestReading).mockResolvedValue(reading({ moisture_pct: 62 }))
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)

    expect(screen.getByText('…')).toBeInTheDocument()

    expect(await screen.findByText('62% — Good')).toBeInTheDocument()
    expect(screen.getByText('5m ago')).toBeInTheDocument()
    expect(screen.queryByText('…')).not.toBeInTheDocument()
    expect(getLatestReading).toHaveBeenCalledWith(BED_ID)
  })

  it('shows "No readings yet" when there is no reading', async () => {
    vi.mocked(getLatestReading).mockResolvedValue(null)
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)

    expect(await screen.findByText('No readings yet')).toBeInTheDocument()
  })

  it('submits the chosen value and displays the new reading', async () => {
    vi.mocked(getLatestReading).mockResolvedValue(reading({ moisture_pct: 62 }))
    vi.mocked(submitReading).mockResolvedValue(
      reading({ id: 2, moisture_pct: 30, read_at: NOW.toISOString() }),
    )
    const user = userEvent.setup()
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)
    await screen.findByText('62% — Good')

    await user.click(screen.getByRole('button', { name: 'Log reading for North bed' }))
    fireEvent.change(screen.getByLabelText('Moisture percentage'), { target: { value: '30' } })
    expect(screen.getByText('30%')).toBeInTheDocument() // live preview next to the slider
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(submitReading).toHaveBeenCalledOnce()
    expect(submitReading).toHaveBeenCalledWith(BED_ID, 30)
    expect(await screen.findByText('30% — Low')).toBeInTheDocument()
    expect(screen.getByText('just now')).toBeInTheDocument()
    expect(screen.queryByLabelText('Moisture percentage')).not.toBeInTheDocument()
  })

  it('shows the ApiError message when saving fails and keeps the form open', async () => {
    vi.mocked(getLatestReading).mockResolvedValue(reading({ moisture_pct: 62 }))
    vi.mocked(submitReading).mockRejectedValue(new ApiError(422, 'Invalid request data.'))
    const user = userEvent.setup()
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)
    await screen.findByText('62% — Good')

    await user.click(screen.getByRole('button', { name: 'Log reading for North bed' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid request data.')
    expect(screen.getByLabelText('Moisture percentage')).toBeInTheDocument()
    expect(screen.getByText('62% — Good')).toBeInTheDocument()
  })

  it('shows a generic message when saving fails with a non-API error', async () => {
    vi.mocked(getLatestReading).mockResolvedValue(null)
    vi.mocked(submitReading).mockRejectedValue(new TypeError('Failed to fetch'))
    const user = userEvent.setup()
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)
    await screen.findByText('No readings yet')

    await user.click(screen.getByRole('button', { name: 'Log reading for North bed' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Failed to save reading.')
  })

  it('a saved reading is not overwritten by a slower initial load that lands after it', async () => {
    const load = deferred<MoistureReading | null>()
    vi.mocked(getLatestReading).mockReturnValue(load.promise)
    vi.mocked(submitReading).mockResolvedValue(
      reading({ id: 2, moisture_pct: 30, read_at: NOW.toISOString() }),
    )
    const user = userEvent.setup()
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)
    expect(screen.getByText('…')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Log reading for North bed' }))
    fireEvent.change(screen.getByLabelText('Moisture percentage'), { target: { value: '30' } })
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('30% — Low')).toBeInTheDocument()

    // The GET sent before the save now answers with the older reading.
    await act(async () => load.resolve(reading({ moisture_pct: 62 })))

    expect(screen.getByText('30% — Low')).toBeInTheDocument()
    expect(screen.getByText('just now')).toBeInTheDocument()
    expect(screen.queryByText('62% — Good')).not.toBeInTheDocument()
  })

  it('a failed load shows "Couldn\'t load moisture." rather than "No readings yet"', async () => {
    vi.mocked(getLatestReading).mockRejectedValue(new ApiError(500, 'Failed to load latest reading.'))
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)

    expect(await screen.findByText("Couldn't load moisture.")).toBeInTheDocument()
    expect(screen.queryByText('No readings yet')).not.toBeInTheDocument()
    expect(screen.queryByText('…')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Log reading for North bed' })).toBeEnabled()
  })

  it('after a failed load, saving still works, shows the reading and clears the load error', async () => {
    vi.mocked(getLatestReading).mockRejectedValue(new TypeError('Failed to fetch'))
    vi.mocked(submitReading).mockResolvedValue(
      reading({ id: 2, moisture_pct: 80, read_at: NOW.toISOString() }),
    )
    const user = userEvent.setup()
    render(<MoistureWidget bedId={BED_ID} bedName={BED_NAME} />)
    await screen.findByText("Couldn't load moisture.")

    await user.click(screen.getByRole('button', { name: 'Log reading for North bed' }))
    fireEvent.change(screen.getByLabelText('Moisture percentage'), { target: { value: '80' } })
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(submitReading).toHaveBeenCalledWith(BED_ID, 80)
    expect(await screen.findByText('80% — Wet')).toBeInTheDocument()
    expect(screen.getByText('just now')).toBeInTheDocument()
    expect(screen.queryByText("Couldn't load moisture.")).not.toBeInTheDocument()
  })
})
