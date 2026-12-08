import path from 'node:path'
import { fileURLToPath } from 'node:url'

// Fixed values shared by playwright.config.ts, the global setup and the specs.
// Ports differ from the dev defaults (8000 / 5173) so a running dev stack is
// never reused; the global setup refuses to start if either port is taken.

export const FRONTEND_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const BACKEND_DIR = path.resolve(FRONTEND_DIR, '..', 'backend')

export const BACKEND_PORT = 8765
export const FRONTEND_PORT = 5174
export const BASE_URL = `http://localhost:${FRONTEND_PORT}`

/** Session cookies of the throwaway account (git-ignored, deleted on teardown). */
export const STORAGE_STATE = path.join(FRONTEND_DIR, 'e2e', '.auth', 'state.json')
