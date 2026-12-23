export type Kind = 'queue' | 'session' | 'supply' | 'open_area'
export interface Activity {
  id: string; name: string; kind: Kind; start: string; end: string; venue: string; appeal: number; staff: string[]; staff_needed: number; skill: string | null
  equipment: string[]; depends_on: string[]; has_speaker: boolean; is_gate: boolean; max_desks: number; service_seconds: number; service_jitter: number
  setup_seconds: number; alert_threshold: number; stock: number | null; unit_cost_vnd: number
}
export interface Department { id: string; name: string; mission: string; style: string; capabilities: string[] }
export interface Staff { id: string; name: string; team: string; skills: string[] }
export interface Venue { id: string; name: string; capacity: number }
export interface Equipment { id: string; name: string; venue: string; spares: number; power_source: string | null; repair_min: number; repair_cost_vnd: number }
export interface BudgetItem { id: string; name: string; planned_vnd: number; cuttable: boolean }
export interface Effect { type: string; target: string; duration_min?: number | null; amount?: number | null }
export interface Template {
  id: string; name: string; description: string; source_note: string; prep_days: number; open: string; close: string
  audience: { potential: number; target: number; expected_registrations: number; show_rate: number; arrival_peak: string; arrival_spread_min: number; patience_min: number }
  budget: { cap_vnd: number; items: BudgetItem[] }
  venues: Venue[]; equipment: Equipment[]; staff: Staff[]; activities: Activity[]; departments: Department[]
  incidents: { id: string; title: string; day: number; time: string; effects: Effect[]; only_if_running: string | null }[]
  risks: { type: string; probability: number }[]
  chaos: { mode: 'adaptive' | 'fixed' | 'off'; max_scenarios: number; max_effects: number; min_gap_min: number }
  success: { max_delay_min: number; max_wait_p95_min: number; min_attendance_ratio: number; max_unmet_ratio: number }
  agents: { max_calls: number; concurrency: number; timeout_s: number; max_retries: number; max_turns_per_discussion: number; human_approval: boolean }
  seed: number
}
export interface Meta { model: string; fake: boolean; problem: string | null; capabilities: Record<string, string>; required_roles: Record<string, string> }
export interface Warning { level: 'error' | 'warning' | 'info'; text: string; where: string }
export interface RunEvent {
  run_id: string; seq: number; event_id: string; event_type: string; sim_s: number; recorded_at: string; source?: string; target?: string; session_id?: string
  turn_id?: string; discussion_id?: string; task_id?: string; causation_id?: string; payload: Record<string, any>
}
export interface WorldActivity {
  status: string; venue: string; start: number; end: number; delay_s: number; present: number; attended: number; unmet: number
  waiting?: number; serving?: number; served?: number; abandoned?: number; desks_open?: number; stock?: number | null
}
export interface World {
  arrived: number; inside: number; left: number; free: number; registered: number; venues: Record<string, { people: number; capacity: number }>
  activities: Record<string, WorldActivity>; equipment_down: string[]; staff_absent: string[]; budget: { cap: number; funding: number; committed: number; spent: number; available: number }
}
export interface PlanCheck {
  runs: number; on_plan_rate: number; checks: Record<string, number>; warnings: Warning[]
  risks: { type: string; label: string; target: string; target_name: string; frequency: number; extra_minutes_lost: number | null; unresolved_rate: number }[]
  activities: { id: string; name: string; late_rate: number; cancelled_rate: number; delay_p90_min: number | null; attended_median: number }[]
  spread: Record<string, { p10: number | null; median: number | null; p90: number | null }>
}
export interface Result {
  checked_in: number; wait_p95_s: number | null; max_queue: number | null; abandoned: number | null; worst_delay_s: number; sessions_cancelled: number; unmet: number; unmet_ratio: number; budget: World['budget']
  guest_minutes_lost: number; checks: Record<string, boolean>; on_plan: boolean; attendance_ratio: number
  activities: { id: string; name: string; kind: Kind; status: string; planned_start: number; actual_start: number | null; actual_end: number | null; delay_s: number | null; attended: number; unmet: number }[]
}
export interface Insight { headline: string; story?: string; insights: { text: string; evidence_ids: string[] }[]; recommendations: { text: string; why?: string; evidence_ids: string[] }[] }
export interface Fix { verdict: string; id: string; title: string; cost: string; before: number; after: number; clear: boolean; clear_lost: boolean; saved: number; worsened: number; lost_before: number; lost_after: number }
export interface Deep {
  runs: number; rate: number; probed: number; failures: number; findings: { kind: string; big: string; title: string; detail: string }[]; fixes: Fix[]; blame: (Omit<Fix, 'verdict' | 'id' | 'title' | 'cost'> & { type: string; label: string; action: string })[]
  combo: { ids: string[]; before: number; after: number } | null; stress: { times: number; guests: number; rate: number; wait_min: number; breaks: string }[]; causes: { check: string; label: string; share: number }[]
  fragile: { id: string; kind: string; name: string; extra: number; hurt: string[]; missed?: string[]; breaks: boolean; extra_fixed?: number; safe_fixed?: boolean }[]
}
export interface Report {
  run_id: string; name: string; model: string; seed: number; chaos_mode: string; parent_run: string | null; source_note: string; target: number; result: Result; quiet: Result; no_reaction: Result
  incidents: { id: string; type_label: string; title: string; origin: string; origin_label: string; time: string; status: string; parents: string[]; minutes_open: number; minutes_to_response: number | null; seq: number; discussion: string | null; messages: number; actions: string[]; later_actions?: string[]; layer1_frequency: number | null; why: string | null }[]
  decisions: { proposal_id: string; action_id: string; actor: string; label: string; params: Record<string, unknown>; reason: string; cost: number; time: string; seq: number; outcome: string; note: string | null; discussion?: string | null }[]
  ripples?: Deep['findings']; unmodelled: { title: string; reason: string }[]; layer1: PlanCheck; deep: Deep; success: Template['success']; insight: Insight | null
  agents: { calls: number; messages: number; proposals: number; qc_rejected: number; actions_applied: number; agent_failures: number; input_tokens: number; output_tokens: number; ran_out_of_calls: boolean; wall_seconds: number }
}
