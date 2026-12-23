import { blank, newActivity } from './blank'
import { slug, tod } from './lib'
import type { Activity, Template } from './types'

const hm = (s: number) => `${String(Math.floor(s / 3600)).padStart(2, '0')}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}`
const people = (team: string, n: number, skills: string[] = [], from = 1) => Array.from({ length: n }, (_, i) => { const k = String(from + i).padStart(2, '0'); return { id: slug(`${team} ${k}`), name: `${team} ${k}`, team, skills: [...skills] } })

export const PRESETS: { id: string; name: string; hint: string; build: () => Template }[] = [
  { id: 'talk', name: 'Hội thảo, tech talk', hint: 'Check-in, vài phiên nói, tea-break', build: () => make('Hội thảo mới', '13:00', '17:30', 200, (t) => {
    t.venues = [{ id: 'main_hall', name: 'Hội trường', capacity: 260 }, { id: 'lobby', name: 'Sảnh', capacity: 200 }]
    t.equipment = [gear('projector', 'Máy chiếu', 'main_hall'), gear('sound', 'Âm thanh', 'main_hall')]
    t.staff = [...people('Check-in', 4, ['checkin']), ...people('Technical', 2, ['technical']), ...people('Volunteer', 5)]
    const s = { equipment: ['projector', 'sound'], skill: 'technical', has_speaker: true, appeal: 0.9 }
    t.activities = [gate('Check-in', 'lobby', '13:00', '15:00', 3), newActivity('opening', 'Khai mạc', 'main_hall', '13:45', '14:00', { equipment: ['sound'], skill: 'technical', appeal: 0.95 }), newActivity('talk_1', 'Phiên 1', 'main_hall', '14:05', '14:50', s),
      food('Tea-break', 'lobby', '14:50', '15:20', 200, 25000), newActivity('talk_2', 'Phiên 2', 'main_hall', '15:25', '16:10', s), newActivity('talk_3', 'Phiên 3', 'main_hall', '16:15', '17:00', { ...s, appeal: 0.75 })]
  }) },
  { id: 'music', name: 'Đêm nhạc, festival', hint: 'Soát vé, sân khấu, quầy đồ ăn', build: () => make('Đêm nhạc mới', '18:00', '22:30', 600, (t) => {
    t.venues = [{ id: 'stage_area', name: 'Khu sân khấu', capacity: 900 }, { id: 'gate_area', name: 'Cổng soát vé', capacity: 400 }, { id: 'food_area', name: 'Khu ẩm thực', capacity: 300 }]
    t.equipment = [gear('main_sound', 'Dàn âm thanh', 'stage_area'), gear('lights', 'Dàn đèn', 'stage_area')]
    t.staff = [...people('Soát vé', 6, ['checkin']), ...people('Technical', 3, ['technical']), ...people('Volunteer', 8)]
    const s = { equipment: ['main_sound', 'lights'], skill: 'technical', has_speaker: true, staff_needed: 2, appeal: 0.95 }
    t.activities = [gate('Soát vé', 'gate_area', '18:00', '20:30', 6, 15), newActivity('open_act', 'Tiết mục mở màn', 'stage_area', '19:00', '19:40', { ...s, appeal: 0.8 }), newActivity('main_act', 'Nghệ sĩ chính', 'stage_area', '20:00', '21:15', s),
      newActivity('finale', 'Tiết mục kết', 'stage_area', '21:25', '22:10', s), food('Quầy nước', 'food_area', '18:30', '21:30', 500, 15000, 0.6)]
  }) },
  { id: 'fair', name: 'Hội chợ, triển lãm', hint: 'Gian hàng, khu trải nghiệm, minigame', build: () => make('Hội chợ mới', '09:00', '17:00', 400, (t) => {
    t.venues = [{ id: 'yard', name: 'Khu gian hàng', capacity: 500 }, { id: 'small_stage', name: 'Sân khấu nhỏ', capacity: 250 }]
    t.equipment = [gear('speaker_set', 'Loa sân khấu', 'small_stage')]
    t.staff = [...people('Đón khách', 4, ['checkin']), ...people('Technical', 2, ['technical']), ...people('Volunteer', 10)]
    t.activities = [gate('Đón khách', 'yard', '09:00', '15:00', 4, 20), newActivity('booths', 'Gian hàng', 'yard', '09:00', '17:00', { kind: 'open_area', staff_needed: 4, appeal: 0.95 }), newActivity('minigame', 'Minigame', 'yard', '10:00', '15:00', { kind: 'queue', max_desks: 2, service_seconds: 90, appeal: 0.5, staff_needed: 2 }),
      newActivity('show', 'Biểu diễn và trao giải', 'small_stage', '15:30', '16:30', { equipment: ['speaker_set'], skill: 'technical', has_speaker: true, appeal: 0.5 })]
    Object.assign(t.audience, { arrival_spread_min: 60 })
  }) },
  { id: 'workshop', name: 'Workshop nhỏ', hint: 'Một phòng, thực hành theo nhóm', build: () => make('Workshop mới', '08:30', '11:30', 50, (t) => {
    t.venues = [{ id: 'room', name: 'Phòng học', capacity: 60 }]
    t.equipment = [gear('projector', 'Máy chiếu', 'room'), gear('wifi', 'WiFi', 'room')]
    t.staff = [...people('Check-in', 2, ['checkin']), ...people('Trợ giảng', 3, ['technical']), ...people('Volunteer', 1)]
    const s = { equipment: ['projector', 'wifi'], skill: 'technical', appeal: 1, staff_needed: 2 }
    t.activities = [gate('Check-in', 'room', '08:30', '09:30', 2), newActivity('part_1', 'Phần 1', 'room', '09:00', '10:00', { ...s, has_speaker: true }), newActivity('part_2', 'Thực hành', 'room', '10:15', '11:15', s)]
    t.budget = { cap_vnd: 3000000, items: [{ id: 'materials', name: 'In ấn, vật tư', planned_vnd: 1500000, cuttable: true }] }
  }) },
  { id: 'empty', name: 'Tự dựng từ đầu', hint: 'Chỉ có check-in và một phiên', build: () => ({ ...blank(), name: '' }) },
]
const gear = (id: string, name: string, venue: string) => ({ id, name, venue, spares: 0, power_source: null, repair_min: 20, repair_cost_vnd: 300000 })
const gate = (name: string, venue: string, start: string, end: string, desks: number, seconds = 40) => newActivity('checkin', name, venue, start, end, { kind: 'queue', is_gate: true, appeal: 1, staff_needed: desks, max_desks: desks, service_seconds: seconds, skill: 'checkin' })
const food = (name: string, venue: string, start: string, end: string, stock: number, unit: number, appeal = 0.8) => newActivity('food', name, venue, start, end, { kind: 'supply', stock, unit_cost_vnd: unit, max_desks: 3, staff_needed: 2, service_seconds: 12, appeal })
function make(name: string, open: string, close: string, target: number, fill: (t: Template) => void): Template {
  const t = { ...blank(), id: slug(name), name, open, close }
  fill(t)
  t.audience = { ...t.audience, arrival_peak: hm(tod(open) + 25 * 60) }
  setTarget(t, target)
  return autoAssign(t)
}

