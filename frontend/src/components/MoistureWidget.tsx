import { useState } from 'react'
import { getLatestReading, submitReading, type MoistureReading } from '../api/moisture'
import { ApiError } from '../api/client'
import { moistureLevel, LEVEL_LABELS } from '../lib/moisture'
import { fmtRelative } from '../lib/dates'
import { useAsync } from '../hooks/useAsync'

interface Props {
  bedId: number
}

export default function MoistureWidget({ bedId }: Props) {
  // The server's latest reading: null = the bed has no readings (the API
  // answers 200 null); undefined = not loaded (yet, or the load failed).
  const { data, error: loadError } = useAsync(() => getLatestReading(bedId), [bedId])
  // The reading returned by a successful save here. It wins over `data`, so a
  // slower initial GET can't overwrite it. It is not tied to bedId: GardenPage
  // keys each BedCard by bed.id, so this widget never changes beds.
  const [submitted, setSubmitted] = useState<MoistureReading | null>(null)
  const latest = submitted ?? data
  const loadFailed = latest === undefined && loadError !== null
  const [logging, setLogging] = useState(false)
  const [sliderVal, setSliderVal] = useState(50)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSubmit() {
    setBusy(true)
    setError(null)
    try {
      const r = await submitReading(bedId, sliderVal)
      setSubmitted(r)
      setLogging(false)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to save reading.')
    } finally {
      setBusy(false)
    }
  }

  const level = latest != null ? moistureLevel(latest.moisture_pct) : null

  return (
    <div className="moisture-widget">
      <div className="moisture-row">
        <span className="moisture-label">Moisture</span>
        {loadFailed ? (
          <p className="msg msg-error" role="alert" style={{ fontSize: '.85rem', padding: '.4rem .75rem' }}>
            Couldn't load moisture.
          </p>
        ) : latest === undefined ? (
          <span className="moisture-loading">…</span>
        ) : latest === null ? (
          <span className="moisture-none">No readings yet</span>
        ) : (
          <span className={`moisture-badge moisture-${level}`}>
            {Math.round(latest.moisture_pct)}% — {LEVEL_LABELS[level!]}
          </span>
        )}
        {latest !== null && !loadFailed && (
          <span className="moisture-age">{latest ? fmtRelative(latest.read_at) : ''}</span>
        )}
        <button
          type="button"
          className="btn-ghost moisture-log-btn"
          onClick={() => { setLogging(l => !l); setError(null) }}
          disabled={busy}
        >
          {logging ? 'Cancel' : 'Log reading'}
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
