import { apiFetch, ApiError } from './client'

export interface MoistureReading {
  id: number
  bed_id: number
  moisture_pct: number
  source: string
  read_at: string
  created_at: string
}

export async function submitReading(
  bedId: number,
  moisturePct: number,
  readAt?: string,
): Promise<MoistureReading> {
  const body: Record<string, unknown> = { moisture_pct: moisturePct }
  if (readAt !== undefined) body.read_at = readAt
  const r = await apiFetch(`/beds/${bedId}/moisture`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new ApiError(r.status, data.detail ?? 'Failed to submit reading.')
  }
  return r.json()
}

export async function listReadings(bedId: number, limit = 50): Promise<MoistureReading[]> {
  const r = await apiFetch(`/beds/${bedId}/moisture?limit=${limit}`)
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new ApiError(r.status, data.detail ?? 'Failed to load readings.')
  }
  return r.json()
}

export async function getLatestReading(bedId: number): Promise<MoistureReading | null> {
  const r = await apiFetch(`/beds/${bedId}/moisture/latest`)
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    throw new ApiError(r.status, data.detail ?? 'Failed to load latest reading.')
  }
  return r.json()
}
