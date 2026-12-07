import { describe, it, expect } from 'vitest'
import {
  editReducer,
  fieldsFromBox,
  parseEditBox,
  type EditFields,
  type EditState,
} from './editBox'

const fields = (over: Partial<EditFields> = {}): EditFields => ({
  x: '10',
  y: '20',
  width: '6',
  height: '4',
  shape: 'rectangle',
  ...over,
})

const state = (over: Partial<EditFields> = {}): EditState<number> => ({ target: 7, fields: fields(over) })

function deepFreeze<O>(o: O): O {
  if (o && typeof o === 'object') {
    for (const v of Object.values(o)) deepFreeze(v)
    Object.freeze(o)
  }
  return o
}

describe('parseEditBox', () => {
  it('parses ordinary numbers and keeps the shape', () => {
    expect(parseEditBox(fields())).toEqual({ x: 10, y: 20, width: 6, height: 4, shape: 'rectangle' })
    expect(parseEditBox(fields({ shape: 'circle' }))).toEqual({ x: 10, y: 20, width: 6, height: 4, shape: 'circle' })
  })

  it('parses decimals and negative x/y', () => {
    expect(parseEditBox(fields({ x: '-3.5', y: '-0.25', width: '1.75', height: '0.5' }))).toEqual({
      x: -3.5, y: -0.25, width: 1.75, height: 0.5, shape: 'rectangle',
    })
  })

  it('parses "1." as 1, "1e2" as 100 and " 5 " as 5', () => {
    expect(parseEditBox(fields({ x: '1.', y: '1e2', width: ' 5 ', height: '4' }))).toEqual({
      x: 1, y: 100, width: 5, height: 4, shape: 'rectangle',
    })
  })

  it('accepts "0" for x and y', () => {
    expect(parseEditBox(fields({ x: '0', y: '0' }))).toEqual({ x: 0, y: 0, width: 6, height: 4, shape: 'rectangle' })
  })

  it('returns null for "-" (NaN) in any field', () => {
    expect(parseEditBox(fields({ x: '-' }))).toBeNull()
    expect(parseEditBox(fields({ y: '-' }))).toBeNull()
    expect(parseEditBox(fields({ width: '-' }))).toBeNull()
    expect(parseEditBox(fields({ height: '-' }))).toBeNull()
  })

  it('returns null for a width or height of 0, negative, or blank', () => {
    expect(parseEditBox(fields({ width: '0' }))).toBeNull()
    expect(parseEditBox(fields({ height: '0' }))).toBeNull()
    expect(parseEditBox(fields({ width: '-2' }))).toBeNull()
    expect(parseEditBox(fields({ height: '-2' }))).toBeNull()
    expect(parseEditBox(fields({ width: '' }))).toBeNull()
    expect(parseEditBox(fields({ height: '' }))).toBeNull()
  })

  it('returns null for non-finite x or y ("Infinity")', () => {
    expect(parseEditBox(fields({ x: 'Infinity' }))).toBeNull()
    expect(parseEditBox(fields({ y: '-Infinity' }))).toBeNull()
  })

  it('returns null for a blank or whitespace-only x or y', () => {
    expect(parseEditBox(fields({ x: '' }))).toBeNull()
    expect(parseEditBox(fields({ y: '' }))).toBeNull()
    expect(parseEditBox(fields({ x: ' ' }))).toBeNull()
    expect(parseEditBox(fields({ y: ' ' }))).toBeNull()
    expect(parseEditBox(fields({ x: '\t \n' }))).toBeNull()
    expect(parseEditBox(fields({ y: '\t \n' }))).toBeNull()
    expect(parseEditBox(fields({ x: ' ', y: '' }))).toBeNull()
  })

  it('still accepts "0" and " 0 " for x and y', () => {
    expect(parseEditBox(fields({ x: '0' }))).toEqual({ x: 0, y: 20, width: 6, height: 4, shape: 'rectangle' })
    expect(parseEditBox(fields({ y: '0' }))).toEqual({ x: 10, y: 0, width: 6, height: 4, shape: 'rectangle' })
    expect(parseEditBox(fields({ x: ' 0 ' }))).toEqual({ x: 0, y: 20, width: 6, height: 4, shape: 'rectangle' })
    expect(parseEditBox(fields({ y: ' 0 ' }))).toEqual({ x: 10, y: 0, width: 6, height: 4, shape: 'rectangle' })
  })
})

describe('fieldsFromBox', () => {
  it('stringifies each number and keeps the shape', () => {
    expect(fieldsFromBox({ x: 13.31, y: 0, width: 2.5, height: 40, shape: 'circle' })).toEqual({
      x: '13.31', y: '0', width: '2.5', height: '40', shape: 'circle',
    })
  })

  it.each(['rectangle', 'circle'] as const)('round-trips through parseEditBox (%s)', shape => {
    const box = { x: 10.5, y: -2, width: 6, height: 0.25, shape }
    expect(parseEditBox(fieldsFromBox(box))).toEqual(box)
  })
})

