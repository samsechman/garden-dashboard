import { expect, request, type APIRequestContext } from '@playwright/test'
import { BASE_URL, STORAGE_STATE } from '../env'

// Test-data setup through the real API (via the Vite /api proxy), with the
// saved session cookies and the X-CSRF-Token header the backend requires for
// mutating requests.

export interface Bed {
  id: number
  name: string
  width_inches: number
  height_inches: number
  x_inches: number
  y_inches: number
}

export interface Placement {
  id: number
  bed_id: number
  plant_id: number
  plant_name: string
}

export interface MoistureReading {
  moisture_pct: number
}

export class GardenApi {
  private readonly ctx: APIRequestContext
  private readonly csrf: string

  private constructor(ctx: APIRequestContext, csrf: string) {
    this.ctx = ctx
    this.csrf = csrf
  }

  static async create(): Promise<GardenApi> {
    const ctx = await request.newContext({ baseURL: BASE_URL, storageState: STORAGE_STATE })
    const { cookies } = await ctx.storageState()
    const csrf = cookies.find(c => c.name === 'csrf_token')?.value
    if (!csrf) throw new Error('[e2e] No csrf_token cookie in the saved session.')
    return new GardenApi(ctx, csrf)
  }

  async dispose(): Promise<void> {
    await this.ctx.dispose()
  }

  private async post<T>(path: string, data: unknown): Promise<T> {
    const r = await this.ctx.post(`/api${path}`, { data, headers: { 'X-CSRF-Token': this.csrf } })
    expect(r.status(), `POST ${path}: ${await r.text()}`).toBe(201)
    return r.json() as Promise<T>
  }

  private async get<T>(path: string): Promise<T> {
    const r = await this.ctx.get(`/api${path}`)
    expect(r.status(), `GET ${path}`).toBe(200)
    return r.json() as Promise<T>
  }

  createBed(bed: { name: string; width_inches: number; height_inches: number; x_inches: number; y_inches: number }) {
    return this.post<Bed>('/beds', bed)
  }

  async getBed(id: number): Promise<Bed> {
    const beds = await this.get<Bed[]>('/beds')
    const bed = beds.find(b => b.id === id)
    if (!bed) throw new Error(`[e2e] Bed ${id} not found.`)
    return bed
  }

  /** Places the catalog plant named `plantName` at the bed's top-left corner. */
  async createPlacement(bedId: number, plantName: string, size = { width_inches: 6, height_inches: 6 }) {
    const plants = await this.get<{ id: number; name: string }[]>('/plants')
    const plant = plants.find(p => p.name === plantName)
    if (!plant) throw new Error(`[e2e] Plant "${plantName}" not in the catalog.`)
    return this.post<Placement>(`/beds/${bedId}/placements`, {
      plant_id: plant.id,
      x_inches: 0,
      y_inches: 0,
      ...size,
      shape: 'rectangle',
      planted_date: new Date().toISOString().slice(0, 10),
    })
  }

  latestMoisture(bedId: number) {
    return this.get<MoistureReading | null>(`/beds/${bedId}/moisture/latest`)
  }
}
