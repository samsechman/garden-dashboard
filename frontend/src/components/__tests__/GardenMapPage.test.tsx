import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import {
  listBeds,
  listPlants,
  createBed,
  updateBed,
  type Bed,
  type Plant,
} from '../../api/garden'
import {
  listContainers,
  createContainer,
  updateContainer,
  deleteContainer,
  type Container,
} from '../../api/containers'
import { ApiError } from '../../api/client'
import GardenMapPage from '../GardenMapPage'

// Characterization tests: they pin down CURRENT behavior of the map's
// edit / save / move / resize / add flows, as a baseline for later refactors.

vi.mock('../../api/garden')
vi.mock('../../api/containers')

type Listeners = {
  start: () => void
  move: (event: { dx: number; dy: number }) => void
  end?: () => void
}

// Fake interact.js (same recording approach as useResizeGesture.test.tsx):
// records, per draggable() call, the node, its listeners and an unset() spy.
const fake = vi.hoisted(() => {
  const attachments: {
    node: Element
    listeners: Listeners
    unset: ReturnType<typeof import('vitest').vi.fn>
  }[] = []
  return { attachments }
})

vi.mock('interactjs', async () => {
  const { vi } = await import('vitest')
  return {
    default: (node: Element) => ({
      draggable(options: { listeners: Listeners }) {
        const unset = vi.fn()
        fake.attachments.push({ node, listeners: options.listeners, unset })
        return { unset }
      },
    }),
  }
})

// ── Fixed layout ─────────────────────────────────────────────────────────────
// Map SCALE is 2 px/in. Everything fits inside 240 in, so the canvas is
// (240 + 24) * 2 = 528 px square. getBoundingClientRect is stubbed to report
// each element's own width/height attributes at (0, 0), so the screen-to-SVG
// scale is 1 and 1 screen px = 0.5 in.
//
//   Bed A    rect   x 10..58   y 10..34    (48 x 24)
//   Bed B    rect   x 100..120 y 10..30    (20 x 20)
//   Pot      rect   x 10..22   y 100..112  (12 x 12), no plant
//   Barrel   circle x 60..80   y 100..120  (20 x 20), plant Basil, planted 2026-04-02

const bed = (id: number, name: string, x: number, y: number, w: number, h: number): Bed => ({
  id, name, notes: null, width_inches: w, height_inches: h, x_inches: x, y_inches: y,
  created_at: '2026-05-01T00:00:00Z',
})
const BED_A = bed(1, 'Bed A', 10, 10, 48, 24)
const BED_B = bed(2, 'Bed B', 100, 10, 20, 20)

const POT: Container = {
  id: 5, name: 'Pot', plant_id: null, plant_name: null, planted_date: null, shape: 'rectangle',
  x_inches: 10, y_inches: 100, width_inches: 12, height_inches: 12, notes: null,
  created_at: '2026-05-01T00:00:00Z',
}
const BARREL: Container = {
  id: 6, name: 'Barrel', plant_id: 1, plant_name: 'Basil', planted_date: '2026-04-02', shape: 'circle',
  x_inches: 60, y_inches: 100, width_inches: 20, height_inches: 20, notes: null,
  created_at: '2026-05-01T00:00:00Z',
}
const PLANTS = [
  { id: 1, name: 'Basil' },
  { id: 2, name: 'Mint' },
] as Plant[]

beforeEach(() => {
  vi.resetAllMocks()
  fake.attachments.length = 0
  vi.spyOn(SVGElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: SVGElement) {
    const width = Number(this.getAttribute('width'))
    const height = Number(this.getAttribute('height'))
    return { left: 0, top: 0, x: 0, y: 0, width, height, right: width, bottom: height, toJSON() {} } as DOMRect
  })
  vi.mocked(listBeds).mockResolvedValue([BED_A, BED_B])
  vi.mocked(listContainers).mockResolvedValue([POT, BARREL])
  vi.mocked(listPlants).mockResolvedValue(PLANTS)
})

afterEach(() => {
  vi.restoreAllMocks()
})

async function renderLoaded() {
  const utils = render(
    <MemoryRouter>
      <GardenMapPage />
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'Garden Map' })
  return utils
}

