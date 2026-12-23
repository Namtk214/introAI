import { expect, test } from '@playwright/test'

// Dùng AI thật và tốn token. Chạy: BASE_URL=http://127.0.0.1:8000 npx playwright test -c playwright.live.config.ts
test('chạy thật từ web tới báo cáo', async ({ page, request }) => {
  const meta = await (await request.get('/api/meta')).json()
  expect(meta.fake).toBe(false)
  await page.goto('/events/gdg_devfest_hanoi_2026')
  await page.getByRole('button', { name: 'Bắt đầu mô phỏng' }).click()
  await page.getByRole('button', { name: 'Chạy ngay' }).click()
  await expect(page.locator('.agent')).toHaveCount(8, { timeout: 60_000 })
  const sessions = await page.locator('.agent').evaluateAll((els) => els.map((e) => e.getAttribute('data-session-id')))
  expect(new Set(sessions).size).toBe(8)
  const id = page.url().match(/run-[\w-]+/)![0]
  console.log('RUN', id)
  const bubble = page.locator('.bubble').first()
  await expect(bubble).toBeVisible({ timeout: 300_000 })
  const message = await bubble.getAttribute('data-message-id')
  await page.screenshot({ path: 'test-results-live/live-talk.png' })
  await expect(page.locator(`.side article[data-message-id="${message}"]`)).toHaveCount(1)
  await page.getByRole('tab', { name: /Sự cố/ }).click()
  await expect(page.locator('.incident').first()).toBeVisible({ timeout: 900_000 })
  await page.getByRole('tab', { name: /Trao đổi/ }).click()
  await page.waitForTimeout(25_000)
  await page.screenshot({ path: 'test-results-live/live-incident.png' })
  await page.getByRole('button', { name: 'Xem báo cáo' }).click({ timeout: 1_500_000 })
  await expect(page.getByRole('heading', { name: 'Phát hiện chính' })).toBeVisible()
  await page.screenshot({ path: 'test-results-live/live-report.png', fullPage: true })
})
