import { resizeCorner, type ResizeCorner } from './geometry'

// Shared by the corner-resize handles on both SVG canvases (GardenMapPage, BedCard).

export const HANDLE_SIZE = 8 // px
export const RESIZE_MIN_SIZE = 1 // inches

export const HANDLE_CURSORS: Record<ResizeCorner, string> = {
  tl: 'nwse-resize',
  tr: 'nesw-resize',
  bl: 'nesw-resize',
  br: 'nwse-resize',
}

export type Box = { x: number; y: number; width: number; height: number }

/**
 * Convert an accumulated pointer delta in screen pixels to inches, given the
 * SVG's user-units-per-screen-pixel scale and the canvas's pixels per inch.
 */
export function pixelDeltaToInches(
  dxPx: number,
  dyPx: number,
  scale: { scaleX: number; scaleY: number },
  pxPerInch: number,
): { dx: number; dy: number } {
  return {
    dx: (dxPx * scale.scaleX) / pxPerInch,
    dy: (dyPx * scale.scaleY) / pxPerInch,
  }
}

/**
 * The box produced by dragging `corner` by `deltaPx` (accumulated since the
 * gesture started) from `start`, with the minimum-size clamp of resizeCorner.
 */
export function resizeFromPointerDelta(
  corner: ResizeCorner,
  start: Box,
  deltaPx: { dx: number; dy: number },
  scale: { scaleX: number; scaleY: number },
  pxPerInch: number,
  minSize: number,
): Box {
  const { dx, dy } = pixelDeltaToInches(deltaPx.dx, deltaPx.dy, scale, pxPerInch)
  return resizeCorner(corner, start.x, start.y, start.width, start.height, dx, dy, minSize)
}

/**
 * SVG user units per rendered screen pixel, from the SVG's declared size and
 * its measured (getBoundingClientRect) size.
 */
export function svgScale(
  svgWidth: number,
  svgHeight: number,
  rendered: { width: number; height: number },
): { scaleX: number; scaleY: number } {
  return { scaleX: svgWidth / rendered.width, scaleY: svgHeight / rendered.height }
}

/** SVG-pixel position of a corner handle's center for a box given in inches. */
export function handleAnchor(
  corner: ResizeCorner,
  box: Box,
  pxPerInch: number,
): { x: number; y: number } {
  return {
    x: (corner === 'tl' || corner === 'bl' ? box.x : box.x + box.width) * pxPerInch,
    y: (corner === 'tl' || corner === 'tr' ? box.y : box.y + box.height) * pxPerInch,
  }
}
