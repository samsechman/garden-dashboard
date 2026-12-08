import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  getDashboard,
  type BedSummary,
  type BedRecommendations,
  type Recommendation,
  type RecKind,
  type RecPriority,
  type MoistureSummary,
} from '../api/dashboard'
import { submitReading } from '../api/moisture'
import { ApiError } from '../api/client'
import { useAsync } from '../hooks/useAsync'
import WeatherWidget from './WeatherWidget'
import RainfallLogForm from './RainfallLogForm'
import { fmtMonthDay, fmtRelative } from '../lib/dates'
import { moistureLevel, LEVEL_LABELS } from '../lib/moisture'

// ── Helpers ───────────────────────────────────────────────────────────────────

type Tone = 'water' | 'warn' | 'info'

/** Tag text and color tone for each recommendation kind. */
const REC_KIND_TAGS: Record<RecKind, { label: string; tone: Tone }> = {
  water: { label: 'Water', tone: 'water' },
  no_water_rain: { label: 'Rain', tone: 'water' },
  cover_frost: { label: 'Frost', tone: 'warn' },
  heat_stress: { label: 'Heat', tone: 'warn' },
  zone_warning: { label: 'Zone', tone: 'warn' },
  fertilize: { label: 'Fertilize', tone: 'info' },
}

const PRIORITY_ORDER: RecPriority[] = ['high', 'medium', 'low']

const PRIORITY_LABELS: Record<RecPriority, string> = {
  high: 'Action needed',
  medium: 'Upcoming',
  low: 'Notes',
}

const TODAY_FORMAT = new Intl.DateTimeFormat('en-US', { weekday: 'long', month: 'short', day: 'numeric' })

function countLine(n: number): string {
  if (n === 0) return 'No tasks today'
  return n === 1 ? '1 thing for the garden' : `${n} things for the garden`
}

// ── Recommendations ───────────────────────────────────────────────────────────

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

function RecCard({ item }: { item: FlatRec }) {
  const tag = REC_KIND_TAGS[item.rec.kind] ?? { label: item.rec.kind, tone: 'info' as Tone }
  return (
    <li className="card rec-card">
      <div className="rec-body">
        <p className="rec-message">{item.rec.message}</p>
        <p className="rec-detail">{item.bed_name} · {item.plant_name}</p>
        <p className="rec-priority">{PRIORITY_LABELS[item.rec.priority]}</p>
      </div>
      <span className={`rec-tag rec-tag-${tag.tone}`}>{tag.label}</span>
    </li>
  )
}

/** All recommendations, most urgent first (high, medium, low). */
function RecommendationList({ items }: { items: FlatRec[] }) {
  if (items.length === 0) {
    return <div className="card today-empty">Nothing to do today.</div>
  }
  const sorted = PRIORITY_ORDER.flatMap(p => items.filter(i => i.rec.priority === p))
  return (
    <ul className="rec-list">
      {sorted.map((item, i) => <RecCard key={i} item={item} />)}
    </ul>
  )
}

// ── Inline moisture log ───────────────────────────────────────────────────────

interface MoistureCellProps {
  bedId: number
  /** The bed's name, for the Log button's accessible name. */
  bedName: string
  initial: MoistureSummary | null
  onLogged: () => void
}

