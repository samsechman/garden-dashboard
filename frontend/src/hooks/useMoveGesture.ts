import { useCallback, useEffect, useEffectEvent, useRef } from 'react'
import interact from 'interactjs'
import { pixelDeltaToInches } from '../lib/resize'

type Pos = { x: number; y: number }

/**
 * Drag-to-move (interact.js) for a set of keyed nodes, shared by the garden map
 * (the selected shape) and the bed canvas (every plant). Nothing is persisted
 * here: onMove receives each proposed position, onEnd the outcome of the drag.
 *
 * Contract:
 * - Callers attach registerNode(key, el) as a ref callback. Listeners are
 *   attached once per distinct key list (compared by keys.join(',')), to the
 *   nodes registered when the effect runs; a key with no node is skipped.
 * - getScale, getStart, onMove, onEnd and snap always see the latest render's
 *   values (useEffectEvent), so changing them, or passing the same keys in a new
 *   array, never re-attaches the listeners or interrupts a gesture in progress.
 * - getStart and getScale are read once at the start of a gesture; getStart
 *   returning null makes the whole gesture (moves and end) a no-op. The pointer
 *   delta accumulates from there, per key.
 * - The `end` listener is attached only when onEnd is provided.
 */
export function useMoveGesture<K extends string | number, S extends { x: number; y: number }>(o: {
  keys: readonly K[]
  pxPerInch: number
  getScale: () => { scaleX: number; scaleY: number }
  getStart: (key: K) => S | null
  onMove: (key: K, pos: Pos, start: S) => void
  onEnd?: (key: K, r: { pos: Pos | null; movedPx: number; start: S }) => void
  snap?: (v: number) => number
}): { registerNode: (key: K, el: Element | null) => void } {
  const { pxPerInch } = o
  const keysKey = o.keys.join(',')
  const hasEnd = o.onEnd !== undefined

  // DOM-node registry, filled by the caller's ref callbacks.
  const nodes = useRef(new Map<K, Element>())
  const registerNode = useCallback((key: K, el: Element | null) => {
    if (el) nodes.current.set(key, el)
    else nodes.current.delete(key)
  }, [])

  const getKeys = useEffectEvent(() => o.keys)
  const getScale = useEffectEvent(() => o.getScale())
  const getStart = useEffectEvent((key: K) => o.getStart(key))
  const onMove = useEffectEvent((key: K, pos: Pos, start: S) => o.onMove(key, pos, start))
  const onEnd = useEffectEvent((key: K, r: { pos: Pos | null; movedPx: number; start: S }) =>
    o.onEnd?.(key, r),
  )
  const snap = useEffectEvent((v: number) => (o.snap ? o.snap(v) : v))

  useEffect(() => {
    const interactables = getKeys().map(key => {
      const node = nodes.current.get(key)
      if (!node) return null
      // Gesture state for this key only; start === null means inactive.
      let start: S | null = null
      let delta = { dx: 0, dy: 0 }
      let scale = { scaleX: 1, scaleY: 1 }
      let last: Pos | null = null

      const listeners: {
        start: () => void
        move: (event: { dx: number; dy: number }) => void
        end?: () => void
      } = {
        start() {
          start = getStart(key)
          if (!start) return
          delta = { dx: 0, dy: 0 }
          scale = getScale()
          last = null
        },
        move(event: { dx: number; dy: number }) {
          if (!start) return
          delta.dx += event.dx
          delta.dy += event.dy
          const inches = pixelDeltaToInches(delta.dx, delta.dy, scale, pxPerInch)
          const pos = { x: snap(start.x + inches.dx), y: snap(start.y + inches.dy) }
          last = pos
          onMove(key, pos, start)
        },
      }
      if (hasEnd) {
        listeners.end = () => {
          if (!start) return
          const s = start
          start = null
          onEnd(key, { pos: last, movedPx: Math.hypot(delta.dx, delta.dy), start: s })
        }
      }
      // Callers register <g>/<rect> etc.; interact.js types its target as HTMLElement | SVGElement.
      return interact(node as HTMLElement | SVGElement).draggable({ listeners })
    })

    return () => {
      interactables.forEach(i => i?.unset())
    }
  }, [keysKey, pxPerInch, hasEnd])

  return { registerNode }
}
