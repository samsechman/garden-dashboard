import { apiFetch, ApiError } from './client'

export interface FertilizerLog {
  id: number
  placement_id: number
  applied_date: string      // ISO date "YYYY-MM-DD"
  product_name: string
  quantity: number | null
  unit: string | null
  notes: string | null
  created_at: string
}

export interface FertilizerLogCreate {
  applied_date: string
  product_name: string
  quantity?: number
  unit?: string
  notes?: string
}

function _base(bedId: number, placementId: number): string {
  return `/beds/${bedId}/placements/${placementId}/fertilizer-logs`
}

export async function listFertilizerLogs(
  bedId: number,
  placementId: number,
): Promise<FertilizerLog[]> {
  const r = await apiFetch(_base(bedId, placementId))
  if (!r.ok) throw new ApiError(r.status, 'Failed to load fertilizer log.')
  return r.json()
}

export async function createFertilizerLog(
  bedId: number,
  placementId: number,
  body: FertilizerLogCreate,
): Promise<FertilizerLog> {
  const r = await apiFetch(_base(bedId, placementId), {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to save log entry.')
  }
  return r.json()
}

export async function deleteFertilizerLog(
  bedId: number,
  placementId: number,
  logId: number,
): Promise<void> {
  const r = await apiFetch(`${_base(bedId, placementId)}/${logId}`, {
    method: 'DELETE',
  })
  if (!r.ok) throw new ApiError(r.status, 'Failed to delete log entry.')
}
