import { defineConfig } from '@playwright/test'

// Máy chủ phải đang chạy. BASE_URL trỏ tới cổng 8001 (model giả) hoặc 8000 (AI thật).
export default defineConfig({ testDir: 'tests', timeout: 120_000, workers: 4, fullyParallel: true, use: { baseURL: process.env.BASE_URL ?? 'http://127.0.0.1:8001', viewport: { width: 1440, height: 900 }, actionTimeout: 15_000, extraHTTPHeaders: { 'X-User': encodeURIComponent('Người kiểm thử') }, storageState: { cookies: [], origins: [{ origin: new URL(process.env.BASE_URL ?? 'http://127.0.0.1:8001').origin, localStorage: [{ name: 'eventlab-user', value: 'Người kiểm thử' }] }] } }, outputDir: 'test-results' })
