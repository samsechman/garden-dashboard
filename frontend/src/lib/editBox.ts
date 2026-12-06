import type { Shape } from './geometry'
import type { Box } from './resize'

// The staged edit box of the selected shape (garden map bed/container, or bed
// placement). The input fields' raw strings are the source of truth, so typing
// is never fought (a cleared field or a partial "1." stays as typed); the parsed
// numbers are derived from them on every render by parseEditBox.

export type BoxField = 'x' | 'y' | 'width' | 'height'
export type EditFields = Record<BoxField, string> & { shape: Shape }
export type ParsedEdit = Box & { shape: Shape }
/** The selection and its edit box together; null = nothing selected. */
export type EditState<T> = { target: T; fields: EditFields } | null

const BOX_FIELDS: readonly BoxField[] = ['x', 'y', 'width', 'height']

export function fieldsFromBox(b: ParsedEdit): EditFields {
  return {
    x: String(b.x),
    y: String(b.y),
    width: String(b.width),
    height: String(b.height),
    shape: b.shape,
  }
}

/**
 * The numeric box for the edit fields, or null if they are not a valid box.
 *
 * CURRENT BEHAVIOR (kept from the components; a later commit will change it):
 * Number('') is 0, so a blank x or y parses as 0 and counts as valid. Blank
 * width or height is 0, which is invalid.
 */
export function parseEditBox(f: EditFields): ParsedEdit | null {
  const x = Number(f.x)
  const y = Number(f.y)
  const width = Number(f.width)
  const height = Number(f.height)
  if (!Number.isFinite(x) || !Number.isFinite(y) || !(width > 0) || !(height > 0)) return null
  return { x, y, width, height, shape: f.shape }
}

export type EditAction<T> =
  | { type: 'select'; target: T; box: ParsedEdit }
  | { type: 'setField'; field: BoxField; value: string }
  | { type: 'setShape'; shape: Shape }
  | { type: 'applyBox'; box: Partial<Box> }
  | { type: 'applyBoxIfTarget'; target: T; box: Partial<Box> }
  | { type: 'clear' }

function withBox(fields: EditFields, box: Partial<Box>): EditFields {
  const next = { ...fields }
  for (const key of BOX_FIELDS) {
    const value = box[key]
    if (value !== undefined) next[key] = String(value)
  }
  return next
}

/**
 * Pure: never mutates its input, and returns the same state object when an
 * action changes nothing (null state, or a non-matching target).
 */
export function editReducer<T>(state: EditState<T>, action: EditAction<T>): EditState<T> {
  switch (action.type) {
    case 'select':
      return { target: action.target, fields: fieldsFromBox(action.box) }
    case 'clear':
      return null
    case 'setField':
      if (!state) return state
      return { ...state, fields: { ...state.fields, [action.field]: action.value } }
    case 'setShape':
      if (!state) return state
      return { ...state, fields: { ...state.fields, shape: action.shape } }
    case 'applyBox':
      if (!state) return state
      return { ...state, fields: withBox(state.fields, action.box) }
    case 'applyBoxIfTarget':
      if (!state || !Object.is(state.target, action.target)) return state
      return { ...state, fields: withBox(state.fields, action.box) }
  }
}
