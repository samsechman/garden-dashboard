import { useState, useEffect, type KeyboardEvent } from 'react'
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
  onNavigate: (page: 'dashboard' | 'garden' | 'garden-map' | 'settings') => void
}

export default function GardenPage({ onLogout, onNavigate }: Props) {
  const [beds, setBeds] = useState<BedWithPlacements[]>([])
  const [plants, setPlants] = useState<Plant[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [addingBed, setAddingBed] = useState(false)
  const [newBedName, setNewBedName] = useState('')
  const [newBedWidth, setNewBedWidth] = useState('')
  const [newBedHeight, setNewBedHeight] = useState('')
  const [creating, setCreating] = useState(false)

  useEffect(() => {
    loadAll()
  }, [])

  async function loadAll() {
    setLoading(true)
    setError(null)
    try {
      const [allBeds, allPlants] = await Promise.all([listBeds(), listPlants()])
      const withPlacements = await Promise.all(
        allBeds.map(async bed => ({
          ...bed,
          placements: await listPlacements(bed.id),
        })),
      )
      setBeds(withPlacements)
      setPlants(allPlants)
    } catch {
      setError('Failed to load garden data. Please refresh the page.')
    } finally {
      setLoading(false)
    }
  }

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
          <button className="btn-ghost" onClick={() => onNavigate('dashboard')}>
            Dashboard
          </button>
          <button className="btn-ghost" onClick={() => onNavigate('garden-map')}>
            Garden Map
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

        <WeatherWidget />

        <div className="garden-header">
          <h1>Garden Layout</h1>
          {!addingBed && (
            <button className="btn-primary" onClick={() => setAddingBed(true)}>
              + Add Bed
            </button>
          )}
        </div>

        {/* ── New bed form ──────────────────────────────────────────── */}
        {addingBed && (
          <section className="card">
            <h2>New Bed</h2>
            <div className="add-bed-form">
              <label className="field">
                <span>Bed name</span>
                <input
                  // eslint-disable-next-line jsx-a11y/no-autofocus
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
      </main>
    </div>
  )
}
