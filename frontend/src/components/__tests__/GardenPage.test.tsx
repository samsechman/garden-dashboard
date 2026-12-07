import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, act, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import {
  listBeds,
  listPlants,
  listPlacements,
  createBed,
  type Bed,
  type Plant,
} from '../../api/garden'
import { ApiError } from '../../api/client'
import GardenPage from '../GardenPage'

vi.mock('../../api/garden')
vi.mock('../WeatherWidget', () => ({ default: () => <div data-testid="weather-stub" /> }))
// BedCard has its own tests; here it only needs to show which bed it got.
vi.mock('../BedCard', () => ({
  default: ({ bed }: { bed: { name: string } }) => <div data-testid="bed-card">{bed.name}</div>,
}))

const bed = (id: number, name: string): Bed => ({
  id,
  name,
  notes: null,
  width_inches: 48,
  height_inches: 96,
  x_inches: 0,
  y_inches: 0,
  created_at: '2026-05-01T00:00:00Z',
})

const LOAD_ERROR = 'Failed to load garden data. Please refresh the page.'

function renderPage() {
  return render(
    <MemoryRouter>
      <GardenPage onLogout={() => {}} />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(listBeds).mockResolvedValue([bed(1, 'North bed'), bed(2, 'South bed')])
  vi.mocked(listPlants).mockResolvedValue([{ id: 1, name: 'Basil' }] as Plant[])
  vi.mocked(listPlacements).mockResolvedValue([])
})

describe('GardenPage', () => {
  it('renders a card per loaded bed', async () => {
    renderPage()

    expect(screen.getByText('Loading garden…')).toBeInTheDocument()
    expect(await screen.findByText('North bed')).toBeInTheDocument()
    expect(screen.getAllByTestId('bed-card').map(c => c.textContent)).toEqual(['North bed', 'South bed'])
    expect(listPlacements).toHaveBeenCalledWith(1)
    expect(listPlacements).toHaveBeenCalledWith(2)
    expect(screen.getByRole('button', { name: '+ Add Bed' })).toBeInTheDocument()
  })

  it('a failed add after load keeps the page and the form, and shows the error', async () => {
    vi.mocked(createBed).mockRejectedValue(new ApiError(409, 'A bed with that name exists.'))
    renderPage()
    await screen.findByText('North bed')

    fireEvent.click(screen.getByRole('button', { name: '+ Add Bed' }))
    fireEvent.change(screen.getByLabelText('Bed name'), { target: { value: 'North bed' } })
    fireEvent.change(screen.getByLabelText('Width (inches)'), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText('Height (inches)'), { target: { value: '20' } })
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Add Bed' })))

    expect(screen.getByRole('alert')).toHaveTextContent('A bed with that name exists.')
    expect(screen.getAllByTestId('bed-card')).toHaveLength(2)
    expect(screen.getByLabelText('Bed name')).toHaveValue('North bed')
    expect(screen.getByRole('button', { name: 'Add Bed' })).toBeEnabled()
    expect(screen.getByTestId('weather-stub')).toBeInTheDocument()
  })

  it('after an initial load failure shows only the error: no add controls and no bed list', async () => {
    vi.mocked(listBeds).mockRejectedValue(new Error('network down'))
    renderPage()

    expect(await screen.findByRole('alert')).toHaveTextContent(LOAD_ERROR)
    expect(screen.getByRole('heading', { name: 'Garden Layout' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Dashboard' })).toBeInTheDocument()

    expect(screen.queryByRole('button', { name: '+ Add Bed' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add Bed' })).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument()
    expect(screen.queryByText(/No beds yet/)).not.toBeInTheDocument()
    expect(screen.queryByTestId('bed-card')).not.toBeInTheDocument()
    expect(screen.queryByTestId('weather-stub')).not.toBeInTheDocument()
  })
})
