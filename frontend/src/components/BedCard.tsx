import { useState, useRef, useEffect, type KeyboardEvent, type MouseEvent } from 'react'
import interact from 'interactjs'
import {
  updateBed,
  deleteBed,
  createPlacement,
  updatePlacement,
  deletePlacement,
  type BedWithPlacements,
  type Placement,
  type Plant,
} from '../api/garden'
import { ApiError } from '../api/client'
import { fitsWithinBounds, shapesOverlap, resizeCorner, type Shape, type ResizeCorner } from '../lib/geometry'
import FertilizerLogPanel from './FertilizerLogPanel'
import MoistureWidget from './MoistureWidget'

interface Props {
  bed: BedWithPlacements
  plants: Plant[]
  onDelete: () => void
  onRename: (name: string) => void
}

const SCALE = 4 // pixels per inch
const HANDLE_SIZE = 8 // px
const RESIZE_MIN_SIZE = 1 // inches

const HANDLE_CURSORS: Record<ResizeCorner, string> = {
  tl: 'nwse-resize',
  tr: 'nesw-resize',
  bl: 'nesw-resize',
  br: 'nwse-resize',
}

const PALETTE = [
  '#4CAF50', '#2196F3', '#FF9800', '#9C27B0',
  '#F44336', '#009688', '#795548', '#607D8B',
]

function colorFor(id: number): string {
  return PALETTE[id % PALETTE.length]
}

function todayISO(): string {
  const d = new Date()
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}

