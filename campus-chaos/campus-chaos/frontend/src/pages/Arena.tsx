import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { FileText, Pause, Play, SkipForward, Square, Zap } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { ProgressBar, type Progress } from '../parts/Progress'
import { api, ApiError, EFFECTS, getUser, go, incidentNames, named, simLabel, tod, vnd } from '../lib'
import { Gantt, type Actual } from '../parts/Gantt'
import { Backdrop } from '../parts/Backdrop'
import { KIND, Neuron, type Cell } from '../parts/Neuron'
import { Bar, Dialog, Num, Pick, Text } from '../parts/ui'
import { useBubbles } from '../parts/useBubbles'
import type { Message, Proposal, RunState } from '../reducer'
import { useRun } from '../store'
import type { RunEvent, Template } from '../types'
import { STATUS } from './Home'

const PHASE: Record<string, string> = { PLANNING: 'Lập kế hoạch', PREPARATION: 'Chuẩn bị', READINESS: 'Kiểm tra cuối', EVENT_DAY: 'Đang diễn ra sự kiện', POST_EVENT: 'Tổng kết' }
const PSTATUS: Record<Proposal['status'], string> = { review: 'Đang xin duyệt', human: 'Chờ bạn duyệt', approved: 'Đã duyệt', scheduled: 'Đang triển khai', applied: 'Đã thực hiện', rejected: 'Bị từ chối', qc: 'Không khả thi', failed: 'Không thực hiện được' }
const OVER = ['FINISHED', 'STOPPED', 'FAILED']

