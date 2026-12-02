export type MoistureLevel = 'dry' | 'low' | 'good' | 'wet'

export function moistureLevel(pct: number): MoistureLevel {
  if (pct < 25) return 'dry'
  if (pct < 50) return 'low'
  if (pct < 75) return 'good'
  return 'wet'
}

export const LEVEL_LABELS: Record<MoistureLevel, string> = {
  dry: 'Dry',
  low: 'Low',
  good: 'Good',
  wet: 'Wet',
}
