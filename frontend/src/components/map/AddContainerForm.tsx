import type { Plant } from '../../api/garden'
import type { Shape } from '../../lib/geometry'

interface Props {
  plants: Plant[]
  name: string
  width: string
  height: string
  shape: Shape
  plantId: string
  plantedDate: string
  busy: boolean
  canAdd: boolean
  overlapError: string | null
  onNameChange: (value: string) => void
  onWidthChange: (value: string) => void
  onHeightChange: (value: string) => void
  onShapeChange: (value: Shape) => void
  onPlantIdChange: (value: string) => void
  onPlantedDateChange: (value: string) => void
  onAdd: () => void
  onCancel: () => void
}

/** The new-container form inside the add panel. */
export default function AddContainerForm({
  plants,
  name,
  width,
  height,
  shape,
  plantId,
  plantedDate,
  busy,
  canAdd,
  overlapError,
  onNameChange,
  onWidthChange,
  onHeightChange,
  onShapeChange,
  onPlantIdChange,
  onPlantedDateChange,
  onAdd,
  onCancel,
}: Props) {
  return (
    <>
      <div className="add-plant-row">
        <label className="field">
          <span>Name</span>
          <input
            autoFocus
            type="text"
            value={name}
            onChange={e => onNameChange(e.target.value)}
            maxLength={200}
            disabled={busy}
          />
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
          <span>Plant (optional)</span>
          <select
            value={plantId}
            onChange={e => onPlantIdChange(e.target.value)}
            disabled={busy}
          >
            <option value="">— none —</option>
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
            value={plantedDate}
            onChange={e => onPlantedDateChange(e.target.value)}
            disabled={busy || !plantId}
          />
        </label>
        <button className="btn-primary" onClick={onAdd} disabled={!canAdd}>
          {busy ? 'Adding…' : 'Add Container'}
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
      {overlapError && (
        <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
          {overlapError}
        </p>
      )}
    </>
  )
}
