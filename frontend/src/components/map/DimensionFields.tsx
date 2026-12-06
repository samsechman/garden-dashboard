interface Props {
  editX: string
  editY: string
  editW: string
  editH: string
  busy: boolean
  onXChange: (value: string) => void
  onYChange: (value: string) => void
  onWChange: (value: string) => void
  onHChange: (value: string) => void
}

/** The X / Y / Width / Height number fields shared by the bed and container edit panels. */
export default function DimensionFields({
  editX,
  editY,
  editW,
  editH,
  busy,
  onXChange,
  onYChange,
  onWChange,
  onHChange,
}: Props) {
  return (
    <>
      <label className="field">
        <span>X (inches)</span>
        <input
          type="number"
          value={editX}
          onChange={e => onXChange(e.target.value)}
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
    </>
  )
}