export function Arena({ id, at }: { id: string; at?: number }) {
  const run = useRun()
  const { open, close, seek } = run
  useEffect(() => { open(id, at); return close }, [id, at, open, close])
  const s = run.view, t = run.template
  const [selected, setSelected] = useState<string | null>(null)
  const [pair, setPair] = useState<[string, string] | null>(null)
  const [tab, setTab] = useState('talk')
  const [dialog, setDialog] = useState(false)
  const [error, setError] = useState('')
  const [playing, setPlaying] = useState(false), [hide, setHide] = useState(false)
  const { bubbles, waiting, pin, catchUp } = useBubbles(s.messages, run.cursor === null ? run.historyEnd : at && run.cursor === at ? at - 1 : 0)
  const replay = run.cursor !== null, over = OVER.includes(run.live.status)
  const [progress, setProgress] = useState<Progress | null>(null), [owner, setOwner] = useState<string | null>(null)
  const guest = !!owner && owner.toLowerCase() !== getUser().toLowerCase()
  useEffect(() => {
    if (over) return
    const ask = () => void api<{ progress?: Progress | null; user: string | null }>(`/api/runs/${id}/state`).then((r) => { setProgress(r.progress ?? null); setOwner(r.user) }).catch(() => {})
    ask()
    const timer = setInterval(ask, 5000)
    return () => clearInterval(timer)
  }, [id, over])
  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => {
      const { cursor, events } = useRun.getState()
      const next = (cursor ?? 0) + 1
      if (next > events.length) { setPlaying(false); return }
      seek(next)
    }, 220)
    return () => clearInterval(timer)
  }, [playing, seek])
  const links = useMemo(() => { const out: Record<string, number> = {}; for (const m of s.messages) { const k = [m.sender, m.recipient].sort().join('|'); out[k] = (out[k] ?? 0) + 1 } return out }, [s.messages])
  const command = async (name: string, body?: unknown) => { setError(''); try { await api(`/api/runs/${id}/${name}`, { method: 'POST', body: body ?? {} }) } catch (e) { setError(e instanceof ApiError ? e.errors.join('. ') : String(e)) } }
  const nextMessage = () => { const m = run.live.messages.find((x) => x.seq > (run.cursor ?? 0)); if (m) { setPlaying(false); seek(m.seq) } }
  if (run.loadError) return <main className="page"><p className="notice bad" role="alert">{run.loadError}</p></main>
  if (!t) return <main className="page"><p className="muted">Đang mở lần chạy…</p></main>
  const said = (text: string) => named(t, incidentNames(text, Object.values(s.incidents)))
  const now = simLabel(s.simS, t.open, t.prep_days), spawned = Object.keys(s.agents).length
  const alarmed = new Set(Object.values(s.incidents).filter((i) => i.status === 'open').map((i) => i.notify[0]))
  const cells: Cell[] = Object.values(s.agents).map((a) => ({ id: a.role, name: a.name, session: a.sessionId, busy: !!a.busy, failed: !!a.failed, alarmed: alarmed.has(a.role), status: a.failed ? 'lượt vừa rồi lỗi' : a.busy ? a.doing : a.kind === 'chaos' ? 'đang quan sát' : alarmed.has(a.role) ? 'có sự cố' : 'sẵn sàng' }))
  const signals = bubbles.map((m) => ({ id: m.id, from: m.sender, to: m.recipient, kind: m.kind, text: said(m.summary), discussion: m.discussion }))
  const justDone = run.live.status === 'FINISHED' && run.cursor === null && run.historyEnd > 0 && run.events.length > run.historyEnd && !hide
  const busy = Object.values(s.agents).filter((a) => a.busy && a.kind !== 'chaos')
  const line = s.status === 'FAILED' ? s.error : !s.teamReady ? `Đang tạo đội: ${spawned}/${s.expected || '…'} phiên` : busy.length ? busy.map((a) => `${a.name} ${a.doing}`).join(', ') : s.phase === 'POST_EVENT' && s.status === 'RUNNING' ? 'Đang viết báo cáo: thử từng cách sửa kế hoạch, khoảng 1 đến 2 phút' : s.chaosBusy ? 'Chaos đang tìm điểm yếu của kế hoạch' : s.status === 'FINISHED' ? 'Đã có báo cáo' : 'Mô phỏng đang chạy'
  return (
    <main className="arena">
      <div className="arena-bar">
        <div className="arena-title"><h1>{t.name}</h1><p aria-live="polite" className={s.status === 'FAILED' ? 'bad-text' : 'muted'}>{line}</p>{progress && !replay && !over && <ProgressBar p={progress} />}</div>
        <div className="clock"><b>{now.time}</b><span>{now.day}<br />{PHASE[s.phase]}</span></div>
        <div className="actions">
          <span className={`state ${s.status}`}>{replay ? 'Đang xem lại' : STATUS[s.status]}</span>
          {!over && guest && <span className="muted">Mô phỏng của {owner}, bạn đang xem</span>}
          {!over && !guest && <>
            {['PAUSED', 'PAUSING'].includes(run.live.status) ? <button className="secondary" onClick={() => void command('resume')}><Play size={16} aria-hidden />Chạy tiếp</button> : <button className="secondary" disabled={!['RUNNING', 'WAITING_HUMAN'].includes(run.live.status)} onClick={() => void command('pause')}><Pause size={16} aria-hidden />Tạm dừng</button>}
            {run.live.status === 'PAUSED' && <button className="secondary" onClick={() => void command('step')}>Chạy 1 bước</button>}
            <button className="secondary" onClick={() => setDialog(true)}><Zap size={16} aria-hidden />Thêm sự cố</button>
            <button className="quiet danger" onClick={() => { if (window.confirm('Dừng hẳn lần chạy này? Sẽ không có báo cáo.')) void command('stop') }}><Square size={14} aria-hidden />Dừng</button>
          </>}
          {run.live.status === 'FINISHED' && <button className="primary" onClick={() => go(`/runs/${id}/report`)}><FileText size={16} aria-hidden />Xem báo cáo</button>}
          {['FAILED', 'STOPPED'].includes(run.live.status) && <button className="primary" onClick={() => go(`/events/again?run=${id}`)}>Chạy lại</button>}
        </div>
      </div>
      {error && <p className="notice bad" role="alert">{error}</p>}
      {!over && !run.connected && run.historyEnd > 0 && <p className="notice warn">Mất kết nối, đang nối lại. Lần chạy vẫn tiếp tục trên máy chủ.</p>}
      <section className="stage" aria-label="Các ban đang trao đổi">
        <Backdrop scene="stars" />
        <Neuron cells={cells} links={links} signals={signals} selected={selected} onSelect={(r) => { setSelected(r); setPair(null) }} onPair={(p) => { setPair(p); setSelected(null); setTab('talk') }} pin={pin} />
        <p className="kinds" aria-label="Màu của xung">{Object.entries(KIND).map(([k, v]) => <span key={k} className={k}>{v}</span>)}</p>
        {justDone && <Finale id={id} name={t.name} close={() => setHide(true)} />}
        {waiting > 2 && <button className="catchup" onClick={catchUp}>Còn {waiting} tin, tới tin mới nhất</button>}
      </section>
      <Side {...{ s, tab, setTab, selected, setSelected, pair, setPair, id, setError, t }} />
      <section className="world" aria-label="Thế giới mô phỏng"><WorldStrip s={s} t={t} /></section>
      <Timeline events={run.events} cursor={run.cursor} live={!over} playing={playing} onSeek={(n) => { setPlaying(false); seek(n) }} onPlay={() => { if (run.cursor === null || run.cursor >= run.events.length) seek(1); setPlaying((p) => !p) }} onNext={nextMessage} />
      {dialog && <IncidentDialog t={t} onClose={() => setDialog(false)} onSend={async (b) => { await api(`/api/runs/${id}/incidents`, { body: b }); setDialog(false) }} />}
    </main>
  )
}

