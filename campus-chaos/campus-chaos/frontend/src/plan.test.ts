import { expect, it } from 'vitest'
import { gist, tod } from './lib'
import { autoAssign, PRESETS, resizeTeam, retime } from './plan'

it.each(PRESETS.map((p) => [p.id, p.build()] as const))('mẫu %s: đủ người, không trùng ca, không sai mã', (_, t) => {
  const ids = new Set(t.staff.map((s) => s.id)), venues = new Set(t.venues.map((v) => v.id))
  expect(ids.size).toBe(t.staff.length)
  for (const a of t.activities) {
    expect(venues.has(a.venue) && a.staff.every((s) => ids.has(s))).toBe(true)
    expect(a.staff.length).toBeGreaterThanOrEqual(Math.min(a.staff_needed, t.id === 'su_kien_moi' ? 1 : a.staff_needed))
    for (const b of t.activities) if (a !== b && tod(a.start) < tod(b.end) && tod(b.start) < tod(a.end)) expect(a.staff.filter((s) => b.staff.includes(s))).toEqual([])
  }
})
it('đổi giờ thì chương trình nằm gọn trong khung mới', () => {
  const t = PRESETS[0].build(); retime(t, '08:00', '11:00')
  for (const a of t.activities) expect(tod(a.start) >= tod('08:00') && tod(a.end) <= tod('11:00') && tod(a.end) > tod(a.start)).toBe(true)
})
it('giảm nhóm thì bỏ người chưa có ca trước', () => {
  const t = PRESETS[0].build(), before = t.staff.length
  resizeTeam(t, 'Volunteer', 6); expect(t.staff.length).toBe(before + 1)
  const busy = new Set(autoAssign(t).activities.flatMap((a) => a.staff)), next = autoAssign(t)
  resizeTeam(next, 'Volunteer', 5); expect([...busy].every((id) => next.staff.some((s) => s.id === id))).toBe(true)
})
it('rút tin dài thành một câu', () => {
  expect(gist('Trả lời msg-012: Còn 2 người rảnh. Chi tiết như sau')).toBe('Còn 2 người rảnh.')
  expect(gist('dài '.repeat(100)).length).toBeLessThan(113)
})
