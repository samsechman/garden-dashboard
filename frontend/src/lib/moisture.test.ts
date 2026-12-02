import { describe, it, expect } from 'vitest'
import { moistureLevel, LEVEL_LABELS } from './moisture'

describe('moistureLevel', () => {
  it('is dry at 0', () => {
    expect(moistureLevel(0)).toBe('dry')
  })

  it('is dry just below 25 and low at 25', () => {
    expect(moistureLevel(24)).toBe('dry')
    expect(moistureLevel(25)).toBe('low')
  })

  it('is low just below 50 and good at 50', () => {
    expect(moistureLevel(49)).toBe('low')
    expect(moistureLevel(50)).toBe('good')
  })

  it('is good just below 75 and wet at 75', () => {
    expect(moistureLevel(74)).toBe('good')
    expect(moistureLevel(75)).toBe('wet')
  })

  it('is wet at 100', () => {
    expect(moistureLevel(100)).toBe('wet')
  })

  it('uses strict thresholds for fractional values', () => {
    expect(moistureLevel(24.9)).toBe('dry')
    expect(moistureLevel(74.9)).toBe('good')
  })
})

describe('LEVEL_LABELS', () => {
  it('has a display label for every level', () => {
    expect(LEVEL_LABELS).toEqual({ dry: 'Dry', low: 'Low', good: 'Good', wet: 'Wet' })
  })
})
