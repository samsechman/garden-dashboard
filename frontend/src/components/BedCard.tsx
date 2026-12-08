import { useState, useReducer, useRef, type KeyboardEvent, type MouseEvent } from 'react'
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
import { useMoveGesture } from '../hooks/useMoveGesture'
import { todayISO } from '../lib/dates'
import { editReducer, parseEditBox } from '../lib/editBox'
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

/** The box a plant drag starts from: the staged edit box or the saved placement. */
type DragStart = { x: number; y: number; width: number; height: number; shape: Shape }

export default function BedCard({ bed, plants, onDelete, onRename }: Props) {
  const [placements, setPlacements] = useState<Placement[]>(bed.placements)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const svgRef = useRef<SVGSVGElement>(null)

  // Selected placement (target = placement id) and its staged edit box, edited
  // via the panel below the canvas
  const [edit, dispatch] = useReducer(editReducer<number>, null)
  const selectedId = edit ? edit.target : null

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
  // Set for 100 ms after a real drag so the click the browser fires next is swallowed.
  const justDraggedRef = useRef(false)
  // Live position while a drag is in flight (and while the drop is being saved)
  const [liveDrag, setLiveDrag] = useState<{ id: number; x: number; y: number; valid: boolean } | null>(null)

  const selected = selectedId != null ? placements.find(p => p.id === selectedId) : undefined

  const svgWidth = bed.width_inches * SCALE
  const svgHeight = bed.height_inches * SCALE

  // null when nothing is selected or the staged fields are not a valid box
  const editBox = edit ? parseEditBox(edit.fields) : null

  let editError: string | null = null
  if (selected && editBox) {
    if (!fitsWithinBounds(editBox.x, editBox.y, editBox.width, editBox.height, bed.width_inches, bed.height_inches)) {
      editError = 'Would go outside the bed'
    } else if (
      placements.some(
        p =>
          p.id !== selectedId &&
          shapesOverlap(
            editBox.x, editBox.y, editBox.width, editBox.height, editBox.shape,
            p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
          ),
      )
    ) {
      editError = 'Would overlap another plant'
    }
  }
  const canSaveEdit = !!selected && editBox !== null && !editError && !busy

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
      dispatch({ type: 'clear' })
      return
    }
    const p = placements.find(pl => pl.id === id)
    if (!p) return
    dispatch({
      type: 'select',
      target: id,
      box: { x: p.x_inches, y: p.y_inches, width: p.width_inches, height: p.height_inches, shape: p.shape },
    })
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
    dispatch({ type: 'clear' })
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
      dispatch({ type: 'applyBoxIfTarget', target: id, box: { x: updated.x_inches, y: updated.y_inches } })
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to move plant.')
    } finally {
      setLiveDrag(null)
      setBusy(false)
    }
  }

  // A drop spot is valid if the dragged box stays inside the bed and clear of
  // every other plant (judged with the shape the drag started with).
  function isValidDrop(id: number, pos: { x: number; y: number }, start: DragStart) {
    return (
      fitsWithinBounds(pos.x, pos.y, start.width, start.height, bed.width_inches, bed.height_inches) &&
      !placements.some(
        other =>
          other.id !== id &&
          shapesOverlap(
            pos.x, pos.y, start.width, start.height, start.shape,
            other.x_inches, other.y_inches, other.width_inches, other.height_inches, other.shape,
          ),
      )
    )
  }

  const { registerNode } = useMoveGesture<number, DragStart>({
    keys: placements.map(p => p.id),
    pxPerInch: SCALE,
    getScale: computeScale,
    snap: v => Math.round(v * 100) / 100,
    getStart: id => {
      if (busy) return null
      const cur = placements.find(pl => pl.id === id)
      if (!cur) return null
      // editBox is non-null only when the staged fields parse as a valid box
      return selectedId === id && editBox
        ? { x: editBox.x, y: editBox.y, width: editBox.width, height: editBox.height, shape: editBox.shape }
        : { x: cur.x_inches, y: cur.y_inches, width: cur.width_inches, height: cur.height_inches, shape: cur.shape }
    },
    onMove: (id, pos, start) => {
      setLiveDrag({ id, x: pos.x, y: pos.y, valid: isValidDrop(id, pos, start) })
    },
    onEnd: (id, { pos, movedPx, start }) => {
      const moved = movedPx > 3
      if (moved) {
        // Swallow the click the browser fires right after a drag
        justDraggedRef.current = true
        setTimeout(() => {
          justDraggedRef.current = false
        }, 100)
      }
      if (!moved || !pos) {
        setLiveDrag(null)
        return
      }
      if (!isValidDrop(id, pos, start)) {
        setLiveDrag(null)
        setError("Can't drop there — it would overlap another plant or leave the bed.")
        return
      }
      void persistMove(id, pos.x, pos.y)
    },
  })


  // Drag-to-resize via the four corner handles. Same stage-only, hard-block
  // behavior as drag-to-move, using resizeCorner to compute the candidate box.
  const { handleRefs } = useResizeGesture({
    activeKey: selectedId != null && editBox ? selectedId : null,
    pxPerInch: SCALE,
    minSize: RESIZE_MIN_SIZE,
    getScale: computeScale,
    // getStartBox and isAllowed only run while the handles exist, i.e. while
    // editBox is non-null; the null branches are unreachable fallbacks.
    getStartBox: () =>
      editBox
        ? { x: editBox.x, y: editBox.y, width: editBox.width, height: editBox.height }
        : { x: 0, y: 0, width: 0, height: 0 },
    isAllowed: box => {
      if (!editBox) return false
      if (!fitsWithinBounds(box.x, box.y, box.width, box.height, bed.width_inches, bed.height_inches)) {
        return false
      }
      const overlaps = placements.some(
        p =>
          p.id !== selectedId &&
          shapesOverlap(
            box.x, box.y, box.width, box.height, editBox.shape,
            p.x_inches, p.y_inches, p.width_inches, p.height_inches, p.shape,
          ),
      )
      return !overlaps
    },
    onResize: box => {
      dispatch({ type: 'applyBox', box: { x: box.x, y: box.y, width: box.width, height: box.height } })
    },
  })

  async function handleSaveEdit() {
    // canSaveEdit implies editBox is non-null; the extra check narrows the type.
    if (selectedId == null || !canSaveEdit || !editBox) return
    setBusy(true)
    setError(null)
    try {
      const updated = await updatePlacement(bed.id, selectedId, {
        x_inches: editBox.x,
        y_inches: editBox.y,
        width_inches: editBox.width,
        height_inches: editBox.height,
        shape: editBox.shape,
      })
      setPlacements(ps => ps.map(p => (p.id === selectedId ? updated : p)))
      dispatch({ type: 'clear' })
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
      if (selectedId === placementId) dispatch({ type: 'clear' })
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

  function handlePlacementClick(id: number) {
    if (justDraggedRef.current) return
    handleSelectPlacement(id)
  }

  return (
    <section className="card bed-card">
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
          editBox={selected ? editBox : null}
          handleRefs={handleRefs}
          registerNode={registerNode}
          onPlacementClick={handlePlacementClick}
          onPlacementSelect={handleSelectPlacement}
        />
      </div>

      {/* ── Moisture widget ────────────────────────────────────────── */}
      <MoistureWidget bedId={bed.id} bedName={bed.name} />

      {/* ── Edit-placement panel ───────────────────────────────────── */}
      {selected && (
        <PlacementEditPanel
          plantName={selected.plant_name}
          editX={edit ? edit.fields.x : ''}
          editY={edit ? edit.fields.y : ''}
          editW={edit ? edit.fields.width : ''}
          editH={edit ? edit.fields.height : ''}
          editShape={edit ? edit.fields.shape : 'rectangle'}
          busy={busy}
          canSave={canSaveEdit}
          editError={editError}
          onXChange={value => dispatch({ type: 'setField', field: 'x', value })}
          onYChange={value => dispatch({ type: 'setField', field: 'y', value })}
          onWChange={value => dispatch({ type: 'setField', field: 'width', value })}
          onHChange={value => dispatch({ type: 'setField', field: 'height', value })}
          onShapeChange={shape => dispatch({ type: 'setShape', shape })}
          onSave={handleSaveEdit}
          onCancel={() => dispatch({ type: 'clear' })}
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

      <p className="hint">
        {placements.length === 0
          ? 'Click the canvas to add a plant.'
          : 'Click a plant to edit or remove it, or click empty space to add.'}
      </p>
    </section>
  )
}
