import type { ReactNode } from 'react'

interface Props {
  x: number
  y: number
  /** Show the "Add Bed / Add Container" chooser (no type picked yet). */
  showChooser: boolean
  onChooseBed: () => void
  onChooseContainer: () => void
  onCancel: () => void
  /** The chosen type's form (AddBedForm or AddContainerForm), rendered after the chooser. */
  children: ReactNode
}

/** The panel shown after clicking empty map at (x, y) inches. */
export default function AddFlowPanel({
  x,
  y,
  showChooser,
  onChooseBed,
  onChooseContainer,
  onCancel,
  children,
}: Props) {
  return (
    <div className="add-plant-panel">
      <p className="add-plant-panel-title">
        At {x.toFixed(1)}&quot;, {y.toFixed(1)}&quot;
      </p>

      {showChooser && (
        <div className="add-plant-row">
          <button className="btn-primary" onClick={onChooseBed}>
            Add Bed here
          </button>
          <button className="btn-primary" onClick={onChooseContainer}>
            Add Container here
          </button>
          <button
            className="btn-ghost"
            onClick={onCancel}
            style={{ color: 'var(--gray-600)' }}
          >
            Cancel
          </button>
        </div>
      )}

      {children}
    </div>
  )
}
