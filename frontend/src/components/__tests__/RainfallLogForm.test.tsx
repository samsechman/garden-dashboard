import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { submitRainfall, type RainfallLogResponse } from '../../api/rainfall'
import { ApiError } from '../../api/client'
import RainfallLogForm from '../RainfallLogForm'

vi.mock('../../api/rainfall')

// Only Date is faked, so user-event's internal timers keep working.
// Local-time constructor: the form works in local time (datetime-local input).
const NOW = new Date(2026, 5, 15, 12, 0, 0) // Jun 15 2026, 12:00 local
const BED_ID = 7
const BED_NAME = 'North bed'

const RESPONSE: RainfallLogResponse = {
  id: 1,
  bed_id: BED_ID,
  rainfall_in: 0.25,
  source: 'manual',
  logged_at: '2026-06-15T13:30:00Z',
  created_at: '2026-06-15T16:00:00Z',
}

function openForm(user: ReturnType<typeof userEvent.setup>) {
  return user.click(screen.getByRole('button', { name: 'Log rainfall for North bed' }))
}

describe('RainfallLogForm', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(NOW)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('hides the form until Log is clicked, and Cancel hides it again', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    expect(screen.queryByLabelText('Inches')).not.toBeInTheDocument()

    await openForm(user)
    expect(screen.getByLabelText('Inches')).toBeInTheDocument()
    expect(screen.getByLabelText('When')).toHaveValue('2026-06-15T12:00')

    await user.click(screen.getByRole('button', { name: 'Cancel rainfall log for North bed' }))
    expect(screen.queryByLabelText('Inches')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Log rainfall for North bed' })).toBeInTheDocument()
  })

  it('rejects an empty amount with an inline error and no API call', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    await openForm(user)
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Enter a non-negative number of inches.')
    expect(submitRainfall).not.toHaveBeenCalled()
  })

  it('rejects a negative amount with no API call', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    await openForm(user)
    await user.type(screen.getByLabelText('Inches'), '-1')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Enter a non-negative number of inches.')
    expect(submitRainfall).not.toHaveBeenCalled()
  })

  it('rejects a date/time in the future with no API call', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    await openForm(user)
    await user.type(screen.getByLabelText('Inches'), '0.5')
    fireEvent.change(screen.getByLabelText('When'), { target: { value: '2026-06-15T13:00' } })
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Date/time cannot be in the future.')
    expect(submitRainfall).not.toHaveBeenCalled()
  })

  it('submits a valid entry, calls onLogged once, and shows "Logged"', async () => {
    vi.mocked(submitRainfall).mockResolvedValue(RESPONSE)
    const onLogged = vi.fn()
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={onLogged} />)

    await openForm(user)
    await user.type(screen.getByLabelText('Inches'), '0.25')
    fireEvent.change(screen.getByLabelText('When'), { target: { value: '2026-06-15T09:30' } })
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(submitRainfall).toHaveBeenCalledOnce()
    expect(submitRainfall).toHaveBeenCalledWith(BED_ID, {
      rainfall_in: 0.25,
      logged_at: new Date(2026, 5, 15, 9, 30).toISOString(),
    })
    expect(onLogged).toHaveBeenCalledOnce()
    expect(screen.getByText('Logged')).toBeInTheDocument()
    expect(screen.queryByLabelText('Inches')).not.toBeInTheDocument()
  })

  it('shows the server message from an ApiError and does not call onLogged', async () => {
    vi.mocked(submitRainfall).mockRejectedValue(new ApiError(422, 'Invalid request data.'))
    const onLogged = vi.fn()
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={onLogged} />)

    await openForm(user)
    await user.type(screen.getByLabelText('Inches'), '25')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('alert')).toHaveTextContent('Invalid request data.')
    expect(onLogged).not.toHaveBeenCalled()
    expect(screen.queryByText('Logged')).not.toBeInTheDocument()
  })

  it('disables Save while the request is pending', async () => {
    let resolve!: (r: RainfallLogResponse) => void
    vi.mocked(submitRainfall).mockReturnValue(new Promise(res => { resolve = res }))
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    await openForm(user)
    await user.type(screen.getByLabelText('Inches'), '0.25')
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(screen.getByRole('button', { name: 'Saving…' })).toBeDisabled()

    await act(async () => resolve(RESPONSE))
    expect(screen.getByText('Logged')).toBeInTheDocument()
  })

  it('pre-fills "When" with the time the form is opened, not the mount time', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    vi.setSystemTime(new Date(2026, 5, 15, 13, 30, 0)) // 90 minutes after mount
    await openForm(user)

    expect(screen.getByLabelText('When')).toHaveValue('2026-06-15T13:30')
  })

  it('resets "When" to the current time when the form is reopened after Cancel', async () => {
    const user = userEvent.setup()
    render(<RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />)

    await openForm(user)
    expect(screen.getByLabelText('When')).toHaveValue('2026-06-15T12:00')
    await user.click(screen.getByRole('button', { name: 'Cancel rainfall log for North bed' }))

    vi.setSystemTime(new Date(2026, 5, 15, 12, 45, 0))
    await openForm(user)

    expect(screen.getByLabelText('When')).toHaveValue('2026-06-15T12:45')
  })

  it('with two beds\' forms open, each Cancel button is named for its bed and cancels only that form', async () => {
    const user = userEvent.setup()
    render(
      <>
        <RainfallLogForm bedId={BED_ID} bedName={BED_NAME} onLogged={vi.fn()} />
        <RainfallLogForm bedId={8} bedName="South bed" onLogged={vi.fn()} />
      </>,
    )
    await user.click(screen.getByRole('button', { name: 'Log rainfall for North bed' }))
    await user.click(screen.getByRole('button', { name: 'Log rainfall for South bed' }))
    expect(screen.getAllByLabelText('Inches')).toHaveLength(2)

    const north = screen.getByRole('button', { name: 'Cancel rainfall log for North bed' })
    const south = screen.getByRole('button', { name: 'Cancel rainfall log for South bed' })
    expect(north).not.toBe(south)
    expect(north).toHaveTextContent('Cancel')
    expect(south).toHaveTextContent('Cancel')

    await user.click(south)
    expect(screen.getAllByLabelText('Inches')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Cancel rainfall log for North bed' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Log rainfall for South bed' })).toBeInTheDocument()
  })
})
