import type { KeyboardEvent, RefObject } from 'react'

interface Props {
  editingName: boolean
  nameValue: string
  busy: boolean
  nameInputRef: RefObject<HTMLInputElement | null>
  onNameChange: (value: string) => void
  onNameBlur: () => void
  onNameKeyDown: (e: KeyboardEvent<HTMLInputElement>) => void
  onStartEdit: () => void
  onDelete: () => void
}

/** Bed name (click to rename) and the Delete bed button. */
export default function BedHeader({
  editingName,
  nameValue,
  busy,
  nameInputRef,
  onNameChange,
  onNameBlur,
  onNameKeyDown,
  onStartEdit,
  onDelete,
}: Props) {
  return (
    <div className="bed-header">
      {editingName ? (
        <input
          ref={nameInputRef}
          className="bed-name-input"
          value={nameValue}
          onChange={e => onNameChange(e.target.value)}
          onBlur={onNameBlur}
          onKeyDown={onNameKeyDown}
          maxLength={200}
          disabled={busy}
          aria-label="Bed name"
        />
      ) : (
        <span
          className="bed-name"
          onClick={onStartEdit}
          role="button"
          tabIndex={0}
          onKeyDown={e => e.key === 'Enter' && onStartEdit()}
          title="Click to rename"
        >
          {nameValue}
        </span>
      )}
      <button
        className="btn-danger-ghost"
        onClick={onDelete}
        disabled={busy}
      >
        Delete bed
      </button>
    </div>
  )
}
