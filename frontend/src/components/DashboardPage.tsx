import { useState, useEffect } from 'react'
import {
  getDashboard,
  type DashboardData,
  type BedSummary,
  type BedRecommendations,
  type Recommendation,
  type MoistureSummary,
} from '../api/dashboard'
import { submitReading } from '../api/moisture'
import { ApiError } from '../api/client'
import WeatherWidget from './WeatherWidget'
import RainfallLogForm from './RainfallLogForm'

interface Props {
  onLogout: () => void
  onNavigate: (page: 'dashboard' | 'garden' | 'garden-map' | 'settings') => void
}

// ── Helpers ───────────────────────────────────────────────────────────────────

type MoistureLevel = 'dry' | 'low' | 'good' | 'wet'

function moistureLevel(pct: number): MoistureLevel {
  if (pct < 25) return 'dry'
  if (pct < 50) return 'low'
  if (pct < 75) return 'good'
  return 'wet'
}

const LEVEL_LABELS: Record<MoistureLevel, string> = {
  dry: 'Dry',
  low: 'Low',
  good: 'Good',
  wet: 'Wet',
}

function fmtRelative(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

function fmtDate(iso: string): string {
  return new Date(iso + 'T00:00:00').toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
  })
}

const REC_KIND_ICONS: Record<string, string> = {
  water: '💧',
  no_water_rain: '🌧',
  cover_frost: '❄️',
  heat_stress: '🔥',
  fertilize: '🌱',
  zone_warning: '⚠️',
}

// ── Recommendation panel ──────────────────────────────────────────────────────

interface FlatRec {
  bed_name: string
  plant_name: string
  rec: Recommendation
}

function flattenRecs(bedRecs: BedRecommendations[]): FlatRec[] {
  const out: FlatRec[] = []
  for (const bed of bedRecs) {
    for (const p of bed.placements) {
      for (const rec of p.recommendations) {
        out.push({ bed_name: bed.bed_name, plant_name: p.plant_name, rec })
      }
    }
  }
  return out
}

function RecItem({ item }: { item: FlatRec }) {
  return (
    <div className={`dash-rec-item dash-rec-${item.rec.priority}`}>
      <span className="dash-rec-icon" aria-hidden>{REC_KIND_ICONS[item.rec.kind] ?? '•'}</span>
      <div className="dash-rec-body">
        <span className="dash-rec-message">{item.rec.message}</span>
        <span className="dash-rec-context">{item.bed_name} · {item.plant_name}</span>
      </div>
    </div>
  )
}

function RecommendationsPanel({ bedRecs }: { bedRecs: BedRecommendations[] }) {
  const all = flattenRecs(bedRecs)
  if (all.length === 0) {
    return (
      <section className="card dash-section">
        <h2>Recommendations</h2>
        <p className="hint">Nothing to flag — garden looks good.</p>
      </section>
    )
  }

  const high   = all.filter(i => i.rec.priority === 'high')
  const medium = all.filter(i => i.rec.priority === 'medium')
  const low    = all.filter(i => i.rec.priority === 'low')

  return (
    <section className="card dash-section">
      <h2>Recommendations <span className="dash-rec-count">{all.length}</span></h2>
      {high.length > 0 && (
        <div className="dash-rec-group">
          <span className="dash-rec-group-label dash-rec-group-high">Action needed</span>
          {high.map((item, i) => <RecItem key={i} item={item} />)}
        </div>
      )}
      {medium.length > 0 && (
        <div className="dash-rec-group">
          <span className="dash-rec-group-label dash-rec-group-medium">Upcoming</span>
          {medium.map((item, i) => <RecItem key={i} item={item} />)}
        </div>
      )}
      {low.length > 0 && (
        <div className="dash-rec-group">
          <span className="dash-rec-group-label dash-rec-group-low">Notes</span>
          {low.map((item, i) => <RecItem key={i} item={item} />)}
        </div>
      )}
    </section>
  )
}

// ── Inline moisture log ───────────────────────────────────────────────────────

interface MoistureCellProps {
  bedId: number
  initial: MoistureSummary | null
}

