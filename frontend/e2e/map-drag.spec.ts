import { expect, test, type Page } from '@playwright/test'
import { GardenApi } from './helpers/api'

// Regression: after a real mouse drag of a selected bed on the Garden Map, the
// click the browser fires on mouseup toggled the selection off and the dragged
// X/Y snapped back. Unit tests fake interact.js, so only a real browser covers it.

const BED = { name: 'E2E Map Bed', width_inches: 40, height_inches: 30, x_inches: 60, y_inches: 40 }
const PX_PER_INCH = 2 // GardenMapPage SCALE; the map is not CSS-scaled
const DRAG = { dx: 80, dy: 60 } // screen px → +40 in, +30 in; 100 px in all

let api: GardenApi
test.beforeAll(async () => { api = await GardenApi.create() })
test.afterAll(async () => { await api.dispose() })

const fieldNumber = async (page: Page, label: string) => Number(await page.getByLabel(label).inputValue())

/** The bed's <g role="button" aria-label="Bed {name}"> on the map (MapCanvas). */
const bedShape = (page: Page) => page.getByRole('button', { name: `Bed ${BED.name}` })
const editPanel = (page: Page) => page.getByText(`Edit ${BED.name}`)

test('dragging a bed on the map persists', async ({ page }) => {
  const bed = await api.createBed(BED)

  await page.goto('/#/garden-map') // HashRouter
  await bedShape(page).click()
  await expect(editPanel(page)).toBeVisible()
  await expect(page.getByLabel('X (inches)')).toHaveValue(String(BED.x_inches))
  await expect(page.getByLabel('Y (inches)')).toHaveValue(String(BED.y_inches))

  // Real mouse drag from the bed's center, in several steps.
  await bedShape(page).scrollIntoViewIfNeeded()
  const box = await bedShape(page).boundingBox()
  expect(box).not.toBeNull()
  const startX = box!.x + box!.width / 2
  const startY = box!.y + box!.height / 2
  await page.mouse.move(startX, startY)
  await page.mouse.down()
  await page.mouse.move(startX + DRAG.dx, startY + DRAG.dy, { steps: 12 })
  await page.mouse.up()

  // The click fired by mouseup must not deselect the bed or reset X/Y.
  await expect(editPanel(page)).toBeVisible()
  const expectedX = BED.x_inches + DRAG.dx / PX_PER_INCH
  const expectedY = BED.y_inches + DRAG.dy / PX_PER_INCH
  await expect.poll(() => fieldNumber(page, 'X (inches)')).toBeCloseTo(expectedX, 0)
  await expect.poll(() => fieldNumber(page, 'Y (inches)')).toBeCloseTo(expectedY, 0)
  const draggedX = await fieldNumber(page, 'X (inches)')
  const draggedY = await fieldNumber(page, 'Y (inches)')
  expect(draggedX).not.toBe(BED.x_inches)
  expect(draggedY).not.toBe(BED.y_inches)

  // Save is only there while the bed is still selected; it persists the drag.
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(editPanel(page)).toBeHidden()

  const saved = await api.getBed(bed.id)
  expect(saved.x_inches).toBeCloseTo(draggedX, 5)
  expect(saved.y_inches).toBeCloseTo(draggedY, 5)

  // After a reload the map shows the saved position.
  await page.reload()
  await bedShape(page).click()
  await expect(editPanel(page)).toBeVisible()
  await expect(page.getByLabel('X (inches)')).toHaveValue(String(saved.x_inches))
  await expect(page.getByLabel('Y (inches)')).toHaveValue(String(saved.y_inches))
})