function MoistureCell({ bedId, bedName, initial, onLogged }: MoistureCellProps) {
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
  const barPct = current ? Math.min(100, Math.max(0, current.moisture_pct)) : 0

  return (
    <div className="dash-moisture">
      <div className="moisture-meter">
        <div className="moisture-bar" aria-hidden="true">
          {current && (
            <div className={`moisture-bar-fill moisture-bar-${level}`} style={{ width: `${barPct}%` }} />
          )}
        </div>
        {current ? (
          <span className="moisture-value">
            {Math.round(current.moisture_pct)}% — {LEVEL_LABELS[level!]}
          </span>
        ) : (
          <span className="moisture-none">No moisture reading</span>
        )}
      </div>
      <div className="dash-moisture-row">
        {current && <span className="moisture-age">{fmtRelative(current.read_at)}</span>}
        <button
          type="button"
          className="btn-ghost moisture-log-btn"
          onClick={() => { setLogging(l => !l); setError(null) }}
          disabled={busy}
          aria-label={logging ? `Cancel moisture log for ${bedName}` : `Log moisture for ${bedName}`}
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
            <p className="msg msg-error msg-compact" role="alert">
              {error}
            </p>
          )}
          <button
            type="button"
            className="btn-primary"
            onClick={handleSubmit}
            disabled={busy}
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
  onMoistureLogged,
}: {
  bed: BedSummary
  onMoistureLogged: () => void
}) {
  return (
    <li className="card dash-bed-card">
      <div className="dash-bed-header">
        <h3 className="dash-bed-name">{bed.name}</h3>
        <span className="dash-bed-count">{bed.placements.length} plant{bed.placements.length !== 1 ? 's' : ''}</span>
      </div>

      <MoistureCell bedId={bed.id} bedName={bed.name} initial={bed.moisture} onLogged={onMoistureLogged} />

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
    </li>
  )
}

// ── Main DashboardPage ────────────────────────────────────────────────────────

export default function DashboardPage() {
  const navigate = useNavigate()
  // refetch() re-fetches the whole dashboard so recommendations reflect newly
  // logged rainfall (e.g. a "water" rec turning into "no_water_rain"). While it
  // runs, and if it fails, the data already on screen stays (with a note below).
  const { data, error, refetch } = useAsync(getDashboard, [])

  // Show the loading screen only before there is any data. `loading` is not
  // used here because it is also true during a refetch.
  if (data === undefined && error === null) {
    return (
      <div className="page-center">
        <p>Loading dashboard…</p>
      </div>
    )
  }

  const recs = data ? flattenRecs(data.recommendations) : []

  return (
    <div className="dash-content today">
      <header className="today-header">
        <p className="today-date">{TODAY_FORMAT.format(new Date())}</p>
        <div className="today-title-row">
          <h1 className="today-title">Today</h1>
          {data && <p className="today-count">{countLine(recs.length)}</p>}
        </div>
      </header>

      {/* Fixed wording in both messages: useAsync's error text is ignored. */}
      {data === undefined && (
        <p className="msg msg-error msg-card" role="alert">Failed to load dashboard. Please refresh.</p>
      )}
      {/* A refetch failed while data is on screen. useAsync clears `error`
          when the next refetch starts, so this hides during a retry. */}
      {data !== undefined && error !== null && (
        <p className="msg msg-error" role="status">Couldn't refresh the dashboard. Showing the last loaded data.</p>
      )}

      {data && (
        <section className="today-section" aria-labelledby="today-todo">
          <h2 id="today-todo" className="section-label">To do</h2>
          <RecommendationList items={recs} />
        </section>
      )}

      <WeatherWidget />

      {data && data.beds.length > 0 && (
        <section className="today-section" aria-labelledby="today-rain">
          <h2 id="today-rain" className="section-label">Rainfall</h2>
          <div className="card today-rain-card">
            {data.beds.map(bed => (
              <div key={bed.id} className="today-rain-bed">
                <p className="today-rain-bed-name">{bed.name}</p>
                <RainfallLogForm bedId={bed.id} bedName={bed.name} onLogged={refetch} />
              </div>
            ))}
          </div>
        </section>
      )}

      {data && (
        <section className="today-section" aria-labelledby="today-moisture">
          <div className="dash-beds-header">
            <h2 id="today-moisture" className="section-label">Soil moisture</h2>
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
            <ul className="dash-beds-list">
              {data.beds.map(bed => (
                <BedSummaryCard key={bed.id} bed={bed} onMoistureLogged={refetch} />
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  )
}
