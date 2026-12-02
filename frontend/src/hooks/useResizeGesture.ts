import { useEffect, useEffectEvent, useRef, type RefObject } from 'react'
import interact from 'interactjs'
import type { ResizeCorner } from '../lib/geometry'
import { resizeFromPointerDelta, type Box } from '../lib/resize'

/**
 * Drag-to-resize via four corner handles (interact.js), shared by the garden map
 * and the bed canvas. Stage-only and hard-blocking: each move proposes a box,
 * and it is passed to onResize only if isAllowed accepts it; otherwise the box
 * simply stops following the pointer. Nothing is persisted here.
 *
 * Contract:
 * - Listeners are attached once per activeKey (null = nothing attached), to the
 *   handle nodes that are mounted when the effect runs. activeKey must be a
 *   primitive so it compares by value across renders.
 * - getScale, getStartBox, isAllowed and onResize always see the latest render's
 *   values (useEffectEvent), so changing them never re-attaches the listeners
 *   and never interrupts a gesture in progress.
 * - getStartBox and getScale are read once at the start of a gesture; the
 *   pointer delta accumulates from there, per corner.
 */
export function useResizeGesture(options: {
  activeKey: string | number | null
  pxPerInch: number
  minSize: number
  getScale: () => { scaleX: number; scaleY: number }
  getStartBox: () => Box
  isAllowed: (box: Box) => boolean
  onResize: (box: Box) => void
}): { handleRefs: Record<ResizeCorner, RefObject<SVGRectElement | null>> } {
  const { activeKey, pxPerInch, minSize } = options

  // DOM handles for the four corner <rect>s, attached by the caller's JSX.
  const tl = useRef<SVGRectElement | null>(null)
  const tr = useRef<SVGRectElement | null>(null)
  const bl = useRef<SVGRectElement | null>(null)
  const br = useRef<SVGRectElement | null>(null)

  const getScale = useEffectEvent(options.getScale)
  const getStartBox = useEffectEvent(options.getStartBox)
  const isAllowed = useEffectEvent(options.isAllowed)
  const onResize = useEffectEvent(options.onResize)

  useEffect(() => {
    if (activeKey == null) return
    const nodes: Record<ResizeCorner, SVGRectElement | null> = {
      tl: tl.current,
      tr: tr.current,
      bl: bl.current,
      br: br.current,
    }
    const corners: ResizeCorner[] = ['tl', 'tr', 'bl', 'br']
    const interactables = corners.map(corner => {
      const node = nodes[corner]
      if (!node) return null
      // Gesture state for this corner only.
      let start: Box | null = null
      let delta = { dx: 0, dy: 0 }
      let scale = { scaleX: 1, scaleY: 1 }
      return interact(node).draggable({
        listeners: {
          start() {
            start = getStartBox()
            delta = { dx: 0, dy: 0 }
            scale = getScale()
          },
          move(event: { dx: number; dy: number }) {
            if (!start) return
            delta.dx += event.dx
            delta.dy += event.dy
            const result = resizeFromPointerDelta(corner, start, delta, scale, pxPerInch, minSize)
            if (!isAllowed(result)) return
            onResize(result)
          },
        },
      })
    })

    return () => {
      interactables.forEach(i => i?.unset())
    }
  }, [activeKey, pxPerInch, minSize])

  return { handleRefs: { tl, tr, bl, br } }
}
