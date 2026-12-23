import { gist } from './lib'
import type { RunEvent, World } from './types'

export interface Agent { role: string; name: string; sessionId: string; kind: string; busy: string | null; doing: string; turns: number; failed: string | null; objective: string }
export interface Message { id: string; seq: number; simS: number; sender: string; recipient: string; kind: string; content: string; summary: string; replyTo: string | null; discussion: string; received: boolean }
export interface Proposal { id: string; seq: number; simS: number; actor: string; label: string; params: Record<string, unknown>; reason: string; cost: number; discussion?: string; actionId: string; status: 'review' | 'human' | 'approved' | 'scheduled' | 'applied' | 'rejected' | 'qc' | 'failed'; note: string; warnings: string[] }
export interface Incident { id: string; seq: number; simS: number; title: string; type: string; origin: string; severity: string; notify: string[]; targetName: string; parents: string[]; status: 'open' | 'resolved' | 'unresolved'; discussion?: string }
export interface Discussion { id: string; topic: string; incident: string | null; outcome: string | null }
export interface Task { id: string; department: string; goal: string; status: string }
export interface RunState {
  lastSeq: number; status: string; phase: string; simS: number; expected: number; teamReady: boolean; peer: { request: string; response: string } | null; calls: number; maxCalls: number; error: string | null
  agents: Record<string, Agent>; messages: Message[]; discussions: Record<string, Discussion>; tasks: Record<string, Task>; proposals: Record<string, Proposal>; incidents: Record<string, Incident>
  world: World | null; activity: Record<string, string>; chaosBusy: boolean; name: string; model: string; parentRun: string | null
}
export const empty = (): RunState => ({
  lastSeq: 0, status: 'STARTING', phase: 'PLANNING', simS: 0, expected: 0, teamReady: false, peer: null, calls: 0, maxCalls: 0, error: null, agents: {}, messages: [], discussions: {}, tasks: {}, proposals: {}, incidents: {},
  world: null, activity: {}, chaosBusy: false, name: '', model: '', parentRun: null,
})

const TOOLS: Record<string, string> = {
  send_message: 'đang soạn tin', assign_task: 'đang giao việc', review_proposal: 'đang xét duyệt', get_available_staff: 'đang xem ai rảnh', get_queue_stats: 'đang xem hàng chờ', check_equipment: 'đang kiểm tra thiết bị',
  read_metrics: 'đang đọc chỉ số', read_events: 'đang đọc diễn biến', submit_report: 'đang viết báo cáo', finish_turn: 'vừa xong lượt',
}
const STATUS_ACT: Record<string, string> = { ACTIVITY_STARTED: 'running', ACTIVITY_PAUSED: 'paused', ACTIVITY_RESUMED: 'running', ACTIVITY_ENDED: 'done', ACTIVITY_CANCELLED: 'cancelled', ACTIVITY_BLOCKED: 'blocked' }