/** Đặt số khách mục tiêu rồi suy ra số đăng ký cần có, kèm dư 10%. */
export function setTarget(t: Template, target: number) {
  const a = t.audience
  a.target = target
  a.expected_registrations = Math.min(8000, Math.max(1, Math.round((target * 1.1) / Math.max(a.show_rate, 0.05))))
  a.potential = Math.min(10000, Math.max(a.potential, a.expected_registrations * 5))
}
/** Đổi khung giờ: các hoạt động co giãn theo, làm tròn 5 phút. */
export function retime(t: Template, open: string, close: string) {
  const a = tod(t.open), b = tod(t.close), x = tod(open), y = tod(close)
  if (y - x < 1800) { t.open = open; t.close = close; return }
  const map = (s: string) => hm(Math.min(y, Math.max(x, Math.round((x + ((tod(s) - a) / (b - a)) * (y - x)) / 300) * 300)))
  for (const act of t.activities) { act.start = map(act.start); act.end = map(act.end); if (tod(act.end) <= tod(act.start)) act.end = hm(Math.min(y, tod(act.start) + 300)) }
  t.audience.arrival_peak = map(t.audience.arrival_peak); t.open = open; t.close = close
}
/** Xếp ca: ưu tiên đúng kỹ năng, không trùng giờ, chia đều việc. Việc cần kỹ năng xếp trước. */
export function autoAssign(old: Template): Template {
  const t = structuredClone(old), shifts = new Map<string, Activity[]>(t.staff.map((s) => [s.id, []]))
  const hours = (id: string) => shifts.get(id)!.reduce((sum, a) => sum + tod(a.end) - tod(a.start), 0)
  for (const a of t.activities) a.staff = []
  for (const a of [...t.activities].sort((x, y) => Number(!x.skill) - Number(!y.skill) || x.start.localeCompare(y.start))) {
    const free = t.staff.filter((s) => (!a.skill || s.skills.includes(a.skill)) && shifts.get(s.id)!.every((b) => tod(b.end) <= tod(a.start) || tod(b.start) >= tod(a.end)))
    free.sort((x, y) => (a.skill ? 0 : x.skills.length - y.skills.length) || hours(x.id) - hours(y.id))
    for (const s of free.slice(0, a.staff_needed)) { a.staff.push(s.id); shifts.get(s.id)!.push(a) }
    if (a.kind === 'queue' || a.kind === 'supply') a.max_desks = Math.max(a.max_desks, a.staff.length, 1)
  }
  return t
}
/** Tăng giảm số người của một nhóm; khi giảm thì bỏ người chưa có ca trước. */
export function resizeTeam(t: Template, team: string, count: number, skills?: string[]) {
  const group = t.staff.filter((s) => s.team === team), ids = new Set(t.staff.map((s) => s.id))
  for (let i = group.length; i < count; i++) {
    let n = i + 1
    while (t.staff.some((s) => s.name === `${team} ${String(n).padStart(2, '0')}`)) n++
    const name = `${team} ${String(n).padStart(2, '0')}`, id = slug(name, ids)
    ids.add(id); t.staff.push({ id, name, team, skills: [...(skills ?? group[0]?.skills ?? [])] })
  }
  const busy = new Set(t.activities.flatMap((a) => a.staff))
  const drop = new Set([...group].reverse().sort((a, b) => Number(busy.has(a.id)) - Number(busy.has(b.id))).slice(0, Math.max(0, group.length - count)).map((s) => s.id))
  if (drop.size) { t.staff = t.staff.filter((s) => !drop.has(s.id)); for (const a of t.activities) a.staff = a.staff.filter((s) => !drop.has(s)) }
}