function MoistureCell({ bedId, initial }: MoistureCellProps) {
  const [current, setCurrent] = useState<MoistureSummary | null>(initial)
  const [logging, setLogging] = useState(false)
  const [sliderVal, setSliderVal] = useState(50)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit() {
    setBusy(true)
    setError(null)
    try {
      const reading = await submitReading(bedId, sliderVal)
      setCurrent({
        moisture_pct: reading.moisture_pct,
        source: reading.source,
        read_at: reading.read_at,
      })
      setLogging(false)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to save reading.')
    } finally {
      setBusy(false)
    }
  }

  const level = current ? moistureLevel(current.moisture_pct) : null

  return (
    <div className="dash-moisture">
      <div className="dash-moisture-row">
        {current ? (
          <>
            <span className={`moisture-badge moisture-${level}`}>
              {Math.round(current.moisture_pct)}% — {LEVEL_LABELS[level!]}
            </span>
            <span className="moisture-age">{fmtRelative(current.read_at)}</span>
          </>
        ) : (
          <span className="moisture-none">No moisture reading</span>
        )}
        <button
          type="button"
          className="btn-ghost moisture-log-btn"
          onClick={() => { setLogging(l => !l); setError(null) }}
          disabled={busy}
        >
          {logging ? 'Cancel' : 'Log'}
        </button>
      </div>
      {logging && (
        <div className="moisture-form">
          <div className="moisture-slider-row">
            <input
              type="range"
              min={0}
              max={100}
              step={1}
              value={sliderVal}
              onChange={e => setSliderVal(Number(e.target.value))}
              disabled={busy}
              className="moisture-slider"
              aria-label="Moisture percentage"
            />
            <span className={`moisture-badge moisture-${moistureLevel(sliderVal)}`}>
              {sliderVal}%
            </span>
          </div>
          {error && (
            <p className="msg msg-error" role="alert" style={{ fontSize: '.85rem', padding: '.4rem .75rem' }}>
              {error}
            </p>
          )}
          <button
            type="button"
            className="btn-primary"
            onClick={handleSubmit}
            disabled={busy}
            style={{ alignSelf: 'flex-start' }}
          >
            {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      )}
    </div>
  )
}

// ── Bed summary card ──────────────────────────────────────────────────────────

function BedSummaryCard({ bed, onRainfallLogged }: { bed: BedSummary; onRainfallLogged: () => void }) {
  return (
    <div className="card dash-bed-card">
      <div className="dash-bed-header">
        <h3 className="dash-bed-name">{bed.name}</h3>
        <span className="dash-bed-count">{bed.placements.length} plant{bed.placements.length !== 1 ? 's' : ''}</span>
      </div>

      <MoistureCell bedId={bed.id} initial={bed.moisture} />
      <RainfallLogForm bedId={bed.id} onLogged={onRainfallLogged} />

      {bed.placements.length > 0 ? (
        <ul className="dash-plant-list">
          {bed.placements.map(p => (
            <li key={p.id} className="dash-plant-item">
              <span className="dash-plant-name">{p.plant_name}</span>
              <span className="dash-plant-date">planted {fmtDate(p.planted_date)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="hint">No plants yet.</p>
      )}
    </div>
  )
}

// ── Main DashboardPage ────────────────────────────────────────────────────────

export default function DashboardPage({ onLogout, onNavigate }: Props) {
  const [data, setData] = useState<DashboardData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    getDashboard()
      .then(setData)
      .catch(() => setError('Failed to load dashboard. Please refresh.'))
      .finally(() => setLoading(false))
  }, [])

  // Re-fetches the whole dashboard so recommendations reflect newly logged
  // rainfall (e.g. a "water" rec turning into "no_water_rain").
  async function refreshDashboard() {
    try {
      setData(await getDashboard())
    } catch {
      // Leave existing data in place; the user's log action already succeeded.
    }
  }

  if (loading) {
    return (
      <div className="page">
        <header className="topbar">
          <span className="topbar-title">🌱 Garden Dashboard</span>
        </header>
        <div className="page-center">
          <p>Loading dashboard…</p>
        </div>
      </div>
    )
  }

  return (
    <div className="page">
      <header className="topbar">
        <span className="topbar-title">🌱 Garden Dashboard</span>
        <nav style={{ display: 'flex', gap: '.5rem', alignItems: 'center' }}>
          <button className="btn-ghost" onClick={() => onNavigate('garden')}>
            Garden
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

      <main className="dash-content">
        {error && (
          <p className="msg msg-error" role="alert">{error}</p>
        )}

        <WeatherWidget />

        {data && (
          <>
            <RecommendationsPanel bedRecs={data.recommendations} />

            <section className="dash-section">
              <div className="dash-beds-header">
                <h2>Beds</h2>
                <button className="btn-ghost" onClick={() => onNavigate('garden')} style={{ fontSize: '.875rem' }}>
                  Edit layout →
                </button>
              </div>

              {data.beds.length === 0 ? (
                <div className="garden-empty">
                  <p>No beds yet — go to the Garden page to add your first bed.</p>
                  <button className="btn-primary" onClick={() => onNavigate('garden')}>
                    Open Garden
                  </button>
                </div>
              ) : (
                <div className="dash-beds-grid">
                  {data.beds.map(bed => (
                    <BedSummaryCard key={bed.id} bed={bed} onRainfallLogged={refreshDashboard} />
                  ))}
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  )
}