const shape = (label: string) => screen.getByRole('button', { name: label })
/** The drawn <rect> inside a bed's / rectangle container's <g>. */
const drawnRect = (label: string) => shape(label).querySelector('rect')!
const input = (label: string) => screen.getByLabelText(label)
const background = () => document.querySelector('svg.bed-canvas > rect')!

function expectDims(x: number, y: number, w: number, h: number) {
  expect(input('X (inches)')).toHaveValue(x)
  expect(input('Y (inches)')).toHaveValue(y)
  expect(input('Width (inches)')).toHaveValue(w)
  expect(input('Height (inches)')).toHaveValue(h)
}

function liveOn(node: Element) {
  const matches = fake.attachments.filter(a => a.node === node && a.unset.mock.calls.length === 0)
  expect(matches).toHaveLength(1)
  return matches[0]
}

/** Live interact.js attachments on the four resize handles, by corner (DOM order tl, tr, bl, br). */
function handleListeners() {
  const handles = Array.from(document.querySelectorAll('svg.bed-canvas > rect[width="8"]'))
  expect(handles).toHaveLength(4)
  const [tl, tr, bl, br] = handles.map(h => liveOn(h).listeners)
  return { tl, tr, bl, br }
}

describe('GardenMapPage', () => {
  it('shows the error banner when loading fails', async () => {
    vi.mocked(listBeds).mockRejectedValue(new Error('network down'))
    render(
      <MemoryRouter>
        <GardenMapPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Failed to load garden map data. Please refresh the page.',
    )
  })

  it('selecting a bed shows its edit panel with its values; Cancel deselects', async () => {
    const user = userEvent.setup()
    await renderLoaded()

    await user.click(shape('Bed Bed A'))
    expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
    expectDims(10, 10, 48, 24)

    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByText('Edit Bed A')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('X (inches)')).not.toBeInTheDocument()
  })

  it('Save sends exactly the four numeric dimensions to updateBed, then deselects and shows the updated bed', async () => {
    const user = userEvent.setup()
    vi.mocked(updateBed).mockResolvedValue({ ...BED_A, x_inches: 12, y_inches: 40, width_inches: 50, height_inches: 20 })
    await renderLoaded()

    await user.click(shape('Bed Bed A'))
    for (const [label, v] of [['X (inches)', '12'], ['Y (inches)', '40'], ['Width (inches)', '50'], ['Height (inches)', '20']]) {
      await user.clear(input(label))
      await user.type(input(label), v)
    }
    // 12..62 x 40..60 overlaps nothing (Bed B is at y 10..30, the containers at y >= 100).
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(updateBed).toHaveBeenCalledTimes(1)
    expect(updateBed).toHaveBeenCalledWith(1, {
      x_inches: 12,
      y_inches: 40,
      width_inches: 50,
      height_inches: 20,
    })
    await waitFor(() => expect(screen.queryByText('Edit Bed A')).not.toBeInTheDocument())
    // Rendered from the server's copy at 2 px/in: x 24, y 80, 100 x 40.
    const r = drawnRect('Bed Bed A')
    expect(r).toHaveAttribute('x', '24')
    expect(r).toHaveAttribute('y', '80')
    expect(r).toHaveAttribute('width', '100')
    expect(r).toHaveAttribute('height', '40')
  })

  it('an overlapping edit shows the overlap error and disables Save; a clear one enables it', async () => {
    const user = userEvent.setup()
    await renderLoaded()
    await user.click(shape('Bed Bed A'))

    // X 60: Bed A spans 60..108 x 10..34, which overlaps Bed B (100..120 x 10..30).
    await user.clear(input('X (inches)'))
    await user.type(input('X (inches)'), '60')
    expect(screen.getByText('Would overlap Bed B on the garden map')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

    // X 40: 40..88, clear of Bed B (starts at 100).
    await user.clear(input('X (inches)'))
    await user.type(input('X (inches)'), '40')
    expect(screen.queryByText(/Would overlap/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  describe('container Save payload', () => {
    it('trims the name, sends the shape, and sends null plant_id/planted_date with no plant', async () => {
      const user = userEvent.setup()
      vi.mocked(updateContainer).mockResolvedValue({ ...POT, name: 'Big Pot', shape: 'circle' })
      await renderLoaded()

      await user.click(shape('Container Pot'))
      expect(input('Planted')).toBeDisabled()
      await user.clear(input('Name'))
      await user.type(input('Name'), '  Big Pot  ')
      await user.selectOptions(input('Shape'), 'circle')
      await user.click(screen.getByRole('button', { name: 'Save' }))

      expect(updateContainer).toHaveBeenCalledWith(5, {
        name: 'Big Pot',
        x_inches: 10,
        y_inches: 100,
        width_inches: 12,
        height_inches: 12,
        shape: 'circle',
        plant_id: null,
        planted_date: null,
      })
    })

    it('sends plant_id and planted_date when a plant and a date are set', async () => {
      const user = userEvent.setup()
      vi.mocked(updateContainer).mockResolvedValue(BARREL)
      await renderLoaded()

      await user.click(shape('Container Barrel'))
      expect(input('Plant')).toHaveValue('1')
      expect(input('Planted')).toHaveValue('2026-04-02')
      await user.selectOptions(input('Plant'), 'Mint')
      fireEvent.change(input('Planted'), { target: { value: '2026-05-05' } })
      await user.click(screen.getByRole('button', { name: 'Save' }))

      expect(updateContainer).toHaveBeenCalledWith(6, {
        name: 'Barrel',
        x_inches: 60,
        y_inches: 100,
        width_inches: 20,
        height_inches: 20,
        shape: 'circle',
        plant_id: 2,
        planted_date: '2026-05-05',
      })
    })

    it('choosing "— none —" clears and disables the date, and Save sends nulls', async () => {
      const user = userEvent.setup()
      vi.mocked(updateContainer).mockResolvedValue({ ...BARREL, plant_id: null, plant_name: null, planted_date: null })
      await renderLoaded()

      await user.click(shape('Container Barrel'))
      await user.selectOptions(input('Plant'), '— none —')
      expect(input('Planted')).toHaveValue('')
      expect(input('Planted')).toBeDisabled()

      await user.click(screen.getByRole('button', { name: 'Save' }))
      expect(updateContainer).toHaveBeenCalledWith(6, expect.objectContaining({ plant_id: null, planted_date: null }))
    })
  })

  describe('Delete container', () => {
    it('does nothing when the confirm is cancelled', async () => {
      const user = userEvent.setup()
      const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
      await renderLoaded()

      await user.click(shape('Container Pot'))
      await user.click(screen.getByRole('button', { name: 'Delete container' }))
      expect(confirm).toHaveBeenCalledWith('Delete container "Pot"?')
      expect(deleteContainer).not.toHaveBeenCalled()
      expect(shape('Container Pot')).toBeInTheDocument()
    })

    it('deletes and removes the container when confirmed', async () => {
      const user = userEvent.setup()
      vi.spyOn(window, 'confirm').mockReturnValue(true)
      vi.mocked(deleteContainer).mockResolvedValue()
      await renderLoaded()

      await user.click(shape('Container Pot'))
      await user.click(screen.getByRole('button', { name: 'Delete container' }))
      expect(deleteContainer).toHaveBeenCalledWith(5)
      await waitFor(() =>
        expect(screen.queryByRole('button', { name: 'Container Pot' })).not.toBeInTheDocument(),
      )
      expect(screen.queryByText('Edit Pot')).not.toBeInTheDocument()
    })
  })

  describe('Save failure', () => {
    it('shows the ApiError message and keeps the bed selected', async () => {
      const user = userEvent.setup()
      vi.mocked(updateBed).mockRejectedValue(new ApiError(409, 'Bed is locked.'))
      await renderLoaded()

      await user.click(shape('Bed Bed A'))
      await user.click(screen.getByRole('button', { name: 'Save' }))
      expect(await screen.findByRole('alert')).toHaveTextContent('Bed is locked.')
      expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    })

    it('shows the generic message for a non-ApiError and keeps the container selected', async () => {
      const user = userEvent.setup()
      vi.mocked(updateContainer).mockRejectedValue(new Error('boom'))
      await renderLoaded()

      await user.click(shape('Container Pot'))
      await user.click(screen.getByRole('button', { name: 'Save' }))
      expect(await screen.findByRole('alert')).toHaveTextContent('Failed to update container.')
      expect(screen.getByText('Edit Pot')).toBeInTheDocument()
    })

    it('uses "Failed to update bed." as the generic bed message', async () => {
      const user = userEvent.setup()
      vi.mocked(updateBed).mockRejectedValue(new Error('boom'))
      await renderLoaded()

      await user.click(shape('Bed Bed A'))
      await user.click(screen.getByRole('button', { name: 'Save' }))
      expect(await screen.findByRole('alert')).toHaveTextContent('Failed to update bed.')
      expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
    })
  })

  describe('add flow', () => {
    it('clicking empty map shows the clicked position and the type chooser', async () => {
      await renderLoaded()
      // clientX 400, clientY 300 at scale 1 -> 400 / 300 SVG px -> / 2 px/in = 200, 150 in.
      fireEvent.click(background(), { clientX: 400, clientY: 300 })
      expect(screen.getByText('At 200.0", 150.0"')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Add Bed here' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Add Container here' })).toBeInTheDocument()
    })

    it('add bed: an overlapping size disables Add; a clear one calls createBed at the clicked spot', async () => {
      const user = userEvent.setup()
      vi.mocked(createBed).mockResolvedValue(bed(3, 'New bed', 80, 20, 10, 5))
      await renderLoaded()

      // clientX 160, clientY 40 -> 80, 20 in.
      fireEvent.click(background(), { clientX: 160, clientY: 40 })
      expect(screen.getByText('At 80.0", 20.0"')).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Add Bed here' }))
      await user.type(input('Name'), '  New bed ')
      await user.type(input('Width (inches)'), '30')
      await user.type(input('Height (inches)'), '5')
      // 80..110 x 20..25 overlaps Bed B (100..120 x 10..30).
      expect(screen.getByText('Would overlap Bed B on the garden map')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Add Bed' })).toBeDisabled()

      // 80..90 is clear of Bed A (ends at 58) and Bed B (starts at 100).
      await user.clear(input('Width (inches)'))
      await user.type(input('Width (inches)'), '10')
      expect(screen.queryByText(/Would overlap/)).not.toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Add Bed' }))

      expect(createBed).toHaveBeenCalledWith({
        name: 'New bed',
        width_inches: 10,
        height_inches: 5,
        x_inches: 80,
        y_inches: 20,
      })
      expect(await screen.findByRole('button', { name: 'Bed New bed' })).toBeInTheDocument()
      expect(screen.queryByText('At 80.0", 20.0"')).not.toBeInTheDocument()
    })

    it('add container: an overlapping size disables Add; a clear one sends shape, plant and date', async () => {
      const user = userEvent.setup()
      vi.mocked(createContainer).mockResolvedValue({
        ...POT, id: 9, name: 'Tub', shape: 'circle', x_inches: 80, y_inches: 20, width_inches: 8, height_inches: 8,
        plant_id: 2, plant_name: 'Mint', planted_date: '2026-06-01',
      })
      await renderLoaded()

      fireEvent.click(background(), { clientX: 160, clientY: 40 }) // 80, 20 in
      await user.click(screen.getByRole('button', { name: 'Add Container here' }))
      await user.type(input('Name'), 'Tub')
      await user.type(input('Width (inches)'), '30')
      await user.type(input('Height (inches)'), '5')
      // Rectangle 80..110 x 20..25 overlaps Bed B.
      expect(screen.getByText('Would overlap Bed B on the garden map')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Add Container' })).toBeDisabled()

      // Circle in the 8 x 8 box at (80, 20): center (84, 24), r 4. Nearest point
      // of Bed B is (100, 24), 16 in away > 4, so no overlap.
      await user.clear(input('Width (inches)'))
      await user.type(input('Width (inches)'), '8')
      await user.clear(input('Height (inches)'))
      await user.type(input('Height (inches)'), '8')
      await user.selectOptions(input('Shape'), 'circle')
      expect(input('Planted')).toBeDisabled()
      await user.selectOptions(input('Plant (optional)'), 'Mint')
      expect(input('Planted')).toBeEnabled()
      fireEvent.change(input('Planted'), { target: { value: '2026-06-01' } })
      await user.click(screen.getByRole('button', { name: 'Add Container' }))

      expect(createContainer).toHaveBeenCalledWith({
        name: 'Tub',
        width_inches: 8,
        height_inches: 8,
        shape: 'circle',
        plant_id: 2,
        planted_date: '2026-06-01',
        x_inches: 80,
        y_inches: 20,
      })
      expect(await screen.findByRole('button', { name: 'Container Tub' })).toBeInTheDocument()
    })
  })

  describe('resize via the corner handles (fake interact)', () => {
    it('br corner grows width/height by the pointer delta at 2 px/in', async () => {
      const user = userEvent.setup()
      await renderLoaded()
      await user.click(shape('Bed Bed A'))
      const { br } = handleListeners()

      // dx 10 px, dy 6 px at scale 1 and 2 px/in -> +5 in, +3 in.
      // br keeps x/y: 10, 10, width 48 + 5 = 53, height 24 + 3 = 27.
      act(() => {
        br.start()
        br.move({ dx: 10, dy: 6 })
      })
      expectDims(10, 10, 53, 27)
    })

    it('a move that would overlap a neighbor leaves the inputs unchanged', async () => {
      const user = userEvent.setup()
      await renderLoaded()
      await user.click(shape('Bed Bed A'))
      const { tr } = handleListeners()

      act(() => {
        tr.start()
        tr.move({ dx: 10, dy: 0 }) // +5 in -> width 53 (right edge 63), allowed
      })
      expectDims(10, 10, 53, 24)

      act(() => {
        // Accumulated dx 90 px = +45 in -> width 93, right edge 103: overlaps Bed B (from 100).
        tr.move({ dx: 80, dy: 0 })
      })
      expectDims(10, 10, 53, 24)
    })
  })

  describe('drag-to-move the selected shape (fake interact)', () => {
    it('moves X/Y by the pointer delta and blocks a move into a neighbor', async () => {
      const user = userEvent.setup()
      await renderLoaded()
      await user.click(shape('Bed Bed A'))
      const drag = liveOn(shape('Bed Bed A')).listeners

      // dx 20 px, dy 10 px -> +10 in, +5 in -> X 20, Y 15.
      act(() => {
        drag.start()
        drag.move({ dx: 20, dy: 10 })
      })
      expectDims(20, 15, 48, 24)

      // Accumulated dx 90 px = +45 in -> x 55, spanning 55..103 x 15..39: overlaps Bed B.
      act(() => {
        drag.move({ dx: 70, dy: 0 })
      })
      expectDims(20, 15, 48, 24)
    })
  })

  describe('initial load failure', () => {
    it('shows only the error: no map, no add flow, no edit panels', async () => {
      vi.mocked(listBeds).mockRejectedValue(new Error('network down'))
      render(
        <MemoryRouter>
          <GardenMapPage />
        </MemoryRouter>,
      )
      expect(await screen.findByRole('alert')).toHaveTextContent(
        'Failed to load garden map data. Please refresh the page.',
      )
      expect(screen.getByRole('heading', { name: 'Garden Map' })).toBeInTheDocument()

      expect(screen.queryByRole('img', { name: 'Whole garden map' })).not.toBeInTheDocument()
      expect(document.querySelector('svg.bed-canvas')).toBeNull()
      expect(screen.queryByRole('button', { name: 'Add Bed here' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Add Container here' })).not.toBeInTheDocument()
      expect(screen.queryByText('Click the map to add a bed or container.')).not.toBeInTheDocument()
    })
  })

  describe('after a successful load', () => {
    it('renders every loaded bed and container on the map', async () => {
      await renderLoaded()
      expect(screen.getByRole('img', { name: 'Whole garden map' })).toBeInTheDocument()
      for (const label of ['Bed Bed A', 'Bed Bed B', 'Container Pot', 'Container Barrel']) {
        expect(shape(label)).toBeInTheDocument()
      }
    })

    it('a failed add keeps the map and the add form, and shows the error', async () => {
      const user = userEvent.setup()
      vi.mocked(createBed).mockRejectedValue(new ApiError(409, 'Overlaps another bed.'))
      await renderLoaded()

      fireEvent.click(background(), { clientX: 400, clientY: 300 })
      await user.click(screen.getByRole('button', { name: 'Add Bed here' }))
      await user.type(input('Name'), 'New bed')
      fireEvent.change(input('Width (inches)'), { target: { value: '10' } })
      fireEvent.change(input('Height (inches)'), { target: { value: '5' } })
      await user.click(screen.getByRole('button', { name: 'Add Bed' }))

      expect(await screen.findByRole('alert')).toHaveTextContent('Overlaps another bed.')
      expect(screen.getByRole('img', { name: 'Whole garden map' })).toBeInTheDocument()
      expect(shape('Bed Bed A')).toBeInTheDocument()
      expect(input('Name')).toHaveValue('New bed')
      expect(screen.getByRole('button', { name: 'Add Bed' })).toBeEnabled()
    })
  })

  describe('a blank X is invalid', () => {
    const handleCount = () => document.querySelectorAll('svg.bed-canvas > rect[width="8"]').length

    it('clearing X draws the shape at its saved position, removes the handles and disables Save; retyping restores them', async () => {
      const user = userEvent.setup()
      await renderLoaded()

      await user.click(shape('Bed Bed A'))
      expect(handleCount()).toBe(4)
      await user.clear(input('X (inches)'))
      expect(input('X (inches)')).toHaveValue(null)

      // Saved Bed A at 2 px/in: x 10 * 2 = 20, y 10 * 2 = 20.
      expect(drawnRect('Bed Bed A')).toHaveAttribute('x', '20')
      expect(drawnRect('Bed Bed A')).toHaveAttribute('y', '20')
      expect(handleCount()).toBe(0)
      expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
      await user.click(screen.getByRole('button', { name: 'Save' }))
      expect(updateBed).not.toHaveBeenCalled()

      // X 30: 30..78 x 10..34, clear of Bed B (from 100). Drawn at 30 * 2 = 60.
      await user.type(input('X (inches)'), '30')
      expect(handleCount()).toBe(4)
      expect(drawnRect('Bed Bed A')).toHaveAttribute('x', '60')
      expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
    })

    it('after clearing X, a drag-move attempt leaves X/Y unchanged', async () => {
      const user = userEvent.setup()
      await renderLoaded()
      await user.click(shape('Bed Bed A'))
      await user.clear(input('X (inches)'))
      const drag = liveOn(shape('Bed Bed A')).listeners

      // dx 20 px, dy 10 px would be +10 in, +5 in on a valid box.
      act(() => {
        drag.start()
        drag.move({ dx: 20, dy: 10 })
      })
      expect(input('X (inches)')).toHaveValue(null)
      expect(input('Y (inches)')).toHaveValue(10)
      expect(drawnRect('Bed Bed A')).toHaveAttribute('x', '20')
    })

    it('after retyping X, resizing via a handle works without reselecting', async () => {
      const user = userEvent.setup()
      await renderLoaded()
      await user.click(shape('Bed Bed A'))
      await user.clear(input('X (inches)'))
      await user.type(input('X (inches)'), '30')
      const { br } = handleListeners()

      // dx 10 px, dy 6 px at 2 px/in -> +5 in, +3 in: width 53, height 27 at (30, 10).
      // 30..83 x 10..37 is clear of Bed B (from x 100).
      act(() => {
        br.start()
        br.move({ dx: 10, dy: 6 })
      })
      expectDims(30, 10, 53, 27)
    })
  })

  describe('selection reloads from the saved entity', () => {
    it('reselecting a circle container after a bed shows its saved box and shape, not the unsaved edits', async () => {
      const user = userEvent.setup()
      await renderLoaded()

      await user.click(shape('Container Barrel'))
      await user.clear(input('Width (inches)'))
      await user.type(input('Width (inches)'), '30')
      await user.selectOptions(input('Shape'), 'rectangle')
      expectDims(60, 100, 30, 20)

      await user.click(shape('Bed Bed A'))
      expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
      expectDims(10, 10, 48, 24)

      await user.click(shape('Container Barrel'))
      expect(screen.getByText('Edit Barrel')).toBeInTheDocument()
      expectDims(60, 100, 20, 20)
      expect(input('Shape')).toHaveValue('circle')
      expect(shape('Container Barrel').querySelector('circle')).not.toBeNull()
      expect(updateContainer).not.toHaveBeenCalled()
    })

    it('selecting another bed after editing one loads the second bed\'s saved values', async () => {
      const user = userEvent.setup()
      await renderLoaded()

      await user.click(shape('Bed Bed A'))
      await user.clear(input('Width (inches)'))
      await user.type(input('Width (inches)'), '30')
      expectDims(10, 10, 30, 24)

      await user.click(shape('Bed Bed B'))
      expect(screen.getByText('Edit Bed B')).toBeInTheDocument()
      expectDims(100, 10, 20, 20)

      await user.click(shape('Bed Bed A'))
      expectDims(10, 10, 48, 24)
      expect(updateBed).not.toHaveBeenCalled()
    })

    it('a bed selected right after a circle container is still overlap-checked as a rectangle', async () => {
      const user = userEvent.setup()
      await renderLoaded()

      await user.click(shape('Container Barrel'))
      await user.click(shape('Bed Bed B'))

      // Bed B (20 x 20) moved to (56, 32): box 56..76 x 32..52. As a rectangle it
      // overlaps Bed A (10..58 x 10..34) in the corner 56..58 x 32..34. As a circle
      // (center (66, 42), r 10) it would not: Bed A's nearest point (58, 34) is
      // hypot(8, 8) ≈ 11.3 in away > 10.
      await user.clear(input('X (inches)'))
      await user.type(input('X (inches)'), '56')
      await user.clear(input('Y (inches)'))
      await user.type(input('Y (inches)'), '32')
      expectDims(56, 32, 20, 20)
      expect(screen.getByText('Would overlap Bed A on the garden map')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
      // Drawn as a rectangle, too.
      expect(shape('Bed Bed B').querySelector('circle')).toBeNull()
    })
  })
})

describe('GardenMapPage drag-to-move: staged values and selection (fake interact)', () => {
  it('judges a drag with the staged width, not the saved one', async () => {
    const user = userEvent.setup()
    await renderLoaded()
    await user.click(shape('Bed Bed A'))

    // Staged width 60: 10..70 x 10..34, still clear of Bed B (100..120 x 10..30).
    await user.clear(input('Width (inches)'))
    await user.type(input('Width (inches)'), '60')
    expect(screen.queryByText(/Would overlap/)).not.toBeInTheDocument()
    const drag = liveOn(shape('Bed Bed A')).listeners

    // dx 20 px -> +10 in -> x 20: 20..80, clear.
    act(() => {
      drag.start()
      drag.move({ dx: 20, dy: 0 })
    })
    expectDims(20, 10, 60, 24)

    // Accumulated dx 70 px -> +35 in -> x 45. Staged width 60: 45..105 overlaps
    // Bed B (from 100), so the move is blocked. At the saved width 48 it would
    // span 45..93 and be allowed.
    act(() => {
      drag.move({ dx: 50, dy: 0 })
    })
    expectDims(20, 10, 60, 24)
  })

  it('does nothing when the staged box is invalid (Width cleared)', async () => {
    const user = userEvent.setup()
    await renderLoaded()
    await user.click(shape('Bed Bed A'))
    await user.clear(input('Width (inches)'))
    const drag = liveOn(shape('Bed Bed A')).listeners

    // Would be +10 in, +5 in if the box were valid.
    act(() => {
      drag.start()
      drag.move({ dx: 20, dy: 10 })
    })
    expect(input('X (inches)')).toHaveValue(10)
    expect(input('Y (inches)')).toHaveValue(10)
    expect(input('Width (inches)')).toHaveValue(null)

    // The gesture started on an invalid box, so it stays inert for its whole
    // length: making the box valid again mid-drag does not revive it.
    await user.type(input('Width (inches)'), '48')
    act(() => {
      drag.move({ dx: 20, dy: 10 }) // accumulated 40, 20 px would be +20, +10 in
    })
    expectDims(10, 10, 48, 24)
  })

  it('after selecting another shape only the new shape has a live drag listener', async () => {
    const user = userEvent.setup()
    await renderLoaded()

    await user.click(shape('Bed Bed A'))
    const nodeA = shape('Bed Bed A')
    const first = liveOn(nodeA)

    await user.click(shape('Bed Bed B'))
    expect(first.unset).toHaveBeenCalledTimes(1)
    expect(fake.attachments.filter(a => a.node === nodeA && a.unset.mock.calls.length === 0)).toHaveLength(0)
    liveOn(shape('Bed Bed B'))
    // The only live attachment on a shape <g> is Bed B's.
    const liveShapes = fake.attachments.filter(
      a => a.node.tagName.toLowerCase() === 'g' && a.unset.mock.calls.length === 0,
    )
    expect(liveShapes).toHaveLength(1)
    expect(liveShapes[0].node).toBe(shape('Bed Bed B'))
  })

  it('checks a dragged circle with circle geometry; the rectangle version of the same move is blocked', async () => {
    const user = userEvent.setup()
    await renderLoaded()

    // Barrel (20 x 20 at 60, 100) dragged by dx -8 px, dy -136 px -> -4 in, -68 in -> (56, 32):
    // box 56..76 x 32..52. Its bounding box overlaps Bed A (10..58 x 10..34) in the
    // corner 56..58 x 32..34, but the circle (center (66, 42), r 10) does not: Bed A's
    // nearest point (58, 34) is hypot(8, 8) ≈ 11.3 in away > 10. Clear of Bed B (x >= 100).
    await user.click(shape('Container Barrel'))
    const circleDrag = liveOn(shape('Container Barrel')).listeners
    act(() => {
      circleDrag.start()
      circleDrag.move({ dx: -8, dy: -136 })
    })
    expectDims(56, 32, 20, 20)

    // Same move as a rectangle: blocked by Bed A's corner.
    await user.click(shape('Bed Bed A'))
    await user.click(shape('Container Barrel'))
    await user.selectOptions(input('Shape'), 'rectangle')
    expectDims(60, 100, 20, 20)
    const rectDrag = liveOn(shape('Container Barrel')).listeners
    act(() => {
      rectDrag.start()
      rectDrag.move({ dx: -8, dy: -136 })
    })
    expectDims(60, 100, 20, 20)
  })
})

describe('GardenMapPage: the click after a drag-move (fake interact)', () => {
  const handleCount = () => document.querySelectorAll('svg.bed-canvas > rect[width="8"]').length

  // The listeners' `end` is called optionally: before this fix the map had no onEnd,
  // so no end listener was attached and the release did nothing.

  /** Select Bed A (a plain click) and return its live drag listeners. */
  async function selectBedA() {
    await renderLoaded()
    fireEvent.click(shape('Bed Bed A'))
    expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
    return liveOn(shape('Bed Bed A')).listeners
  }

  function expectDeselected() {
    expect(screen.queryByText('Edit Bed A')).not.toBeInTheDocument()
    expect(handleCount()).toBe(0)
    // Drawn from the saved Bed A again: x 10 * 2 = 20.
    expect(drawnRect('Bed Bed A')).toHaveAttribute('x', '20')
  }

  it('a click right after a real drag is swallowed: the shape stays selected with the dragged X/Y', async () => {
    const drag = await selectBedA()

    // dx 20 px, dy 10 px -> +10 in, +5 in -> X 20, Y 15 (clear of Bed B).
    act(() => {
      drag.start()
      drag.move({ dx: 20, dy: 10 })
      drag.end?.()
    })
    fireEvent.click(shape('Bed Bed A'))

    expect(screen.getByText('Edit Bed A')).toBeInTheDocument()
    expectDims(20, 15, 48, 24)
    expect(handleCount()).toBe(4)
    expect(drawnRect('Bed Bed A')).toHaveAttribute('x', '40')
  })

  it('a click on the selected shape with no drag deselects it', async () => {
    await selectBedA()
    fireEvent.click(shape('Bed Bed A'))
    expectDeselected()
  })

  it('a click more than 100 ms after a drag toggles the selection off as normal', async () => {
    const drag = await selectBedA()
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    try {
      act(() => {
        drag.start()
        drag.move({ dx: 20, dy: 10 })
        drag.end?.()
      })
      act(() => {
        vi.advanceTimersByTime(101)
      })
      fireEvent.click(shape('Bed Bed A'))
      expectDeselected()
    } finally {
      vi.useRealTimers()
    }
  })

  it('a drag of 3 px or less counts as a click: the click after it deselects', async () => {
    const drag = await selectBedA()

    // hypot(2, 2) ≈ 2.83 px <= 3.
    act(() => {
      drag.start()
      drag.move({ dx: 2, dy: 2 })
      drag.end?.()
    })
    fireEvent.click(shape('Bed Bed A'))
    expectDeselected()
  })
})
