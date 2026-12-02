import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render } from '@testing-library/react'
import { useResizeGesture } from './useResizeGesture'
import type { Box } from '../lib/resize'
import type { ResizeCorner } from '../lib/geometry'

type Listeners = {
  start: () => void
  move: (event: { dx: number; dy: number }) => void
}

// Fake interact.js: records, per node, the listeners passed to draggable() and
// an unset() spy for each attachment.
const fake = vi.hoisted(() => {
  const attachments: {
    node: Element
    listeners: Listeners
    options: Record<string, unknown>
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
        fake.attachments.push({ node, listeners: options.listeners, options, unset })
        return { unset }
      },
    }),
  }
})

const CORNERS: ResizeCorner[] = ['tl', 'tr', 'bl', 'br']

type Opts = Parameters<typeof useResizeGesture>[0]

function Canvas(props: Opts) {
  const { handleRefs } = useResizeGesture(props)
  return (
    <svg>
      {CORNERS.map(corner => (
        <rect key={corner} data-corner={corner} ref={handleRefs[corner]} />
      ))}
    </svg>
  )
}

function makeOpts(overrides: Partial<Opts> = {}): Opts {
  return {
    activeKey: 'bed:1',
    pxPerInch: 4,
    minSize: 1,
    getScale: vi.fn(() => ({ scaleX: 1, scaleY: 1 })),
    getStartBox: vi.fn((): Box => ({ x: 10, y: 10, width: 20, height: 20 })),
    isAllowed: vi.fn(() => true),
    onResize: vi.fn(),
    ...overrides,
  }
}

/** Live (not yet unset) attachment for a corner. */
function live(corner: ResizeCorner) {
  const matches = fake.attachments.filter(
    a => (a.node as Element).getAttribute('data-corner') === corner && a.unset.mock.calls.length === 0,
  )
  expect(matches).toHaveLength(1)
  return matches[0]
}

beforeEach(() => {
  fake.attachments.length = 0
})

