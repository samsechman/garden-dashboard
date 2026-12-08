import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  createPlacement,
  updatePlacement,
  deletePlacement,
  updateBed,
  type Bed,
  type BedWithPlacements,
  type Placement,
  type Plant,
} from '../../api/garden'
import { ApiError } from '../../api/client'
import BedCard from '../BedCard'

// Characterization tests: they pin down CURRENT behavior of BedCard's
// edit / save / move / resize / add / rename flows, as a baseline for later
// refactors. (Handle re-attachment after clearing Width/Height is covered in
// BedCard.resizeHandles.test.tsx.)

vi.mock('../../api/garden')
vi.mock('../MoistureWidget', () => ({ default: () => null }))
vi.mock('../FertilizerLogPanel', () => ({ default: () => null }))

type Listeners = {
  start: () => void
  move: (event: { dx: number; dy: number }) => void
  end?: () => void
}

// Fake interact.js (same recording approach as useResizeGesture.test.tsx).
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
// BedCard SCALE is 4 px/in. The bed is 48 x 36 in -> a 192 x 144 px svg.
// getBoundingClientRect is stubbed to report each element's own width/height
// at (0, 0), so the screen-to-SVG scale is 1 and 1 screen px = 0.25 in.
//
//   Basil  rect   x 10..16  y 10..14  (6 x 4)
//   Mint   circle x 30..36  y 10..16  (6 x 6) -> center (33, 13), r (6 + 6) / 4 = 3

const placement = (
  id: number, name: string, x: number, y: number, w: number, h: number, shape: Placement['shape'],
): Placement => ({
  id, bed_id: 1, plant_id: id, plant_name: name, x_inches: x, y_inches: y,
  width_inches: w, height_inches: h, shape, planted_date: '2026-05-01', notes: null,
  created_at: '2026-05-01T00:00:00Z',
})
const BASIL = placement(7, 'Basil', 10, 10, 6, 4, 'rectangle')
const MINT = placement(8, 'Mint', 30, 10, 6, 6, 'circle')
const BED: BedWithPlacements = {
  id: 1, name: 'Bed A', notes: null, width_inches: 48, height_inches: 36, x_inches: 0, y_inches: 0,
  created_at: '2026-05-01T00:00:00Z', placements: [BASIL, MINT],
}
const PLANTS = [
  { id: 3, name: 'Basil' },
  { id: 4, name: 'Mint' },
] as Plant[]

beforeEach(() => {
  vi.resetAllMocks()
  fake.attachments.length = 0
  vi.spyOn(SVGElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: SVGElement) {
    const width = Number(this.getAttribute('width'))
    const height = Number(this.getAttribute('height'))
    return { left: 0, top: 0, x: 0, y: 0, width, height, right: width, bottom: height, toJSON() {} } as DOMRect
  })
})

afterEach(() => {
  vi.restoreAllMocks()
})

function renderCard(props: { onDelete?: () => void; onRename?: (name: string) => void } = {}) {
  const onDelete = props.onDelete ?? vi.fn()
  const onRename = props.onRename ?? vi.fn()
  const utils = render(<BedCard bed={BED} plants={PLANTS} onDelete={onDelete} onRename={onRename} />)
  return { ...utils, onDelete, onRename }
}

const plantG = (name: string) => screen.getByRole('button', { name: `${name}, planted 2026-05-01` })
const input = (label: string) => screen.getByLabelText(label)
const svg = () => document.querySelector('svg.bed-canvas')!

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

async function setField(user: ReturnType<typeof userEvent.setup>, label: string, value: string) {
  await user.clear(input(label))
  await user.type(input(label), value)
}

