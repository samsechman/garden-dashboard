import type { Shape } from '../../lib/geometry'

interface Props {
  plantName: string
  editX: string
  editY: string
  editW: string
  editH: string
  editShape: Shape
  busy: boolean
  canSave: boolean
  editError: string | null
  onXChange: (value: string) => void
  onYChange: (value: string) => void
  onWChange: (value: string) => void
  onHChange: (value: string) => void
  onShapeChange: (value: Shape) => void
  onSave: () => void
  onCancel: () => void
  onRemove: () => void
}

/** The "Edit {plant}" panel shown below the canvas for the selected placement. */
export default function PlacementEditPanel({
  plantName,
  editX,
  editY,
  editW,
  editH,
  editShape,
  busy,
  canSave,
  editError,
  onXChange,
  onYChange,
  onWChange,
  onHChange,
  onShapeChange,
  onSave,
  onCancel,
  onRemove,
}: Props) {
  return (
    <div className="add-plant-panel">
      <p className="add-plant-panel-title">Edit {plantName}</p>
      <div className="add-plant-row">
        <label className="field">
          <span>X (inches)</span>
          <input
            type="number"
            value={editX}
            onChange={e => onXChange(e.target.value)}
            min={0}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Y (inches)</span>
          <input
            type="number"
            value={editY}
            onChange={e => onYChange(e.target.value)}
            min={0}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Width (inches)</span>
          <input
            type="number"
            value={editW}
            onChange={e => onWChange(e.target.value)}
            min={0.01}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Height (inches)</span>
          <input
            type="number"
            value={editH}
            onChange={e => onHChange(e.target.value)}
            min={0.01}
            step="any"
            disabled={busy}
          />
        </label>
        <label className="field">
          <span>Shape</span>
          <select
            value={editShape}
            onChange={e => onShapeChange(e.target.value as Shape)}
            disabled={busy}
          >
            <option value="rectangle">Rectangle</option>
            <option value="circle">Circle</option>
          </select>
        </label>
        <button className="btn-primary" onClick={onSave} disabled={!canSave}>
          {busy ? 'Saving…' : 'Save'}
        </button>
        <button
          className="btn-ghost"
          onClick={onCancel}
          disabled={busy}
          style={{ color: 'var(--gray-600)' }}
        >
          Cancel
        </button>
        <button
          className="btn-danger-ghost"
          onClick={onRemove}
          disabled={busy}
        >
          Remove plant
        </button>
      </div>
      {editError && (
        <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
          {editError}
        </p>
      )}
    </div>
  )
}