function Finale({ id, name, close }: { id: string; name: string; close: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  useGSAP(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    gsap.from('.finale-card', { y: 60, scale: 0.9, opacity: 0, duration: 0.7, ease: 'back.out(1.6)' })
    gsap.utils.toArray<HTMLElement>('.confetti i').forEach((el, i) => gsap.fromTo(el, { x: 0, y: 0, rotate: 0, opacity: 1 }, { x: gsap.utils.random(-420, 420), y: gsap.utils.random(-260, 260), rotate: gsap.utils.random(-400, 400), opacity: 0, duration: gsap.utils.random(1.4, 2.6), ease: 'power3.out', delay: i * 0.008 }))
  }, { scope: box })
  return <div className="finale" ref={box}><div className="confetti" aria-hidden>{Array.from({ length: 48 }, (_, i) => <i key={i} />)}</div>
    <div className="finale-card" role="status"><h2>{name} đã mô phỏng xong</h2><p>Báo cáo chi tiết đã sẵn sàng: phát hiện chính, đề xuất cải thiện và toàn bộ diễn biến.</p><div className="actions"><button className="primary big" onClick={() => go(`/runs/${id}/report`)}>Mở báo cáo</button><a className="button secondary" href={`/api/runs/${id}/report.docx`} download>Tải file Word</a><button className="quiet" onClick={close}>Ở lại xem</button></div></div></div>
}

