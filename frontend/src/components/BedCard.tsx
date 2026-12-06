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
import { fitsWithinBounds, shapesOverlap, type Shape } from '../lib/geometry'
import { RESIZE_MIN_SIZE, svgScale } from '../lib/resize'
import { useResizeGesture } from '../hooks/useResizeGesture'
import { todayISO } from '../lib/dates'
import FertilizerLogPanel from './FertilizerLogPanel'
import MoistureWidget from './MoistureWidget'
import BedHeader from './bed/BedHeader'
import BedCanvas from './bed/BedCanvas'
import PlacementEditPanel from './bed/PlacementEditPanel'
import AddPlantPanel from './bed/AddPlantPanel'

interface Props {
  bed: BedWithPlacements
  plants: Plant[]
  onDelete: () => void
  onRename: (name: string) => void
}

const SCALE = 4 // pixels per inch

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
  // Synchronous re-entrancy guard for the rename save: a blur arriving while the
  // Enter-triggered save is in flight must not save again (busy updates too late).
  const renameInFlightRef = useRef(false)

  // Drag-and-drop: every plant can be dragged directly (no need to select first).
  // nodeRefs maps placement id -> its <g> node so interact.js can attach to each.
  const nodeRefs = useRef(new Map<number, SVGGElement>())
  const justDraggedRef = useRef(false)
  // Live position while a drag is in flight (and while the drop is being saved)
  const [liveDrag, setLiveDrag] = useState<{ id: number; x: number; y: number; valid: boolean } | null>(null)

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
    return svgScale(svgWidth, svgHeight, rect)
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
  const { handleRefs } = useResizeGesture({
    activeKey: selectedId != null && editDimsValid ? selectedId : null,
    pxPerInch: SCALE,
    minSize: RESIZE_MIN_SIZE,
    getScale: computeScale,
    getStartBox: () => ({ x: editXNum, y: editYNum, width: editWNum, height: editHNum }),
    isAllowed: box => {
      if (!fitsWithinBounds(box.x, box.y, box.width, box.height, bed.width_inches, bed.height_inches)) {
        return false
      }
      const overlaps = placements.some(
        p =>
          p.id !== selectedId &&
          shapesOverlap(
            box.x, box.y, box.width, box.height, editShape,
            p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
          ),
      )
      return !overlaps
    },
    onResize: box => {
      setEditX(String(box.x))
      setEditY(String(box.y))
      setEditW(String(box.width))
      setEditH(String(box.height))
    },
  })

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
    if (renameInFlightRef.current) return
    renameInFlightRef.current = true
    setBusy(true)
    try {
      await updateBed(bed.id, { name: trimmed })
      onRename(trimmed)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to rename bed.')
      setNameValue(bed.name)
    } finally {
      renameInFlightRef.current = false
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

  // Ref callback for each placement's <g>, so interact.js can attach to it.
  function registerNode(id: number, el: SVGGElement | null) {
    if (el) nodeRefs.current.set(id, el)
    else nodeRefs.current.delete(id)
  }

  function handlePlacementClick(id: number) {
    if (justDraggedRef.current) return
    handleSelectPlacement(id)
  }

  return (
    <section className="card">
      {/* ── Bed header ─────────────────────────────────────────────── */}
      <BedHeader
        editingName={editingName}
        nameValue={nameValue}
        busy={busy}
        nameInputRef={nameInputRef}
        onNameChange={setNameValue}
        onNameBlur={commitNameEdit}
        onNameKeyDown={handleNameKey}
        onStartEdit={startNameEdit}
        onDelete={handleDelete}
      />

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
        <BedCanvas
          svgRef={svgRef}
          svgWidth={svgWidth}
          svgHeight={svgHeight}
          pxPerInch={SCALE}
          ariaLabel={`${nameValue} planting layout, ${bed.width_inches} by ${bed.height_inches} inches`}
          onCanvasClick={handleCanvasClick}
          placements={placements}
          selectedId={selectedId}
          liveDrag={liveDrag}
          busy={busy}
          editXNum={editXNum}
          editYNum={editYNum}
          editWNum={editWNum}
          editHNum={editHNum}
          editShape={editShape}
          editDimsValid={editDimsValid}
          showHandles={!!selected && editDimsValid}
          handleRefs={handleRefs}
          registerNode={registerNode}
          onPlacementClick={handlePlacementClick}
          onPlacementSelect={handleSelectPlacement}
        />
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
        <PlacementEditPanel
          plantName={selected.plant_name}
          editX={editX}
          editY={editY}
          editW={editW}
          editH={editH}
          editShape={editShape}
          busy={busy}
          canSave={canSaveEdit}
          editError={editError}
          onXChange={setEditX}
          onYChange={setEditY}
          onWChange={setEditW}
          onHChange={setEditH}
          onShapeChange={setEditShape}
          onSave={handleSaveEdit}
          onCancel={() => setSelectedId(null)}
          onRemove={() => handleRemove(selected.id)}
        />
      )}

      {/* ── Add-plant panel ────────────────────────────────────────── */}
      {addClick && (
        <AddPlantPanel
          x={addClick.x}
          y={addClick.y}
          plants={plants}
          plantId={addPlantId}
          width={addWidth}
          height={addHeight}
          shape={addShape}
          date={addDate}
          busy={busy}
          canAdd={canAdd}
          addError={addError}
          onPlantIdChange={setAddPlantId}
          onWidthChange={setAddWidth}
          onHeightChange={setAddHeight}
          onShapeChange={setAddShape}
          onDateChange={setAddDate}
          onAdd={handleAdd}
          onCancel={resetAddForm}
        />
      )}

      <p className="hint">
        {placements.length === 0
          ? 'Click the canvas to add a plant.'
          : 'Click a plant to edit or remove it, or click empty space to add.'}
      </p>
    </section>
  )
}
