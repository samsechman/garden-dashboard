import { useState, useEffect, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  listBeds,
  createBed,
  listPlacements,
  listPlants,
  type BedWithPlacements,
  type Plant,
} from '../api/garden'
import { ApiError } from '../api/client'
import BedCard from './BedCard'
import WeatherWidget from './WeatherWidget'

interface Props {
  onLogout: () => void
}

export default function GardenPage({ onLogout }: Props) {
  const navigate = useNavigate()
  const [beds, setBeds] = useState<BedWithPlacements[]>([])
  const [plants, setPlants] = useState<Plant[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  // Set only by the initial load's failure (action errors use `error` alone):
  // the page then shows just the error, with no empty garden to add to.
  const [loadFailed, setLoadFailed] = useState(false)

  const [addingBed, setAddingBed] = useState(false)
  const [newBedName, setNewBedName] = useState('')
  const [newBedWidth, setNewBedWidth] = useState('')
  const [newBedHeight, setNewBedHeight] = useState('')
  const [creating, setCreating] = useState(false)

  useEffect(() => {
    Promise.all([listBeds(), listPlants()])
      .then(([allBeds, allPlants]) =>
        Promise.all(
          allBeds.map(async bed => ({
            ...bed,
            placements: await listPlacements(bed.id),
          })),
        ).then(withPlacements => {
          setBeds(withPlacements)
          setPlants(allPlants)
        }),
      )
      .catch(() => {
        setError('Failed to load garden data. Please refresh the page.')
        setLoadFailed(true)
      })
      .finally(() => {
        setLoading(false)
      })
  }, [])

  function isValidPositiveNumber(value: string): boolean {
    const n = Number(value)
    return value.trim() !== '' && Number.isFinite(n) && n > 0
  }

  async function handleAddBed() {
    const name = newBedName.trim()
    if (!name || !isValidPositiveNumber(newBedWidth) || !isValidPositiveNumber(newBedHeight)) return
    setCreating(true)
    setError(null)
    try {
      const bed = await createBed({
        name,
        width_inches: Number(newBedWidth),
        height_inches: Number(newBedHeight),
      })
      setBeds(bs => [...bs, { ...bed, placements: [] }])
      setNewBedName('')
      setNewBedWidth('')
      setNewBedHeight('')
      setAddingBed(false)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to create bed.')
    } finally {
      setCreating(false)
    }
  }

  function handleAddBedKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') handleAddBed()
    if (e.key === 'Escape') {
      setAddingBed(false)
      setNewBedName('')
      setNewBedWidth('')
      setNewBedHeight('')
    }
  }

  function handleDeleteBed(bedId: number) {
    setBeds(bs => bs.filter(b => b.id !== bedId))
  }

  function handleRenameBed(bedId: number, name: string) {
    setBeds(bs => bs.map(b => (b.id === bedId ? { ...b, name } : b)))
  }

  if (loading) {
    return (
      <div className="page">
        <header className="topbar">
          <span className="topbar-title">🌱 Garden Dashboard</span>
        </header>
        <div className="page-center">
          <p>Loading garden…</p>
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
          <button className="btn-ghost" onClick={() => navigate('/garden-map')}>
            Garden Map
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

        {!loadFailed && <WeatherWidget />}

        <div className="garden-header">
          <h1>Garden Layout</h1>
          {!addingBed && !loadFailed && (
            <button className="btn-primary" onClick={() => setAddingBed(true)}>
              + Add Bed
            </button>
          )}
        </div>

        {!loadFailed && (
          <>
            {/* ── New bed form ──────────────────────────────────────────── */}
            {addingBed && (
              <section className="card">
                <h2>New Bed</h2>
                <div className="add-bed-form">
                  <label className="field">
                    <span>Bed name</span>
                    <input
                      autoFocus
                      type="text"
                      value={newBedName}
                      onChange={e => setNewBedName(e.target.value)}
                      onKeyDown={handleAddBedKey}
                      placeholder="e.g. Raised Bed 1"
                      maxLength={200}
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Width (inches)</span>
                    <input
                      type="number"
                      value={newBedWidth}
                      onChange={e => setNewBedWidth(e.target.value)}
                      onKeyDown={handleAddBedKey}
                      min={0.01}
                      step="any"
                      placeholder="e.g. 48"
                      disabled={creating}
                    />
                  </label>
                  <label className="field">
                    <span>Height (inches)</span>
                    <input
                      type="number"
                      value={newBedHeight}
                      onChange={e => setNewBedHeight(e.target.value)}
                      onKeyDown={handleAddBedKey}
                      min={0.01}
                      step="any"
                      placeholder="e.g. 96"
                      disabled={creating}
                    />
                  </label>
                  <button
                    className="btn-primary"
                    onClick={handleAddBed}
                    disabled={
                      creating ||
                      !newBedName.trim() ||
                      !isValidPositiveNumber(newBedWidth) ||
                      !isValidPositiveNumber(newBedHeight)
                    }
                  >
                    {creating ? 'Adding…' : 'Add Bed'}
                  </button>
                  <button
                    className="btn-ghost"
                    onClick={() => {
                      setAddingBed(false)
                      setNewBedName('')
                      setNewBedWidth('')
                      setNewBedHeight('')
                    }}
                    disabled={creating}
                    style={{ color: 'var(--gray-600)' }}
                  >
                    Cancel
                  </button>
                </div>
              </section>
            )}

            {/* ── Bed list or empty state ───────────────────────────────── */}
            {beds.length === 0 && !addingBed ? (
              <div className="garden-empty">
                <p>No beds yet — add one to start planning your garden.</p>
                <button className="btn-primary" onClick={() => setAddingBed(true)}>
                  + Add Bed
                </button>
              </div>
            ) : (
              beds.map(bed => (
                <BedCard
                  key={bed.id}
                  bed={bed}
                  plants={plants}
                  onDelete={() => handleDeleteBed(bed.id)}
                  onRename={name => handleRenameBed(bed.id, name)}
                />
              ))
            )}
          </>
        )}
      </main>
    </div>
  )
}