function Side({ s, tab, setTab, selected, setSelected, pair, setPair, id, setError, t }: { s: RunState; tab: string; setTab: (v: string) => void; selected: string | null; setSelected: (v: string | null) => void; pair: [string, string] | null; setPair: (v: [string, string] | null) => void; id: string; setError: (v: string) => void; t: Template }) {
  const said = (text: string) => named(t, incidentNames(text, Object.values(s.incidents)))
  const name = (r: string) => s.agents[r]?.name ?? r
  const list = useRef<HTMLDivElement>(null)
  const [below, setBelow] = useState(0)
  const stuck = useRef(true), count = useRef(0)
  const messages = s.messages.filter((m) => (!selected || m.sender === selected || m.recipient === selected) && (!pair || (pair.includes(m.sender) && pair.includes(m.recipient))))
  useEffect(() => {
    const el = list.current
    if (!el || tab !== 'talk') return
    if (stuck.current) { el.scrollTop = el.scrollHeight; setBelow(0) } else if (messages.length > count.current) setBelow((b) => b + messages.length - count.current)
    count.current = messages.length
  }, [messages.length, tab])
  const groups = useMemo(() => { const out: { id: string; items: Message[] }[] = []; for (const m of messages) { if (out.at(-1)?.id === m.discussion) out.at(-1)!.items.push(m); else out.push({ id: m.discussion, items: [m] }) } return out }, [messages])
  const proposals = Object.values(s.proposals).filter((p) => !selected || p.actor === selected).reverse(), incidents = Object.values(s.incidents).reverse()
  const human = Object.values(s.proposals).filter((p) => p.status === 'human').length
  const decide = async (p: Proposal, yes: boolean) => { try { await api(`/api/runs/${id}/decisions/${p.id}/${yes ? 'approve' : 'reject'}`, { body: { reason: '' } }) } catch (e) { setError((e as Error).message) } }
  const agent = selected ? s.agents[selected] : null
  return (
    <aside className="side">
      <nav className="tabs" role="tablist">
        {([['talk', `Trao đổi (${messages.length})`], ['decisions', `Quyết định (${proposals.length})`], ['incidents', `Sự cố (${incidents.length})`], ['tasks', 'Việc']] as const).map(([k, l]) => <button role="tab" key={k} aria-selected={tab === k} onClick={() => setTab(k)}>{l}{k === 'decisions' && human > 0 && <i className="dot" aria-label="có quyết định chờ bạn" />}</button>)}
      </nav>
      {agent && <div className="inspector"><div><b>{agent.name}</b><p>{agent.objective}</p><small>{agent.turns} lượt làm việc{agent.failed ? `, lỗi: ${agent.failed}` : ''}</small></div><button className="quiet" onClick={() => setSelected(null)}>Bỏ lọc</button></div>}
      {pair && <div className="inspector"><b>{name(pair[0])} và {name(pair[1])}</b><button className="quiet" onClick={() => setPair(null)}>Xem tất cả</button></div>}
      <div className="side-body" ref={list} role="tabpanel" onScroll={(e) => { const el = e.currentTarget; stuck.current = el.scrollHeight - el.scrollTop - el.clientHeight < 60; if (stuck.current) setBelow(0) }}>
        {tab === 'talk' && (groups.length ? groups.map((g, i) => (
          <section className="talk-group" key={`${g.id}-${i}`} data-discussion-id={g.id}>
            <h3 className={s.discussions[g.id]?.incident ? 'hot' : ''}>{s.discussions[g.id]?.topic ? said(s.discussions[g.id].topic) : 'Trao đổi'}</h3>
            {g.items.map((m) => <article key={m.id} className={`say ${m.kind}`} data-message-id={m.id} data-discussion-id={m.discussion}><header><b>{name(m.sender)}</b> {KIND[m.kind]} <b>{name(m.recipient)}</b><time>{simLabel(m.simS, t.open, t.prep_days).time}</time></header><p>{said(m.summary)}</p>{m.content.trim() !== m.summary && <details><summary>Xem nguyên văn</summary><p>{said(m.content)}</p></details>}</article>)}
          </section>)) : <p className="muted">Chưa có tin nào. Các ban sẽ tự bắt đầu sau khi đội được tạo xong.</p>)}
        {tab === 'decisions' && (proposals.length ? proposals.map((p) => (
          <article className={`decision ${p.status}`} key={p.id}><header><b>{p.label}</b><span>{PSTATUS[p.status]}</span></header>
            <p className="params">{Object.entries(p.params).filter(([, v]) => v !== false).map(([, v]) => pretty(t, String(v))).join(', ')}{p.cost > 0 && `, ${vnd(p.cost)}`}</p>
            <p>{name(p.actor)}: {said(p.reason)}</p>{p.note && <p className="muted">{p.note}</p>}{p.warnings.map((w) => <p className="muted" key={w}>Lưu ý: {w}</p>)}
            {p.status === 'human' && <div className="actions"><button className="primary small" onClick={() => void decide(p, true)}>Đồng ý</button><button className="secondary small" onClick={() => void decide(p, false)}>Từ chối</button></div>}
          </article>)) : <p className="muted">Chưa có đề xuất nào.</p>)}
        {tab === 'incidents' && (incidents.length ? incidents.map((x) => <article className={`incident ${x.status}`} key={x.id}><header><b>{said(x.title)}</b><span>{x.status === 'open' ? 'Đang mở' : x.status === 'resolved' ? 'Đã xong' : 'Chưa xử lý được'}</span></header>
          <p className="muted">{simLabel(x.simS, t.open, t.prep_days).day} {simLabel(x.simS, t.open, t.prep_days).time}. {x.origin === 'chaos' ? 'Do Chaos đặt ra' : x.origin === 'manual' ? 'Do bạn thêm' : x.origin === 'scripted' ? 'Kịch bản có sẵn' : 'Tự phát sinh'}. {name(x.notify[0])} chủ trì.</p>
          {x.parents.length > 0 && <p className="muted">Kéo theo từ: {x.parents.map((p) => s.incidents[p]?.title ?? 'một quyết định trước đó').join(', ')}</p>}</article>) : <p className="muted">Chưa có sự cố.</p>)}
        {tab === 'tasks' && (Object.values(s.tasks).length ? Object.values(s.tasks).map((x) => <article key={x.id}><header><b>{name(x.department)}</b><span>{x.status === 'DONE' ? 'Xong' : 'Đang làm'}</span></header><p>{said(x.goal)}</p></article>) : <p className="muted">Director chưa giao việc.</p>)}
      </div>
      {below > 0 && tab === 'talk' && <button className="catchup" onClick={() => { stuck.current = true; list.current?.scrollTo({ top: list.current.scrollHeight }); setBelow(0) }}>{below} tin mới</button>}
    </aside>
  )
}
export function pretty(t: Template, v: string) {
  for (const g of [t.staff, t.activities, t.venues, t.equipment, t.budget.items]) { const x = g.find((i) => i.id === v); if (x) return x.name }
  return v === 'true' ? 'rút khỏi ca cũ' : v
}

