import { apiFetch, ApiError } from './client'

export interface Container {
  id: number
  name: string
  plant_id: number | null
  plant_name: string | null
  planted_date: string | null
  shape: 'rectangle' | 'circle'
  x_inches: number
  y_inches: number
  width_inches: number
  height_inches: number
  notes: string | null
  created_at: string
}

// ── Containers ────────────────────────────────────────────────────────────────

export async function listContainers(): Promise<Container[]> {
  const r = await apiFetch('/containers')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load containers.')
  return r.json()
}

export async function createContainer(body: {
  name: string
  plant_id?: number
  planted_date?: string
  shape?: 'rectangle' | 'circle'
  x_inches?: number
  y_inches?: number
  width_inches: number
  height_inches: number
  notes?: string
}): Promise<Container> {
  const r = await apiFetch('/containers', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to create container.')
  }
  return r.json()
}

export async function updateContainer(
  id: number,
  patch: {
    name?: string
    plant_id?: number | null
    planted_date?: string | null
    shape?: 'rectangle' | 'circle'
    x_inches?: number
    y_inches?: number
    width_inches?: number
    height_inches?: number
    notes?: string
  },
): Promise<Container> {
  const r = await apiFetch(`/containers/${id}`, {
    method: 'PUT',
    body: JSON.stringify(patch),
  })
  if (!r.ok) {
    const b = await r.json().catch(() => ({})) as { detail?: string }
    throw new ApiError(r.status, b.detail ?? 'Failed to update container.')
  }
  return r.json()
}

export async function deleteContainer(id: number): Promise<void> {
  const r = await apiFetch(`/containers/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new ApiError(r.status, 'Failed to remove container.')
}
