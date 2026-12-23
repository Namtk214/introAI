import { defineConfig } from '@playwright/test'

export default defineConfig({ testDir: 'tests-live', timeout: 2_400_000, workers: 1, use: { baseURL: process.env.BASE_URL ?? 'http://127.0.0.1:8000', viewport: { width: 1440, height: 900 } }, outputDir: 'test-results-live' })
