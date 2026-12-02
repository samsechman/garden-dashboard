import { apiFetch, ApiError } from './client'

export interface RainfallLogCreate {
  rainfall_in: number
  logged_at?: string
}

export interface RainfallLogResponse {
  id: number
  bed_id: number
  rainfall_in: number
  source: string
  logged_at: string
  created_at: string
}

export async function submitRainfall(
  bedId: number,
  body: RainfallLogCreate,
): Promise<RainfallLogResponse> {
  const r = await apiFetch(`/beds/${bedId}/rainfall`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new ApiError(r.status, data.detail ?? 'Failed to log rainfall.')
  }
  return r.json()
}

export async function listRainfall(bedId: number, limit = 50): Promise<RainfallLogResponse[]> {
  const r = await apiFetch(`/beds/${bedId}/rainfall?limit=${limit}`)
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new ApiError(r.status, data.detail ?? 'Failed to load rainfall logs.')
  }
  return r.json()
}
