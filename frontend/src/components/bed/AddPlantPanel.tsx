import type { Plant } from '../../api/garden'
import type { Shape } from '../../lib/geometry'

interface Props {
  x: number
  y: number
  plants: Plant[]
  plantId: string
  width: string
  height: string
  shape: Shape
  date: string
  busy: boolean
  canAdd: boolean
  addError: string | null
  onPlantIdChange: (value: string) => void
  onWidthChange: (value: string) => void
  onHeightChange: (value: string) => void
  onShapeChange: (value: Shape) => void
  onDateChange: (value: string) => void
  onAdd: () => void
  onCancel: () => void
}

/** The "Add plant" panel shown after clicking empty canvas at (x, y) inches. */
export default function AddPlantPanel({
  x,
  y,
  plants,
  plantId,
  width,
  height,
  shape,
  date,
  busy,
  canAdd,
  addError,
  onPlantIdChange,
  onWidthChange,
  onHeightChange,
  onShapeChange,
  onDateChange,
  onAdd,
  onCancel,
}: Props) {
  return (
    <div className="add-plant-panel">
      <p className="add-plant-panel-title">
        Add plant — {x.toFixed(1)}&quot;, {y.toFixed(1)}&quot;
      </p>
      <div className="add-plant-row">
        <label className="field">
          <span>Plant</span>
          <select
            value={plantId}
            onChange={e => onPlantIdChange(e.target.value)}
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
          <span>Width (inches)</span>
          <input
            type="number"
            value={width}
            onChange={e => onWidthChange(e.target.value)}
            min={0.01}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Height (inches)</span>
          <input
            type="number"
            value={height}
            onChange={e => onHeightChange(e.target.value)}
            min={0.01}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Shape</span>
          <select
            value={shape}
            onChange={e => onShapeChange(e.target.value as Shape)}
            disabled={busy}
          >
            <option value="rectangle">Rectangle</option>
            <option value="circle">Circle</option>
          </select>
        </label>
        <label className="field">
          <span>Planted</span>
          <input
            type="date"
            value={date}
            onChange={e => onDateChange(e.target.value)}
            disabled={busy}
          />
        </label>
        <button className="btn-primary" onClick={onAdd} disabled={!canAdd}>
          {busy ? 'Adding…' : 'Add Plant'}
        </button>
        <button
          className="btn-ghost"
          onClick={onCancel}
          disabled={busy}
          style={{ color: 'var(--gray-600)' }}
        >
          Cancel
        </button>
      </div>
      {addError && (
        <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
          {addError}
        </p>
      )}
    </div>
  )
}
