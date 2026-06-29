import { apiFetch, ApiError } from './client'

export interface User {
  id: number
  username: string
  zone: string
  created_at: string
}

export async function login(username: string, password: string): Promise<User> {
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

export async function logout(): Promise<void> {
  await apiFetch('/auth/logout', { method: 'POST' })
}

export async function getMe(): Promise<User> {
  const r = await apiFetch('/auth/me')
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new ApiError(r.status, body.detail ?? 'Not authenticated.')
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
