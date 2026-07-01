import { useState, useEffect, useRef, type MouseEvent } from 'react'
import { listBeds, createBed, listPlants, type Bed, type Plant } from '../api/garden'
import { listContainers, createContainer, type Container } from '../api/containers'
import { ApiError } from '../api/client'
import { shapesOverlap, type Shape } from '../lib/geometry'

interface Props {
  onLogout: () => void
  onNavigate: (page: 'dashboard' | 'garden' | 'garden-map' | 'settings') => void
}

const SCALE = 2 // pixels per inch
const MIN_CANVAS_INCHES = 240 // 20 feet
const MARGIN_INCHES = 24

const BED_COLOR = '#a1887f'
const CONTAINER_COLOR = '#d98c56'

export default function GardenMapPage({ onLogout, onNavigate }: Props) {
  const [beds, setBeds] = useState<Bed[]>([])
  const [containers, setContainers] = useState<Container[]>([])
  const [plants, setPlants] = useState<Plant[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)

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
    if (creating) return
    const svg = svgRef.current
    if (!svg) return
    const rect = svg.getBoundingClientRect()
    const scaleX = svgWidth / rect.width
    const scaleY = svgHeight / rect.height
    const px = (e.clientX - rect.left) * scaleX
    const py = (e.clientY - rect.top) * scaleY
    setAddType(null)
    setAddClick({ x: px / SCALE, y: py / SCALE })
  }

  const bedWNum = Number(bedWidth)
  const bedHNum = Number(bedHeight)
  const bedDimsValid = bedWNum > 0 && bedHNum > 0

  let bedOverlapError: string | null = null
  if (addClick && bedDimsValid) {
    const conflict =
      beds.find(b =>
        shapesOverlap(
          addClick.x, addClick.y, bedWNum, bedHNum, 'rectangle',
          b.x_inches, b.y_inches, b.width_inches, b.height_inches, 'rectangle',
        ),
      ) ??
      containers.find(c =>
        shapesOverlap(
          addClick.x, addClick.y, bedWNum, bedHNum, 'rectangle',
          c.x_inches, c.y_inches, c.width_inches, c.height_inches, c.shape,
        ),
      )
    if (conflict) bedOverlapError = `Would overlap ${conflict.name} on the garden map`
  }
  const canAddBed = !!addClick && !!bedName.trim() && bedDimsValid && !bedOverlapError && !creating

  const containerWNum = Number(containerWidth)
  const containerHNum = Number(containerHeight)
  const containerDimsValid = containerWNum > 0 && containerHNum > 0

  let containerOverlapError: string | null = null
  if (addClick && containerDimsValid) {
    const conflict =
      beds.find(b =>
        shapesOverlap(
          addClick.x, addClick.y, containerWNum, containerHNum, containerShape,
          b.x_inches, b.y_inches, b.width_inches, b.height_inches, 'rectangle',
        ),
      ) ??
      containers.find(c =>
        shapesOverlap(
          addClick.x, addClick.y, containerWNum, containerHNum, containerShape,
          c.x_inches, c.y_inches, c.width_inches, c.height_inches, c.shape,
        ),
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
              style={{ cursor: creating ? 'default' : 'crosshair' }}
            />
            {beds.map(bed => {
              const x = bed.x_inches * SCALE
              const y = bed.y_inches * SCALE
              const w = bed.width_inches * SCALE
              const h = bed.height_inches * SCALE
              return (
                <g key={`bed-${bed.id}`}>
                  <rect x={x} y={y} width={w} height={h} fill={BED_COLOR} fillOpacity={0.85} />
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
              const x = c.x_inches * SCALE
              const y = c.y_inches * SCALE
              const w = c.width_inches * SCALE
              const h = c.height_inches * SCALE
              const cx = x + w / 2
              const cy = y + h / 2
              return (
                <g key={`container-${c.id}`}>
                  {c.shape === 'circle' ? (
                    <circle cx={cx} cy={cy} r={(w + h) / 4} fill={CONTAINER_COLOR} fillOpacity={0.85} />
                  ) : (
                    <rect x={x} y={y} width={w} height={h} fill={CONTAINER_COLOR} fillOpacity={0.85} />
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
          </svg>
        </div>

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

        <p className="hint">Click the map to add a bed or container.</p>
      </main>
    </div>
  )
}