/** Áp một event vào trạng thái. Hàm thuần: xem trực tiếp và xem lại dùng chung. */
export function reduce(s: RunState, e: RunEvent): RunState {
  if (e.seq <= s.lastSeq) return s
  const p = e.payload
  const n: RunState = { ...s, lastSeq: e.seq, simS: Math.max(s.simS, e.sim_s) }
  const agent = (role: string | undefined, change: Partial<Agent>) => { if (role && n.agents[role]) n.agents = { ...n.agents, [role]: { ...n.agents[role], ...change } } }
  const proposal = (id: string, change: Partial<Proposal>) => { if (n.proposals[id]) n.proposals = { ...n.proposals, [id]: { ...n.proposals[id], ...change } } }
  const byAction = (id: string) => Object.values(n.proposals).find((x) => x.actionId === id)?.id ?? ''
  switch (e.event_type) {
    case 'RUN_CREATED': n.name = p.name; n.model = p.model; n.maxCalls = p.max_calls; n.parentRun = p.parent_run; break
    case 'ROOT_STARTED': n.expected = p.expected; break
    case 'SESSION_SPAWNED': n.agents = { ...n.agents, [p.role]: { role: p.role, name: p.name, sessionId: p.session_id, kind: p.kind, busy: null, doing: '', turns: 0, failed: null, objective: p.objective } }; break
    case 'TEAM_READY': n.teamReady = true; break
    case 'STATUS_CHANGED': n.status = p.status; break
    case 'PHASE_CHANGED': n.phase = p.phase; break
    case 'PEER_EXCHANGE_CONFIRMED': n.peer = { request: p.request, response: p.response }; break
    case 'AGENT_STARTED': agent(p.role, { busy: e.turn_id ?? null, doing: 'đang suy nghĩ', failed: null, turns: (n.agents[p.role]?.turns ?? 0) + 1 }); if (p.role === 'chaos') n.chaosBusy = true; break
    case 'AGENT_FINISHED': case 'AGENT_FAILED':
      if (n.agents[p.role]?.busy === e.turn_id) agent(p.role, { busy: null, doing: '', failed: e.event_type === 'AGENT_FAILED' ? p.reason : null })
      if (p.role === 'chaos') n.chaosBusy = false
      break
    case 'TOOL_CALLED': agent(e.source, { doing: TOOLS[p.tool] ?? (String(p.tool).startsWith('propose_') && e.source !== 'chaos' ? 'đang đề xuất' : 'đang xem kế hoạch') }); break
    case 'MODEL_CALLED': n.calls = p.calls; break
    case 'MESSAGE_SENT': n.messages = [...n.messages, { id: p.message_id, seq: e.seq, simS: e.sim_s, sender: p.sender, recipient: p.recipient, kind: p.kind, content: p.content, summary: p.summary || gist(p.content), replyTo: p.reply_to, discussion: e.discussion_id ?? '', received: false }]; break
    case 'MESSAGE_RECEIVED': n.messages = n.messages.map((m) => (m.id === p.message_id ? { ...m, received: true } : m)); break
    case 'DISCUSSION_OPENED':
      n.discussions = { ...n.discussions, [e.discussion_id!]: { id: e.discussion_id!, topic: p.topic, incident: p.incident, outcome: null } }
      if (p.incident && n.incidents[p.incident]) n.incidents = { ...n.incidents, [p.incident]: { ...n.incidents[p.incident], discussion: e.discussion_id } }
      break
    case 'DISCUSSION_CLOSED': if (n.discussions[e.discussion_id!]) n.discussions = { ...n.discussions, [e.discussion_id!]: { ...n.discussions[e.discussion_id!], outcome: p.outcome } }; break
    case 'TASK_CREATED': n.tasks = { ...n.tasks, [p.task_id]: { id: p.task_id, department: p.department, goal: p.goal, status: p.status } }; break
    case 'TASK_UPDATED': if (n.tasks[p.task_id]) n.tasks = { ...n.tasks, [p.task_id]: { ...n.tasks[p.task_id], status: p.status } }; break
    case 'PROPOSAL_SUBMITTED':
      n.proposals = { ...n.proposals, [p.proposal_id]: { id: p.proposal_id, seq: e.seq, simS: e.sim_s, actor: e.source ?? '', label: p.label, params: p.params, reason: p.reason, cost: p.cost, discussion: e.discussion_id, actionId: p.action_id, status: 'review', note: '', warnings: p.warnings ?? [] } }
      break
    case 'HUMAN_APPROVAL_REQUESTED': proposal(p.proposal_id, { status: 'human' }); break
    case 'DECISION_APPROVED': proposal(p.proposal_id, { status: 'approved', note: p.reason }); break
    case 'DECISION_REJECTED': proposal(p.proposal_id, { status: 'rejected', note: p.reason }); break
    case 'QC_REJECTED': proposal(p.proposal_id, { status: 'qc', note: p.message }); break
    case 'ACTION_SCHEDULED': proposal(byAction(p.action), { status: 'scheduled' }); break
    case 'ACTION_APPLIED': proposal(byAction(p.action), { status: 'applied' }); break
    case 'ACTION_FAILED': proposal(byAction(p.action), { status: 'failed', note: p.message }); break
    case 'INCIDENT_TRIGGERED':
      n.incidents = { ...n.incidents, [p.incident]: { id: p.incident, seq: e.seq, simS: e.sim_s, title: p.title, type: p.type, origin: p.origin, severity: p.severity, notify: p.notify, targetName: p.target_name, parents: p.parents, status: 'open' } }
      break
    case 'INCIDENT_RESOLVED': case 'INCIDENT_UNRESOLVED':
      if (n.incidents[p.incident]) n.incidents = { ...n.incidents, [p.incident]: { ...n.incidents[p.incident], status: e.event_type === 'INCIDENT_RESOLVED' ? 'resolved' : 'unresolved' } }
      break
    case 'WORLD_STATE_UPDATED': n.world = p as World; break
    case 'RUN_FINISHED': case 'RUN_FAILED': case 'RUN_STOPPED':
      n.status = p.status; n.error = p.reason ?? null
      n.agents = Object.fromEntries(Object.entries(n.agents).map(([k, a]) => [k, { ...a, busy: null, doing: '' }]))
      break
  }
  if (STATUS_ACT[e.event_type]) n.activity = { ...n.activity, [p.activity]: STATUS_ACT[e.event_type] }
  return n
}

/** Ghép luồng đến lộn xộn hoặc trùng thành dãy liên tục. */
export function absorb(events: RunEvent[], pending: Map<number, RunEvent>, incoming: RunEvent): RunEvent[] {
  if (incoming.seq <= events.length) return events
  pending.set(incoming.seq, incoming)
  if (!pending.has(events.length + 1)) return events
  const next = events.slice()
  while (pending.has(next.length + 1)) { const e = pending.get(next.length + 1)!; pending.delete(e.seq); next.push(e) }
  return next
}
