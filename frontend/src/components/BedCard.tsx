import { useState, useRef, type KeyboardEvent } from 'react'
import {
  updateBed,
  deleteBed,
  createPlacement,
  updatePlacement,
  deletePlacement,
  type BedWithPlacements,
  type Placement,
  type Plant,
} from '../api/garden'
import { ApiError } from '../api/client'
import FertilizerLogPanel from './FertilizerLogPanel'
import MoistureWidget from './MoistureWidget'

interface Props {
  bed: BedWithPlacements
  plants: Plant[]
  onDelete: () => void
  onRename: (name: string) => void
}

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
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export default function BedCard({ bed, plants, onDelete, onRename }: Props) {
  const [placements, setPlacements] = useState<Placement[]>(bed.placements)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Move mode: id of the placement being moved
  const [moveId, setMoveId] = useState<number | null>(null)

  // Add mode: the cell the user clicked to add a plant into
  const [addCell, setAddCell] = useState<{ row: number; col: number } | null>(null)
  const [addPlantId, setAddPlantId] = useState<string>('')
  const [addDate, setAddDate] = useState(todayISO)

  // Bed name editing
  const [editingName, setEditingName] = useState(false)
  const [nameValue, setNameValue] = useState(bed.name)
  const nameInputRef = useRef<HTMLInputElement>(null)

  // Grid size: always show at least 1 empty row/col beyond the furthest placement
  const maxRow = placements.reduce((m, p) => Math.max(m, p.grid_row), -1)
  const maxCol = placements.reduce((m, p) => Math.max(m, p.grid_col), -1)
  const rows = Math.max(4, maxRow + 2)
  const cols = Math.max(6, maxCol + 2)

  function getPlacement(row: number, col: number): Placement | undefined {
    return placements.find(p => p.grid_row === row && p.grid_col === col)
  }

  function handleCellClick(row: number, col: number) {
    if (busy) return
    const occupant = getPlacement(row, col)
    if (occupant) {
      // Clicking an occupied cell
      if (moveId === occupant.id) {
        setMoveId(null)           // tap again to deselect
      } else {
        setMoveId(occupant.id)    // select for move
        setAddCell(null)
      }
    } else {
      // Clicking an empty cell
      if (moveId !== null) {
        doMove(moveId, row, col)  // place the selected plant here
      } else {
        setAddCell({ row, col })  // start add flow
        setMoveId(null)
      }
    }
  }

  async function doMove(placementId: number, newRow: number, newCol: number) {
    setBusy(true)
    setError(null)
    try {
      const updated = await updatePlacement(bed.id, placementId, {
        grid_row: newRow,
        grid_col: newCol,
      })
      setPlacements(ps => ps.map(p => (p.id === placementId ? updated : p)))
      setMoveId(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to move plant.')
    } finally {
      setBusy(false)
    }
  }

  async function handleRemove(placementId: number) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await deletePlacement(bed.id, placementId)
      setPlacements(ps => ps.filter(p => p.id !== placementId))
      if (moveId === placementId) setMoveId(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to remove plant.')
    } finally {
      setBusy(false)
    }
  }

  async function handleAdd() {
    if (!addCell || !addPlantId || !addDate || busy) return
    setBusy(true)
    setError(null)
    try {
      const p = await createPlacement(bed.id, {
        plant_id: Number(addPlantId),
        grid_row: addCell.row,
        grid_col: addCell.col,
        planted_date: addDate,
      })
      setPlacements(ps => [...ps, p])
      setAddCell(null)
      setAddPlantId('')
      setAddDate(todayISO())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to add plant.')
    } finally {
      setBusy(false)
    }
  }

  function startNameEdit() {
    setEditingName(true)
    setTimeout(() => nameInputRef.current?.select(), 0)
  }

  async function commitNameEdit() {
    const trimmed = nameValue.trim()
    if (!trimmed) {
      setNameValue(bed.name)
      setEditingName(false)
      return
    }
    if (trimmed === bed.name) {
      setEditingName(false)
      return
    }
    setBusy(true)
    try {
      await updateBed(bed.id, { name: trimmed })
      onRename(trimmed)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to rename bed.')
      setNameValue(bed.name)
    } finally {
      setBusy(false)
      setEditingName(false)
    }
  }

  function handleNameKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') commitNameEdit()
    if (e.key === 'Escape') {
      setNameValue(bed.name)
      setEditingName(false)
    }
  }

  async function handleDelete() {
    if (busy) return
    if (!confirm(`Delete "${bed.name}" and all its plants?`)) return
    setBusy(true)
    try {
      await deleteBed(bed.id)
      onDelete()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Failed to delete bed.')
      setBusy(false)
    }
  }

  const movingPlant = moveId !== null ? placements.find(p => p.id === moveId) : null

  const cells = Array.from({ length: rows }, (_, row) =>
    Array.from({ length: cols }, (_, col) => {
      const occupant = getPlacement(row, col)
      const isSelected = occupant?.id === moveId
      const isMoveTarget = moveId !== null && !occupant

      let cls = 'grid-cell'
      if (occupant) cls += ' cell-occupied'
      else cls += ' cell-empty'
      if (isSelected) cls += ' cell-selected'
      if (isMoveTarget) cls += ' cell-move-target'

      return (
        <div
          key={`${row}-${col}`}
          className={cls}
          onClick={() => handleCellClick(row, col)}
          title={
            occupant
              ? `${occupant.plant_name} — planted ${occupant.planted_date}`
              : `Row ${row + 1}, Col ${col + 1} — click to add`
          }
          role="button"
          tabIndex={0}
          onKeyDown={e => e.key === 'Enter' && handleCellClick(row, col)}
          aria-label={
            occupant
              ? `${occupant.plant_name}, planted ${occupant.planted_date}`
              : `Empty cell row ${row + 1} col ${col + 1}`
          }
        >
          {occupant && (
            <div className="plant-chip">
              <span className="plant-chip-name">{occupant.plant_name}</span>
              <span className="plant-chip-date">{fmtDate(occupant.planted_date)}</span>
              <button
                className="plant-chip-remove"
                onClick={e => {
                  e.stopPropagation()
                  handleRemove(occupant.id)
                }}
                disabled={busy}
                aria-label={`Remove ${occupant.plant_name}`}
                title="Remove plant"
              >
                ✕
              </button>
            </div>
          )}
        </div>
      )
    }),
  ).flat()

  return (
    <section className="card">
      {/* ── Bed header ─────────────────────────────────────────────── */}
      <div className="bed-header">
        {editingName ? (
          <input
            ref={nameInputRef}
            className="bed-name-input"
            value={nameValue}
            onChange={e => setNameValue(e.target.value)}
            onBlur={commitNameEdit}
            onKeyDown={handleNameKey}
            maxLength={200}
            disabled={busy}
            aria-label="Bed name"
          />
        ) : (
          <span
            className="bed-name"
            onClick={startNameEdit}
            role="button"
            tabIndex={0}
            onKeyDown={e => e.key === 'Enter' && startNameEdit()}
            title="Click to rename"
          >
            {nameValue}
          </span>
        )}
        <button
          className="btn-danger-ghost"
          onClick={handleDelete}
          disabled={busy}
        >
          Delete bed
        </button>
      </div>

      {/* ── Error banner ───────────────────────────────────────────── */}
      {error && (
        <p className="msg msg-error" role="alert">
          {error}
          <button
            type="button"
            className="msg-dismiss"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
          >
            ✕
          </button>
        </p>
      )}

      {/* ── Move-mode banner ───────────────────────────────────────── */}
      {movingPlant && (
        <div className="move-banner">
          <span>
            Moving <strong>{movingPlant.plant_name}</strong> — click an empty cell to place it
          </span>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => setMoveId(null)}
            style={{ fontSize: '.8rem', padding: '.25rem .6rem' }}
          >
            Cancel
          </button>
        </div>
      )}

      {/* ── Grid ───────────────────────────────────────────────────── */}
      <div className="bed-grid-scroll">
        <div
          className="bed-grid"
          style={{ gridTemplateColumns: `repeat(${cols}, 64px)` }}
          role="grid"
          aria-label={`${nameValue} planting grid`}
        >
          {cells}
        </div>
      </div>

      {/* ── Moisture widget ────────────────────────────────────────── */}
      <MoistureWidget bedId={bed.id} />

      {/* ── Per-plant fertilizer panels ────────────────────────────── */}
      {placements.length > 0 && (
        <div className="placement-panels">
          {placements.map(p => (
            <FertilizerLogPanel
              key={p.id}
              bedId={bed.id}
              placement={p}
              plant={plants.find(pl => pl.id === p.plant_id)}
            />
          ))}
        </div>
      )}

      {/* ── Add-plant panel ────────────────────────────────────────── */}
      {addCell && (
        <div className="add-plant-panel">
          <p className="add-plant-panel-title">
            Add plant — Row {addCell.row + 1}, Col {addCell.col + 1}
          </p>
          <div className="add-plant-row">
            <label className="field">
              <span>Plant</span>
              <select
                value={addPlantId}
                onChange={e => setAddPlantId(e.target.value)}
                disabled={busy}
                autoFocus
              >
                <option value="">— choose —</option>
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
                value={addDate}
                onChange={e => setAddDate(e.target.value)}
                disabled={busy}
              />
            </label>
            <button
              className="btn-primary"
              onClick={handleAdd}
              disabled={busy || !addPlantId || !addDate}
            >
              {busy ? 'Adding…' : 'Add Plant'}
            </button>
            <button
              className="btn-ghost"
              onClick={() => {
                setAddCell(null)
                setAddPlantId('')
              }}
              disabled={busy}
              style={{ color: 'var(--gray-600)' }}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <p className="hint">
        {placements.length === 0
          ? 'Click any cell to add a plant.'
          : 'Click a plant to move it, click ✕ to remove it, or click an empty cell to add.'}
      </p>
    </section>
  )
}
