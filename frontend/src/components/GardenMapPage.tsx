import { useState, useEffect, useRef, type MouseEvent } from 'react'
import interact from 'interactjs'
import { listBeds, createBed, updateBed, listPlants, type Bed, type Plant } from '../api/garden'
import {
  listContainers,
  createContainer,
  updateContainer,
  deleteContainer,
  type Container,
} from '../api/containers'
import { ApiError } from '../api/client'
import { shapesOverlap, resizeCorner, type Shape, type ResizeCorner } from '../lib/geometry'

interface Props {
  onLogout: () => void
  onNavigate: (page: 'dashboard' | 'garden' | 'garden-map' | 'settings') => void
}

const SCALE = 2 // pixels per inch
const MIN_CANVAS_INCHES = 240 // 20 feet
const MARGIN_INCHES = 24
const HANDLE_SIZE = 8 // px
const RESIZE_MIN_SIZE = 1 // inches

const BED_COLOR = '#a1887f'
const CONTAINER_COLOR = '#d98c56'

const HANDLE_CURSORS: Record<ResizeCorner, string> = {
  tl: 'nwse-resize',
  tr: 'nesw-resize',
  bl: 'nesw-resize',
  br: 'nwse-resize',
}

type Selection = { type: 'bed' | 'container'; id: number }

// The canvas is unbounded by design, so overlap against every other bed and
// container (never the entity itself) is the only placement constraint.
function findMapConflict(
  x: number,
  y: number,
  width: number,
  height: number,
  shape: Shape,
  allBeds: Bed[],
  allContainers: Container[],
  exclude: Selection | null,
): { name: string } | undefined {
  return (
    allBeds.find(
      b =>
        !(exclude?.type === 'bed' && exclude.id === b.id) &&
        shapesOverlap(
          x, y, width, height, shape,
          b.x_inches, b.y_inches, b.width_inches, b.height_inches, 'rectangle',
        ),
    ) ??
    allContainers.find(
      c =>
        !(exclude?.type === 'container' && exclude.id === c.id) &&
        shapesOverlap(
          x, y, width, height, shape,
          c.x_inches, c.y_inches, c.width_inches, c.height_inches, c.shape,
        ),
    )
  )
}

