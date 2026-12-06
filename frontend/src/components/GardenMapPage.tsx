import { useState, useEffect, useRef, type MouseEvent } from 'react'
import { useNavigate } from 'react-router-dom'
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
import { shapesOverlap, type Shape } from '../lib/geometry'
import { RESIZE_MIN_SIZE, svgScale } from '../lib/resize'
import { useResizeGesture } from '../hooks/useResizeGesture'
import MapCanvas from './map/MapCanvas'
import BedEditPanel from './map/BedEditPanel'
import ContainerEditPanel from './map/ContainerEditPanel'
import AddFlowPanel from './map/AddFlowPanel'
import AddBedForm from './map/AddBedForm'
import AddContainerForm from './map/AddContainerForm'

interface Props {
  onLogout: () => void
}

const SCALE = 2 // pixels per inch
const MIN_CANVAS_INCHES = 240 // 20 feet
const MARGIN_INCHES = 24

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

export default function GardenMapPage({ onLogout }: Props) {
  const navigate = useNavigate()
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

  useEffect(() => {
    Promise.all([listBeds(), listContainers(), listPlants()])
      .then(([allBeds, allContainers, allPlants]) => {
        setBeds(allBeds)
        setContainers(allContainers)
        setPlants(allPlants)
      })
      .catch(() => {
        setError('Failed to load garden map data. Please refresh the page.')
      })
      .finally(() => {
        setLoading(false)
      })
  }, [])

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
    return svgScale(svgWidth, svgHeight, rect)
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
  const { handleRefs } = useResizeGesture({
    activeKey: selected && editDimsValid ? `${selected.type}:${selected.id}` : null,
    pxPerInch: SCALE,
    minSize: RESIZE_MIN_SIZE,
    getScale: computeScale,
    getStartBox: () => ({ x: editXNum, y: editYNum, width: editWNum, height: editHNum }),
    isAllowed: box =>
      !findMapConflict(
        box.x, box.y, box.width, box.height, selected?.type === 'bed' ? 'rectangle' : editShape,
        beds, containers, selected,
      ),
    onResize: box => {
      setEditX(String(box.x))
      setEditY(String(box.y))
      setEditW(String(box.width))
      setEditH(String(box.height))
    },
  })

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
          <button className="btn-ghost" onClick={() => navigate('/')}>
            Dashboard
          </button>
          <button className="btn-ghost" onClick={() => navigate('/garden')}>
            Garden
          </button>
          <button className="btn-ghost" onClick={() => navigate('/settings')}>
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
          <MapCanvas
            svgRef={svgRef}
            svgWidth={svgWidth}
            svgHeight={svgHeight}
            pxPerInch={SCALE}
            creating={creating}
            busy={busy}
            onCanvasClick={handleCanvasClick}
            beds={beds}
            containers={containers}
            selected={selected}
            editXNum={editXNum}
            editYNum={editYNum}
            editWNum={editWNum}
            editHNum={editHNum}
            editShape={editShape}
            editDimsValid={editDimsValid}
            showHandles={!!selected && editDimsValid}
            selectedNodeRef={selectedNodeRef}
            handleRefs={handleRefs}
            onSelectShape={handleSelectShape}
          />
        </div>

        {selectedBed && (
          <BedEditPanel
            name={selectedBed.name}
            editX={editX}
            editY={editY}
            editW={editW}
            editH={editH}
            busy={busy}
            canSave={canSaveEdit}
            editError={editError}
            onXChange={setEditX}
            onYChange={setEditY}
            onWChange={setEditW}
            onHChange={setEditH}
            onSave={handleSaveEdit}
            onCancel={() => setSelected(null)}
          />
        )}

        {selectedContainer && (
          <ContainerEditPanel
            title={selectedContainer.name}
            plants={plants}
            editName={editName}
            editX={editX}
            editY={editY}
            editW={editW}
            editH={editH}
            editShape={editShape}
            editPlantId={editPlantId}
            editPlantedDate={editPlantedDate}
            busy={busy}
            canSave={canSaveEdit}
            editError={editError}
            onNameChange={setEditName}
            onXChange={setEditX}
            onYChange={setEditY}
            onWChange={setEditW}
            onHChange={setEditH}
            onShapeChange={setEditShape}
            onPlantIdChange={v => {
              setEditPlantId(v)
              if (!v) setEditPlantedDate('')
            }}
            onPlantedDateChange={setEditPlantedDate}
            onSave={handleSaveEdit}
            onCancel={() => setSelected(null)}
            onDelete={handleDeleteContainer}
          />
        )}

        {addClick && (
          <AddFlowPanel
            x={addClick.x}
            y={addClick.y}
            showChooser={addType === null}
            onChooseBed={() => setAddType('bed')}
            onChooseContainer={() => setAddType('container')}
            onCancel={resetAddFlow}
          >
            {addType === 'bed' && (
              <AddBedForm
                name={bedName}
                width={bedWidth}
                height={bedHeight}
                busy={creating}
                canAdd={canAddBed}
                overlapError={bedOverlapError}
                onNameChange={setBedName}
                onWidthChange={setBedWidth}
                onHeightChange={setBedHeight}
                onAdd={handleAddBed}
                onCancel={resetAddFlow}
              />
            )}

            {addType === 'container' && (
              <AddContainerForm
                plants={plants}
                name={containerName}
                width={containerWidth}
                height={containerHeight}
                shape={containerShape}
                plantId={containerPlantId}
                plantedDate={containerPlantedDate}
                busy={creating}
                canAdd={canAddContainer}
                overlapError={containerOverlapError}
                onNameChange={setContainerName}
                onWidthChange={setContainerWidth}
                onHeightChange={setContainerHeight}
                onShapeChange={setContainerShape}
                onPlantIdChange={v => {
                  setContainerPlantId(v)
                  if (!v) setContainerPlantedDate('')
                }}
                onPlantedDateChange={setContainerPlantedDate}
                onAdd={handleAddContainer}
                onCancel={resetAddFlow}
              />
            )}
          </AddFlowPanel>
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
