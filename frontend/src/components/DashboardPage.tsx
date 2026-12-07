import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  getDashboard,
  type BedSummary,
  type BedRecommendations,
  type Recommendation,
  type MoistureSummary,
} from '../api/dashboard'
import { submitReading } from '../api/moisture'
import { ApiError } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import WeatherWidget from './WeatherWidget'
import RainfallLogForm from './RainfallLogForm'
import { fmtMonthDay, fmtRelative } from '../lib/dates'
import { moistureLevel, LEVEL_LABELS } from '../lib/moisture'

interface Props {
  onLogout: () => void
}

// ── Helpers ───────────────────────────────────────────────────────────────────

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
  onLogged: () => void
}

function MoistureCell({ bedId, initial, onLogged }: MoistureCellProps) {
  // The reading just logged here, shown until the page brings a new server
  // value. Every successful dashboard fetch passes a new `initial` object, so a
  // changed prop means the server's value is current again: drop the override
  // (adjusting state during render rather than in an effect). A failed refetch
  // leaves the prop unchanged, so the logged reading stays.
  const [submitted, setSubmitted] = useState<MoistureSummary | null>(null)
  const [prevInitial, setPrevInitial] = useState(initial)
  if (initial !== prevInitial) {
    setPrevInitial(initial)
    setSubmitted(null)
  }
  const current = submitted ?? initial
  const [logging, setLogging] = useState(false)
  const [sliderVal, setSliderVal] = useState(50)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit() {
    setBusy(true)
    setError(null)
    try {
      const reading = await submitReading(bedId, sliderVal)
      setSubmitted({
        moisture_pct: reading.moisture_pct,
        source: reading.source,
        read_at: reading.read_at,
      })
      setLogging(false)
      onLogged()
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

function BedSummaryCard({
  bed,
  onRainfallLogged,
  onMoistureLogged,
}: {
  bed: BedSummary
  onRainfallLogged: () => void
  onMoistureLogged: () => void
}) {
  return (
    <div className="card dash-bed-card">
      <div className="dash-bed-header">
        <h3 className="dash-bed-name">{bed.name}</h3>
        <span className="dash-bed-count">{bed.placements.length} plant{bed.placements.length !== 1 ? 's' : ''}</span>
      </div>

      <MoistureCell bedId={bed.id} initial={bed.moisture} onLogged={onMoistureLogged} />
      <RainfallLogForm bedId={bed.id} onLogged={onRainfallLogged} />

      {bed.placements.length > 0 ? (
        <ul className="dash-plant-list">
          {bed.placements.map(p => (
            <li key={p.id} className="dash-plant-item">
              <span className="dash-plant-name">{p.plant_name}</span>
              <span className="dash-plant-date">planted {fmtMonthDay(p.planted_date)}</span>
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

export default function DashboardPage({ onLogout }: Props) {
  const navigate = useNavigate()
  // refetch() re-fetches the whole dashboard so recommendations reflect newly
  // logged rainfall (e.g. a "water" rec turning into "no_water_rain"). While it
  // runs, and if it fails, the data already on screen stays (with a note below).
  const { data, error, refetch } = useAsync(getDashboard, [])

  // Show the loading screen only before there is any data. `loading` is not
  // used here because it is also true during a refetch.
  if (data === undefined && error === null) {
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
          <button className="btn-ghost" onClick={() => navigate('/garden')}>
            Garden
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

      <main className="dash-content">
        {/* Fixed wording in both messages: useAsync's error text is ignored. */}
        {data === undefined && (
          <p className="msg msg-error" role="alert">Failed to load dashboard. Please refresh.</p>
        )}
        {/* A refetch failed while data is on screen. useAsync clears `error`
            when the next refetch starts, so this hides during a retry. */}
        {data !== undefined && error !== null && (
          <p className="msg msg-error" role="status">Couldn't refresh the dashboard. Showing the last loaded data.</p>
        )}

        <WeatherWidget />

        {data && (
          <>
            <RecommendationsPanel bedRecs={data.recommendations} />

            <section className="dash-section">
              <div className="dash-beds-header">
                <h2>Beds</h2>
                <button className="btn-ghost" onClick={() => navigate('/garden')} style={{ fontSize: '.875rem' }}>
                  Edit layout →
                </button>
              </div>

              {data.beds.length === 0 ? (
                <div className="garden-empty">
                  <p>No beds yet — go to the Garden page to add your first bed.</p>
                  <button className="btn-primary" onClick={() => navigate('/garden')}>
                    Open Garden
                  </button>
                </div>
              ) : (
                <div className="dash-beds-grid">
                  {data.beds.map(bed => (
                    <BedSummaryCard key={bed.id} bed={bed} onRainfallLogged={refetch} onMoistureLogged={refetch} />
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
