import { apiFetch, ApiError } from './client'

export interface TokenResponse {
  access_token: string
  token_type: string
}

export async function login(username: string, password: string): Promise<TokenResponse> {
  const r = await apiFetch('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new ApiError(r.status, body.detail ?? 'Login failed.')
  }
  return r.json()
}

export async function register(username: string, password: string): Promise<void> {
  const r = await apiFetch('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new ApiError(r.status, body.detail ?? 'Registration failed.')
  }
}
