import { expect, test } from '@playwright/test'
import { GardenApi } from './helpers/api'

const BED_NAME = 'E2E Moisture Bed'

let api: GardenApi
test.beforeAll(async () => { api = await GardenApi.create() })
test.afterAll(async () => { await api.dispose() })

test('logging moisture from the dashboard updates it', async ({ page }) => {
  // Far from the map spec's bed so the two never collide.
  const bed = await api.createBed({ name: BED_NAME, width_inches: 24, height_inches: 12, x_inches: 0, y_inches: 200 })
  await api.createPlacement(bed.id, 'Lettuce')

  await page.goto('/')
  const card = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('heading', { level: 3, name: BED_NAME }) })
  await expect(card).toContainText('No moisture reading')
  await expect(card).toContainText('1 plant')
  await expect(card).toContainText('Lettuce')

  await card.getByRole('button', { name: `Log moisture for ${BED_NAME}` }).click()
  await card.getByRole('slider', { name: 'Moisture percentage' }).fill('30')
  await expect(card).toContainText('30%')
  // The save triggers a fresh dashboard fetch (refetch on onLogged).
  const dashboardRefetch = page.waitForResponse(
    r => new URL(r.url()).pathname === '/api/dashboard' && r.request().method() === 'GET',
  )
  await card.getByRole('button', { name: 'Save' }).click()
  expect((await dashboardRefetch).status()).toBe(200)

  await expect(card).toContainText('30% — Low')
  await expect(card.getByRole('button', { name: `Log moisture for ${BED_NAME}` })).toBeVisible()
  expect((await api.latestMoisture(bed.id))?.moisture_pct).toBe(30)

  // Still there after a reload (from the server, not local state).
  await page.reload()
  await expect(card).toContainText('30% — Low')
})
