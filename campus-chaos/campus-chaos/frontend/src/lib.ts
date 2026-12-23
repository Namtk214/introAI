import { useSyncExternalStore } from 'react'
import type { Template } from './types'

export class ApiError extends Error {
  constructor(public status: number, public errors: string[]) { super(errors.join('\n')) }
}
let memory = ''
/** Tên người dùng, nhớ trong trình duyệt. Trình duyệt chặn lưu trữ thì chỉ nhớ tới khi đóng trang. */
export function getUser(): string { try { return localStorage.getItem('eventlab-user') ?? memory } catch { return memory } }
export function setUser(name: string) { memory = name; try { localStorage.setItem('eventlab-user', name) } catch { /* chỉ nhớ tạm */ } }
/** crypto.randomUUID chỉ có trên HTTPS hoặc localhost. */
export const uid = () => crypto.randomUUID?.() ?? Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')

export async function api<T>(path: string, init: { method?: string; body?: unknown; headers?: Record<string, string> } = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, { method: init.method ?? (init.body ? 'POST' : 'GET'), headers: { ...(init.body ? { 'Content-Type': 'application/json' } : {}), 'X-User': encodeURIComponent(getUser()), ...init.headers }, body: init.body ? JSON.stringify(init.body) : undefined })
  } catch {
    throw new ApiError(0, ['Không kết nối được máy chủ. Hãy thử tải lại trang sau ít phút.'])
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const d = data?.detail
    throw new ApiError(res.status, d?.errors ?? [typeof d === 'string' ? d : `Lỗi ${res.status}`])
  }
  return data as T
}

// Điều hướng tối giản dựa trên History API.
const listeners = new Set<() => void>()
const notify = () => listeners.forEach((f) => f())
if (typeof window !== 'undefined') window.addEventListener('popstate', notify)
export function go(path: string) { window.history.pushState(null, '', path); notify(); window.scrollTo(0, 0) }
export function useLocation() {
  return useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f) }, () => window.location.pathname + window.location.search)
}

export const vnd = (n: number) => `${Math.round(n).toLocaleString('vi-VN')} đ`
export const pct = (n: number) => `${Math.round(n * 100)}%`
export const tod = (s: string) => { const [h, m] = s.split(':').map(Number); return h * 3600 + m * 60 }
export const clock = (s: number) => `${String(Math.floor(s / 3600) % 24).padStart(2, '0')}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}`
export function simLabel(simS: number, open: string, prepDays: number) {
  const abs = simS + tod(open)
  const day = Math.floor(abs / 86400) - prepDays
  return { day: day === 0 ? 'Ngày sự kiện' : `Trước ${-day} ngày`, time: clock(((abs % 86400) + 86400) % 86400) }
}
/** Đổi mã sự cố như inc-003 thành tên sự cố. */
export const incidentNames = (text: string, all: { id: string; title: string }[]) => text.replace(/\binc-\d+\b/g, (x) => { const i = all.find((y) => y.id === x); return i ? `sự cố “${i.title}”` : x })
/** Đổi mã máy như tech_02 thành tên để người đọc hiểu. Bỏ qua hạng mục ngân sách vì mã trùng từ thường gặp. */
export function named(t: Template, text: string): string {
  const names = new Map([...t.staff, ...t.activities, ...t.venues, ...t.equipment, ...(t.departments ?? [])].filter((x) => x.id.length > 3).map((x) => [x.id, x.name]))
  return text.replace(/[a-z][a-z0-9_]*/g, (word, at: number) => (/[\p{L}\d_]/u.test(text[at - 1] ?? '') || /[\p{L}_-]/u.test(text[at + word.length] ?? '') ? word : names.get(word) ?? word))
}
const LEAD = /^\s*(?:(?:trả lời|phản hồi|ghi nhận|re)\s+(?:msg|task|inc)-\d+\s*[:,.\-–]*|(?:request|response|notification)\s*:|(?:msg|task|inc|prop)-\d+\s*(?:\([^)]*\))?\s*[:,\-–]*|(?:chào|hi)\s+[^,.:!]{2,24}[,.:!])\s*/i
/** Rút một tin dài thành một câu ngắn, dùng cho các lần chạy cũ mà AI chưa tự tóm tắt. */
export function gist(content: string, limit = 110) {
  let text = content.replace(/\s+/g, ' ').trim()
  for (;;) { const cut = text.replace(LEAD, ''); if (cut === text || !cut) break; text = cut }
  text = text.split(/(?<=[^\d\s][.!?])\s+/)[0]
  if (text.length > limit) text = text.slice(0, limit).replace(/\s\S*$/, '').replace(/[ ,;:(–-]+$/, '') + '…'
  return text.charAt(0).toUpperCase() + text.slice(1)
}
export function slug(name: string, taken: Iterable<string> = []) {
  const base = (name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^[^a-z]+|_+$/g, '') || 'muc').slice(0, 32)
  const used = new Set(taken)
  let id = base
  for (let i = 2; used.has(id); i++) id = `${base}_${i}`
  return id
}
export const CHECKS: Record<string, string> = { on_time: 'Đúng giờ', queue: 'Chờ vào cổng', attendance: 'Đủ khách', demand: 'Đủ chỗ', budget: 'Trong ngân sách' }
export const KINDS: Record<string, string> = { queue: 'Xếp hàng phục vụ', session: 'Phiên trong phòng', supply: 'Phát đồ có số lượng', open_area: 'Khu tự do ra vào' }
export const EFFECTS: Record<string, { label: string; target: 'staff' | 'equipment' | 'venues' | 'speakers' | 'activities' | 'supply' | 'items' | 'all' | 'budget'; duration?: string; amount?: string }> = {
  mark_staff_absent: { label: 'Nhân sự vắng mặt', target: 'staff', duration: 'Vắng trong (phút, bỏ trống là cả buổi)' },
  disable_equipment: { label: 'Thiết bị hỏng', target: 'equipment', duration: 'Hỏng trong (phút, bỏ trống là tới khi sửa)' },
  close_venue: { label: 'Địa điểm phải đóng', target: 'venues', duration: 'Đóng trong (phút)' },
  reduce_capacity: { label: 'Giảm sức chứa', target: 'venues', amount: 'Sức chứa mới' },
  speaker_absent: { label: 'Người dẫn chính vắng', target: 'speakers', duration: 'Đến muộn (phút, bỏ trống là hủy)' },
  delay_activity: { label: 'Hoạt động bị trễ', target: 'activities', duration: 'Trễ (phút)' },
  arrival_surge: { label: 'Khách đến dồn', target: 'all', duration: 'Dồn trong (phút)' },
  delay_arrivals: { label: 'Khách đến muộn', target: 'all', duration: 'Muộn tối đa (phút)' },
  reduce_stock: { label: 'Thiếu đồ phát', target: 'supply', amount: 'Số phần bị thiếu' },
  increase_cost: { label: 'Chi phí tăng', target: 'items', amount: 'Tăng thêm (đ)' },
  decrease_budget: { label: 'Nguồn tiền bị cắt', target: 'budget', amount: 'Bị cắt (đ)' },
}
