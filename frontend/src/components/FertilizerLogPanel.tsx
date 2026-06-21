import { useState, useEffect, type FormEvent } from 'react'
import {
  listFertilizerLogs,
  createFertilizerLog,
  deleteFertilizerLog,
  type FertilizerLog,
} from '../api/fertilizer'
import { ApiError } from '../api/client'
import type { Plant, Placement } from '../api/garden'

interface Props {
  bedId: number
  placement: Placement
  plant: Plant | undefined
}

const UNITS = ['oz', 'g', 'lb', 'kg', 'tbsp', 'tsp', 'ml', 'L', 'cups']

function todayISO(): string {
  const d = new Date()
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}

function fmtDate(iso: string): string {
  const d = new Date(iso + 'T00:00:00')
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function nextDueLabel(logs: FertilizerLog[], intervalDays: number): string | null {
  if (intervalDays === 0 || logs.length === 0) return null
  const lastDate = new Date(logs[0].applied_date + 'T00:00:00')
  const nextDate = new Date(lastDate.getTime() + intervalDays * 86_400_000)
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const diffDays = Math.ceil((nextDate.getTime() - today.getTime()) / 86_400_000)
  if (diffDays < 0) return `${Math.abs(diffDays)}d overdue`
  if (diffDays === 0) return 'due today'
  return `due in ${diffDays}d`
}

export default function FertilizerLogPanel({ bedId, placement, plant }: Props) {
  const [open, setOpen] = useState(false)
  const [logs, setLogs] = useState<FertilizerLog[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [showForm, setShowForm] = useState(false)
  const [formDate, setFormDate] = useState(todayISO)
  const [formProduct, setFormProduct] = useState('')
  const [formQty, setFormQty] = useState('')
  const [formUnit, setFormUnit] = useState('')
  const [formNotes, setFormNotes] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const [deleting, setDeleting] = useState<Set<number>>(new Set())

  const intervalDays = plant?.fertilizer_interval_days ?? 0
  const fertType = plant?.fertilizer_type ?? ''
  const noFertilizer = fertType === 'none' || intervalDays === 0

  useEffect(() => {
    if (!open || logs !== null) return
    listFertilizerLogs(bedId, placement.id)
      .then(setLogs)
      .catch(() => setLoadError('Failed to load fertilizer history.'))
  }, [open, bedId, placement.id, logs])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!formProduct.trim() || !formDate) return
    setSaving(true)
    setFormError(null)
    try {
      const body: Parameters<typeof createFertilizerLog>[2] = {
        applied_date: formDate,
        product_name: formProduct.trim(),
      }
      const qty = parseFloat(formQty)
      if (!isNaN(qty) && qty > 0) body.quantity = qty
      if (formUnit.trim()) body.unit = formUnit.trim()
      if (formNotes.trim()) body.notes = formNotes.trim()

      const log = await createFertilizerLog(bedId, placement.id, body)
      setLogs(prev => (prev ? [log, ...prev] : [log]))
      resetForm()
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : 'Failed to save.')
    } finally {
      setSaving(false)
    }
  }

  function resetForm() {
    setShowForm(false)
    setFormDate(todayISO())
    setFormProduct('')
    setFormQty('')
    setFormUnit('')
    setFormNotes('')
    setFormError(null)
  }

  async function handleDelete(logId: number) {
    setDeleting(prev => new Set(prev).add(logId))
    try {
      await deleteFertilizerLog(bedId, placement.id, logId)
      setLogs(prev => prev?.filter(l => l.id !== logId) ?? null)
    } catch {
      // silently leave the item in place on error
    } finally {
      setDeleting(prev => {
        const next = new Set(prev)
        next.delete(logId)
        return next
      })
    }
  }

  const dueLabel = logs ? nextDueLabel(logs, intervalDays) : null
  const isOverdue = dueLabel?.includes('overdue') || dueLabel === 'due today'
  const logCount = logs?.length ?? 0

  return (
    <div className="fert-panel">
      <div className="fert-panel-header">
        <button
          type="button"
          className="fert-toggle"
          onClick={() => setOpen(o => !o)}
          aria-expanded={open}
        >
          <span className="fert-toggle-label">
            {plant?.name ?? 'Plant'} — Fertilizer
            {logCount > 0 && <span className="fert-count">{logCount}</span>}
          </span>
          {dueLabel && (
            <span className={`fert-due ${isOverdue ? 'fert-due-warn' : ''}`}>
              {dueLabel}
            </span>
          )}
          <span className="fert-chevron" aria-hidden>{open ? '▲' : '▼'}</span>
        </button>
      </div>

      {open && (
        <div className="fert-panel-body">
          {noFertilizer ? (
            <p className="hint">No fertilizer needed for {plant?.name ?? 'this plant'}.</p>
          ) : (
            <>
              {intervalDays > 0 && (
                <p className="hint fert-interval-note">
                  Recommended: {fertType} every {intervalDays} days.
                </p>
              )}

              {!showForm && (
                <button
                  type="button"
                  className="btn-ghost fert-add-btn"
                  onClick={() => setShowForm(true)}
                >
                  + Log application
                </button>
              )}

              {showForm && (
                <form className="fert-form" onSubmit={handleSubmit} noValidate>
                  <div className="fert-form-row">
                    <label className="field">
                      <span>Date applied</span>
                      <input
                        type="date"
                        value={formDate}
                        onChange={e => setFormDate(e.target.value)}
                        required
                        disabled={saving}
                      />
                    </label>
                    <label className="field fert-field-product">
                      <span>Product name</span>
                      <input
                        type="text"
                        value={formProduct}
                        onChange={e => setFormProduct(e.target.value)}
                        placeholder="e.g. Tomato-tone"
                        maxLength={200}
                        required
                        disabled={saving}
                        // eslint-disable-next-line jsx-a11y/no-autofocus
                        autoFocus
                      />
                    </label>
                  </div>
                  <div className="fert-form-row">
                    <label className="field fert-field-qty">
                      <span>Qty (optional)</span>
                      <input
                        type="number"
                        value={formQty}
                        onChange={e => setFormQty(e.target.value)}
                        min={0.001}
                        step="any"
                        placeholder="e.g. 2"
                        disabled={saving}
                      />
                    </label>
                    <label className="field fert-field-unit">
                      <span>Unit</span>
                      <select
                        value={formUnit}
                        onChange={e => setFormUnit(e.target.value)}
                        disabled={saving}
                      >
                        <option value="">—</option>
                        {UNITS.map(u => (
                          <option key={u} value={u}>{u}</option>
                        ))}
                      </select>
                    </label>
                    <label className="field fert-field-notes">
                      <span>Notes (optional)</span>
                      <input
                        type="text"
                        value={formNotes}
                        onChange={e => setFormNotes(e.target.value)}
                        placeholder="e.g. diluted 1:4"
                        maxLength={1000}
                        disabled={saving}
                      />
                    </label>
                  </div>
                  {formError && (
                    <p className="msg msg-error" style={{ fontSize: '.85rem', padding: '.4rem .75rem' }}>
                      {formError}
                    </p>
                  )}
                  <div className="fert-form-actions">
                    <button type="submit" className="btn-primary" disabled={saving || !formProduct.trim() || !formDate}>
                      {saving ? 'Saving…' : 'Save'}
                    </button>
                    <button type="button" className="btn-ghost" onClick={resetForm} disabled={saving}>
                      Cancel
                    </button>
                  </div>
                </form>
              )}
            </>
          )}

          {loadError && <p className="msg msg-error" style={{ fontSize: '.85rem' }}>{loadError}</p>}

          {logs === null && !loadError && (
            <p className="hint">Loading…</p>
          )}

          {logs !== null && logs.length === 0 && !noFertilizer && (
            <p className="hint">No applications logged yet.</p>
          )}

          {logs !== null && logs.length > 0 && (
            <div className="fert-log-list">
              {logs.map(log => (
                <div key={log.id} className="fert-log-entry">
                  <span className="fert-log-date">{fmtDate(log.applied_date)}</span>
                  <span className="fert-log-product">{log.product_name}</span>
                  {log.quantity != null && (
                    <span className="fert-log-qty">
                      {log.quantity}{log.unit ? ` ${log.unit}` : ''}
                    </span>
                  )}
                  {log.notes && (
                    <span className="fert-log-notes">{log.notes}</span>
                  )}
                  <button
                    type="button"
                    className="fert-log-delete"
                    onClick={() => handleDelete(log.id)}
                    disabled={deleting.has(log.id)}
                    aria-label="Delete this log entry"
                    title="Delete"
                  >
                    ✕
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