describe('editReducer', () => {
  it('select from null sets the target and the stringified box', () => {
    expect(editReducer<number>(null, { type: 'select', target: 7, box: { x: 10, y: 20, width: 6, height: 4, shape: 'circle' } }))
      .toEqual({ target: 7, fields: { x: '10', y: '20', width: '6', height: '4', shape: 'circle' } })
  })

  it('select replaces an existing selection (other target, and the same target)', () => {
    const s = state({ x: '99' })
    expect(editReducer(s, { type: 'select', target: 8, box: { x: 1, y: 2, width: 3, height: 4, shape: 'rectangle' } }))
      .toEqual({ target: 8, fields: { x: '1', y: '2', width: '3', height: '4', shape: 'rectangle' } })
    const same = editReducer(s, { type: 'select', target: 7, box: { x: 10, y: 20, width: 6, height: 4, shape: 'rectangle' } })
    expect(same).toEqual({ target: 7, fields: { x: '10', y: '20', width: '6', height: '4', shape: 'rectangle' } })
    expect(same).not.toBe(s)
  })

  it('setField stores the raw string and leaves the other fields', () => {
    expect(editReducer(state(), { type: 'setField', field: 'x', value: '' })).toEqual(state({ x: '' }))
    expect(editReducer(state(), { type: 'setField', field: 'width', value: '1.' })).toEqual(state({ width: '1.' }))
  })

  it('setShape changes only the shape', () => {
    expect(editReducer(state(), { type: 'setShape', shape: 'circle' })).toEqual(state({ shape: 'circle' }))
  })

  it('applyBox stringifies the present keys and leaves absent ones untouched', () => {
    expect(editReducer(state({ width: '1.' }), { type: 'applyBox', box: { x: 12.5, y: 0 } }))
      .toEqual({ target: 7, fields: { x: '12.5', y: '0', width: '1.', height: '4', shape: 'rectangle' } })
    expect(editReducer(state(), { type: 'applyBox', box: { x: 1, y: 2, width: 3, height: 4 } }))
      .toEqual({ target: 7, fields: { x: '1', y: '2', width: '3', height: '4', shape: 'rectangle' } })
  })

  it('applyBoxIfTarget applies for a matching target', () => {
    expect(editReducer(state(), { type: 'applyBoxIfTarget', target: 7, box: { x: 13.31, y: 10.63 } }))
      .toEqual({ target: 7, fields: { x: '13.31', y: '10.63', width: '6', height: '4', shape: 'rectangle' } })
  })

  it('applyBoxIfTarget returns the identical state for a non-matching target or null state', () => {
    const s = state()
    expect(editReducer(s, { type: 'applyBoxIfTarget', target: 8, box: { x: 1 } })).toBe(s)
    expect(editReducer<number>(null, { type: 'applyBoxIfTarget', target: 7, box: { x: 1 } })).toBeNull()
  })

  it('applyBoxIfTarget compares object targets by identity', () => {
    const target = { type: 'bed' as const, id: 1 }
    const s: EditState<typeof target> = { target, fields: fields() }
    expect(editReducer(s, { type: 'applyBoxIfTarget', target: { type: 'bed', id: 1 }, box: { x: 1 } })).toBe(s)
    expect(editReducer(s, { type: 'applyBoxIfTarget', target, box: { x: 1 } })?.fields.x).toBe('1')
  })

  it('setField, setShape and applyBox on null state return null', () => {
    const none: EditState<number> = null
    expect(editReducer(none, { type: 'setField', field: 'x', value: '1' })).toBe(none)
    expect(editReducer(none, { type: 'setShape', shape: 'circle' })).toBe(none)
    expect(editReducer(none, { type: 'applyBox', box: { x: 1 } })).toBe(none)
  })

  it('clear returns null', () => {
    expect(editReducer(state(), { type: 'clear' })).toBeNull()
    expect(editReducer<number>(null, { type: 'clear' })).toBeNull()
  })

  it('never mutates its input (deep-frozen state)', () => {
    const s = deepFreeze(state())
    const snapshot = structuredClone(s)
    editReducer(s, { type: 'setField', field: 'x', value: '1' })
    editReducer(s, { type: 'setShape', shape: 'circle' })
    editReducer(s, { type: 'applyBox', box: { x: 1, y: 2, width: 3, height: 4 } })
    editReducer(s, { type: 'applyBoxIfTarget', target: 7, box: { x: 1 } })
    editReducer(s, { type: 'select', target: 8, box: { x: 1, y: 2, width: 3, height: 4, shape: 'circle' } })
    editReducer(s, { type: 'clear' })
    expect(s).toEqual(snapshot)
  })
})
