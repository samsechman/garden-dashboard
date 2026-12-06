import DimensionFields from './DimensionFields'

interface Props {
  name: string
  editX: string
  editY: string
  editW: string
  editH: string
  busy: boolean
  canSave: boolean
  editError: string | null
  onXChange: (value: string) => void
  onYChange: (value: string) => void
  onWChange: (value: string) => void
  onHChange: (value: string) => void
  onSave: () => void
  onCancel: () => void
}

/** The "Edit {bed}" panel shown below the map for the selected bed. */
export default function BedEditPanel({
  name,
  editX,
  editY,
  editW,
  editH,
  busy,
  canSave,
  editError,
  onXChange,
  onYChange,
  onWChange,
  onHChange,
  onSave,
  onCancel,
}: Props) {
  return (
    <div className="add-plant-panel">
      <p className="add-plant-panel-title">Edit {name}</p>
      <div className="add-plant-row">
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
      </div>
      {editError && (
        <p className="msg msg-error" style={{ fontSize: '.85rem' }}>
          {editError}
        </p>
      )}
    </div>
  )
}
