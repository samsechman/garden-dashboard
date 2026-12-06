import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { BedWithPlacements, Placement } from '../../api/garden'
import BedCard from '../BedCard'

// Regression: clearing Width/Height unmounts the four resize handles; typing a
// valid value again mounts new <rect>s. The resize listeners must move to the
// new nodes (and the old attachments be unset), without reselecting the plant.

vi.mock('../../api/garden')
vi.mock('../MoistureWidget', () => ({ default: () => null }))
vi.mock('../FertilizerLogPanel', () => ({ default: () => null }))

// Fake interact.js (same recording approach as useResizeGesture.test.tsx):
// records, per draggable() call, the node and an unset() spy.
const fake = vi.hoisted(() => {
  const attachments: {
    node: Element
    unset: ReturnType<typeof import('vitest').vi.fn>
  }[] = []
  return { attachments }
})

vi.mock('interactjs', async () => {
  const { vi } = await import('vitest')
  return {
    default: (node: Element) => ({
      draggable() {
        const unset = vi.fn()
        fake.attachments.push({ node, unset })
        return { unset }
      },
    }),
  }
})

const placement: Placement = {
  id: 7,
  bed_id: 1,
  plant_id: 3,
  plant_name: 'Basil',
  x_inches: 10,
  y_inches: 10,
  width_inches: 6,
  height_inches: 6,
  shape: 'rectangle',
  planted_date: '2026-05-01',
  notes: null,
  created_at: '2026-05-01T00:00:00Z',
}

const bed: BedWithPlacements = {
  id: 1,
  name: 'Bed A',
  notes: null,
  width_inches: 48,
  height_inches: 48,
  x_inches: 0,
  y_inches: 0,
  created_at: '2026-05-01T00:00:00Z',
  placements: [placement],
}

// Resize handles are the only <rect>s interact.js attaches to; drag-to-move
// attaches to each placement's <g>.
function liveHandleAttachments() {
  return fake.attachments.filter(
    a => a.node.tagName.toLowerCase() === 'rect' && a.unset.mock.calls.length === 0,
  )
}

beforeEach(() => {
  vi.resetAllMocks()
  fake.attachments.length = 0
})

describe('BedCard resize handles', () => {
  it.each([
    ['Width (inches)', '8'],
    ['Height (inches)', '0', '8'],
  ])('re-attach to the new handle nodes after %s is cleared and retyped', async (label, ...values) => {
    const user = userEvent.setup()
    render(<BedCard bed={bed} plants={[]} onDelete={() => {}} onRename={() => {}} />)

    await user.click(screen.getByRole('button', { name: 'Basil, planted 2026-05-01' }))

    const before = liveHandleAttachments()
    expect(before).toHaveLength(4)
    expect(new Set(before.map(a => a.node)).size).toBe(4)
    for (const a of before) expect(a.node.isConnected).toBe(true)

    const input = screen.getByLabelText(label)
    await user.clear(input)
    // Typing each intermediate value (e.g. 0) keeps the handles unmounted.
    for (const v of values) {
      await user.clear(input)
      await user.type(input, v)
    }

    // Old attachments were unset exactly once; their nodes are gone.
    for (const a of before) {
      expect(a.unset).toHaveBeenCalledTimes(1)
      expect(a.node.isConnected).toBe(false)
    }

    // Four new live attachments, on four new, mounted nodes.
    const after = liveHandleAttachments()
    expect(after).toHaveLength(4)
    expect(new Set(after.map(a => a.node)).size).toBe(4)
    for (const a of after) {
      expect(a.node.isConnected).toBe(true)
      expect(before.some(b => b.node === a.node)).toBe(false)
    }
  })
})