describe('BedCard flows', () => {
  it('select, edit and Save sends x/y/width/height and shape to updatePlacement, then deselects', async () => {
    const user = userEvent.setup()
    vi.mocked(updatePlacement).mockResolvedValue({
      ...BASIL, x_inches: 12, y_inches: 20, width_inches: 8, height_inches: 5, shape: 'circle',
    })
    renderCard()

    await user.click(plantG('Basil'))
    expect(screen.getByText('Edit Basil')).toBeInTheDocument()
    expectDims(10, 10, 6, 4)
    expect(input('Shape')).toHaveValue('rectangle')

    await setField(user, 'X (inches)', '12')
    await setField(user, 'Y (inches)', '20')
    await setField(user, 'Width (inches)', '8')
    await setField(user, 'Height (inches)', '5')
    await user.selectOptions(input('Shape'), 'circle')
    // Circle box 12..20 x 20..25: inside 48 x 36; center (16, 22.5), r 3.25 is far from Mint.
    await user.click(screen.getByRole('button', { name: 'Save' }))

    expect(updatePlacement).toHaveBeenCalledTimes(1)
    expect(updatePlacement).toHaveBeenCalledWith(1, 7, {
      x_inches: 12,
      y_inches: 20,
      width_inches: 8,
      height_inches: 5,
      shape: 'circle',
    })
    await waitFor(() => expect(screen.queryByText('Edit Basil')).not.toBeInTheDocument())
    // The saved plant is now drawn as a circle from the server copy.
    expect(plantG('Basil').querySelector('circle')).not.toBeNull()
  })

  it('"Would go outside the bed" and "Would overlap another plant" disable Save', async () => {
    const user = userEvent.setup()
    renderCard()
    await user.click(plantG('Basil'))

    // X 44: 44 + 6 = 50 > 48.
    await setField(user, 'X (inches)', '44')
    expect(screen.getByText('Would go outside the bed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

    // X 28: rect 28..34 x 10..14 contains Mint's center (33, 13).
    await setField(user, 'X (inches)', '28')
    expect(screen.getByText('Would overlap another plant')).toBeInTheDocument()
    expect(screen.queryByText('Would go outside the bed')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

    // X 20: rect 20..26; nearest point to (33, 13) is (26, 13), 7 in away > 3.
    await setField(user, 'X (inches)', '20')
    expect(screen.queryByText(/Would/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
  })

  describe('drag-to-move (fake interact)', () => {
    it('on end, persists the dropped position via updatePlacement, rounded to 2 decimals', async () => {
      vi.mocked(updatePlacement).mockResolvedValue({ ...BASIL, x_inches: 13.31, y_inches: 10.63 })
      renderCard()
      const drag = liveOn(plantG('Basil')).listeners

      // x = 10 + 13.234 / 4 = 13.3085 -> round(1330.85) / 100 = 13.31
      // y = 10 +  2.5   / 4 = 10.625  -> round(1062.5)  / 100 = 10.63
      // Box 13.31..19.31 x 10.63..14.63 is inside the bed and clear of Mint.
      // Total movement hypot(13.234, 2.5) > 3 px, so it counts as a drag.
      act(() => {
        drag.start()
        drag.move({ dx: 13.234, dy: 2.5 })
        drag.end!()
      })

      expect(updatePlacement).toHaveBeenCalledTimes(1)
      expect(updatePlacement).toHaveBeenCalledWith(1, 7, { x_inches: 13.31, y_inches: 10.63 })
      // Drawn from the server copy after the save: 13.31 * 4 = 53.24 px.
      await waitFor(() =>
        expect(Number(plantG('Basil').querySelector('rect:last-of-type')!.getAttribute('x'))).toBeCloseTo(53.24),
      )
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })

    it.each([
      // dx 80 px = +20 in -> x 30: rect 30..36 x 10..14 contains Mint's center (33, 13).
      ['onto another plant', 80],
      // dx 160 px = +40 in -> x 50: 50 + 6 = 56 > 48.
      ['outside the bed', 160],
    ])('a drop %s shows "Can\'t drop there" and makes no API call', (_label, dx) => {
      renderCard()
      const drag = liveOn(plantG('Basil')).listeners

      act(() => {
        drag.start()
        drag.move({ dx, dy: 0 })
        drag.end!()
      })

      expect(screen.getByRole('alert')).toHaveTextContent(
        "Can't drop there — it would overlap another plant or leave the bed.",
      )
      expect(updatePlacement).not.toHaveBeenCalled()
    })

    it('dragging the selected plant updates its X/Y inputs to the saved position and keeps it selected', async () => {
      const user = userEvent.setup()
      vi.mocked(updatePlacement).mockResolvedValue({ ...BASIL, x_inches: 13.31, y_inches: 10.63 })
      renderCard()
      await user.click(plantG('Basil'))
      expectDims(10, 10, 6, 4)
      const drag = liveOn(plantG('Basil')).listeners

      // Same numbers as the persist test above: the drag starts from the (unchanged)
      // edit box 10, 10 and drops at x 13.31, y 10.63 (rounded to 2 decimals).
      act(() => {
        drag.start()
        drag.move({ dx: 13.234, dy: 2.5 })
        drag.end!()
      })

      expect(updatePlacement).toHaveBeenCalledTimes(1)
      expect(updatePlacement).toHaveBeenCalledWith(1, 7, { x_inches: 13.31, y_inches: 10.63 })
      // After the save resolves, the panel's X/Y come from the server copy; W/H unchanged.
      await waitFor(() => expect(input('X (inches)')).toHaveValue(13.31))
      expectDims(13.31, 10.63, 6, 4)
      expect(screen.getByText('Edit Basil')).toBeInTheDocument()
    })

    it('a drag of the selected plant is judged against its edited (unsaved) box', async () => {
      const user = userEvent.setup()
      renderCard()
      await user.click(plantG('Basil'))

      // Width 21: rect 10..31 x 10..14; nearest point to Mint's center (33, 13) is
      // (31, 13), 2 in away < 3, so the edited box already overlaps Mint.
      await setField(user, 'Width (inches)', '21')
      expect(screen.getByText('Would overlap another plant')).toBeInTheDocument()

      // dx 8 px = +2 in -> x 12. With the saved width 6 (12..18) that spot would be
      // clear; with the edited width 21 (12..33) it contains Mint's center: invalid.
      const drag = liveOn(plantG('Basil')).listeners
      act(() => {
        drag.start()
        drag.move({ dx: 8, dy: 0 })
        drag.end!()
      })

      expect(screen.getByRole('alert')).toHaveTextContent(
        "Can't drop there — it would overlap another plant or leave the bed.",
      )
      expect(updatePlacement).not.toHaveBeenCalled()
    })
  })

  it('reselecting a plant reloads its saved values, discarding unsaved edits', async () => {
    const user = userEvent.setup()
    renderCard()

    await user.click(plantG('Basil'))
    await setField(user, 'Width (inches)', '9')
    expectDims(10, 10, 9, 4)

    // Switching to Mint without saving loads Mint's saved box.
    await user.click(plantG('Mint'))
    expect(screen.getByText('Edit Mint')).toBeInTheDocument()
    expectDims(30, 10, 6, 6)

    // Back to Basil: its saved width 6, not the edited 9.
    await user.click(plantG('Basil'))
    expect(screen.getByText('Edit Basil')).toBeInTheDocument()
    expectDims(10, 10, 6, 4)
    expect(updatePlacement).not.toHaveBeenCalled()
  })

  describe('resize via the corner handles (fake interact)', () => {
    it('br grows the inputs by the pointer delta and is blocked at a neighbor', async () => {
      const user = userEvent.setup()
      renderCard()
      await user.click(plantG('Basil'))
      const { br } = handleListeners()

      // dx 8 px, dy 4 px at 4 px/in -> +2 in, +1 in: width 8, height 5; x/y fixed.
      act(() => {
        br.start()
        br.move({ dx: 8, dy: 4 })
      })
      expectDims(10, 10, 8, 5)

      // Accumulated dx 64 px = +16 in -> width 22, rect 10..32 x 10..15.
      // Nearest point to Mint's center (33, 13) is (32, 13), 1 in away < 3: blocked.
      act(() => {
        br.move({ dx: 56, dy: 0 })
      })
      expectDims(10, 10, 8, 5)
    })

    it('bl is blocked at the bed edge', async () => {
      const user = userEvent.setup()
      renderCard()
      await user.click(plantG('Basil'))
      const { bl } = handleListeners()

      // dx -32 px = -8 in -> x 2, width 14: allowed.
      act(() => {
        bl.start()
        bl.move({ dx: -32, dy: 0 })
      })
      expectDims(2, 10, 14, 4)

      // Accumulated dx -48 px = -12 in -> x -2: outside the bed, blocked.
      act(() => {
        bl.move({ dx: -16, dy: 0 })
      })
      expectDims(2, 10, 14, 4)
    })
  })

  it('Remove plant calls deletePlacement and removes the plant', async () => {
    const user = userEvent.setup()
    vi.mocked(deletePlacement).mockResolvedValue()
    renderCard()

    await user.click(plantG('Basil'))
    await user.click(screen.getByRole('button', { name: 'Remove plant' }))

    expect(deletePlacement).toHaveBeenCalledWith(1, 7)
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Basil, planted 2026-05-01' })).not.toBeInTheDocument(),
    )
    expect(screen.queryByText('Edit Basil')).not.toBeInTheDocument()
    expect(plantG('Mint')).toBeInTheDocument()
  })

  it('add-plant flow sends the clicked x/y and the form values to createPlacement', async () => {
    const user = userEvent.setup()
    vi.mocked(createPlacement).mockResolvedValue({
      ...placement(9, 'Basil', 25, 20, 4, 4, 'rectangle'), plant_id: 3, planted_date: '2026-06-01',
    })
    renderCard()

    // clientX 100, clientY 80 at scale 1 -> 100 / 80 SVG px -> / 4 px/in = 25, 20 in.
    fireEvent.click(svg(), { clientX: 100, clientY: 80 })
    expect(screen.getByText('Add plant — 25.0", 20.0"')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add Plant' })).toBeDisabled()

    await user.selectOptions(input('Plant'), 'Basil')
    await user.type(input('Width (inches)'), '4')
    await user.type(input('Height (inches)'), '4')
    fireEvent.change(input('Planted'), { target: { value: '2026-06-01' } })
    // 25..29 x 20..24: inside the bed; nearest point to Mint's center is (29, 20), ~8.1 in away.
    await user.click(screen.getByRole('button', { name: 'Add Plant' }))

    expect(createPlacement).toHaveBeenCalledWith(1, {
      plant_id: 3,
      x_inches: 25,
      y_inches: 20,
      width_inches: 4,
      height_inches: 4,
      shape: 'rectangle',
      planted_date: '2026-06-01',
    })
    expect(await screen.findByRole('button', { name: 'Basil, planted 2026-06-01' })).toBeInTheDocument()
    expect(screen.queryByText(/Add plant —/)).not.toBeInTheDocument()
  })

  describe('rename', () => {
    it('Enter calls updateBed once with the trimmed name', async () => {
      const user = userEvent.setup()
      vi.mocked(updateBed).mockResolvedValue({ ...(BED as Bed), name: 'Raised bed' })
      const { onRename } = renderCard()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), '  Raised bed  {Enter}')

      await waitFor(() => expect(onRename).toHaveBeenCalledWith('Raised bed'))
      await waitFor(() => expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument())
      // In jsdom, disabling and then unmounting the focused input fires no blur.
      expect(updateBed).toHaveBeenCalledTimes(1)
      expect(updateBed).toHaveBeenCalledWith(1, { name: 'Raised bed' })
      expect(onRename).toHaveBeenCalledTimes(1)
    })

    it('Enter followed by a blur while the save is in flight calls updateBed and onRename once', async () => {
      const user = userEvent.setup()
      let resolve!: (b: Bed) => void
      vi.mocked(updateBed).mockReturnValue(new Promise<Bed>(r => (resolve = r)))
      const { onRename } = renderCard()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), '  Raised bed  {Enter}')
      expect(updateBed).toHaveBeenCalledTimes(1)

      // The save is still pending; a blur (e.g. from the input becoming disabled) is ignored.
      fireEvent.blur(input('Bed name'))
      expect(updateBed).toHaveBeenCalledTimes(1)

      await act(async () => resolve({ ...(BED as Bed), name: 'Raised bed' }))
      expect(updateBed).toHaveBeenCalledTimes(1)
      expect(updateBed).toHaveBeenCalledWith(1, { name: 'Raised bed' })
      expect(onRename).toHaveBeenCalledTimes(1)
      expect(onRename).toHaveBeenCalledWith('Raised bed')
      expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument()
    })

    it('Escape after typing a new name does not save and shows the original name again', async () => {
      const user = userEvent.setup()
      const { onRename } = renderCard()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), 'Something else{Escape}')

      expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument()
      expect(screen.getByTitle('Click to rename')).toHaveTextContent(/^Bed A$/)
      expect(updateBed).not.toHaveBeenCalled()
      expect(onRename).not.toHaveBeenCalled()
    })

    it('after a successful save, a later rename saves again', async () => {
      const user = userEvent.setup()
      vi.mocked(updateBed).mockResolvedValue(BED as Bed)
      const { onRename } = renderCard()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), 'Raised bed{Enter}')
      await waitFor(() => expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument())
      expect(onRename).toHaveBeenLastCalledWith('Raised bed')

      // The bed prop still says "Bed A" (onRename is a mock), so "Herb bed" is a change.
      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), 'Herb bed{Enter}')
      await waitFor(() => expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument())

      expect(updateBed).toHaveBeenCalledTimes(2)
      expect(updateBed).toHaveBeenNthCalledWith(2, 1, { name: 'Herb bed' })
      expect(onRename).toHaveBeenCalledTimes(2)
      expect(onRename).toHaveBeenLastCalledWith('Herb bed')
    })

    it('after a failed save, the error shows and a later rename saves again', async () => {
      const user = userEvent.setup()
      vi.mocked(updateBed)
        .mockRejectedValueOnce(new ApiError(500, 'Server said no.'))
        .mockResolvedValueOnce(BED as Bed)
      const { onRename } = renderCard()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), 'Raised bed{Enter}')
      expect(await screen.findByRole('alert')).toHaveTextContent('Server said no.')
      // The failed rename reverts the displayed name and closes the input.
      await waitFor(() => expect(screen.queryByLabelText('Bed name')).not.toBeInTheDocument())
      expect(screen.getByTitle('Click to rename')).toHaveTextContent(/^Bed A$/)
      expect(onRename).not.toHaveBeenCalled()

      await user.click(screen.getByTitle('Click to rename'))
      await user.clear(input('Bed name'))
      await user.type(input('Bed name'), 'Herb bed{Enter}')
      await waitFor(() => expect(onRename).toHaveBeenCalledWith('Herb bed'))

      expect(updateBed).toHaveBeenCalledTimes(2)
      expect(updateBed).toHaveBeenNthCalledWith(2, 1, { name: 'Herb bed' })
      expect(onRename).toHaveBeenCalledTimes(1)
    })
  })
})