function WorldStrip({ s, t }: { s: RunState; t: Template }) {
  const w = s.world, d0 = t.prep_days * 86400, open = tod(t.open)
  const actual: Record<string, Actual> = {}
  if (w) for (const a of t.activities) {
    const x = w.activities[a.id], status = s.activity[a.id] ?? x?.status ?? 'scheduled'
    if (!x) continue
    const started = tod(a.start) - open + x.delay_s
    actual[a.id] = { status, start: ['running', 'paused', 'done'].includes(status) ? started : null, end: status === 'done' ? Math.min(x.end - d0, s.simS - d0) : null }
  }
  const onDay = s.simS >= d0 - 1800
  return (
    <>
      <Gantt t={t} actual={actual} now={onDay ? s.simS - d0 : null} compact />
      <div className="venues">
        {!onDay && <p className="muted">Khách sẽ xuất hiện khi tới ngày sự kiện.{w || Object.keys(s.agents).length ? '' : ''}</p>}
        {onDay && w && t.venues.map((v) => {
          const x = w.venues[v.id], stations = t.activities.filter((a) => (a.kind === 'queue' || a.kind === 'supply') && a.venue === v.id && w.activities[a.id]?.status === 'running')
          return <div className="venue" key={v.id}><header><b>{v.name}</b><span>{x.people}/{x.capacity}</span></header><Bar value={x.people / Math.max(1, x.capacity)} bad={x.people > x.capacity * 0.95} label={`${v.name} ${x.people} trên ${x.capacity} người`} />
            {stations.map((a) => { const q = w.activities[a.id]; return <p key={a.id} className={(q.waiting ?? 0) > a.alert_threshold ? 'bad-text' : ''}>{a.name}: {q.waiting} chờ, {q.desks_open} quầy mở{q.stock != null ? `, còn ${q.stock} phần` : ''}</p> })}</div>
        })}
        {onDay && w && <div className="venue"><header><b>Chung</b></header><p>{w.arrived} khách đã đến, {w.left} đã về</p><p>Còn {vnd(w.budget.available)}</p>{w.equipment_down.map((e) => <p className="bad-text" key={e}>{pretty(t, e)} đang hỏng</p>)}{w.staff_absent.length > 0 && <p className="bad-text">Vắng: {w.staff_absent.map((x) => pretty(t, x)).join(', ')}</p>}</div>}
      </div>
    </>
  )
}

