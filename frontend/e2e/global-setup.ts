import { spawn, type ChildProcess } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import fs from 'node:fs'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { chromium, expect } from '@playwright/test'
import {
  BACKEND_DIR,
  BACKEND_PORT,
  BASE_URL,
  FRONTEND_DIR,
  FRONTEND_PORT,
  STORAGE_STATE,
} from './env'

// Starts a throwaway backend (own port, SQLite file in a fresh temp dir) and a
// Vite dev server proxying /api to it, then registers and logs in a fresh
// account through the real UI and saves its cookies for every spec. The
// returned function is the global teardown: it stops both servers and deletes
// the temp dir and the saved session.

const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`
const START_TIMEOUT_MS = 60_000

/** Throws unless `child` resolves to a path strictly inside `parent`. */
function assertInside(child: string, parent: string, what: string): void {
  const rel = path.relative(parent, path.resolve(child))
  if (rel === '' || rel.startsWith('..') || path.isAbsolute(rel)) {
    throw new Error(`[e2e] Refusing to run: ${what} (${child}) is not inside ${parent}.`)
  }
}

function portInUse(port: number, host: string): Promise<boolean> {
  return new Promise(resolve => {
    const socket = net.connect({ port, host })
    socket.once('connect', () => { socket.destroy(); resolve(true) })
    socket.once('error', () => resolve(false))
  })
}

async function assertPortFree(port: number): Promise<void> {
  for (const host of ['127.0.0.1', '::1']) {
    if (await portInUse(port, host)) {
      throw new Error(
        `[e2e] Port ${port} is already in use (${host}). Stop whatever is listening there; ` +
          'the suite will not reuse an existing server.',
      )
    }
  }
}

/** Starts a child process, keeping its recent output to show if startup fails. */
function startProcess(
  name: string,
  command: string,
  args: string[],
  opts: { cwd: string; env: NodeJS.ProcessEnv },
): { child: ChildProcess; output: () => string } {
  const child = spawn(command, args, { ...opts, stdio: ['ignore', 'pipe', 'pipe'] })
  const lines: string[] = []
  const keep = (chunk: Buffer) => {
    lines.push(...chunk.toString().split('\n'))
    lines.splice(0, Math.max(0, lines.length - 40))
  }
  child.stdout?.on('data', keep)
  child.stderr?.on('data', keep)
  return { child, output: () => `--- last ${name} output ---\n${lines.join('\n')}` }
}

async function waitForHttp(
  url: string,
  proc: { child: ChildProcess; output: () => string },
  name: string,
): Promise<void> {
  const deadline = Date.now() + START_TIMEOUT_MS
  while (Date.now() < deadline) {
    if (proc.child.exitCode !== null) {
      throw new Error(`[e2e] ${name} exited with code ${proc.child.exitCode}.\n${proc.output()}`)
    }
    try {
      const r = await fetch(url)
      if (r.ok) return
    } catch {
      // not listening yet
    }
    await new Promise(resolve => setTimeout(resolve, 250))
  }
  throw new Error(`[e2e] ${name} did not answer ${url} within ${START_TIMEOUT_MS} ms.\n${proc.output()}`)
}

function stop(child: ChildProcess | undefined): Promise<void> {
  if (!child || child.exitCode !== null || child.signalCode !== null) return Promise.resolve()
  return new Promise(resolve => {
    const timer = setTimeout(() => { child.kill('SIGKILL') }, 5_000)
    child.once('exit', () => { clearTimeout(timer); resolve() })
    child.kill('SIGTERM')
  })
}

/** A Fernet key: url-safe base64 (with padding) of 32 random bytes. */
function fernetKey(): string {
  return randomBytes(32).toString('base64').replace(/\+/g, '-').replace(/\//g, '_')
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  // ── Temp dir + database path guard ─────────────────────────────────────────
  const tmpRoot = fs.realpathSync(os.tmpdir())
  const tmpDir = fs.mkdtempSync(path.join(tmpRoot, 'garden-e2e-'))
  const dbPath = path.join(tmpDir, 'e2e.db')
  assertInside(tmpDir, tmpRoot, 'the temp dir')
  assertInside(dbPath, tmpDir, 'the database path')

  let backend: ReturnType<typeof startProcess> | undefined
  let frontend: ReturnType<typeof startProcess> | undefined

  const teardown = async () => {
    await stop(frontend?.child)
    await stop(backend?.child)
    fs.rmSync(tmpDir, { recursive: true, force: true })
    fs.rmSync(STORAGE_STATE, { force: true })
    console.log(`[e2e] Removed throwaway dir ${tmpDir} (exists now: ${fs.existsSync(tmpDir)})`)
  }

  try {
    await assertPortFree(BACKEND_PORT)
    await assertPortFree(FRONTEND_PORT)

    // ── Backend ──────────────────────────────────────────────────────────────
    // cwd is the temp dir, so backend/.env is never read (pydantic-settings
    // loads ".env" relative to cwd) and relative paths land in the temp dir.
    // Every setting is passed explicitly; secrets are random per run.
    // E2E_PYTHON (e.g. in CI) names a Python that already has the backend
    // requirements installed; otherwise use the local backend/.venv.
    const python = process.env.E2E_PYTHON || path.join(BACKEND_DIR, '.venv', 'bin', 'python')
    if (!fs.existsSync(python)) {
      throw new Error(
        `[e2e] Backend Python not found at ${python}. Set E2E_PYTHON to a Python with the backend ` +
          'requirements installed, or create backend/.venv (see README "Local Development Setup").',
      )
    }
    const backendEnv: NodeJS.ProcessEnv = {
      PATH: process.env.PATH,
      HOME: process.env.HOME,
      PYTHONDONTWRITEBYTECODE: '1',
      ENV: 'development', // real rate limits; cookies without Secure over http
      SECRET_KEY: randomBytes(32).toString('hex'),
      JWT_SECRET_KEY: randomBytes(32).toString('hex'),
      FIELD_ENCRYPTION_KEY: fernetKey(),
      DATABASE_URL: `sqlite:///${dbPath}`,
      OPENWEATHER_API_KEY: '', // no third-party calls: weather degrades to "no key/location"
      ALLOWED_ORIGINS: BASE_URL,
      SSL_CERTFILE: '',
      SSL_KEYFILE: '',
      LOG_LEVEL: 'WARNING',
      LOG_FILE: path.join(tmpDir, 'logs', 'garden.log'),
      BACKUP_DIR: path.join(tmpDir, 'backups'),
    }
    backend = startProcess(
      'backend',
      python,
      ['-m', 'uvicorn', 'app.main:app', '--app-dir', BACKEND_DIR, '--host', '127.0.0.1', '--port', String(BACKEND_PORT)],
      { cwd: tmpDir, env: backendEnv },
    )
    await waitForHttp(`${BACKEND_URL}/health`, backend, 'backend')
    // The lifespan creates the tables on startup: the file must exist where we pointed it.
    if (!fs.existsSync(dbPath)) {
      throw new Error(`[e2e] Backend is up but ${dbPath} was not created; refusing to continue.\n${backend.output()}`)
    }
    console.log(`[e2e] Throwaway database: ${dbPath} (${fs.statSync(dbPath).size} bytes)`)

    // ── Vite dev server, proxying /api to the throwaway backend ──────────────
    frontend = startProcess(
      'vite',
      path.join(FRONTEND_DIR, 'node_modules', '.bin', 'vite'),
      ['--port', String(FRONTEND_PORT), '--strictPort', '--host', 'localhost'],
      { cwd: FRONTEND_DIR, env: { ...process.env, API_PROXY_TARGET: BACKEND_URL } },
    )
    await waitForHttp(BASE_URL, frontend, 'vite')

    // ── Register + log in once through the real UI, save the session ─────────
    const username = `e2e_${randomBytes(6).toString('hex')}`
    const password = randomBytes(24).toString('base64url') // never printed or stored
    const browser = await chromium.launch()
    try {
      const page = await browser.newPage({ baseURL: BASE_URL, viewport: { width: 390, height: 844 } })
      await page.goto('/')
      await page.getByRole('button', { name: 'Create one' }).click()
      await page.getByLabel(/^Username/).fill(username)
      await page.getByLabel(/^Password/).fill(password)
      await page.getByLabel(/^Confirm password/).fill(password)
      await page.getByRole('button', { name: 'Create account' }).click()
      await expect(page.getByRole('status')).toHaveText('Account created — please sign in.')

      await expect(page.getByLabel('Username')).toHaveValue(username)
      await page.getByLabel('Password').fill(password)
      await page.getByRole('button', { name: 'Sign in' }).click()
      await expect(page.getByRole('heading', { level: 1, name: 'Today' })).toBeVisible()

      fs.mkdirSync(path.dirname(STORAGE_STATE), { recursive: true })
      await page.context().storageState({ path: STORAGE_STATE })
    } finally {
      await browser.close()
    }
  } catch (err) {
    await teardown()
    throw err
  }

  return teardown
}
