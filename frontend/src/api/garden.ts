import { apiFetch, ApiError } from './client'

export interface Bed {
  id: number
  name: string
  notes: string | null
  width_inches: number
  height_inches: number
  x_inches: number
  y_inches: number
  created_at: string
}

export interface Placement {
  id: number
  bed_id: number
  plant_id: number
  plant_name: string
  x_inches: number
  y_inches: number
  width_inches: number
  height_inches: number
  shape: 'rectangle' | 'circle'
  planted_date: string
  notes: string | null
  created_at: string
}

export interface Plant {
  id: number
  name: string
  days_between_watering: number
  moisture_threshold: number
  fertilizer_type: string
  fertilizer_interval_days: number
  zone_min: string
  zone_max: string
  frost_sensitive: boolean
  heat_sensitive: boolean
  notes: string
}

export interface BedWithPlacements extends Bed {
  placements: Placement[]
}

// ── Beds ──────────────────────────────────────────────────────────────────────

export async function listBeds(): Promise<Bed[]> {
  const r = await apiFetch('/beds')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load beds.')
  return r.json()
}

export async function createBed(body: {
  name: string
  width_inches: number
  height_inches: number
  x_inches?: number
  y_inches?: number
  notes?: string
}): Promise<Bed> {
  const r = await apiFetch('/beds', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to create bed.')
  }
  return r.json()
}

export async function updateBed(
  id: number,
  patch: {
    name?: string
    notes?: string
    width_inches?: number
    height_inches?: number
    x_inches?: number
    y_inches?: number
  },
): Promise<Bed> {
  const r = await apiFetch(`/beds/${id}`, {
    method: 'PUT',
    body: JSON.stringify(patch),
  })
  if (!r.ok) {
    const body = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, body.detail ?? 'Failed to update bed.')
  }
  return r.json()
}

export async function deleteBed(id: number): Promise<void> {
  const r = await apiFetch(`/beds/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new ApiError(r.status, 'Failed to delete bed.')
}

// ── Placements ────────────────────────────────────────────────────────────────

export async function listPlacements(bedId: number): Promise<Placement[]> {
  const r = await apiFetch(`/beds/${bedId}/placements`)
  if (!r.ok) throw new ApiError(r.status, 'Failed to load placements.')
  return r.json()
}

export async function createPlacement(
  bedId: number,
  body: {
    plant_id: number
    x_inches: number
    y_inches: number
    width_inches: number
    height_inches: number
    shape: 'rectangle' | 'circle'
    planted_date: string
    notes?: string
  },
): Promise<Placement> {
  const r = await apiFetch(`/beds/${bedId}/placements`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to add plant.')
  }
  return r.json()
}

export async function updatePlacement(
  bedId: number,
  placementId: number,
  body: {
    plant_id?: number
    x_inches?: number
    y_inches?: number
    width_inches?: number
    height_inches?: number
    shape?: 'rectangle' | 'circle'
    planted_date?: string
    notes?: string
  },
): Promise<Placement> {
  const r = await apiFetch(`/beds/${bedId}/placements/${placementId}`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to update plant.')
  }
  return r.json()
}

export async function deletePlacement(bedId: number, placementId: number): Promise<void> {
  const r = await apiFetch(`/beds/${bedId}/placements/${placementId}`, {
    method: 'DELETE',
  })
  if (!r.ok) throw new ApiError(r.status, 'Failed to remove plant.')
}

// ── Plant catalog ─────────────────────────────────────────────────────────────

export async function listPlants(): Promise<Plant[]> {
  const r = await apiFetch('/plants')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load plant catalog.')
  return r.json()
}
