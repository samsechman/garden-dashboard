import { describe, it, expect } from 'vitest'
import { fitsWithinBounds, shapesOverlap, resizeCorner } from './geometry'

describe('fitsWithinBounds', () => {
  it('is true for a placement fully inside the bounds', () => {
    expect(fitsWithinBounds(10, 10, 20, 20, 100, 100)).toBe(true)
  })

  it('is true when flush against every edge (inclusive)', () => {
    expect(fitsWithinBounds(0, 0, 100, 100, 100, 100)).toBe(true)
  })

  it('is false when poking outside the left edge', () => {
    expect(fitsWithinBounds(-1, 10, 20, 20, 100, 100)).toBe(false)
  })

  it('is false when poking outside the top edge', () => {
    expect(fitsWithinBounds(10, -1, 20, 20, 100, 100)).toBe(false)
  })

  it('is false when poking outside the right edge', () => {
    expect(fitsWithinBounds(90, 10, 20, 20, 100, 100)).toBe(false)
  })

  it('is false when poking outside the bottom edge', () => {
    expect(fitsWithinBounds(10, 90, 20, 20, 100, 100)).toBe(false)
  })
})

describe('shapesOverlap - rectangle vs rectangle', () => {
  it('is true when two rectangles clearly overlap', () => {
    expect(shapesOverlap(0, 0, 10, 10, 'rectangle', 5, 5, 10, 10, 'rectangle')).toBe(true)
  })

  it('is false when two rectangles clearly do not overlap', () => {
    expect(shapesOverlap(0, 0, 10, 10, 'rectangle', 50, 50, 10, 10, 'rectangle')).toBe(false)
  })

  it('is false when two rectangles exactly touch at an edge', () => {
    expect(shapesOverlap(0, 0, 10, 10, 'rectangle', 10, 0, 10, 10, 'rectangle')).toBe(false)
  })
})

describe('shapesOverlap - rectangle vs circle', () => {
  it('is true when a rectangle and circle overlap', () => {
    // circle bounding box centered near the rectangle's corner
    expect(shapesOverlap(0, 0, 10, 10, 'rectangle', 8, 8, 10, 10, 'circle')).toBe(true)
  })

  it('is false when a rectangle and circle do not overlap', () => {
    expect(shapesOverlap(0, 0, 10, 10, 'rectangle', 100, 100, 10, 10, 'circle')).toBe(false)
  })
})

describe('shapesOverlap - circle vs circle', () => {
  it('handles unequal width/height bounding boxes', () => {
    // circle1: bounding box 20x10 -> center (10,5), radius (20+10)/4 = 7.5
    // circle2: bounding box 10x20 -> center placed so centers are 10 apart
    expect(shapesOverlap(0, 0, 20, 10, 'circle', 15, -5, 10, 20, 'circle')).toBe(true)
  })

  it('is false when unequal bounding-box circles are far apart', () => {
    expect(shapesOverlap(0, 0, 20, 10, 'circle', 200, 200, 10, 20, 'circle')).toBe(false)
  })
})

describe('resizeCorner', () => {
  const startX = 10
  const startY = 10
  const startWidth = 20
  const startHeight = 20
  const minSize = 1

  describe('tl', () => {
    it('shrinks normally, moving the top-left corner in', () => {
      expect(resizeCorner('tl', startX, startY, startWidth, startHeight, 5, 5, minSize))
        .toEqual({ x: 15, y: 15, width: 15, height: 15 })
    })

    it('grows normally, moving the top-left corner out', () => {
      expect(resizeCorner('tl', startX, startY, startWidth, startHeight, -5, -5, minSize))
        .toEqual({ x: 5, y: 5, width: 25, height: 25 })
    })

    it('clamps width at minSize and anchors the right edge', () => {
      expect(resizeCorner('tl', startX, startY, startWidth, startHeight, 25, 0, minSize))
        .toEqual({ x: 29, y: 10, width: 1, height: 20 })
    })

    it('clamps height at minSize and anchors the bottom edge', () => {
      expect(resizeCorner('tl', startX, startY, startWidth, startHeight, 0, 25, minSize))
        .toEqual({ x: 10, y: 29, width: 20, height: 1 })
    })
  })

  describe('tr', () => {
    it('shrinks normally, moving the top-right corner in', () => {
      expect(resizeCorner('tr', startX, startY, startWidth, startHeight, -5, 5, minSize))
        .toEqual({ x: 10, y: 15, width: 15, height: 15 })
    })

    it('grows normally, moving the top-right corner out', () => {
      expect(resizeCorner('tr', startX, startY, startWidth, startHeight, 5, -5, minSize))
        .toEqual({ x: 10, y: 5, width: 25, height: 25 })
    })

    it('clamps width at minSize and leaves the left edge (x) fixed', () => {
      expect(resizeCorner('tr', startX, startY, startWidth, startHeight, -25, 0, minSize))
        .toEqual({ x: 10, y: 10, width: 1, height: 20 })
    })

    it('clamps height at minSize and anchors the bottom edge', () => {
      expect(resizeCorner('tr', startX, startY, startWidth, startHeight, 0, 25, minSize))
        .toEqual({ x: 10, y: 29, width: 20, height: 1 })
    })
  })

  describe('bl', () => {
    it('shrinks normally, moving the bottom-left corner in', () => {
      expect(resizeCorner('bl', startX, startY, startWidth, startHeight, 5, -5, minSize))
        .toEqual({ x: 15, y: 10, width: 15, height: 15 })
    })

    it('grows normally, moving the bottom-left corner out', () => {
      expect(resizeCorner('bl', startX, startY, startWidth, startHeight, -5, 5, minSize))
        .toEqual({ x: 5, y: 10, width: 25, height: 25 })
    })

    it('clamps width at minSize and anchors the right edge', () => {
      expect(resizeCorner('bl', startX, startY, startWidth, startHeight, 25, 0, minSize))
        .toEqual({ x: 29, y: 10, width: 1, height: 20 })
    })

    it('clamps height at minSize and leaves the top edge (y) fixed', () => {
      expect(resizeCorner('bl', startX, startY, startWidth, startHeight, 0, -25, minSize))
        .toEqual({ x: 10, y: 10, width: 20, height: 1 })
    })
  })

  describe('br', () => {
    it('shrinks normally, moving the bottom-right corner in', () => {
      expect(resizeCorner('br', startX, startY, startWidth, startHeight, -5, -5, minSize))
        .toEqual({ x: 10, y: 10, width: 15, height: 15 })
    })

    it('grows normally, moving the bottom-right corner out', () => {
      expect(resizeCorner('br', startX, startY, startWidth, startHeight, 5, 5, minSize))
        .toEqual({ x: 10, y: 10, width: 25, height: 25 })
    })

    it('clamps width at minSize and leaves the left edge (x) fixed', () => {
      expect(resizeCorner('br', startX, startY, startWidth, startHeight, -25, 0, minSize))
        .toEqual({ x: 10, y: 10, width: 1, height: 20 })
    })

    it('clamps height at minSize and leaves the top edge (y) fixed', () => {
      expect(resizeCorner('br', startX, startY, startWidth, startHeight, 0, -25, minSize))
        .toEqual({ x: 10, y: 10, width: 20, height: 1 })
    })
  })
})
