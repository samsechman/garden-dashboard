import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render } from '@testing-library/react'
import { useMoveGesture } from './useMoveGesture'

type Listeners = {
  start: () => void
  move: (event: { dx: number; dy: number }) => void
  end?: () => void
}

// Fake interact.js: records, per node, the listeners (including end, when
// present) and the whole options object passed to draggable(), and an unset()
// spy for each attachment.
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

type Start = { x: number; y: number; tag: string }
type Opts = Parameters<typeof useMoveGesture<number, Start>>[0]

/** Renders a <rect> per entry of `rendered` (default: every key). */
function Canvas(props: Opts & { rendered?: readonly number[] }) {
  const { rendered, ...opts } = props
  const { registerNode } = useMoveGesture(opts)
  return (
    <svg>
      {(rendered ?? opts.keys).map(k => (
        <rect key={k} data-key={k} ref={el => registerNode(k, el)} />
      ))}
    </svg>
  )
}

function makeOpts(overrides: Partial<Opts> = {}): Opts {
  return {
    keys: [1, 2],
    pxPerInch: 4,
    getScale: vi.fn(() => ({ scaleX: 1, scaleY: 1 })),
    getStart: vi.fn((key: number): Start => ({ x: 10, y: 10, tag: `s${key}` })),
    onMove: vi.fn(),
    ...overrides,
  }
}

const liveAll = () => fake.attachments.filter(a => a.unset.mock.calls.length === 0)

/** Live (not yet unset) attachment for a key. */
function live(key: number) {
  const matches = liveAll().filter(a => a.node.getAttribute('data-key') === String(key))
  expect(matches).toHaveLength(1)
  return matches[0]
}

const liveKeys = () => liveAll().map(a => a.node.getAttribute('data-key')).sort()

beforeEach(() => {
  fake.attachments.length = 0
})

