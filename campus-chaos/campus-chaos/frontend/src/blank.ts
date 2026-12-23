import type { Activity, Template } from './types'

export const newActivity = (id: string, name: string, venue: string, start: string, end: string, over: Partial<Activity> = {}): Activity => ({
  id, name, kind: 'session', start, end, venue, appeal: 0.8, staff: [], staff_needed: 1, skill: null, equipment: [], depends_on: [], has_speaker: false, is_gate: false, max_desks: 0, service_seconds: 45,
  service_jitter: 0.3, setup_seconds: 300, alert_threshold: 20, stock: null, unit_cost_vnd: 0, ...over,
})
export const blank = (): Template => ({
  id: 'su_kien_moi', name: 'Sự kiện mới', description: '', source_note: '', prep_days: 14, open: '08:00', close: '12:00',
  audience: { potential: 800, target: 100, expected_registrations: 140, show_rate: 0.75, arrival_peak: '08:15', arrival_spread_min: 15, patience_min: 30 },
  budget: { cap_vnd: 10000000, items: [{ id: 'venue', name: 'Thuê địa điểm', planned_vnd: 5000000, cuttable: false }] },
  venues: [{ id: 'main_hall', name: 'Hội trường', capacity: 150 }], equipment: [],
  staff: Array.from({ length: 5 }, (_, i) => ({ id: `team_0${i + 1}`, name: `Team 0${i + 1}`, team: 'Team', skills: [] })),
  activities: [
    newActivity('checkin', 'Check-in', 'main_hall', '08:00', '10:00', { kind: 'queue', is_gate: true, appeal: 1, staff: ['team_01', 'team_02'], staff_needed: 2, max_desks: 3 }),
    newActivity('main_session', 'Phiên chính', 'main_hall', '08:45', '10:15', { appeal: 0.95, staff: ['team_03'], has_speaker: true }),
  ],
  departments: [
    { id: 'director', name: 'Director', mission: 'Giữ mục tiêu chung, phân công và chốt phương án.', style: 'Chốt nhanh, nêu lý do.', capabilities: ['leadership'] },
    { id: 'finance', name: 'Finance', mission: 'Bảo vệ ngân sách.', style: 'Hỏi con số trước khi đồng ý.', capabilities: ['finance'] },
    { id: 'hr', name: 'HR', mission: 'Mỗi vị trí đủ người, không ai trùng ca.', style: 'Nêu người và giờ cụ thể.', capabilities: ['staffing'] },
    { id: 'logistics', name: 'Logistics', mission: 'Giữ luồng khách, quầy và phòng trơn tru.', style: 'Tính theo công suất.', capabilities: ['operations'] },
  ],
  incidents: [],
  risks: [{ type: 'staff_absent', probability: 0.05 }, { type: 'equipment_failure', probability: 0.05 }, { type: 'speaker_late', probability: 0.08 }, { type: 'speaker_cancel', probability: 0.02 }, { type: 'rain', probability: 0.15 }, { type: 'supply_short', probability: 0.1 }, { type: 'funding_cut', probability: 0.05 }],
  chaos: { mode: 'adaptive', max_scenarios: 3, max_effects: 2, min_gap_min: 30 },
  success: { max_delay_min: 10, max_wait_p95_min: 15, min_attendance_ratio: 0.9, max_unmet_ratio: 0.05 },
  agents: { max_calls: 160, concurrency: 3, timeout_s: 90, max_retries: 1, max_turns_per_discussion: 14, human_approval: false }, seed: 42,
})
