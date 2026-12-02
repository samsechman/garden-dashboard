import { describe, it, expect } from 'vitest'
import {
  pixelDeltaToInches,
  resizeFromPointerDelta,
  svgScale,
  handleAnchor,
  HANDLE_CURSORS,
  HANDLE_SIZE,
  RESIZE_MIN_SIZE,
  type Box,
} from './resize'

const ONE = { scaleX: 1, scaleY: 1 }

describe('constants', () => {
  it('match the values both canvases used', () => {
    expect(HANDLE_SIZE).toBe(8)
    expect(RESIZE_MIN_SIZE).toBe(1)
    expect(HANDLE_CURSORS).toEqual({
      tl: 'nwse-resize',
      tr: 'nesw-resize',
      bl: 'nesw-resize',
      br: 'nwse-resize',
    })
  })
})

describe('pixelDeltaToInches', () => {
  it('divides by pxPerInch at scale 1 (map: 2 px/in, bed: 4 px/in)', () => {
    expect(pixelDeltaToInches(10, -6, ONE, 2)).toEqual({ dx: 5, dy: -3 })
    expect(pixelDeltaToInches(10, -6, ONE, 4)).toEqual({ dx: 2.5, dy: -1.5 })
  })

  it('applies scale before dividing (scale 2)', () => {
    const two = { scaleX: 2, scaleY: 2 }
    expect(pixelDeltaToInches(10, -6, two, 2)).toEqual({ dx: 10, dy: -6 })
    expect(pixelDeltaToInches(10, -6, two, 4)).toEqual({ dx: 5, dy: -3 })
  })

  it('uses scaleX for dx and scaleY for dy independently', () => {
    expect(pixelDeltaToInches(8, 8, { scaleX: 2, scaleY: 0.5 }, 4)).toEqual({ dx: 4, dy: 1 })
  })
})

describe('resizeFromPointerDelta', () => {
  const start: Box = { x: 10, y: 10, width: 20, height: 20 }

  it('returns the start box for a zero delta', () => {
    expect(resizeFromPointerDelta('tl', start, { dx: 0, dy: 0 }, ONE, 2, 1)).toEqual(start)
    expect(resizeFromPointerDelta('br', start, { dx: 0, dy: 0 }, ONE, 4, 1)).toEqual(start)
  })

  it('grows the bottom-right corner (hand-computed)', () => {
    // Bed canvas, 4 px/in, scale 1. Pointer moves +8 px right, -12 px up.
    //   dx = 8 * 1 / 4 = 2 in,  dy = -12 * 1 / 4 = -3 in
    // br moves the right and bottom edges; x/y stay put:
    //   width = 20 + 2 = 22,  height = 20 + (-3) = 17
    expect(resizeFromPointerDelta('br', start, { dx: 8, dy: -12 }, ONE, 4, 1)).toEqual({
      x: 10, y: 10, width: 22, height: 17,
    })
  })

  it('gives the same inch result for map (2 px/in) and bed (4 px/in) when pixels scale accordingly', () => {
    // 10 px on the map and 20 px in a bed are both 5 inches.
    const map = resizeFromPointerDelta('br', start, { dx: 10, dy: 10 }, ONE, 2, 1)
    const bed = resizeFromPointerDelta('br', start, { dx: 20, dy: 20 }, ONE, 4, 1)
    expect(map).toEqual({ x: 10, y: 10, width: 25, height: 25 })
    expect(bed).toEqual(map)
  })

  // Each case drags far enough past the opposite edge (25 in against a 20 in
  // box) that both dimensions clamp to minSize = 1. Map canvas: 50 px = 25 in
  // at 2 px/in; bed canvas: 100 px = 25 in at 4 px/in.
  describe('minimum-size clamp', () => {
    it('tl: clamps and keeps the right/bottom edges fixed (map, 2 px/in)', () => {
      expect(resizeFromPointerDelta('tl', start, { dx: 50, dy: 50 }, ONE, 2, 1)).toEqual({
        x: 29, y: 29, width: 1, height: 1,
      })
    })

    it('tr: clamps and keeps the left/bottom edges fixed (bed, 4 px/in)', () => {
      expect(resizeFromPointerDelta('tr', start, { dx: -100, dy: 100 }, ONE, 4, 1)).toEqual({
        x: 10, y: 29, width: 1, height: 1,
      })
    })

    it('bl: clamps and keeps the right/top edges fixed (map, 2 px/in)', () => {
      expect(resizeFromPointerDelta('bl', start, { dx: 50, dy: -50 }, ONE, 2, 1)).toEqual({
        x: 29, y: 10, width: 1, height: 1,
      })
    })

    it('br: clamps and keeps the left/top edges fixed (bed, 4 px/in)', () => {
      expect(resizeFromPointerDelta('br', start, { dx: -100, dy: -100 }, ONE, 4, 1)).toEqual({
        x: 10, y: 10, width: 1, height: 1,
      })
    })
  })

  it('applies the SVG scale before converting to inches', () => {
    // 10 px * scale 2 / 4 px/in = 5 in on each axis
    expect(
      resizeFromPointerDelta('br', start, { dx: 10, dy: 10 }, { scaleX: 2, scaleY: 2 }, 4, 1),
    ).toEqual({ x: 10, y: 10, width: 25, height: 25 })
  })
})

describe('svgScale', () => {
  it('is 1:1 when the rendered size matches the declared size', () => {
    expect(svgScale(480, 240, { width: 480, height: 240 })).toEqual({ scaleX: 1, scaleY: 1 })
  })

  it('is declared / rendered on each axis when they differ', () => {
    expect(svgScale(480, 240, { width: 240, height: 480 })).toEqual({ scaleX: 2, scaleY: 0.5 })
  })
})

describe('handleAnchor', () => {
  // Expected values derived from the old JSX:
  //   hx = (corner === 'tl' || corner === 'bl' ? x : x + w) * SCALE
  //   hy = (corner === 'tl' || corner === 'tr' ? y : y + h) * SCALE
  // with x = 10, y = 20, w = 30, h = 40.
  const box: Box = { x: 10, y: 20, width: 30, height: 40 }

  it.each([
    ['tl', 2, { x: 20, y: 40 }],
    ['tr', 2, { x: 80, y: 40 }],
    ['bl', 2, { x: 20, y: 120 }],
    ['br', 2, { x: 80, y: 120 }],
    ['tl', 4, { x: 40, y: 80 }],
    ['tr', 4, { x: 160, y: 80 }],
    ['bl', 4, { x: 40, y: 240 }],
    ['br', 4, { x: 160, y: 240 }],
  ] as const)('%s at %i px/in', (corner, pxPerInch, expected) => {
    expect(handleAnchor(corner, box, pxPerInch)).toEqual(expected)
  })
})