describe('useResizeGesture', () => {
  it('attaches nothing while activeKey is null', () => {
    render(<Canvas {...makeOpts({ activeKey: null })} />)
    expect(fake.attachments).toHaveLength(0)
  })

  it('attaches draggable listeners (start and move only) to all four handles', () => {
    render(<Canvas {...makeOpts()} />)
    const live4 = fake.attachments.filter(a => a.unset.mock.calls.length === 0)
    expect(live4).toHaveLength(4)
    for (const corner of CORNERS) {
      const a = live(corner)
      expect(a.node.tagName.toLowerCase()).toBe('rect')
      // Same draggable() configuration as the old effects: listeners only, no end.
      expect(Object.keys(a.options)).toEqual(['listeners'])
      expect(Object.keys(a.listeners).sort()).toEqual(['move', 'start'])
    }
  })

  it('unsets the old listeners and attaches new ones when activeKey changes', () => {
    const { rerender } = render(<Canvas {...makeOpts({ activeKey: 'bed:1' })} />)
    const first = fake.attachments.filter(a => a.unset.mock.calls.length === 0)
    expect(first).toHaveLength(4)

    rerender(<Canvas {...makeOpts({ activeKey: 'container:1' })} />)
    for (const a of first) expect(a.unset).toHaveBeenCalledTimes(1)
    const second = fake.attachments.filter(a => a.unset.mock.calls.length === 0)
    expect(second).toHaveLength(4)
    expect(second.some(a => first.includes(a))).toBe(false)
  })

  it('unsets everything when activeKey becomes null', () => {
    const { rerender } = render(<Canvas {...makeOpts()} />)
    rerender(<Canvas {...makeOpts({ activeKey: null })} />)
    expect(fake.attachments.length).toBeGreaterThan(0)
    for (const a of fake.attachments) expect(a.unset).toHaveBeenCalledTimes(1)
  })

  it('unsets everything on unmount', () => {
    const { unmount } = render(<Canvas {...makeOpts()} />)
    unmount()
    expect(fake.attachments.length).toBeGreaterThan(0)
    for (const a of fake.attachments) expect(a.unset).toHaveBeenCalledTimes(1)
  })

  it('computes the candidate from the start box, scale and accumulated delta', () => {
    const opts = makeOpts({
      pxPerInch: 4,
      getScale: vi.fn(() => ({ scaleX: 2, scaleY: 1 })),
      getStartBox: vi.fn((): Box => ({ x: 10, y: 10, width: 20, height: 20 })),
    })
    render(<Canvas {...opts} />)
    const br = live('br')

    br.listeners.start()
    br.listeners.move({ dx: 4, dy: 8 })
    br.listeners.move({ dx: 2, dy: 4 })

    // Accumulated delta: dx = 4 + 2 = 6 px, dy = 8 + 4 = 12 px.
    // Inches: dx = 6 * 2 / 4 = 3,  dy = 12 * 1 / 4 = 3.
    // br grows width/height, x/y fixed: width 20 + 3 = 23, height 20 + 3 = 23.
    const expected = { x: 10, y: 10, width: 23, height: 23 }
    expect(opts.getStartBox).toHaveBeenCalledTimes(1)
    expect(opts.getScale).toHaveBeenCalledTimes(1)
    expect(opts.isAllowed).toHaveBeenLastCalledWith(expected)
    expect(opts.onResize).toHaveBeenLastCalledWith(expected)
    expect(opts.onResize).toHaveBeenCalledTimes(2)
  })

  it('does not call onResize when isAllowed rejects the box', () => {
    const opts = makeOpts({ isAllowed: vi.fn(() => false) })
    render(<Canvas {...opts} />)
    const tl = live('tl')
    tl.listeners.start()
    tl.listeners.move({ dx: 4, dy: 4 })
    // tl at 4 px/in: dx = dy = 1 in -> x 11, y 11, width 19, height 19.
    expect(opts.isAllowed).toHaveBeenCalledWith({ x: 11, y: 11, width: 19, height: 19 })
    expect(opts.onResize).not.toHaveBeenCalled()
  })

  it('keeps accumulated delta separate per corner', () => {
    const opts = makeOpts()
    render(<Canvas {...opts} />)
    const br = live('br')
    const tl = live('tl')

    br.listeners.start()
    br.listeners.move({ dx: 40, dy: 40 }) // br accumulates 40 px = 10 in

    tl.listeners.start()
    tl.listeners.move({ dx: 4, dy: 0 })
    // tl's own delta is only 4 px = 1 in (not 44 px): x 11, width 19; y/height unchanged.
    expect(opts.onResize).toHaveBeenLastCalledWith({ x: 11, y: 10, width: 19, height: 20 })
  })

  it('ignores a move on a corner whose gesture has not started', () => {
    const opts = makeOpts()
    render(<Canvas {...opts} />)
    live('br').listeners.start()
    live('tr').listeners.move({ dx: 4, dy: 4 })
    expect(opts.isAllowed).not.toHaveBeenCalled()
    expect(opts.onResize).not.toHaveBeenCalled()
  })

  it('uses new callbacks after a re-render without re-attaching', () => {
    const first = makeOpts()
    const { rerender } = render(<Canvas {...first} />)
    const countBefore = fake.attachments.length
    const br = live('br')
    br.listeners.start()

    const second = makeOpts({ isAllowed: vi.fn(() => false), onResize: vi.fn() })
    rerender(<Canvas {...second} />)

    expect(fake.attachments.length).toBe(countBefore)
    expect(br.unset).not.toHaveBeenCalled()

    br.listeners.move({ dx: 4, dy: 4 })
    // br at 4 px/in: 1 in each way -> width 21, height 21.
    expect(first.isAllowed).not.toHaveBeenCalled()
    expect(second.isAllowed).toHaveBeenCalledWith({ x: 10, y: 10, width: 21, height: 21 })
    expect(first.onResize).not.toHaveBeenCalled()
    expect(second.onResize).not.toHaveBeenCalled()
  })

  it('does not re-attach when re-rendered with the same activeKey and a new options object', () => {
    const { rerender } = render(<Canvas {...makeOpts()} />)
    const before = [...fake.attachments]
    rerender(<Canvas {...makeOpts()} />)
    rerender(<Canvas {...makeOpts()} />)
    expect(fake.attachments).toEqual(before)
    for (const a of before) expect(a.unset).not.toHaveBeenCalled()
  })
})