describe('BedCard drag-to-move: gating, threshold, click swallow, listeners (fake interact)', () => {
  // Drawn shapes at 4 px/in: Basil's <rect> is the last one in its <g> (the first is
  // the invisible hit area, since Basil is only 16 px tall); Mint is a <circle>.
  const basilRect = () => plantG('Basil').querySelector('rect:last-of-type')!
  const mintCircle = () => plantG('Mint').querySelector('circle')!

  afterEach(() => {
    vi.useRealTimers()
  })

  it('while a drop is being saved, a second drag does nothing', async () => {
    let resolve!: (p: Placement) => void
    vi.mocked(updatePlacement).mockReturnValue(new Promise<Placement>(r => (resolve = r)))
    renderCard()

    // Basil dx 8 px = +2 in -> x 12: 12..18 x 10..14, clear of Mint. Saving starts (busy).
    const basil = liveOn(plantG('Basil')).listeners
    act(() => {
      basil.start()
      basil.move({ dx: 8, dy: 0 })
      basil.end!()
    })
    expect(updatePlacement).toHaveBeenCalledTimes(1)

    // Mint dx -8 px = -2 in -> x 28 would be a valid spot; drawn it would be cx (28 + 3) * 4 = 124.
    const mint = liveOn(plantG('Mint')).listeners
    act(() => {
      mint.start()
      mint.move({ dx: -8, dy: 0 })
    })
    expect(mintCircle()).toHaveAttribute('cx', '132') // (30 + 3) * 4: not following the pointer
    act(() => {
      mint.end!()
    })
    expect(updatePlacement).toHaveBeenCalledTimes(1)

    // Mint dx -80 px = -20 in -> x 10 would sit on Basil (invalid): still no red outline, no error.
    act(() => {
      mint.start()
      mint.move({ dx: -80, dy: 0 })
    })
    expect(mintCircle()).toHaveAttribute('cx', '132')
    expect(document.querySelector('[stroke="var(--drop-bad)"]')).toBeNull()
    act(() => {
      mint.end!()
    })
    expect(updatePlacement).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    await act(async () => resolve({ ...BASIL, x_inches: 12 }))
    expect(updatePlacement).toHaveBeenCalledTimes(1)
  })

  it('a drop counts only after more than 3 px of movement; start + end alone does nothing', async () => {
    vi.mocked(updatePlacement).mockResolvedValue({ ...BASIL, x_inches: 11 })
    renderCard()
    const drag = liveOn(plantG('Basil')).listeners

    // No move at all.
    act(() => {
      drag.start()
      drag.end!()
    })
    expect(updatePlacement).not.toHaveBeenCalled()

    // 2 px: hypot(2, 0) = 2 <= 3, not a drag (x would be 10 + 2 / 4 = 10.5). Snaps back.
    act(() => {
      drag.start()
      drag.move({ dx: 2, dy: 0 })
    })
    expect(basilRect()).toHaveAttribute('x', '42') // 10.5 * 4 while dragging
    act(() => {
      drag.end!()
    })
    expect(basilRect()).toHaveAttribute('x', '40')

    // Exactly 3 px: hypot(3, 0) = 3, still not > 3.
    act(() => {
      drag.start()
      drag.move({ dx: 3, dy: 0 })
      drag.end!()
    })
    expect(updatePlacement).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    // 4 px: hypot(4, 0) = 4 > 3. x = 10 + 4 / 4 = 11, y 10: 11..17 x 10..14, valid.
    act(() => {
      drag.start()
      drag.move({ dx: 4, dy: 0 })
      drag.end!()
    })
    expect(updatePlacement).toHaveBeenCalledTimes(1)
    expect(updatePlacement).toHaveBeenCalledWith(1, 7, { x_inches: 11, y_inches: 10 })
    await waitFor(() => expect(basilRect()).toHaveAttribute('x', '44'))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('swallows the click on the dragged plant for 100 ms after a drag', () => {
    vi.useFakeTimers({ toFake: ['setTimeout'] })
    renderCard()
    const drag = liveOn(plantG('Basil')).listeners

    // dx 80 px = +20 in -> x 30, onto Mint: a real drag (80 > 3 px) whose drop is
    // rejected, so nothing is saved and the card is not busy afterwards.
    act(() => {
      drag.start()
      drag.move({ dx: 80, dy: 0 })
      drag.end!()
    })
    expect(screen.getByRole('alert')).toHaveTextContent("Can't drop there")

    fireEvent.click(plantG('Basil'))
    expect(screen.queryByText('Edit Basil')).not.toBeInTheDocument()

    act(() => {
      vi.advanceTimersByTime(99)
    })
    fireEvent.click(plantG('Basil'))
    expect(screen.queryByText('Edit Basil')).not.toBeInTheDocument()

    act(() => {
      vi.advanceTimersByTime(1)
    })
    fireEvent.click(plantG('Basil'))
    expect(screen.getByText('Edit Basil')).toBeInTheDocument()
  })

  it('a plant added after mount gets a drag listener; a removed plant\'s listener is unset', async () => {
    const user = userEvent.setup()
    vi.mocked(createPlacement).mockResolvedValue({
      ...placement(9, 'Basil', 25, 20, 4, 4, 'rectangle'), plant_id: 3, planted_date: '2026-06-01',
    })
    vi.mocked(deletePlacement).mockResolvedValue()
    renderCard()

    // Add a 4 x 4 plant at (25, 20) (clientX 100, clientY 80 -> 25, 20 in).
    fireEvent.click(svg(), { clientX: 100, clientY: 80 })
    await user.selectOptions(input('Plant'), 'Basil')
    await user.type(input('Width (inches)'), '4')
    await user.type(input('Height (inches)'), '4')
    fireEvent.change(input('Planted'), { target: { value: '2026-06-01' } })
    await user.click(screen.getByRole('button', { name: 'Add Plant' }))
    const added = await screen.findByRole('button', { name: 'Basil, planted 2026-06-01' })

    // dx 4 px = +1 in -> x 26: 26..30 x 20..24, valid; drawn at 26 * 4 = 104 px.
    const drag = liveOn(added).listeners
    act(() => {
      drag.start()
      drag.move({ dx: 4, dy: 0 })
    })
    expect(added.querySelector('rect:last-of-type')).toHaveAttribute('x', '104')

    // Remove the original Basil: its listener is unset and none is left on it.
    const basilNode = plantG('Basil')
    const basilAttachment = liveOn(basilNode)
    await user.click(basilNode)
    await user.click(screen.getByRole('button', { name: 'Remove plant' }))
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Basil, planted 2026-05-01' })).not.toBeInTheDocument(),
    )
    expect(basilAttachment.unset).toHaveBeenCalledTimes(1)
    expect(fake.attachments.filter(a => a.node === basilNode && a.unset.mock.calls.length === 0)).toHaveLength(0)
    liveOn(plantG('Mint'))
  })

  it('an invalid drag shows the red outline before the drop, then snaps back with the error', () => {
    renderCard()
    const drag = liveOn(plantG('Basil')).listeners

    // dx 80 px = +20 in -> x 30: rect 30..36 x 10..14 contains Mint's center (33, 13).
    act(() => {
      drag.start()
      drag.move({ dx: 80, dy: 0 })
    })
    expect(basilRect()).toHaveAttribute('x', '120') // 30 * 4, following the pointer
    expect(basilRect()).toHaveAttribute('stroke', 'var(--drop-bad)')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    act(() => {
      drag.end!()
    })
    expect(basilRect()).toHaveAttribute('x', '40') // back at 10 * 4
    expect(basilRect()).not.toHaveAttribute('stroke', 'var(--drop-bad)')
    expect(screen.getByRole('alert')).toHaveTextContent(
      "Can't drop there — it would overlap another plant or leave the bed.",
    )
    expect(updatePlacement).not.toHaveBeenCalled()
  })
})

describe('BedCard: a blank X or Y is invalid', () => {
  const handleCount = () => document.querySelectorAll('svg.bed-canvas > rect[width="8"]').length
  const basilRect = () => plantG('Basil').querySelector('rect:last-of-type')!

  it('clearing X and then Y draws the plant at its saved position, removes the handles and disables Save', async () => {
    const user = userEvent.setup()
    renderCard()
    await user.click(plantG('Basil'))
    expect(handleCount()).toBe(4)

    // Saved Basil at 4 px/in: x 10 * 4 = 40, y 10 * 4 = 40.
    await user.clear(input('X (inches)'))
    expect(handleCount()).toBe(0)
    expect(basilRect()).toHaveAttribute('x', '40')
    expect(basilRect()).toHaveAttribute('y', '40')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()

    await user.clear(input('Y (inches)'))
    expect(handleCount()).toBe(0)
    expect(basilRect()).toHaveAttribute('x', '40')
    expect(basilRect()).toHaveAttribute('y', '40')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(updatePlacement).not.toHaveBeenCalled()
  })

  it('retyping X and Y brings the handles back, enables Save, and resizing works', async () => {
    const user = userEvent.setup()
    renderCard()
    await user.click(plantG('Basil'))
    await user.clear(input('X (inches)'))
    await user.clear(input('Y (inches)'))
    expect(handleCount()).toBe(0)

    // X 12, Y 20: 12..18 x 20..24, inside the bed and far from Mint (center (33, 13)).
    await user.type(input('X (inches)'), '12')
    expect(handleCount()).toBe(0) // Y is still blank
    await user.type(input('Y (inches)'), '20')
    expect(handleCount()).toBe(4)
    expect(basilRect()).toHaveAttribute('x', '48') // 12 * 4
    expect(basilRect()).toHaveAttribute('y', '80') // 20 * 4
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()

    // br: dx 8 px, dy 4 px at 4 px/in -> +2 in, +1 in: width 8, height 5 at (12, 20).
    // 12..20 x 20..25 stays inside the 48 x 36 bed and clear of Mint.
    const { br } = handleListeners()
    act(() => {
      br.start()
      br.move({ dx: 8, dy: 4 })
    })
    expectDims(12, 20, 8, 5)
  })
})
