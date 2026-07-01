export type Shape = 'rectangle' | 'circle'

/**
 * Whether bounding box [x, x+width] x [y, y+height] sits entirely inside
 * [0, containerWidth] x [0, containerHeight]. Inclusive of the edges.
 *
 * Shape-agnostic: circles use the same bounding-box check as rectangles,
 * since x/y/width/height already represent a circle's bounding square.
 */
export function fitsWithinBounds(
  x: number,
  y: number,
  width: number,
  height: number,
  containerWidth: number,
  containerHeight: number,
): boolean {
  return x >= 0 && y >= 0 && x + width <= containerWidth && y + height <= containerHeight
}

function rectRectOverlap(
  x1: number, y1: number, w1: number, h1: number,
  x2: number, y2: number, w2: number, h2: number,
): boolean {
  return x1 < x2 + w2 && x1 + w1 > x2 && y1 < y2 + h2 && y1 + h1 > y2
}

function circleCircleOverlap(
  x1: number, y1: number, w1: number, h1: number,
  x2: number, y2: number, w2: number, h2: number,
): boolean {
  const cx1 = x1 + w1 / 2
  const cy1 = y1 + h1 / 2
  const cx2 = x2 + w2 / 2
  const cy2 = y2 + h2 / 2
  // Width/height of a circle's bounding box aren't DB-constrained to be equal,
  // so derive the radius as the average of the two rather than assuming a square.
  const r1 = (w1 + h1) / 4
  const r2 = (w2 + h2) / 4
  const dx = cx1 - cx2
  const dy = cy1 - cy2
  return dx * dx + dy * dy < (r1 + r2) ** 2
}

function rectCircleOverlap(
  rx: number, ry: number, rw: number, rh: number,
  cx: number, cy: number, cw: number, ch: number,
): boolean {
  const circleCx = cx + cw / 2
  const circleCy = cy + ch / 2
  const radius = (cw + ch) / 4
  const closestX = Math.max(rx, Math.min(circleCx, rx + rw))
  const closestY = Math.max(ry, Math.min(circleCy, ry + rh))
  const dx = closestX - circleCx
  const dy = closestY - circleCy
  return dx * dx + dy * dy < radius * radius
}

export type ResizeCorner = 'tl' | 'tr' | 'bl' | 'br'

/**
 * Compute a placement's new bounding box while dragging one corner, given
 * accumulated pixel-independent deltas (dx/dy, positive = right/down) since
 * the resize gesture started. Enforces a minimum size by holding the
 * dragged edge at minSize and keeping the opposite (undragged) edge fixed.
 */
export function resizeCorner(
  corner: ResizeCorner,
  startX: number,
  startY: number,
  startWidth: number,
  startHeight: number,
  dx: number,
  dy: number,
  minSize: number,
): { x: number; y: number; width: number; height: number } {
  const movesLeftEdge = corner === 'tl' || corner === 'bl'
  const movesTopEdge = corner === 'tl' || corner === 'tr'

  let x = movesLeftEdge ? startX + dx : startX
  let y = movesTopEdge ? startY + dy : startY
  let width = movesLeftEdge ? startWidth - dx : startWidth + dx
  let height = movesTopEdge ? startHeight - dy : startHeight + dy

  if (width < minSize) {
    width = minSize
    if (movesLeftEdge) {
      x = startX + startWidth - minSize
    }
  }

  if (height < minSize) {
    height = minSize
    if (movesTopEdge) {
      y = startY + startHeight - minSize
    }
  }

  return { x, y, width, height }
}

/**
 * Whether two placement bounding shapes genuinely overlap (strict —
 * touching/tangent edges do not count).
 */
export function shapesOverlap(
  x1: number, y1: number, w1: number, h1: number, shape1: Shape,
  x2: number, y2: number, w2: number, h2: number, shape2: Shape,
): boolean {
  if (shape1 === 'rectangle' && shape2 === 'rectangle') {
    return rectRectOverlap(x1, y1, w1, h1, x2, y2, w2, h2)
  }
  if (shape1 === 'circle' && shape2 === 'circle') {
    return circleCircleOverlap(x1, y1, w1, h1, x2, y2, w2, h2)
  }
  if (shape1 === 'rectangle' && shape2 === 'circle') {
    return rectCircleOverlap(x1, y1, w1, h1, x2, y2, w2, h2)
  }
  return rectCircleOverlap(x2, y2, w2, h2, x1, y1, w1, h1)
}
