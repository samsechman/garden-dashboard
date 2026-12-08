import { expect, test } from '@playwright/test'

test('login shows the Today screen', async ({ page }) => {
  await page.goto('/')

  await expect(page.getByRole('heading', { level: 1, name: 'Today' })).toBeVisible()

  // Bottom tab bar on the phone viewport: the Main nav with its four links,
  // sitting at the bottom edge of the screen.
  const nav = page.getByRole('navigation', { name: 'Main' })
  await expect(nav).toBeVisible()
  const links = nav.getByRole('link')
  await expect(links).toHaveText(['Today', 'Garden', 'Map', 'Settings'])
  const navBox = await nav.boundingBox()
  const viewport = page.viewportSize()
  expect(navBox).not.toBeNull()
  expect(viewport).not.toBeNull()
  expect(navBox!.y + navBox!.height).toBeGreaterThan(viewport!.height - 2)

  await expect(page.getByRole('heading', { level: 2, name: 'To do' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: 'Soil moisture' })).toBeVisible()

  // No API key and no location in the throwaway setup: weather degrades to a hint.
  const weather = page.locator('.weather-widget')
  await expect(weather.getByRole('heading', { name: 'Weather' })).toBeVisible()
  await expect(weather).toContainText(/Set your location in Settings|Add an OpenWeatherMap API key/)
})
