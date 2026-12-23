import { describe, expect, it } from 'vitest'
import { absorb, empty, reduce } from './reducer'
import { named, simLabel, slug } from './lib'
import type { RunEvent, Template } from './types'

const ev = (seq: number, event_type: string, payload: Record<string, unknown>, more: Partial<RunEvent> = {}): RunEvent => ({ run_id: 'r', seq, event_id: `evt-${seq}`, event_type, sim_s: 0, recorded_at: '', payload, ...more })
const play = (events: RunEvent[]) => events.reduce(reduce, empty())
const ask = ev(3, 'MESSAGE_SENT', { message_id: 'm1', sender: 'logistics', recipient: 'hr', kind: 'REQUEST', content: 'Ai rảnh?' }, { discussion_id: 'd1' })
const spawn = (seq: number, role: string) => ev(seq, 'SESSION_SPAWNED', { role, name: role, session_id: `s-${role}`, kind: 'organizer' })

describe('luồng sự kiện', () => {
  it('ghép event đến lộn xộn, bỏ event trùng', () => {
    const pending = new Map<number, RunEvent>()
    let list: RunEvent[] = []
    for (const e of [ev(2, 'X', {}), ev(1, 'X', {}), ev(2, 'X', {}), ev(4, 'X', {}), ask]) list = absorb(list, pending, e)
    expect(list.map((e) => e.seq)).toEqual([1, 2, 3, 4])
  })
  it('mỗi tin chỉ hiện một lần, đánh dấu đã nhận không tạo bản sao', () => {
    const s = play([spawn(1, 'logistics'), spawn(2, 'hr'), ask, ask, ev(4, 'MESSAGE_RECEIVED', { message_id: 'm1' })])
    expect(s.messages).toHaveLength(1)
    expect(s.messages[0].received).toBe(true)
  })
  it('duyệt xong chưa đổi số quầy, chỉ đổi khi thế giới cập nhật', () => {
    const world = (seq: number, desks_open: number) => ev(seq, 'WORLD_STATE_UPDATED', { activities: { checkin: { desks_open } } })
    const base = [world(1, 1), ev(2, 'PROPOSAL_SUBMITTED', { proposal_id: 'p', action_id: 'a', label: 'Mở quầy', params: {}, reason: '', cost: 0 }), ev(3, 'DECISION_APPROVED', { proposal_id: 'p', reason: '' }), ev(4, 'ACTION_SCHEDULED', { action: 'a' })]
    const before = play(base)
    expect([before.world!.activities.checkin.desks_open, before.proposals.p.status]).toEqual([1, 'scheduled'])
    const after = play([...base, ev(5, 'ACTION_APPLIED', { action: 'a' }), world(6, 2)])
    expect([after.world!.activities.checkin.desks_open, after.proposals.p.status]).toEqual([2, 'applied'])
  })
  it('lượt cũ kết thúc muộn không tắt lượt mới', () => {
    const s = play([spawn(1, 'hr'), ev(2, 'AGENT_STARTED', { role: 'hr' }, { turn_id: 't1' }), ev(3, 'AGENT_STARTED', { role: 'hr' }, { turn_id: 't2' }), ev(4, 'AGENT_FINISHED', { role: 'hr' }, { turn_id: 't1' })])
    expect(s.agents.hr.busy).toBe('t2')
  })
})
describe('tiện ích', () => {
  it('tạo mã không dấu và không trùng', () => { expect(slug('Đêm nhạc Hội')).toBe('dem_nhac_hoi'); expect(slug('An ninh', ['an_ninh'])).toBe('an_ninh_2'); expect(slug('123')).toBe('muc') })
  it('đổi giờ mô phỏng ra ngày giờ', () => { expect(simLabel(0, '13:00', 14)).toEqual({ day: 'Trước 14 ngày', time: '13:00' }); expect(simLabel(14 * 86400 + 600, '13:00', 14)).toEqual({ day: 'Ngày sự kiện', time: '13:10' }) })
})

it('mã máy được đổi thành tên, chữ thường giữ nguyên', () => {
  const t = { staff: [{ id: 'tech_02', name: 'Technical 02' }], activities: [{ id: 'opening', name: 'Khai mạc' }], venues: [{ id: 'main_hall', name: 'Hội trường' }], equipment: [] } as unknown as Template
  expect(named(t, 'opening ở main_hall thiếu tech_02, openings và tech_021 thì không')).toBe('Khai mạc ở Hội trường thiếu Technical 02, openings và tech_021 thì không')
})
