import { apiFetch, ApiError } from './client'
import type { Placement } from './garden'

export interface MoistureSummary {
  moisture_pct: number
  source: string
  read_at: string
}

export interface BedSummary {
  id: number
  name: string
  notes: string | null
  created_at: string
  placements: Placement[]
  moisture: MoistureSummary | null
}

export type RecKind = 'water' | 'no_water_rain' | 'cover_frost' | 'heat_stress' | 'fertilize' | 'zone_warning'
export type RecPriority = 'high' | 'medium' | 'low'

export interface Recommendation {
  kind: RecKind
  message: string
  priority: RecPriority
}

export interface PlacementRecommendations {
  placement_id: number
  bed_id: number
  plant_id: number
  plant_name: string
  recommendations: Recommendation[]
}

export interface BedRecommendations {
  bed_id: number
  bed_name: string
  placements: PlacementRecommendations[]
}

export interface DashboardData {
  beds: BedSummary[]
  recommendations: BedRecommendations[]
  generated_at: string
}

export async function getDashboard(): Promise<DashboardData> {
  const r = await apiFetch('/dashboard')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load dashboard.')
  return r.json()
}