describe('useMoveGesture', () => {
  it('attaches nothing for an empty key list', () => {
    render(<Canvas {...makeOpts({ keys: [] })} />)
    expect(fake.attachments).toHaveLength(0)
  })

  it('attaches to every key whose node is registered', () => {
    render(<Canvas {...makeOpts({ keys: [1, 2, 3] })} />)
    expect(liveKeys()).toEqual(['1', '2', '3'])
    for (const a of liveAll()) expect(a.node.tagName.toLowerCase()).toBe('rect')
  })

  it('skips a key that has no registered node', () => {
    render(<Canvas {...makeOpts({ keys: [1, 2, 3] })} rendered={[1, 3]} />)
    expect(fake.attachments).toHaveLength(2)
    expect(liveKeys()).toEqual(['1', '3'])
  })

  it('unsets the old listeners and attaches new ones when the key list changes', () => {
    const { rerender } = render(<Canvas {...makeOpts({ keys: [1, 2] })} />)
    const first = liveAll()
    expect(first).toHaveLength(2)

    rerender(<Canvas {...makeOpts({ keys: [2, 3] })} />)
    for (const a of first) expect(a.unset).toHaveBeenCalledTimes(1)
    const second = liveAll()
    expect(liveKeys()).toEqual(['2', '3'])
    expect(second.some(a => first.includes(a))).toBe(false)
  })

  it('does not re-attach when re-rendered with the same keys in a new array', () => {
    const { rerender } = render(<Canvas {...makeOpts({ keys: [1, 2] })} />)
    const before = [...fake.attachments]
    rerender(<Canvas {...makeOpts({ keys: [1, 2] })} />)
    rerender(<Canvas {...makeOpts({ keys: [1, 2] })} />)
    expect(fake.attachments).toEqual(before)
    for (const a of before) expect(a.unset).not.toHaveBeenCalled()
  })

  it('uses new callbacks on the next event without re-attaching', () => {
    const first = makeOpts({ onEnd: vi.fn() })
    const { rerender } = render(<Canvas {...first} />)
    const countBefore = fake.attachments.length

    const second = makeOpts({
      getScale: vi.fn(() => ({ scaleX: 2, scaleY: 2 })),
      getStart: vi.fn((key: number): Start => ({ x: 0, y: 0, tag: `new${key}` })),
      onMove: vi.fn(),
      onEnd: vi.fn(),
    })
    rerender(<Canvas {...second} />)
    expect(fake.attachments.length).toBe(countBefore)

    const a = live(1)
    expect(a.unset).not.toHaveBeenCalled()
    a.listeners.start()
    a.listeners.move({ dx: 4, dy: 8 })
    a.listeners.end!()
    // 4 px * 2 / 4 = 2 in; 8 px * 2 / 4 = 4 in; from (0, 0).
    expect(first.getStart).not.toHaveBeenCalled()
    expect(first.getScale).not.toHaveBeenCalled()
    expect(first.onMove).not.toHaveBeenCalled()
    expect(first.onEnd).not.toHaveBeenCalled()
    expect(second.onMove).toHaveBeenCalledWith(1, { x: 2, y: 4 }, { x: 0, y: 0, tag: 'new1' })
    expect(second.onEnd).toHaveBeenCalledTimes(1)
  })

  it('uses new callbacks mid-gesture without re-attaching or resetting the gesture', () => {
    const first = makeOpts({ onEnd: vi.fn() })
    const { rerender } = render(<Canvas {...first} />)
    const countBefore = fake.attachments.length
    const a = live(1)
    a.listeners.start()
    a.listeners.move({ dx: 4, dy: 0 }) // first.onMove: (11, 10)

    const second = makeOpts({ onMove: vi.fn(), onEnd: vi.fn() })
    rerender(<Canvas {...second} />)
    expect(fake.attachments.length).toBe(countBefore)
    expect(a.unset).not.toHaveBeenCalled()

    a.listeners.move({ dx: 4, dy: 0 })
    a.listeners.end!()
    // Delta keeps accumulating across the re-render: 8 px / 4 = 2 in -> x 12.
    // The start (from first.getStart) is kept for the rest of the gesture.
    expect(first.onMove).toHaveBeenCalledTimes(1)
    expect(first.onMove).toHaveBeenCalledWith(1, { x: 11, y: 10 }, { x: 10, y: 10, tag: 's1' })
    expect(second.onMove).toHaveBeenCalledWith(1, { x: 12, y: 10 }, { x: 10, y: 10, tag: 's1' })
    expect(first.onEnd).not.toHaveBeenCalled()
    expect(second.onEnd).toHaveBeenCalledWith(1, {
      pos: { x: 12, y: 10 },
      movedPx: 8,
      start: { x: 10, y: 10, tag: 's1' },
    })
    expect(second.getStart).not.toHaveBeenCalled()
  })

  it('makes move and end no-ops when getStart returns null', () => {
    const opts = makeOpts({ getStart: vi.fn(() => null), onEnd: vi.fn() })
    render(<Canvas {...opts} />)
    const a = live(1)
    a.listeners.start()
    a.listeners.move({ dx: 4, dy: 4 })
    a.listeners.end!()
    expect(opts.getStart).toHaveBeenCalledWith(1)
    expect(opts.getScale).not.toHaveBeenCalled()
    expect(opts.onMove).not.toHaveBeenCalled()
    expect(opts.onEnd).not.toHaveBeenCalled()
  })

  it('ignores move and end on a key whose gesture has not started', () => {
    const opts = makeOpts({ onEnd: vi.fn() })
    render(<Canvas {...opts} />)
    live(1).listeners.start()
    live(2).listeners.move({ dx: 4, dy: 4 })
    live(2).listeners.end!()
    expect(opts.onMove).not.toHaveBeenCalled()
    expect(opts.onEnd).not.toHaveBeenCalled()
  })

  it('computes the position from the start, scale and accumulated delta', () => {
    const opts = makeOpts({
      pxPerInch: 4,
      getScale: vi.fn(() => ({ scaleX: 2, scaleY: 0.5 })),
      getStart: vi.fn((): Start => ({ x: 10, y: 20, tag: 's' })),
    })
    render(<Canvas {...opts} />)
    const a = live(1)
    a.listeners.start()
    a.listeners.move({ dx: 4, dy: 8 })
    // dx = 4 px * 2 / 4 = 2 in -> x 12; dy = 8 px * 0.5 / 4 = 1 in -> y 21.
    expect(opts.onMove).toHaveBeenLastCalledWith(1, { x: 12, y: 21 }, { x: 10, y: 20, tag: 's' })
    a.listeners.move({ dx: 2, dy: -24 })
    // Accumulated: dx = 6 px -> 6 * 2 / 4 = 3 in -> x 13; dy = -16 px -> -16 * 0.5 / 4 = -2 in -> y 18.
    expect(opts.onMove).toHaveBeenLastCalledWith(1, { x: 13, y: 18 }, { x: 10, y: 20, tag: 's' })
    expect(opts.onMove).toHaveBeenCalledTimes(2)
    expect(opts.getStart).toHaveBeenCalledTimes(1)
    expect(opts.getScale).toHaveBeenCalledTimes(1)
  })

  it('applies snap to the positions given to onMove and onEnd', () => {
    const opts = makeOpts({
      pxPerInch: 8,
      getScale: vi.fn(() => ({ scaleX: 1, scaleY: 1 })),
      getStart: vi.fn((): Start => ({ x: 13.3085, y: 10, tag: 's' })),
      onEnd: vi.fn(),
      snap: v => Math.round(v * 100) / 100,
    })
    render(<Canvas {...opts} />)
    const a = live(1)
    a.listeners.start()
    a.listeners.move({ dx: 0, dy: 5 })
    // x: 13.3085 + 0 -> 13.31; y: 10 + 5 / 8 = 10.625 -> 10.63.
    expect(opts.onMove).toHaveBeenLastCalledWith(1, { x: 13.31, y: 10.63 }, { x: 13.3085, y: 10, tag: 's' })
    a.listeners.end!()
    expect(opts.onEnd).toHaveBeenCalledWith(1, {
      pos: { x: 13.31, y: 10.63 },
      movedPx: 5,
      start: { x: 13.3085, y: 10, tag: 's' },
    })
  })

  it('gives onEnd pos null when no move happened, with the start from getStart', () => {
    const startObj: Start = { x: 10, y: 10, tag: 'only' }
    const opts = makeOpts({ getStart: vi.fn(() => startObj), onEnd: vi.fn() })
    render(<Canvas {...opts} />)
    const a = live(1)
    a.listeners.start()
    a.listeners.end!()
    expect(opts.onEnd).toHaveBeenCalledTimes(1)
    const [key, r] = vi.mocked(opts.onEnd!).mock.calls[0]
    expect(key).toBe(1)
    expect(r.pos).toBeNull()
    expect(r.movedPx).toBe(0)
    expect(r.start).toBe(startObj)
  })

  it('gives onEnd movedPx as the hypot of the accumulated px delta and the last position', () => {
    const opts = makeOpts({ onEnd: vi.fn() })
    render(<Canvas {...opts} />)
    const a = live(1)
    a.listeners.start()
    a.listeners.move({ dx: 1, dy: 1 })
    a.listeners.move({ dx: 2, dy: 3 })
    // Accumulated px: (3, 4) -> hypot 5. Inches at 4 px/in: (0.75, 1) -> (10.75, 11).
    a.listeners.end!()
    expect(opts.onEnd).toHaveBeenCalledWith(1, {
      pos: { x: 10.75, y: 11 },
      movedPx: 5,
      start: { x: 10, y: 10, tag: 's1' },
    })
    // The gesture is over: a stray end does not fire again.
    a.listeners.end!()
    expect(opts.onEnd).toHaveBeenCalledTimes(1)
  })

  it('keeps accumulated delta separate per key', () => {
    const opts = makeOpts({ onEnd: vi.fn() })
    render(<Canvas {...opts} />)
    const one = live(1)
    const two = live(2)

    one.listeners.start()
    one.listeners.move({ dx: 40, dy: 40 }) // key 1 accumulates 40 px = 10 in

    two.listeners.start()
    two.listeners.move({ dx: 4, dy: 0 })
    // Key 2's own delta is only 4 px = 1 in (not 44 px).
    expect(opts.onMove).toHaveBeenLastCalledWith(2, { x: 11, y: 10 }, { x: 10, y: 10, tag: 's2' })

    one.listeners.move({ dx: 4, dy: 0 }) // key 1: 44 px = 11 in
    expect(opts.onMove).toHaveBeenLastCalledWith(1, { x: 21, y: 20 }, { x: 10, y: 10, tag: 's1' })

    two.listeners.end!()
    one.listeners.end!()
    expect(opts.onEnd).toHaveBeenNthCalledWith(1, 2, {
      pos: { x: 11, y: 10 },
      movedPx: 4,
      start: { x: 10, y: 10, tag: 's2' },
    })
    expect(opts.onEnd).toHaveBeenNthCalledWith(2, 1, {
      pos: { x: 21, y: 20 },
      movedPx: Math.hypot(44, 40),
      start: { x: 10, y: 10, tag: 's1' },
    })
  })

  it('passes exactly { listeners } with start and move only when onEnd is absent', () => {
    render(<Canvas {...makeOpts()} />)
    for (const a of liveAll()) {
      expect(Object.keys(a.options)).toEqual(['listeners'])
      expect(Object.keys(a.listeners)).toEqual(['start', 'move'])
    }
  })

  it('passes exactly { listeners } with start, move and end when onEnd is present', () => {
    render(<Canvas {...makeOpts({ onEnd: vi.fn() })} />)
    for (const a of liveAll()) {
      expect(Object.keys(a.options)).toEqual(['listeners'])
      expect(Object.keys(a.listeners)).toEqual(['start', 'move', 'end'])
    }
  })

  it('unsets everything on unmount', () => {
    const { unmount } = render(<Canvas {...makeOpts({ keys: [1, 2, 3] })} />)
    unmount()
    expect(fake.attachments).toHaveLength(3)
    for (const a of fake.attachments) expect(a.unset).toHaveBeenCalledTimes(1)
  })
})