export default function BedCard({ bed, plants, onDelete, onRename }: Props) {
  const [placements, setPlacements] = useState<Placement[]>(bed.placements)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const svgRef = useRef<SVGSVGElement>(null)

  // Selected placement, being edited via the panel below the canvas
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [editX, setEditX] = useState('')
  const [editY, setEditY] = useState('')
  const [editW, setEditW] = useState('')
  const [editH, setEditH] = useState('')
  const [editShape, setEditShape] = useState<Shape>('rectangle')

  // Add mode: canvas position (in inches) the user clicked to add a plant into
  const [addClick, setAddClick] = useState<{ x: number; y: number } | null>(null)
  const [addPlantId, setAddPlantId] = useState('')
  const [addDate, setAddDate] = useState(todayISO)
  const [addWidth, setAddWidth] = useState('')
  const [addHeight, setAddHeight] = useState('')
  const [addShape, setAddShape] = useState<Shape>('rectangle')

  // Bed name editing
  const [editingName, setEditingName] = useState(false)
  const [nameValue, setNameValue] = useState(bed.name)
  const nameInputRef = useRef<HTMLInputElement>(null)

  // Drag-and-drop: every plant can be dragged directly (no need to select first).
  // nodeRefs maps placement id -> its <g> node so interact.js can attach to each.
  const nodeRefs = useRef(new Map<number, SVGGElement>())
  const justDraggedRef = useRef(false)
  // Live position while a drag is in flight (and while the drop is being saved)
  const [liveDrag, setLiveDrag] = useState<{ id: number; x: number; y: number; valid: boolean } | null>(null)

  // Drag-to-resize: one ref set shared across all four corner handles (only one
  // resize gesture can be active at a time)
  const handleNodeRefs = {
    tl: useRef<SVGRectElement | null>(null),
    tr: useRef<SVGRectElement | null>(null),
    bl: useRef<SVGRectElement | null>(null),
    br: useRef<SVGRectElement | null>(null),
  }
  const resizeStartRef = useRef<{
    corner: ResizeCorner
    x: number
    y: number
    width: number
    height: number
  } | null>(null)
  const resizeDeltaRef = useRef({ dx: 0, dy: 0 })
  const resizeScaleRef = useRef({ scaleX: 1, scaleY: 1 })

  const selected = selectedId != null ? placements.find(p => p.id === selectedId) : undefined

  const svgWidth = bed.width_inches * SCALE
  const svgHeight = bed.height_inches * SCALE

  const editXNum = Number(editX)
  const editYNum = Number(editY)
  const editWNum = Number(editW)
  const editHNum = Number(editH)
  const editDimsValid =
    Number.isFinite(editXNum) && Number.isFinite(editYNum) && editWNum > 0 && editHNum > 0

  // Kept in sync on every render (via effect, not during render) so interact.js
  // listeners set up once per selection always read the latest edit values
  // instead of a stale closure from whenever the effect last ran.
  const latestEditRef = useRef({ x: editXNum, y: editYNum, width: editWNum, height: editHNum, shape: editShape })
  const placementsRef = useRef(placements)
  const busyRef = useRef(busy)
  const selectedIdRef = useRef(selectedId)
  const persistMoveRef = useRef<(id: number, x: number, y: number) => Promise<void>>(async () => {})
  useEffect(() => {
    latestEditRef.current = { x: editXNum, y: editYNum, width: editWNum, height: editHNum, shape: editShape }
    placementsRef.current = placements
    busyRef.current = busy
    selectedIdRef.current = selectedId
  })

  let editError: string | null = null
  if (selected && editDimsValid) {
    if (!fitsWithinBounds(editXNum, editYNum, editWNum, editHNum, bed.width_inches, bed.height_inches)) {
      editError = 'Would go outside the bed'
    } else if (
      placements.some(
        p =>
          p.id !== selectedId &&
          shapesOverlap(
            editXNum, editYNum, editWNum, editHNum, editShape,
            p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
          ),
      )
    ) {
      editError = 'Would overlap another plant'
    }
  }
  const canSaveEdit = !!selected && editDimsValid && !editError && !busy

  const addWNum = Number(addWidth)
  const addHNum = Number(addHeight)
  const addDimsValid = addWNum > 0 && addHNum > 0

  let addError: string | null = null
  if (addClick && addDimsValid) {
    if (!fitsWithinBounds(addClick.x, addClick.y, addWNum, addHNum, bed.width_inches, bed.height_inches)) {
      addError = 'Would go outside the bed'
    } else if (
      placements.some(p =>
        shapesOverlap(
          addClick.x, addClick.y, addWNum, addHNum, addShape,
          p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
        ),
      )
    ) {
      addError = 'Would overlap another plant'
    }
  }
  const canAdd = !!addClick && !!addPlantId && !!addDate && addDimsValid && !addError && !busy

  function handleSelectPlacement(id: number) {
    if (busy) return
    setAddClick(null)
    if (selectedId === id) {
      setSelectedId(null)
      return
    }
    const p = placements.find(pl => pl.id === id)
    if (!p) return
    setEditX(String(p.x_inches))
    setEditY(String(p.y_inches))
    setEditW(String(p.width_inches))
    setEditH(String(p.height_inches))
    setEditShape(p.shape)
    setSelectedId(id)
  }

  function handleCanvasClick(e: MouseEvent<SVGSVGElement>) {
    if (busy) return
    const svg = svgRef.current
    if (!svg) return
    const rect = svg.getBoundingClientRect()
    const scaleX = svgWidth / rect.width
    const scaleY = svgHeight / rect.height
    const px = (e.clientX - rect.left) * scaleX
    const py = (e.clientY - rect.top) * scaleY
    setSelectedId(null)
    setAddClick({ x: px / SCALE, y: py / SCALE })
  }

  function computeScale() {
    const svg = svgRef.current
    if (!svg) return { scaleX: 1, scaleY: 1 }
    const rect = svg.getBoundingClientRect()
    return { scaleX: svgWidth / rect.width, scaleY: svgHeight / rect.height }
  }

  // Drag-and-drop move for every plant. The shape follows the cursor live (red
  // outline when the spot is invalid). On drop it saves immediately if the spot is
  // inside the bed and clear of other plants; otherwise it snaps back.
  async function persistMove(id: number, x: number, y: number) {
    setBusy(true)
    setError(null)
    try {
      const updated = await updatePlacement(bed.id, id, { x_inches: x, y_inches: y })
      setPlacements(ps => ps.map(p => (p.id === id ? updated : p)))
      if (selectedIdRef.current === id) {
        setEditX(String(updated.x_inches))
        setEditY(String(updated.y_inches))
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to move plant.')
    } finally {
      setLiveDrag(null)
      setBusy(false)
    }
  }

  useEffect(() => {
    persistMoveRef.current = persistMove
  })

  const placementIdsKey = placements.map(p => p.id).join(',')
  useEffect(() => {
    const interactables = placementsRef.current.map(p => {
      const id = p.id
      const node = nodeRefs.current.get(id)
      if (!node) return null
      let active = false
      let start = { x: 0, y: 0, width: 0, height: 0, shape: 'rectangle' as Shape }
      let delta = { dx: 0, dy: 0 }
      let scale = { scaleX: 1, scaleY: 1 }
      let last: { x: number; y: number; valid: boolean } | null = null
      return interact(node).draggable({
        listeners: {
          start() {
            active = !busyRef.current
            if (!active) return
            const cur = placementsRef.current.find(pl => pl.id === id)
            if (!cur) {
              active = false
              return
            }
            const edit = latestEditRef.current
            const useEdit =
              selectedIdRef.current === id && Number.isFinite(edit.x) && Number.isFinite(edit.y) && edit.width > 0 && edit.height > 0
            start = useEdit
              ? { x: edit.x, y: edit.y, width: edit.width, height: edit.height, shape: edit.shape }
              : { x: cur.x_inches, y: cur.y_inches, width: cur.width_inches, height: cur.height_inches, shape: cur.shape }
            delta = { dx: 0, dy: 0 }
            scale = computeScale()
            last = null
          },
          move(event: { dx: number; dy: number }) {
            if (!active) return
            delta.dx += event.dx
            delta.dy += event.dy
            const x = Math.round(((start.x + (delta.dx * scale.scaleX) / SCALE) * 100)) / 100
            const y = Math.round(((start.y + (delta.dy * scale.scaleY) / SCALE) * 100)) / 100
            const valid =
              fitsWithinBounds(x, y, start.width, start.height, bed.width_inches, bed.height_inches) &&
              !placementsRef.current.some(
                other =>
                  other.id !== id &&
                  shapesOverlap(
                    x, y, start.width, start.height, start.shape,
                    other.x_inches, other.y_inches, other.width_inches, other.height_inches, other.shape,
                  ),
              )
            last = { x, y, valid }
            setLiveDrag({ id, x, y, valid })
          },
          end() {
            if (!active) return
            active = false
            const moved = Math.hypot(delta.dx, delta.dy) > 3
            if (moved) {
              // Swallow the click the browser fires right after a drag
              justDraggedRef.current = true
              setTimeout(() => {
                justDraggedRef.current = false
              }, 100)
            }
            if (!moved || !last) {
              setLiveDrag(null)
              return
            }
            if (!last.valid) {
              setLiveDrag(null)
              setError("Can't drop there — it would overlap another plant or leave the bed.")
              return
            }
            void persistMoveRef.current(id, last.x, last.y)
          },
        },
      })
    })
    return () => {
      interactables.forEach(i => i?.unset())
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [placementIdsKey])


  // Drag-to-resize via the four corner handles. Same stage-only, hard-block
  // behavior as drag-to-move, using resizeCorner to compute the candidate box.
  useEffect(() => {
    if (selectedId == null) return
    const corners: ResizeCorner[] = ['tl', 'tr', 'bl', 'br']
    const interactables = corners.map(corner => {
      const node = handleNodeRefs[corner].current
      if (!node) return null
      return interact(node).draggable({
        listeners: {
          start() {
            resizeStartRef.current = {
              corner,
              x: latestEditRef.current.x,
              y: latestEditRef.current.y,
              width: latestEditRef.current.width,
              height: latestEditRef.current.height,
            }
            resizeDeltaRef.current = { dx: 0, dy: 0 }
            resizeScaleRef.current = computeScale()
          },
          move(event: { dx: number; dy: number }) {
            const start = resizeStartRef.current
            if (!start || start.corner !== corner) return
            resizeDeltaRef.current.dx += event.dx
            resizeDeltaRef.current.dy += event.dy
            const { scaleX, scaleY } = resizeScaleRef.current
            const dxInches = (resizeDeltaRef.current.dx * scaleX) / SCALE
            const dyInches = (resizeDeltaRef.current.dy * scaleY) / SCALE
            const result = resizeCorner(
              corner, start.x, start.y, start.width, start.height, dxInches, dyInches, RESIZE_MIN_SIZE,
            )
            if (!fitsWithinBounds(result.x, result.y, result.width, result.height, bed.width_inches, bed.height_inches)) {
              return
            }
            const overlaps = placementsRef.current.some(
              p =>
                p.id !== selectedId &&
                shapesOverlap(
                  result.x, result.y, result.width, result.height, latestEditRef.current.shape,
                  p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
                ),
            )
            if (overlaps) return
            setEditX(String(result.x))
            setEditY(String(result.y))
            setEditW(String(result.width))
            setEditH(String(result.height))
          },
        },
      })
    })

    return () => {
      interactables.forEach(i => i?.unset())
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId])

  async function handleSaveEdit() {
    if (selectedId == null || !canSaveEdit) return
    setBusy(true)
    setError(null)
    try {
      const updated = await updatePlacement(bed.id, selectedId, {
        x_inches: editXNum,
        y_inches: editYNum,
        width_inches: editWNum,
        height_inches: editHNum,
        shape: editShape,
      })
      setPlacements(ps => ps.map(p => (p.id === selectedId ? updated : p)))
      setSelectedId(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to update plant.')
    } finally {
      setBusy(false)
    }
  }

  async function handleRemove(placementId: number) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await deletePlacement(bed.id, placementId)
      setPlacements(ps => ps.filter(p => p.id !== placementId))
      if (selectedId === placementId) setSelectedId(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to remove plant.')
    } finally {
      setBusy(false)
    }
  }

  function resetAddForm() {
    setAddClick(null)
    setAddPlantId('')
    setAddDate(todayISO())
    setAddWidth('')
    setAddHeight('')
    setAddShape('rectangle')
  }

  async function handleAdd() {
    if (!addClick || !canAdd) return
    setBusy(true)
    setError(null)
    try {
      const p = await createPlacement(bed.id, {
        plant_id: Number(addPlantId),
        x_inches: addClick.x,
        y_inches: addClick.y,
        width_inches: addWNum,
        height_inches: addHNum,
        shape: addShape,
        planted_date: addDate,
      })
      setPlacements(ps => [...ps, p])
      resetAddForm()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to add plant.')
    } finally {
      setBusy(false)
    }
  }

  function startNameEdit() {
    setEditingName(true)
    setTimeout(() => nameInputRef.current?.select(), 0)
  }

  async function commitNameEdit() {
    const trimmed = nameValue.trim()
    if (!trimmed) {
      setNameValue(bed.name)
      setEditingName(false)
      return
    }
    if (trimmed === bed.name) {
      setEditingName(false)
      return
    }
    setBusy(true)
    try {
      await updateBed(bed.id, { name: trimmed })
      onRename(trimmed)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to rename bed.')
      setNameValue(bed.name)
    } finally {
      setBusy(false)
      setEditingName(false)
    }
  }

  function handleNameKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') commitNameEdit()
    if (e.key === 'Escape') {
      setNameValue(bed.name)
      setEditingName(false)
    }
  }

  async function handleDelete() {
    if (busy) return
    if (!confirm(`Delete "${bed.name}" and all its plants?`)) return
    setBusy(true)
    try {
      await deleteBed(bed.id)
      onDelete()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to delete bed.')
      setBusy(false)
    }
  }

  return (
    <section className="card">
      {/* ── Bed header ─────────────────────────────────────────────── */}
      <div className="bed-header">
        {editingName ? (
          <input
            ref={nameInputRef}
            className="bed-name-input"
            value={nameValue}
            onChange={e => setNameValue(e.target.value)}
            onBlur={commitNameEdit}
            onKeyDown={handleNameKey}
            maxLength={200}
            disabled={busy}
            aria-label="Bed name"
          />
        ) : (
          <span
            className="bed-name"
            onClick={startNameEdit}
            role="button"
            tabIndex={0}
            onKeyDown={e => e.key === 'Enter' && startNameEdit()}
            title="Click to rename"
          >
            {nameValue}
          </span>
        )}
        <button
          className="btn-danger-ghost"
          onClick={handleDelete}
          disabled={busy}
        >
          Delete bed
        </button>
      </div>

      {/* ── Error banner ───────────────────────────────────────────── */}
      {error && (
        <p className="msg msg-error" role="alert">
          {error}
          <button
            type="button"
            className="msg-dismiss"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
          >
            ✕
          </button>
        </p>
      )}

      {/* ── Canvas ─────────────────────────────────────────────────── */}
      <div className="bed-canvas-scroll">
        <svg
          ref={svgRef}
          width={svgWidth}
          height={svgHeight}
          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
          className="bed-canvas"
          onClick={handleCanvasClick}
          role="img"
          aria-label={`${nameValue} planting layout, ${bed.width_inches} by ${bed.height_inches} inches`}
        >
          <rect
            x={0}
            y={0}
            width={svgWidth}
            height={svgHeight}
            fill="var(--gray-50)"
            stroke="var(--gray-600)"
            strokeWidth={2}
          />
          {placements.map(p => {
            const isSelected = p.id === selectedId
            // While selected, render from the live edit state (so drag/resize and
            // the number inputs track in real time); otherwise from server state.
            const useEditValues = isSelected && editDimsValid
            const live = liveDrag && liveDrag.id === p.id ? liveDrag : null
            const invalidDrop = !!live && !live.valid
            const xInches = live ? live.x : useEditValues ? editXNum : p.x_inches
            const yInches = live ? live.y : useEditValues ? editYNum : p.y_inches
            const widthInches = useEditValues ? editWNum : p.width_inches
            const heightInches = useEditValues ? editHNum : p.height_inches
            const shapeToRender = useEditValues ? editShape : p.shape
            const x = xInches * SCALE
            const y = yInches * SCALE
            const w = widthInches * SCALE
            const h = heightInches * SCALE
            const cx = x + w / 2
            const cy = y + h / 2
            const color = colorFor(p.id)
            return (
              <g
                key={p.id}
                ref={el => {
                  if (el) nodeRefs.current.set(p.id, el)
                  else nodeRefs.current.delete(p.id)
                }}
                onClick={e => {
                  e.stopPropagation()
                  if (justDraggedRef.current) return
                  handleSelectPlacement(p.id)
                }}
                role="button"
                tabIndex={0}
                onKeyDown={e => {
                  if (e.key === 'Enter') {
                    e.stopPropagation()
                    handleSelectPlacement(p.id)
                  }
                }}
                aria-label={`${p.plant_name}, planted ${p.planted_date}`}
                style={{ cursor: busy ? 'default' : live ? 'grabbing' : 'grab', touchAction: 'none' }}
              >
                {(w < 24 || h < 24) && (
                  // Invisible larger hit area so tiny plants are easy to grab
                  <rect
                    x={cx - Math.max(w, 24) / 2}
                    y={cy - Math.max(h, 24) / 2}
                    width={Math.max(w, 24)}
                    height={Math.max(h, 24)}
                    fill="transparent"
                  />
                )}
                {shapeToRender === 'circle' ? (
                  <circle
                    cx={cx}
                    cy={cy}
                    r={(w + h) / 4}
                    fill={color}
                    fillOpacity={invalidDrop ? 0.5 : isSelected ? 1 : 0.75}
                    stroke={invalidDrop ? '#d32f2f' : isSelected ? 'var(--gray-800)' : 'none'}
                    strokeWidth={2}
                  />
                ) : (
                  <rect
                    x={x}
                    y={y}
                    width={w}
                    height={h}
                    fill={color}
                    fillOpacity={invalidDrop ? 0.5 : isSelected ? 1 : 0.75}
                    stroke={invalidDrop ? '#d32f2f' : isSelected ? 'var(--gray-800)' : 'none'}
                    strokeWidth={2}
                  />
                )}
                <text
                  x={cx}
                  y={cy}
                  textAnchor="middle"
                  dominantBaseline="middle"
                  fontSize={10}
                  fill="#fff"
                  pointerEvents="none"
                >
                  {p.plant_name}
                </text>
              </g>
            )
          })}
          {selected &&
            editDimsValid &&
            (['tl', 'tr', 'bl', 'br'] as ResizeCorner[]).map(corner => {
              const hx = (corner === 'tl' || corner === 'bl' ? editXNum : editXNum + editWNum) * SCALE
              const hy = (corner === 'tl' || corner === 'tr' ? editYNum : editYNum + editHNum) * SCALE
              return (
                <rect
                  key={corner}
                  ref={handleNodeRefs[corner]}
                  x={hx - HANDLE_SIZE / 2}
                  y={hy - HANDLE_SIZE / 2}
                  width={HANDLE_SIZE}
                  height={HANDLE_SIZE}
                  fill="#fff"
                  stroke="var(--gray-800)"
                  strokeWidth={1.5}
                  style={{ cursor: HANDLE_CURSORS[corner], touchAction: 'none' }}
                  onClick={e => e.stopPropagation()}
                />
              )
            })}
        </svg>
      </div>

      {/* ── Moisture widget ────────────────────────────────────────── */}
      <MoistureWidget bedId={bed.id} />

      {/* ── Per-plant fertilizer panels ────────────────────────────── */}
      {placements.length > 0 && (
        <div className="placement-panels">
          {placements.map(p => (
            <FertilizerLogPanel
              key={p.id}
              bedId={bed.id}
              placement={p}
              plant={plants.find(pl => pl.id === p.plant_id)}
            />
          ))}
        </div>
      )}

      {/* ── Edit-placement panel ───────────────────────────────────── */}
      {selected && (
        <div className="add-plant-panel">
          <p className="add-plant-panel-title">Edit {selected.plant_name}</p>
          <div className="add-plant-row">
            <label className="field">
              <span>X (inches)</span>
              <input
                type="number"
                value={editX}
                onChange={e => setEditX(e.target.value)}
                min={0}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Y (inches)</span>
              <input
                type="number"
                value={editY}
                onChange={e => setEditY(e.target.value)}
                min={0}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Width (inches)</span>
              <input
                type="number"
                value={editW}
                onChange={e => setEditW(e.target.value)}
                min={0.01}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Height (inches)</span>
              <input
                type="number"
                value={editH}
                onChange={e => setEditH(e.target.value)}
                min={0.01}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Shape</span>
              <select
                value={editShape}
                onChange={e => setEditShape(e.target.value as Shape)}
                disabled={busy}
              >
                <option value="rectangle">Rectangle</option>
                <option value="circle">Circle</option>
              </select>
            </label>
            <button className="btn-primary" onClick={handleSaveEdit} disabled={!canSaveEdit}>
              {busy ? 'Saving…' : 'Save'}
            </button>
            <button
              className="btn-ghost"
              onClick={() => setSelectedId(null)}
              disabled={busy}
              style={{ color: 'var(--gray-600)' }}
            >
              Cancel
            </button>
            <button
              className="btn-danger-ghost"
              onClick={() => handleRemove(selected.id)}
              disabled={busy}
            >
              Remove plant
            </button>
          </div>
          {editError && (
            <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
              {editError}
            </p>
          )}
        </div>
      )}

      {/* ── Add-plant panel ────────────────────────────────────────── */}
      {addClick && (
        <div className="add-plant-panel">
          <p className="add-plant-panel-title">
            Add plant — {addClick.x.toFixed(1)}&quot;, {addClick.y.toFixed(1)}&quot;
          </p>
          <div className="add-plant-row">
            <label className="field">
              <span>Plant</span>
              <select
                value={addPlantId}
                onChange={e => setAddPlantId(e.target.value)}
                disabled={busy}
                autoFocus
              >
                <option value="">— choose —</option>
                {plants.map(p => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Width (inches)</span>
              <input
                type="number"
                value={addWidth}
                onChange={e => setAddWidth(e.target.value)}
                min={0.01}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Height (inches)</span>
              <input
                type="number"
                value={addHeight}
                onChange={e => setAddHeight(e.target.value)}
                min={0.01}
                step="any"
                disabled={busy}
              />
            </label>
            <label className="field">
              <span>Shape</span>
              <select
                value={addShape}
                onChange={e => setAddShape(e.target.value as Shape)}
                disabled={busy}
              >
                <option value="rectangle">Rectangle</option>
                <option value="circle">Circle</option>
              </select>
            </label>
            <label className="field">
              <span>Planted</span>
              <input
                type="date"
                value={addDate}
                onChange={e => setAddDate(e.target.value)}
                disabled={busy}
              />
            </label>
            <button className="btn-primary" onClick={handleAdd} disabled={!canAdd}>
              {busy ? 'Adding…' : 'Add Plant'}
            </button>
            <button
              className="btn-ghost"
              onClick={resetAddForm}
              disabled={busy}
              style={{ color: 'var(--gray-600)' }}
            >
              Cancel
            </button>
          </div>
          {addError && (
            <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
              {addError}
            </p>
          )}
        </div>
      )}

      <p className="hint">
        {placements.length === 0
          ? 'Click the canvas to add a plant.'
          : 'Click a plant to edit or remove it, or click empty space to add.'}
      </p>
    </section>
  )
}