export default function GardenMapPage({ onLogout, onNavigate }: Props) {
  const [beds, setBeds] = useState<Bed[]>([])
  const [containers, setContainers] = useState<Container[]>([])
  const [plants, setPlants] = useState<Plant[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [busy, setBusy] = useState(false)

  const svgRef = useRef<SVGSVGElement>(null)

  const [addClick, setAddClick] = useState<{ x: number; y: number } | null>(null)
  const [addType, setAddType] = useState<'bed' | 'container' | null>(null)

  const [bedName, setBedName] = useState('')
  const [bedWidth, setBedWidth] = useState('')
  const [bedHeight, setBedHeight] = useState('')

  const [containerName, setContainerName] = useState('')
  const [containerWidth, setContainerWidth] = useState('')
  const [containerHeight, setContainerHeight] = useState('')
  const [containerShape, setContainerShape] = useState<Shape>('rectangle')
  const [containerPlantId, setContainerPlantId] = useState('')
  const [containerPlantedDate, setContainerPlantedDate] = useState('')

  // Selected bed or container, being edited via the panel below the canvas
  const [selected, setSelected] = useState<Selection | null>(null)
  const [editX, setEditX] = useState('')
  const [editY, setEditY] = useState('')
  const [editW, setEditW] = useState('')
  const [editH, setEditH] = useState('')
  const [editName, setEditName] = useState('')
  const [editShape, setEditShape] = useState<Shape>('rectangle')
  const [editPlantId, setEditPlantId] = useState('')
  const [editPlantedDate, setEditPlantedDate] = useState('')

  // Drag-to-move: gesture-scoped refs (avoid stale closures inside interact.js listeners)
  const selectedNodeRef = useRef<SVGGElement | null>(null)
  const dragStartRef = useRef<{ x: number; y: number } | null>(null)
  const dragDeltaRef = useRef({ dx: 0, dy: 0 })
  const dragScaleRef = useRef({ scaleX: 1, scaleY: 1 })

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

  useEffect(() => {
    loadAll()
  }, [])

  async function loadAll() {
    setLoading(true)
    setError(null)
    try {
      const [allBeds, allContainers, allPlants] = await Promise.all([
        listBeds(),
        listContainers(),
        listPlants(),
      ])
      setBeds(allBeds)
      setContainers(allContainers)
      setPlants(allPlants)
    } catch {
      setError('Failed to load garden map data. Please refresh the page.')
    } finally {
      setLoading(false)
    }
  }

  const contentMaxX = Math.max(
    0,
    ...beds.map(b => b.x_inches + b.width_inches),
    ...containers.map(c => c.x_inches + c.width_inches),
  )
  const contentMaxY = Math.max(
    0,
    ...beds.map(b => b.y_inches + b.height_inches),
    ...containers.map(c => c.y_inches + c.height_inches),
  )
  const maxX = Math.max(MIN_CANVAS_INCHES, contentMaxX) + MARGIN_INCHES
  const maxY = Math.max(MIN_CANVAS_INCHES, contentMaxY) + MARGIN_INCHES
  const svgWidth = maxX * SCALE
  const svgHeight = maxY * SCALE

  const selectedBed = selected?.type === 'bed' ? beds.find(b => b.id === selected.id) : undefined
  const selectedContainer =
    selected?.type === 'container' ? containers.find(c => c.id === selected.id) : undefined

  const editXNum = Number(editX)
  const editYNum = Number(editY)
  const editWNum = Number(editW)
  const editHNum = Number(editH)
  const editDimsValid =
    Number.isFinite(editXNum) && Number.isFinite(editYNum) && editWNum > 0 && editHNum > 0

  // Kept in sync on every render (via effect, not during render) so interact.js
  // listeners set up once per selection always read the latest edit values
  // instead of a stale closure from whenever the effect last ran.
  const latestEditRef = useRef<{ x: number; y: number; width: number; height: number; shape: Shape }>({
    x: editXNum,
    y: editYNum,
    width: editWNum,
    height: editHNum,
    shape: 'rectangle',
  })
  const bedsRef = useRef(beds)
  const containersRef = useRef(containers)
  useEffect(() => {
    latestEditRef.current = {
      x: editXNum,
      y: editYNum,
      width: editWNum,
      height: editHNum,
      shape: selected?.type === 'bed' ? 'rectangle' : editShape,
    }
    bedsRef.current = beds
    containersRef.current = containers
  })

  let editError: string | null = null
  if (selected && editDimsValid) {
    const candidateShape: Shape = selected.type === 'bed' ? 'rectangle' : editShape
    const conflict = findMapConflict(
      editXNum, editYNum, editWNum, editHNum, candidateShape, beds, containers, selected,
    )
    if (conflict) editError = `Would overlap ${conflict.name} on the garden map`
  }
  const canSaveEdit =
    !!selected &&
    editDimsValid &&
    !editError &&
    !busy &&
    (selected.type === 'bed' || !!editName.trim())

  function resetAddFlow() {
    setAddClick(null)
    setAddType(null)
    setBedName('')
    setBedWidth('')
    setBedHeight('')
    setContainerName('')
    setContainerWidth('')
    setContainerHeight('')
    setContainerShape('rectangle')
    setContainerPlantId('')
    setContainerPlantedDate('')
  }

  function handleCanvasClick(e: MouseEvent<SVGRectElement>) {
    if (creating || busy) return
    const svg = svgRef.current
    if (!svg) return
    const rect = svg.getBoundingClientRect()
    const scaleX = svgWidth / rect.width
    const scaleY = svgHeight / rect.height
    const px = (e.clientX - rect.left) * scaleX
    const py = (e.clientY - rect.top) * scaleY
    setSelected(null)
    setAddType(null)
    setAddClick({ x: px / SCALE, y: py / SCALE })
  }

  function handleSelectShape(type: 'bed' | 'container', id: number) {
    if (creating || busy) return
    resetAddFlow()
    if (selected && selected.type === type && selected.id === id) {
      setSelected(null)
      return
    }
    if (type === 'bed') {
      const b = beds.find(bed => bed.id === id)
      if (!b) return
      setEditX(String(b.x_inches))
      setEditY(String(b.y_inches))
      setEditW(String(b.width_inches))
      setEditH(String(b.height_inches))
    } else {
      const c = containers.find(container => container.id === id)
      if (!c) return
      setEditX(String(c.x_inches))
      setEditY(String(c.y_inches))
      setEditW(String(c.width_inches))
      setEditH(String(c.height_inches))
      setEditName(c.name)
      setEditShape(c.shape)
      setEditPlantId(c.plant_id != null ? String(c.plant_id) : '')
      setEditPlantedDate(c.planted_date ?? '')
    }
    setSelected({ type, id })
  }

  function computeScale() {
    const svg = svgRef.current
    if (!svg) return { scaleX: 1, scaleY: 1 }
    const rect = svg.getBoundingClientRect()
    return { scaleX: svgWidth / rect.width, scaleY: svgHeight / rect.height }
  }

  // Drag-to-move the selected bed or container. Only stages values into
  // editX/editY — never calls the API. Overlapping moves are hard-blocked:
  // the shape simply stops following the cursor rather than snapping elsewhere.
  useEffect(() => {
    if (!selected) return
    const sel = selected
    const node = selectedNodeRef.current
    if (!node) return

    const interactable = interact(node).draggable({
      listeners: {
        start() {
          dragStartRef.current = { x: latestEditRef.current.x, y: latestEditRef.current.y }
          dragDeltaRef.current = { dx: 0, dy: 0 }
          dragScaleRef.current = computeScale()
        },
        move(event: { dx: number; dy: number }) {
          const start = dragStartRef.current
          if (!start) return
          dragDeltaRef.current.dx += event.dx
          dragDeltaRef.current.dy += event.dy
          const { scaleX, scaleY } = dragScaleRef.current
          const dxInches = (dragDeltaRef.current.dx * scaleX) / SCALE
          const dyInches = (dragDeltaRef.current.dy * scaleY) / SCALE
          const candidateX = start.x + dxInches
          const candidateY = start.y + dyInches
          const { width, height, shape } = latestEditRef.current
          if (!(width > 0) || !(height > 0)) return
          const conflict = findMapConflict(
            candidateX, candidateY, width, height, shape,
            bedsRef.current, containersRef.current, sel,
          )
          if (conflict) return
          setEditX(String(candidateX))
          setEditY(String(candidateY))
        },
      },
    })

    return () => {
      interactable.unset()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected?.type, selected?.id])

  // Drag-to-resize via the four corner handles. Same stage-only, hard-block
  // behavior as drag-to-move, using resizeCorner to compute the candidate box.
  useEffect(() => {
    if (!selected) return
    const sel = selected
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
            const conflict = findMapConflict(
              result.x, result.y, result.width, result.height, latestEditRef.current.shape,
              bedsRef.current, containersRef.current, sel,
            )
            if (conflict) return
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
  }, [selected?.type, selected?.id])

  async function handleSaveEdit() {
    if (!selected || !canSaveEdit) return
    setBusy(true)
    setError(null)
    try {
      if (selected.type === 'bed') {
        const updated = await updateBed(selected.id, {
          x_inches: editXNum,
          y_inches: editYNum,
          width_inches: editWNum,
          height_inches: editHNum,
        })
        setBeds(bs => bs.map(b => (b.id === selected.id ? updated : b)))
      } else {
        const updated = await updateContainer(selected.id, {
          name: editName.trim(),
          x_inches: editXNum,
          y_inches: editYNum,
          width_inches: editWNum,
          height_inches: editHNum,
          shape: editShape,
          plant_id: editPlantId ? Number(editPlantId) : null,
          planted_date: editPlantId && editPlantedDate ? editPlantedDate : null,
        })
        setContainers(cs => cs.map(c => (c.id === selected.id ? updated : c)))
      }
      setSelected(null)
    } catch (e) {
      setError(
        e instanceof ApiError
          ? e.message
          : selected.type === 'bed'
            ? 'Failed to update bed.'
            : 'Failed to update container.',
      )
    } finally {
      setBusy(false)
    }
  }

  async function handleDeleteContainer() {
    if (!selected || selected.type !== 'container' || busy) return
    const c = containers.find(x => x.id === selected.id)
    if (!c) return
    if (!window.confirm(`Delete container "${c.name}"?`)) return
    setBusy(true)
    setError(null)
    try {
      await deleteContainer(selected.id)
      setContainers(cs => cs.filter(x => x.id !== selected.id))
      setSelected(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to remove container.')
    } finally {
      setBusy(false)
    }
  }

  const bedWNum = Number(bedWidth)
  const bedHNum = Number(bedHeight)
  const bedDimsValid = bedWNum > 0 && bedHNum > 0

  let bedOverlapError: string | null = null
  if (addClick && bedDimsValid) {
    const conflict = findMapConflict(
      addClick.x, addClick.y, bedWNum, bedHNum, 'rectangle', beds, containers, null,
    )
    if (conflict) bedOverlapError = `Would overlap ${conflict.name} on the garden map`
  }
  const canAddBed = !!addClick && !!bedName.trim() && bedDimsValid && !bedOverlapError && !creating

  const containerWNum = Number(containerWidth)
  const containerHNum = Number(containerHeight)
  const containerDimsValid = containerWNum > 0 && containerHNum > 0

  let containerOverlapError: string | null = null
  if (addClick && containerDimsValid) {
    const conflict = findMapConflict(
      addClick.x, addClick.y, containerWNum, containerHNum, containerShape, beds, containers, null,
    )
    if (conflict) containerOverlapError = `Would overlap ${conflict.name} on the garden map`
  }
  const canAddContainer =
    !!addClick && !!containerName.trim() && containerDimsValid && !containerOverlapError && !creating

  async function handleAddBed() {
    if (!addClick || !canAddBed) return
    setCreating(true)
    setError(null)
    try {
      const bed = await createBed({
        name: bedName.trim(),
        width_inches: bedWNum,
        height_inches: bedHNum,
        x_inches: addClick.x,
        y_inches: addClick.y,
      })
      setBeds(bs => [...bs, bed])
      resetAddFlow()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to create bed.')
    } finally {
      setCreating(false)
    }
  }

  async function handleAddContainer() {
    if (!addClick || !canAddContainer) return
    setCreating(true)
    setError(null)
    try {
      const container = await createContainer({
        name: containerName.trim(),
        width_inches: containerWNum,
        height_inches: containerHNum,
        shape: containerShape,
        plant_id: containerPlantId ? Number(containerPlantId) : undefined,
        planted_date: containerPlantId && containerPlantedDate ? containerPlantedDate : undefined,
        x_inches: addClick.x,
        y_inches: addClick.y,
      })
      setContainers(cs => [...cs, container])
      resetAddFlow()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to create container.')
    } finally {
      setCreating(false)
    }
  }

  if (loading) {
    return (
      <div className="page">
        <header className="topbar">
          <span className="topbar-title">🌱 Garden Dashboard</span>
        </header>
        <div className="page-center">
          <p>Loading garden map…</p>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="topbar">
        <span className="topbar-title">🌱 Garden Dashboard</span>
        <nav style={{ display: 'flex', gap: '.5rem', alignItems: 'center' }}>
          <button className="btn-ghost" onClick={() => onNavigate('dashboard')}>
            Dashboard
          </button>
          <button className="btn-ghost" onClick={() => onNavigate('garden')}>
            Garden
          </button>
          <button className="btn-ghost" onClick={() => onNavigate('settings')}>
            Settings
          </button>
          <button className="btn-ghost" onClick={onLogout}>
            Sign out
          </button>
        </nav>
      </header>

      <main className="garden-content">
        {error && (
          <p className="msg msg-error" role="alert">
            {error}
          </p>
        )}

        <div className="garden-header">
          <h1>Garden Map</h1>
        </div>

        <div className="bed-canvas-scroll">
          <svg
            ref={svgRef}
            width={svgWidth}
            height={svgHeight}
            viewBox={`0 0 ${svgWidth} ${svgHeight}`}
            className="bed-canvas"
            role="img"
            aria-label="Whole garden map"
          >
            <rect
              x={0}
              y={0}
              width={svgWidth}
              height={svgHeight}
              fill="var(--gray-50)"
              onClick={handleCanvasClick}
              style={{ cursor: creating || busy ? 'default' : 'crosshair' }}
            />
            {beds.map(bed => {
              const isSelected = selected?.type === 'bed' && selected.id === bed.id
              // While selected, render from the live edit state (so drag/resize and
              // the number inputs track in real time); otherwise from server state.
              const useEditValues = isSelected && editDimsValid
              const xInches = useEditValues ? editXNum : bed.x_inches
              const yInches = useEditValues ? editYNum : bed.y_inches
              const widthInches = useEditValues ? editWNum : bed.width_inches
              const heightInches = useEditValues ? editHNum : bed.height_inches
              const x = xInches * SCALE
              const y = yInches * SCALE
              const w = widthInches * SCALE
              const h = heightInches * SCALE
              return (
                <g
                  key={`bed-${bed.id}`}
                  ref={isSelected ? selectedNodeRef : undefined}
                  onClick={e => {
                    e.stopPropagation()
                    handleSelectShape('bed', bed.id)
                  }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={e => {
                    if (e.key === 'Enter') {
                      e.stopPropagation()
                      handleSelectShape('bed', bed.id)
                    }
                  }}
                  aria-label={`Bed ${bed.name}`}
                  style={{
                    cursor: isSelected ? 'move' : 'pointer',
                    touchAction: isSelected ? 'none' : undefined,
                  }}
                >
                  <rect
                    x={x}
                    y={y}
                    width={w}
                    height={h}
                    fill={BED_COLOR}
                    fillOpacity={isSelected ? 1 : 0.85}
                    stroke={isSelected ? 'var(--gray-800)' : 'none'}
                    strokeWidth={2}
                  />
                  <text
                    x={x + w / 2}
                    y={y + h / 2}
                    textAnchor="middle"
                    dominantBaseline="middle"
                    fontSize={10}
                    fill="#fff"
                    pointerEvents="none"
                  >
                    {bed.name}
                  </text>
                </g>
              )
            })}
            {containers.map(c => {
              const isSelected = selected?.type === 'container' && selected.id === c.id
              const useEditValues = isSelected && editDimsValid
              const xInches = useEditValues ? editXNum : c.x_inches
              const yInches = useEditValues ? editYNum : c.y_inches
              const widthInches = useEditValues ? editWNum : c.width_inches
              const heightInches = useEditValues ? editHNum : c.height_inches
              const shapeToRender = useEditValues ? editShape : c.shape
              const x = xInches * SCALE
              const y = yInches * SCALE
              const w = widthInches * SCALE
              const h = heightInches * SCALE
              const cx = x + w / 2
              const cy = y + h / 2
              return (
                <g
                  key={`container-${c.id}`}
                  ref={isSelected ? selectedNodeRef : undefined}
                  onClick={e => {
                    e.stopPropagation()
                    handleSelectShape('container', c.id)
                  }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={e => {
                    if (e.key === 'Enter') {
                      e.stopPropagation()
                      handleSelectShape('container', c.id)
                    }
                  }}
                  aria-label={`Container ${c.name}`}
                  style={{
                    cursor: isSelected ? 'move' : 'pointer',
                    touchAction: isSelected ? 'none' : undefined,
                  }}
                >
                  {shapeToRender === 'circle' ? (
                    <circle
                      cx={cx}
                      cy={cy}
                      r={(w + h) / 4}
                      fill={CONTAINER_COLOR}
                      fillOpacity={isSelected ? 1 : 0.85}
                      stroke={isSelected ? 'var(--gray-800)' : 'none'}
                      strokeWidth={2}
                    />
                  ) : (
                    <rect
                      x={x}
                      y={y}
                      width={w}
                      height={h}
                      fill={CONTAINER_COLOR}
                      fillOpacity={isSelected ? 1 : 0.85}
                      stroke={isSelected ? 'var(--gray-800)' : 'none'}
                      strokeWidth={2}
                    />
                  )}
                  <text
                    x={cx}
                    y={c.plant_name ? cy - 6 : cy}
                    textAnchor="middle"
                    dominantBaseline="middle"
                    fontSize={10}
                    fill="#fff"
                    pointerEvents="none"
                  >
                    {c.name}
                  </text>
                  {c.plant_name && (
                    <text
                      x={cx}
                      y={cy + 8}
                      textAnchor="middle"
                      dominantBaseline="middle"
                      fontSize={8}
                      fill="#fff"
                      pointerEvents="none"
                    >
                      {c.plant_name}
                    </text>
                  )}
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

        {selectedBed && (
          <div className="add-plant-panel">
            <p className="add-plant-panel-title">Edit {selectedBed.name}</p>
            <div className="add-plant-row">
              <label className="field">
                <span>X (inches)</span>
                <input
                  type="number"
                  value={editX}
                  onChange={e => setEditX(e.target.value)}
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
              <button className="btn-primary" onClick={handleSaveEdit} disabled={!canSaveEdit}>
                {busy ? 'Saving…' : 'Save'}
              </button>
              <button
                className="btn-ghost"
                onClick={() => setSelected(null)}
                disabled={busy}
                style={{ color: 'var(--gray-600)' }}
              >
                Cancel
              </button>
            </div>
            {editError && (
              <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
                {editError}
              </p>
            )}
          </div>
        )}

        {selectedContainer && (
          <div className="add-plant-panel">
            <p className="add-plant-panel-title">Edit {selectedContainer.name}</p>
            <div className="add-plant-row">
              <label className="field">
                <span>Name</span>
                <input
                  type="text"
                  value={editName}
                  onChange={e => setEditName(e.target.value)}
                  maxLength={200}
                  disabled={busy}
                />
              </label>
              <label className="field">
                <span>X (inches)</span>
                <input
                  type="number"
                  value={editX}
                  onChange={e => setEditX(e.target.value)}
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
              <label className="field">
                <span>Plant</span>
                <select
                  value={editPlantId}
                  onChange={e => {
                    const v = e.target.value
                    setEditPlantId(v)
                    if (!v) setEditPlantedDate('')
                  }}
                  disabled={busy}
                >
                  <option value="">— none —</option>
                  {plants.map(p => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Planted</span>
                <input
                  type="date"
                  value={editPlantedDate}
                  onChange={e => setEditPlantedDate(e.target.value)}
                  disabled={busy || !editPlantId}
                />
              </label>
              <button className="btn-primary" onClick={handleSaveEdit} disabled={!canSaveEdit}>
                {busy ? 'Saving…' : 'Save'}
              </button>
              <button
                className="btn-ghost"
                onClick={() => setSelected(null)}
                disabled={busy}
                style={{ color: 'var(--gray-600)' }}
              >
                Cancel
              </button>
              <button className="btn-danger-ghost" onClick={handleDeleteContainer} disabled={busy}>
                Delete container
              </button>
            </div>
            {editError && (
              <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
                {editError}
              </p>
            )}
          </div>
        )}

        {addClick && (
          <div className="add-plant-panel">
            <p className="add-plant-panel-title">
              At {addClick.x.toFixed(1)}&quot;, {addClick.y.toFixed(1)}&quot;
            </p>

            {addType === null && (
              <div className="add-plant-row">
                <button className="btn-primary" onClick={() => setAddType('bed')}>
                  Add Bed here
                </button>
                <button className="btn-primary" onClick={() => setAddType('container')}>
                  Add Container here
                </button>
                <button
                  className="btn-ghost"
                  onClick={resetAddFlow}
                  style={{ color: 'var(--gray-600)' }}
                >
                  Cancel
                </button>
              </div>
            )}

            {addType === 'bed' && (
              <>
                <div className="add-plant-row">
                  <label className="field">
                    <span>Name</span>
                    <input
                      // eslint-disable-next-line jsx-a11y/no-autofocus
                      autoFocus
                      type="text"
                      value={bedName}
                      onChange={e => setBedName(e.target.value)}
                      maxLength={200}
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Width (inches)</span>
                    <input
                      type="number"
                      value={bedWidth}
                      onChange={e => setBedWidth(e.target.value)}
                      min={0.01}
                      step="any"
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Height (inches)</span>
                    <input
                      type="number"
                      value={bedHeight}
                      onChange={e => setBedHeight(e.target.value)}
                      min={0.01}
                      step="any"
                      disabled={creating}
                    />
                  </label>
                  <button className="btn-primary" onClick={handleAddBed} disabled={!canAddBed}>
                    {creating ? 'Adding…' : 'Add Bed'}
                  </button>
                  <button
                    className="btn-ghost"
                    onClick={resetAddFlow}
                    disabled={creating}
                    style={{ color: 'var(--gray-600)' }}
                  >
                    Cancel
                  </button>
                </div>
                {bedOverlapError && (
                  <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
                    {bedOverlapError}
                  </p>
                )}
              </>
            )}

            {addType === 'container' && (
              <>
                <div className="add-plant-row">
                  <label className="field">
                    <span>Name</span>
                    <input
                      // eslint-disable-next-line jsx-a11y/no-autofocus
                      autoFocus
                      type="text"
                      value={containerName}
                      onChange={e => setContainerName(e.target.value)}
                      maxLength={200}
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Width (inches)</span>
                    <input
                      type="number"
                      value={containerWidth}
                      onChange={e => setContainerWidth(e.target.value)}
                      min={0.01}
                      step="any"
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Height (inches)</span>
                    <input
                      type="number"
                      value={containerHeight}
                      onChange={e => setContainerHeight(e.target.value)}
                      min={0.01}
                      step="any"
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Shape</span>
                    <select
                      value={containerShape}
                      onChange={e => setContainerShape(e.target.value as Shape)}
                      disabled={creating}
                    >
                      <option value="rectangle">Rectangle</option>
                      <option value="circle">Circle</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>Plant (optional)</span>
                    <select
                      value={containerPlantId}
                      onChange={e => {
                        const v = e.target.value
                        setContainerPlantId(v)
                        if (!v) setContainerPlantedDate('')
                      }}
                      disabled={creating}
                    >
                      <option value="">— none —</option>
                      {plants.map(p => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Planted</span>
                    <input
                      type="date"
                      value={containerPlantedDate}
                      onChange={e => setContainerPlantedDate(e.target.value)}
                      disabled={creating || !containerPlantId}
                    />
                  </label>
                  <button className="btn-primary" onClick={handleAddContainer} disabled={!canAddContainer}>
                    {creating ? 'Adding…' : 'Add Container'}
                  </button>
                  <button
                    className="btn-ghost"
                    onClick={resetAddFlow}
                    disabled={creating}
                    style={{ color: 'var(--gray-600)' }}
                  >
                    Cancel
                  </button>
                </div>
                {containerOverlapError && (
                  <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
                    {containerOverlapError}
                  </p>
                )}
              </>
            )}
          </div>
        )}

        <p className="hint">
          {beds.length === 0 && containers.length === 0
            ? 'Click the map to add a bed or container.'
            : 'Click a bed or container to move, resize, or edit it, or click empty space to add.'}
        </p>
      </main>
    </div>
  )
}
