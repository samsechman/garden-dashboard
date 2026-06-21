import { apiFetch, ApiError } from './client'

export const VALID_ZONES: readonly string[] = [
  '3a', '3b',
  '4a', '4b',
  '5a', '5b',
  '6a', '6b',
  '7a', '7b',
  '8a', '8b',
  '9a', '9b',
  '10a', '10b',
  '11a', '11b',
]

export interface SettingsData {
  username: string
  zone: string
  has_api_key: boolean
  location: string | null
}

export interface SettingsPatch {
  zone?: string
  /** undefined = leave unchanged, "" = clear, non-empty = replace */
  api_key?: string
  /** undefined = leave unchanged, "" = clear, non-empty = set */
  location?: string
}

export async function getSettings(): Promise<SettingsData> {
  const r = await apiFetch('/settings')
  if (!r.ok) throw new ApiError(r.status, 'Failed to load settings.')
  return r.json()
}

export async function patchSettings(patch: SettingsPatch): Promise<SettingsData> {
  const r = await apiFetch('/settings', {
    method: 'PATCH',
    body: JSON.stringify(patch),
  })
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new ApiError(r.status, body.detail ?? 'Failed to save settings.')
  }
  return r.json()
}