const MARK: Record<string, string> = { MESSAGE_SENT: 'm', INCIDENT_TRIGGERED: 'i', ACTION_APPLIED: 'a' }
function Timeline({ events, cursor, live, playing, onSeek, onPlay, onNext }: { events: RunEvent[]; cursor: number | null; live: boolean; playing: boolean; onSeek: (n: number | null) => void; onPlay: () => void; onNext: () => void }) {
  const total = events.length || 1, at = cursor ?? total
  const marks = useMemo(() => events.filter((e) => MARK[e.event_type]), [events])
  return (
    <section className="timeline" aria-label="Xem lại">
      <button className="secondary small" onClick={onPlay}>{playing ? <Pause size={15} aria-hidden /> : <Play size={15} aria-hidden />}{playing ? 'Dừng phát' : 'Phát lại'}</button><button className="secondary small" onClick={onNext}><SkipForward size={15} aria-hidden />Tin kế tiếp</button>
      <div className="track"><div className="marks" aria-hidden>{marks.map((e) => <i key={e.seq} className={MARK[e.event_type]} style={{ left: `${(e.seq / total) * 100}%` }} />)}</div>
        <input type="range" min={1} max={total} value={at} aria-label="Tua tới diễn biến" onChange={(e) => onSeek(Number(e.target.value))} /></div>
      <span className="legend"><i className="m" />tin nhắn<i className="i" />sự cố<i className="a" />hành động</span>
      {live && cursor !== null && <button className="primary small" onClick={() => onSeek(null)}>Về trực tiếp</button>}
    </section>
  )
}

function IncidentDialog({ t, onClose, onSend }: { t: Template; onClose: () => void; onSend: (b: unknown) => Promise<void> }) {
  const [type, setType] = useState('mark_staff_absent'), [target, setTarget] = useState(''), [title, setTitle] = useState(''), [amount, setAmount] = useState(0), [duration, setDuration] = useState(0), [when, setWhen] = useState(1), [error, setError] = useState('')
  const e = EFFECTS[type]
  const options: [string, string][] = e.target === 'all' ? [['all', 'Tất cả khách']] : e.target === 'budget' ? [['budget', 'Ngân sách']] : e.target === 'items' ? t.budget.items.map((x) => [x.id, x.name]) : e.target === 'speakers' ? t.activities.filter((a) => a.has_speaker).map((a) => [a.id, a.name]) : e.target === 'supply' ? t.activities.filter((a) => a.kind === 'supply').map((a) => [a.id, a.name]) : t[e.target].map((x) => [x.id, x.name])
  const chosen = options.some(([k]) => k === target) ? target : options[0]?.[0] ?? ''
  const send = async () => {
    setError('')
    try { await onSend({ title: title.trim() || `${e.label}: ${options.find(([k]) => k === chosen)?.[1] ?? ''}`, in_minutes: when, effects: [{ type, target: chosen, ...(e.amount ? { amount } : {}), ...(e.duration && duration ? { duration_min: duration } : {}) }] }) } catch (x) { setError(x instanceof ApiError ? x.errors.join('. ') : String(x)) }
  }
  return (
    <Dialog title="Thêm sự cố" onClose={onClose}>
      <Pick label="Chuyện gì xảy ra" value={type} options={Object.entries(EFFECTS).map(([k, v]) => [k, v.label])} onChange={setType} /><Pick label="Với ai, cái gì" value={chosen} options={options} onChange={setTarget} />
      <div className="grid">{e.amount && <Num label={e.amount} value={amount} onChange={setAmount} />}{e.duration && <Num label={e.duration} value={duration || null} onChange={setDuration} />}<Num label="Xảy ra sau (phút mô phỏng)" min={1} value={when} onChange={setWhen} /></div>
      <Text label="Tên gọi, có thể bỏ trống" value={title} onChange={setTitle} />
      {error && <p className="notice bad" role="alert">{error}</p>}<button className="primary" disabled={!chosen} onClick={() => void send()}>Đặt sự cố</button>
    </Dialog>
  )
}
