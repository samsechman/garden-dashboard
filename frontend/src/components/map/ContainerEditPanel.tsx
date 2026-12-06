import type { Plant } from '../../api/garden'
import type { Shape } from '../../lib/geometry'
import DimensionFields from './DimensionFields'

interface Props {
  /** The container's saved name, for the panel title. */
  title: string
  plants: Plant[]
  editName: string
  editX: string
  editY: string
  editW: string
  editH: string
  editShape: Shape
  editPlantId: string
  editPlantedDate: string
  busy: boolean
  canSave: boolean
  editError: string | null
  onNameChange: (value: string) => void
  onXChange: (value: string) => void
  onYChange: (value: string) => void
  onWChange: (value: string) => void
  onHChange: (value: string) => void
  onShapeChange: (value: Shape) => void
  onPlantIdChange: (value: string) => void
  onPlantedDateChange: (value: string) => void
  onSave: () => void
  onCancel: () => void
  onDelete: () => void
}

/** The "Edit {container}" panel shown below the map for the selected container. */
export default function ContainerEditPanel({
  title,
  plants,
  editName,
  editX,
  editY,
  editW,
  editH,
  editShape,
  editPlantId,
  editPlantedDate,
  busy,
  canSave,
  editError,
  onNameChange,
  onXChange,
  onYChange,
  onWChange,
  onHChange,
  onShapeChange,
  onPlantIdChange,
  onPlantedDateChange,
  onSave,
  onCancel,
  onDelete,
}: Props) {
  return (
    <div className="add-plant-panel">
      <p className="add-plant-panel-title">Edit {title}</p>
      <div className="add-plant-row">
        <label className="field">
          <span>Name</span>
          <input
            type="text"
            value={editName}
            onChange={e => onNameChange(e.target.value)}
            maxLength={200}
            disabled={busy}
          />
        </label>
        <DimensionFields
          editX={editX}
          editY={editY}
          editW={editW}
          editH={editH}
          busy={busy}
          onXChange={onXChange}
          onYChange={onYChange}
          onWChange={onWChange}
          onHChange={onHChange}
        />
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
        <label className="field">
          <span>Plant</span>
          <select
            value={editPlantId}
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
            value={editPlantedDate}
            onChange={e => onPlantedDateChange(e.target.value)}
            disabled={busy || !editPlantId}
          />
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
        <button className="btn-danger-ghost" onClick={onDelete} disabled={busy}>
          Delete container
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
