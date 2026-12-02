import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { todayISO, fmtRelative, fmtMonthDay, fmtMonthDayYear } from './dates'

describe('todayISO', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('returns the local date as YYYY-MM-DD with zero padding', () => {
    vi.setSystemTime(new Date(2026, 0, 5, 12, 0, 0)) // Jan 5, noon local
    expect(todayISO()).toBe('2026-01-05')
  })

  it('returns the local date late in the evening (when UTC may already be tomorrow)', () => {
    vi.setSystemTime(new Date(2026, 11, 31, 23, 30, 0)) // Dec 31, 11:30pm local
    expect(todayISO()).toBe('2026-12-31')
  })

  it('returns the local date just after midnight (when UTC may still be yesterday)', () => {
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30, 0)) // Jan 1, 12:30am local
    expect(todayISO()).toBe('2027-01-01')
  })
})

describe('fmtRelative', () => {
  const NOW = new Date(2026, 5, 15, 12, 0, 0)
  const SEC = 1000
  const MIN = 60 * SEC
  const HOUR = 60 * MIN
  const DAY = 24 * HOUR

  // Offsets are converted to absolute ISO instants (with Z), so results don't
  // depend on the machine's timezone.
  function ago(ms: number): string {
    return new Date(NOW.getTime() - ms).toISOString()
  }

  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(NOW)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('is "just now" at 0 and 59 seconds ago', () => {
    expect(fmtRelative(ago(0))).toBe('just now')
    expect(fmtRelative(ago(59 * SEC))).toBe('just now')
  })

  it('shows minutes from exactly 1 minute to 59 minutes', () => {
    expect(fmtRelative(ago(1 * MIN))).toBe('1m ago')
    expect(fmtRelative(ago(59 * MIN))).toBe('59m ago')
  })

  it('shows hours from exactly 60 minutes to 23h59m', () => {
    expect(fmtRelative(ago(60 * MIN))).toBe('1h ago')
    expect(fmtRelative(ago(23 * HOUR + 59 * MIN))).toBe('23h ago')
  })

  it('shows days from exactly 24 hours', () => {
    expect(fmtRelative(ago(24 * HOUR))).toBe('1d ago')
    expect(fmtRelative(ago(3 * DAY))).toBe('3d ago')
  })

  it('is "just now" for a timestamp in the future', () => {
    expect(fmtRelative(ago(-5 * MIN))).toBe('just now')
  })

  it('returns an empty string for an unparseable timestamp', () => {
    expect(fmtRelative('')).toBe('')
    expect(fmtRelative('garbage')).toBe('')
  })
})

// toLocaleDateString(undefined, …) depends on the runtime locale, so compare
// against the same formatting of a Date built with the local-time constructor.
// This checks that the "YYYY-MM-DD" string is read as a local calendar date
// (no off-by-one-day shift from UTC parsing) and that the right fields are shown.
describe('fmtMonthDay', () => {
  it('formats a date as short month and day, without the year', () => {
    const expected = new Date(2026, 2, 5).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
    expect(fmtMonthDay('2026-03-05')).toBe(expected)
    expect(fmtMonthDay('2026-03-05')).not.toContain('2026')
  })
})

describe('fmtMonthDayYear', () => {
  it('formats a date as short month, day, and year', () => {
    const expected = new Date(2026, 2, 5).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    })
    expect(fmtMonthDayYear('2026-03-05')).toBe(expected)
    expect(fmtMonthDayYear('2026-03-05')).toContain('2026')
  })

  it('keeps Jan 1 in the same year (no shift to the previous day)', () => {
    const expected = new Date(2026, 0, 1).toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    })
    expect(fmtMonthDayYear('2026-01-01')).toBe(expected)
    expect(fmtMonthDayYear('2026-01-01')).toContain('2026')
  })
})
