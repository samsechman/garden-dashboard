interface Props {
  name: string
  width: string
  height: string
  busy: boolean
  canAdd: boolean
  overlapError: string | null
  onNameChange: (value: string) => void
  onWidthChange: (value: string) => void
  onHeightChange: (value: string) => void
  onAdd: () => void
  onCancel: () => void
}

/** The new-bed form inside the add panel. */
export default function AddBedForm({
  name,
  width,
  height,
  busy,
  canAdd,
  overlapError,
  onNameChange,
  onWidthChange,
  onHeightChange,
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
        <button className="btn-primary" onClick={onAdd} disabled={!canAdd}>
          {busy ? 'Adding…' : 'Add Bed'}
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
