import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { ArrowLeft, ArrowRight, Check as Tick, Lightbulb, Minus, Play, Plus, Radar, Wand2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { newActivity } from '../blank'
import { api, ApiError, CHECKS, go, KINDS, pct, slug, tod, uid, vnd } from '../lib'
import { Backdrop } from '../parts/Backdrop'
import { Gantt } from '../parts/Gantt'
import { Findings, Fixes } from '../parts/Insights'
import { StartDialog } from '../parts/StartDialog'
import { Bar, Check, Multi, Num, Percent, Pick, Text, Time } from '../parts/ui'
import { autoAssign, PRESETS, resizeTeam, retime, setTarget } from '../plan'
import type { Activity, Deep, Department, Fix, Kind, Meta, PlanCheck, Template, Warning } from '../types'

const RISKS: Record<string, string> = { staff_absent: 'Mỗi nhân sự vắng mặt', equipment_failure: 'Mỗi thiết bị hỏng', speaker_late: 'Người dẫn đến muộn', speaker_cancel: 'Người dẫn hủy', rain: 'Mưa lớn, khách đến muộn', supply_short: 'Giao thiếu đồ phát', funding_cut: 'Bị cắt tài trợ 15%' }
const SUGGEST: [string, string, string, string[]][] = [
  ['Program', 'Giữ lịch chương trình đúng giờ và chất lượng nội dung.', 'Nghĩ tới tác động dây chuyền.', ['program']], ['Marketing', 'Đạt đủ số khách mục tiêu và giữ uy tín.', 'Chủ động, nghĩ từ góc nhìn của khách.', ['promotion']],
  ['Technical', 'Giữ thiết bị hoạt động, có phương án dự phòng.', 'Chính xác, nêu thời gian khắc phục.', ['technical']], ['Experience', 'Bảo vệ trải nghiệm của khách.', 'Lên tiếng khi khách phải chờ.', ['experience']],
  ['Analytics', 'Đọc số liệu và nói rõ mức chắc chắn.', 'Chỉ kết luận khi có số liệu.', ['analytics']], ['Security', 'Giữ an toàn cho khách và khu vực đông người.', 'Dứt khoát, ưu tiên an toàn.', []],
]
const KIND_HINT: Record<Kind, string> = { queue: 'Khách xếp hàng để được phục vụ, ví dụ check-in', session: 'Có giờ bắt đầu và số chỗ, ví dụ một buổi nói', supply: 'Phát đồ có số lượng, ví dụ tea-break', open_area: 'Ra vào tự do, ví dụ gian hàng' }
type Set = (change: (t: Template) => void) => void

const STEPS = [
  { id: 'kind', name: 'Loại sự kiện', ask: 'Bạn muốn mô phỏng sự kiện nào?', guide: 'Chọn loại gần giống nhất. Hệ thống điền sẵn chương trình, nhân sự và thiết bị thường gặp, bạn chỉ cần chỉnh lại.', color: '#1f4bff' },
  { id: 'basic', name: 'Tên và giờ', ask: 'Sự kiện tên gì, diễn ra lúc nào?', guide: 'Đổi khung giờ thì chương trình tự co giãn theo. Phần mô tả giúp các ban AI hiểu không khí sự kiện.', color: '#ff4f9a' },
  { id: 'guests', name: 'Khách', ask: 'Dự kiến bao nhiêu khách tham dự?', guide: 'Chỉ cần nhập mục tiêu, số đăng ký cần có được tính giúp bạn. Thường 20 đến 30% người đăng ký sẽ không đến.', color: '#17c795' },
  { id: 'places', name: 'Địa điểm', ask: 'Diễn ra ở đâu, dùng thiết bị gì?', guide: 'Ghi những thiết bị mà hỏng là phải dừng chương trình: máy chiếu, âm thanh, WiFi. Không cần ghi vật dụng nhỏ.', color: '#ffd43b' },
  { id: 'program', name: 'Chương trình', ask: 'Chương trình gồm những gì?', guide: 'Bấm vào một hoạt động để sửa. Nên chừa 5 đến 10 phút giữa hai phiên trong cùng phòng để có chỗ bù trễ.', color: '#1f4bff' },
  { id: 'team', name: 'Nhân sự', ask: 'Nhân sự gồm những ai?', guide: 'Chỉ cần số người mỗi nhóm, không cần tên thật. Sau đó bấm Tự xếp ca, hệ thống tự tránh trùng giờ và xếp đúng kỹ năng.', color: '#ff4f9a' },
  { id: 'departments', name: 'Các ban AI', ask: 'Những ban nào tham gia điều hành?', guide: 'Mỗi ban là một AI tự nói chuyện với ban khác. Bốn ban đầu luôn phải có. Thêm ban nào thì ban đó gánh bớt việc cho Director.', color: '#17c795' },
  { id: 'money', name: 'Ngân sách', ask: 'Ngân sách là bao nhiêu?', guide: 'Nên giữ lại ít nhất 5 đến 10% chưa chi. Khi có sự cố, các ban chỉ mua thêm được bằng khoản này.', color: '#ffd43b' },
  { id: 'ready', name: 'Sẵn sàng', ask: 'Xem lại trước khi mô phỏng', guide: 'Nên bấm Phân tích rủi ro trước. Phần này không tốn lượt AI, chỉ ra các điểm yếu và cho phép áp dụng cách sửa bằng một nút.', color: '#1f4bff' },
] as const
const CHAOS: [string, string, number][] = [['Không có', 'Chạy theo kế hoạch', 0], ['Nhẹ', 'Tối đa 1 sự cố', 1], ['Thực tế', 'Tối đa 3 sự cố', 3], ['Khắc nghiệt', 'Tối đa 6 sự cố', 6]]

export function Wizard({ id, fromRun, meta }: { id: string; fromRun: string | null; meta: Meta }) {
  const fresh = id === 'new' && !fromRun
  const [t, setT] = useState<Template | null>(null), [own, setOwn] = useState(false), [step, setStep] = useState(fresh ? 0 : STEPS.length - 1), [preset, setPreset] = useState('')
  const [errors, setErrors] = useState<string[]>([]), [warnings, setWarnings] = useState<Warning[]>([]), [message, setMessage] = useState(''), [saved, setSaved] = useState(false)
  const [check, setCheck] = useState<PlanCheck | null>(null), [deep, setDeep] = useState<Deep | null>(null), [applied, setApplied] = useState<string[]>([]), [busy, setBusy] = useState(''), [dirty, setDirty] = useState(false), [asking, setAsking] = useState(false)
  const intent = useRef<string | null>(null), locked = useRef(false), stage = useRef<HTMLDivElement>(null), way = useRef(1)
  useEffect(() => {
    const failed = (e: Error) => setMessage(e.message)
    if (fromRun) void api<Template>(`/api/runs/${fromRun}/template`).then(setT).catch(failed)
    else if (id === 'new') setT(PRESETS[0].build())
    else void api<{ own: boolean; template: Template }>(`/api/templates/${id}`).then((r) => { setT(r.template); setOwn(r.own) }).catch(failed)
  }, [id, fromRun])
  useEffect(() => {
    if (!t) return
    let live = true
    const timer = setTimeout(() => void api<{ errors: string[]; warnings: Warning[] }>('/api/templates/validate', { body: { template: t } }).then((r) => { if (live) { setErrors(r.errors); setWarnings(r.warnings) } }).catch(() => {}), 350)
    return () => { live = false; clearTimeout(timer) }
  }, [t])
  const loaded = !!t
  useGSAP(() => {
    if (!loaded || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    gsap.from('.ask > *', { x: 40 * way.current, opacity: 0, duration: 0.5, stagger: 0.06, ease: 'power3.out', clearProps: 'all' })
    gsap.from('.answer > *', { y: 26, opacity: 0, duration: 0.5, stagger: 0.04, ease: 'power3.out', clearProps: 'all', delay: 0.08 })
  }, { scope: stage, dependencies: [step, loaded] })
  useEffect(() => { document.querySelector('.steps [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' }) }, [step, loaded])
  const touch = (next: Template) => { intent.current = null; setDirty(true); setSaved(false); setCheck(null); setDeep(null); setT(next) }
  const set: Set = (change) => { intent.current = null; setDirty(true); setSaved(false); setCheck(null); setDeep(null); setT((old) => { const next = structuredClone(old!); change(next); return next }) }
  if (!t) return <main className="page"><p className="muted">{message || 'Đang tải kế hoạch…'}</p></main>

  const first = fresh ? 0 : 1, last = STEPS.length - 1, now = STEPS[step]
  const jump = (to: number) => { way.current = to >= step ? 1 : -1; setMessage(''); setStep(to); window.scrollTo({ top: 0 }) }
  const fail = (e: unknown) => setMessage(e instanceof ApiError ? e.errors.join('. ') : String(e))
  const start = async () => {
    if (locked.current) return
    locked.current = true; setBusy('run'); setMessage('')
    intent.current ??= uid()
    try {
      const headers = { 'Idempotency-Key': intent.current }
      const r = await api<{ run_id: string }>(fromRun ? `/api/runs/${fromRun}/fork` : '/api/runs', { body: { template: t }, headers })
      go(`/runs/${r.run_id}`)
    } catch (e) { fail(e) } finally { locked.current = false; setBusy('') }
  }
  const work = async (name: string, job: () => Promise<void>) => { setBusy(name); setMessage(''); try { await job() } catch (e) { fail(e) } finally { setBusy('') } }
  const quick = () => work('check', async () => setCheck(await api<PlanCheck>('/api/plan-checks', { body: { template: t, runs: 200 } })))
  const probe = () => work('deep', async () => { setApplied([]); setDeep(await api<Deep>('/api/plan-insights', { body: { template: t } })) })
  const apply = (f: Fix) => work('fix', async () => { const r = await api<{ template: Template }>('/api/plan-fixes', { body: { template: t, fixes: [f.id] } }); const keep = deep; touch(r.template); setDeep(keep); setApplied((a) => [...a, f.id]) })
  const save = () => work('save', async () => {
    const mine = structuredClone(t)
    if (!own) { const list = await api<{ id: string }[]>('/api/templates'); mine.id = slug(mine.name, list.map((x) => x.id)) }
    await api(`/api/templates/${mine.id}`, { method: 'PUT', body: { template: mine } }); setDirty(false); setSaved(true)
    if (!own) go(`/events/${mine.id}`)
  })
  const nameless = !t.name.trim()
  return (
    <main className="wizard">
      <Backdrop scene="shapes" tint={now.color} />
      <nav className="steps" aria-label="Các bước">{STEPS.map((s, i) => i >= first && <button key={s.id} className={i < step ? 'past' : ''} aria-current={i === step ? 'step' : undefined} onClick={() => jump(i)}><i aria-hidden>{i < step ? <Tick size={14} aria-hidden /> : i + 1 - first}</i><span>{s.name}</span></button>)}</nav>
      <div className="wizard-stage" ref={stage} key={now.id}>
        <header className="ask"><h1>{now.id === 'ready' && t.name ? t.name : now.ask}</h1><p className="guide"><Lightbulb size={20} aria-hidden /><span>{fromRun && now.id === 'ready' ? 'Sửa chỗ nào bạn muốn rồi chạy lại. Lần này gặp đúng các sự cố của lần trước để so sánh công bằng.' : now.guide}</span></p></header>
        <div className="answer">
          {now.id === 'kind' && <div className="choices">{PRESETS.map((p) => <button key={p.id} className="choice" aria-pressed={preset === p.id} onClick={() => { setPreset(p.id); touch(p.build()); jump(1) }}><b>{p.name}</b><span>{p.hint}</span></button>)}</div>}
          {now.id === 'basic' && <Basic t={t} set={set} />}
          {now.id === 'guests' && <Guests t={t} set={set} />}
          {now.id === 'places' && <Places t={t} set={set} />}
          {now.id === 'program' && <Activities t={t} set={set} />}
          {now.id === 'team' && <Team t={t} set={set} assign={() => touch(autoAssign(t))} />}
          {now.id === 'departments' && <Departments t={t} set={set} meta={meta} />}
          {now.id === 'money' && <Money t={t} set={set} />}
          {now.id === 'ready' && <Ready {...{ t, set, jump, warnings, check, deep, busy, applied, blocked: errors.length > 0, quick, probe, apply }} />}
        </div>
        {errors.length > 0 && now.id !== 'kind' && <div className="notice bad" role="alert"><b>Cần sửa trước khi chạy</b><ul>{errors.map((e) => <li key={e}>{e}</li>)}</ul></div>}
        {message && !asking && <p className="notice bad" role="alert">{message}</p>}
      </div>
      <footer className="wizard-foot">
        {step > first ? <button className="secondary" onClick={() => jump(step - 1)}><ArrowLeft size={18} aria-hidden />Quay lại</button> : <span />}
        <div className="progress" aria-hidden><i style={{ width: `${((step - first) / (last - first)) * 100}%` }} /></div>
        {step === last ? <>
          <button className="quiet" disabled={errors.length > 0 || nameless || !!busy || (own && !dirty)} onClick={() => void save()}>{saved || (own && !dirty) ? 'Đã lưu' : own ? 'Lưu' : 'Lưu thành sự kiện của tôi'}</button>
          <button className="primary big" disabled={errors.length > 0 || nameless || !!busy || !!meta.problem} onClick={() => { setMessage(''); setAsking(true) }}><Play size={18} aria-hidden />Bắt đầu mô phỏng</button>
        </> : <button className="primary big" disabled={now.id === 'basic' && nameless} onClick={() => jump(step + 1)}>Tiếp tục<ArrowRight size={18} aria-hidden /></button>}
      </footer>
      {asking && <StartDialog busy={busy === 'run'} error={message} onStart={() => void start()} onClose={() => setAsking(false)} />}
    </main>
  )
}

function Basic({ t, set }: { t: Template; set: Set }) {
  return <>
    <Text label="Tên sự kiện" value={t.name} placeholder="Ví dụ: DevFest mùa thu" onChange={(v) => set((d) => { d.name = v })} />
    <div className="grid"><Time label="Mở cửa" value={t.open} onChange={(v) => set((d) => retime(d, v, tod(v) < tod(d.close) ? d.close : '23:30'))} /><Time label="Đóng cửa" value={t.close} onChange={(v) => set((d) => { if (tod(v) > tod(d.open)) retime(d, d.open, v) })} />
      <Num label="Số ngày chuẩn bị" min={1} max={120} value={t.prep_days} onChange={(v) => set((d) => { d.prep_days = v })} /></div>
    <Text area label="Kể ngắn về sự kiện" value={t.description} placeholder="Dành cho ai, không khí thế nào, điều gì quan trọng nhất" onChange={(v) => set((d) => { d.description = v })} />
  </>
}

function Guests({ t, set }: { t: Template; set: Set }) {
  const a = t.audience, s = t.success
  return <>
    <Counter label="Khách mục tiêu" value={a.target} step={a.target >= 200 ? 50 : 10} max={5000} onChange={(v) => set((d) => setTarget(d, v))} big />
    <p className="fact">Cần khoảng <b>{a.expected_registrations.toLocaleString('vi-VN')} người đăng ký</b> vì chỉ chừng {pct(a.show_rate)} sẽ đến thật.</p>
    <div className="grid"><Percent label="Tỷ lệ đến thật" value={a.show_rate} onChange={(v) => set((d) => { d.audience.show_rate = v; setTarget(d, d.audience.target) })} /><Num label="Số đăng ký dự kiến" min={1} max={8000} value={a.expected_registrations} onChange={(v) => set((d) => { d.audience.expected_registrations = v; d.audience.potential = Math.max(d.audience.potential, v) })} /><Time label="Giờ đến đông nhất" value={a.arrival_peak} onChange={(v) => set((d) => { d.audience.arrival_peak = v })} /></div>
    <details className="more"><summary>Tinh chỉnh thêm</summary>
      <div className="grid"><Num label="Đến rải ra khoảng (phút)" value={a.arrival_spread_min} onChange={(v) => set((d) => { d.audience.arrival_spread_min = v })} /><Num label="Chờ tối đa trước khi bỏ về (phút)" min={1} value={a.patience_min} onChange={(v) => set((d) => { d.audience.patience_min = v })} /><Num label="Tệp khách tiềm năng" min={1} max={10000} value={a.potential} onChange={(v) => set((d) => { d.audience.potential = v })} /></div>
      <h3>Thế nào là đúng kế hoạch</h3>
      <div className="grid"><Num label="Phiên trễ không quá (phút)" value={s.max_delay_min} onChange={(v) => set((d) => { d.success.max_delay_min = v })} /><Num label="95% khách chờ cổng dưới (phút)" value={s.max_wait_p95_min} onChange={(v) => set((d) => { d.success.max_wait_p95_min = v })} />
        <Percent label="Số khách đạt ít nhất" value={s.min_attendance_ratio} onChange={(v) => set((d) => { d.success.min_attendance_ratio = v })} hint="So với mục tiêu" /><Percent label="Khách không vào được phiên tối đa" value={s.max_unmet_ratio} onChange={(v) => set((d) => { d.success.max_unmet_ratio = v })} /></div>
    </details>
  </>
}
function Counter({ label, value, step = 1, min = 1, max = 300, onChange, big }: { label: string; value: number; step?: number; min?: number; max?: number; onChange: (v: number) => void; big?: boolean }) {
  const move = (v: number) => onChange(Math.min(max, Math.max(min, v)))
  return <div className={`counter ${big ? 'big' : ''}`}><button type="button" aria-label={`Bớt ${label}`} disabled={value <= min} onClick={() => move(value - step)}><Minus size={18} aria-hidden /></button><input type="number" aria-label={label} min={min} max={max} value={value} onChange={(e) => move(Number(e.target.value) || min)} /><button type="button" aria-label={`Thêm ${label}`} disabled={value >= max} onClick={() => move(value + step)}><Plus size={18} aria-hidden /></button></div>
}

function Team({ t, set, assign }: { t: Template; set: Set; assign: () => void }) {
  const [name, setName] = useState(''), teams = [...new Set(t.staff.map((s) => s.team))]
  const skills = [...new Set([...t.staff.flatMap((s) => s.skills), ...t.activities.flatMap((a) => a.skill ? [a.skill] : [])])]
  const short = t.activities.filter((a) => a.staff.length < a.staff_needed), busy = new Set(t.activities.flatMap((a) => a.staff)), spare = t.staff.filter((s) => !busy.has(s.id)).length
  return <>
    <div className="teams">{teams.map((team) => { const group = t.staff.filter((s) => s.team === team); return <article key={team || 'chung'}><h3>{team || 'Chưa có nhóm'}</h3><Counter label={`người nhóm ${team}`} value={group.length} min={teams.length > 1 ? 0 : 1} onChange={(v) => set((d) => resizeTeam(d, team, v))} />
      {skills.length > 0 && <div className="skills" role="group" aria-label={`Kỹ năng nhóm ${team}`}>{skills.map((k) => { const has = group.length > 0 && group.every((s) => s.skills.includes(k)), some = group.some((s) => s.skills.includes(k)); return <button type="button" key={k} aria-pressed={has} className={some && !has ? 'some' : ''} onClick={() => set((d) => { for (const s of d.staff) if (s.team === team) s.skills = has ? s.skills.filter((x) => x !== k) : [...new Set([...s.skills, k])] })}>{k}</button> })}</div>}</article> })}
      <form className="add-team" onSubmit={(e) => { e.preventDefault(); if (name.trim()) { set((d) => resizeTeam(d, name.trim(), t.staff.filter((s) => s.team === name.trim()).length + 2, [])); setName('') } }}><input aria-label="Tên nhóm mới" placeholder="Tên nhóm mới" value={name} onChange={(e) => setName(e.target.value)} /><button className="secondary small" disabled={!name.trim()}><Plus size={16} aria-hidden />Thêm nhóm</button></form></div>
    <div className="assign"><button className="primary" onClick={assign}><Wand2 size={18} aria-hidden />Tự xếp ca</button><p className={short.length ? 'bad-text' : 'good-text'}>{short.length ? `Còn thiếu người: ${short.map((a) => `${a.name} (${a.staff.length}/${a.staff_needed})`).join(', ')}` : `Mọi hoạt động đủ người, còn ${spare} người dự phòng.`}</p></div>
    <details className="more"><summary>Sửa từng người</summary><StaffTable t={t} set={set} /></details>
  </>
}

function Ready({ t, set, jump, warnings, check, deep, busy, applied, blocked, quick, probe, apply }: { t: Template; set: Set; jump: (n: number) => void; warnings: Warning[]; check: PlanCheck | null; deep: Deep | null; busy: string; applied: string[]; blocked: boolean; quick: () => void; probe: () => void; apply: (f: Fix) => void }) {
  const serious = warnings.filter((w) => w.level !== 'info'), planned = t.budget.items.reduce((s, i) => s + i.planned_vnd, 0), level = t.chaos.mode === 'off' ? 0 : t.chaos.max_scenarios
  const at = (id: string) => STEPS.findIndex((s) => s.id === id)
  const cards: [string, string, string][] = [['basic', `${t.open} – ${t.close}`, `Chuẩn bị ${t.prep_days} ngày`], ['guests', `${t.audience.target.toLocaleString('vi-VN')} khách`, `${t.audience.expected_registrations.toLocaleString('vi-VN')} đăng ký dự kiến`], ['places', `${t.venues.length} địa điểm`, `${t.equipment.length} thiết bị`], ['program', `${t.activities.length} hoạt động`, `${t.activities.filter((a) => a.has_speaker).length} phiên có người dẫn`],
    ['team', `${t.staff.length} người`, `${t.staff.filter((s) => !t.activities.some((a) => a.staff.includes(s.id))).length} người dự phòng`], ['departments', `${t.departments.length} ban AI`, t.departments.map((d) => d.name).join(', ')], ['money', vnd(t.budget.cap_vnd), planned > t.budget.cap_vnd ? `vượt ${vnd(planned - t.budget.cap_vnd)}` : `còn dự phòng ${vnd(t.budget.cap_vnd - planned)}`]]
  return <>
    <div className="recap">{cards.map(([id, main, sub]) => <button key={id} onClick={() => jump(at(id))} aria-label={`Sửa ${STEPS[at(id)].name}: ${main}`}><span>{STEPS[at(id)].name}</span><b>{main}</b><small>{sub}</small></button>)}</div>
    {serious.length > 0 && <div className="notice warn"><b>Nhìn trên giấy đã thấy {serious.length} chỗ đáng lo</b><ul>{serious.map((w) => <li key={w.text}>{w.text}</li>)}</ul></div>}
    <section className="probe"><div><h2>Kiểm tra kế hoạch trước khi mô phỏng</h2><p>Chạy thử hàng nghìn lần bằng máy tính, không tốn lượt AI.</p></div><div className="actions"><button className="secondary" disabled={blocked || !!busy} onClick={quick}>{busy === 'check' ? 'Đang chạy 200 lần…' : 'Kiểm tra nhanh'}</button><button className="primary" disabled={blocked || !!busy} onClick={probe}><Radar size={18} aria-hidden />{busy === 'deep' ? 'Đang thử từng tình huống, khoảng 1 phút…' : 'Phân tích rủi ro'}</button></div>
      {busy === 'deep' && <div className="scan" aria-hidden />}
    </section>
    {check && <QuickResult check={check} />}
    {deep && <><section aria-label="Điểm yếu tìm được"><Findings items={deep.findings} /></section><section><h2>Sửa thử thì được gì</h2>{applied.length > 0 && <p className="notice">Đã áp dụng {applied.length} cách sửa vào kế hoạch. Bấm Phân tích rủi ro lần nữa để xem kết quả mới.</p>}<Fixes deep={{ ...deep, fixes: deep.fixes.filter((f) => !applied.includes(f.id)) }} onApply={apply} busy={!!busy || blocked} /></section></>}
    <section><h2>Mức độ sự cố</h2>
      {t.chaos.mode === 'fixed' ? <p className="muted">Kế hoạch này đang dùng {t.incidents.length} sự cố đặt sẵn. <button className="cite" onClick={() => set((d) => { d.chaos.mode = 'adaptive' })}>Để Chaos tự chọn sự cố</button></p> : <div className="choices small">{CHAOS.map(([label, hint, n]) => <button className="choice" key={label} aria-pressed={n === level || (n === 6 && level > 3)} onClick={() => set((d) => { d.chaos.mode = n ? 'adaptive' : 'off'; if (n) d.chaos.max_scenarios = n })}><b>{label}</b><span>{hint}</span></button>)}</div>}
      <Check label="Hỏi tôi trước khi thực hiện mỗi quyết định" value={t.agents.human_approval} onChange={(v) => set((d) => { d.agents.human_approval = v })} />
      <details className="more"><summary>Tinh chỉnh rủi ro và AI</summary><Risks t={t} set={set} /></details>
    </section>
  </>
}

function QuickResult({ check }: { check: PlanCheck }) {
  return (
    <section className="quick" aria-label="Kết quả kiểm tra nhanh">
      <div className="quick-main"><strong>{pct(check.on_plan_rate)}</strong><p>trong {check.runs} lần chạy thử đạt mọi tiêu chí</p></div>
      <div>{Object.entries(check.checks).map(([k, v]) => <div className="meter" key={k}><span>{CHECKS[k]}</span><Bar value={v} bad={v < 0.8} label={`${CHECKS[k]} đạt ${pct(v)}`} /><b>{pct(v)}</b></div>)}</div>
    </section>
  )
}
export const RiskList = ({ risks }: { risks: PlanCheck['risks'] }) => (
  <table className="risks"><thead><tr><th>Chuyện gì</th><th>Tần suất</th><th>Phút khách mất thêm</th></tr></thead><tbody>
    {risks.map((r) => <tr key={r.type + r.target}><td>{r.label}<small>{r.target_name}</small></td><td>{pct(r.frequency)}</td><td>{r.extra_minutes_lost === null ? 'luôn xảy ra' : r.extra_minutes_lost > 0 ? `+${r.extra_minutes_lost.toLocaleString('vi-VN')}` : 'không đáng kể'}</td></tr>)}
    {!risks.length && <tr><td colSpan={3}>Không thấy sự cố nào</td></tr>}
  </tbody></table>
)


function Activities({ t, set }: { t: Template; set: Set }) {
  const [open, setOpen] = useState<string | null>(null)
  const edit = (id: string, change: (a: Activity) => void) => set((d) => { change(d.activities.find((a) => a.id === id)!) })
  const venues = t.venues.map((v) => [v.id, v.name] as [string, string]), staff = t.staff.map((s) => [s.id, s.name] as [string, string])
  const skills = [...new Set(t.staff.flatMap((s) => s.skills))].map((s) => [s, s] as [string, string])
  const add = (kind: Kind) => { const id = slug(KINDS[kind], t.activities.map((a) => a.id)); set((d) => { d.activities.push(newActivity(id, KINDS[kind], d.venues[0]?.id ?? '', d.open, d.close, { kind, staff_needed: 1, ...(kind === 'queue' || kind === 'supply' ? { max_desks: 2 } : {}), ...(kind === 'supply' ? { stock: 100 } : {}) })) }); setOpen(id) }
  return (
    <>
      <Gantt t={t} compact />
      <div className="list">
        {[...t.activities].sort((a, b) => a.start.localeCompare(b.start)).map((a) => {
          const station = a.kind === 'queue' || a.kind === 'supply'
          return (
            <details key={a.id} open={open === a.id} onToggle={(e) => { const isOpen = e.currentTarget.open; setOpen((o) => isOpen ? a.id : o === a.id ? null : o) }}>
              <summary><b>{a.name}</b><span>{a.start}–{a.end}</span><span>{KINDS[a.kind]}</span><span className={a.staff.length < a.staff_needed ? 'bad-text' : ''}>{a.staff.length}/{a.staff_needed} người</span></summary>
              <div className="grid">
                <Text label="Tên" value={a.name} onChange={(v) => edit(a.id, (x) => { x.name = v })} />
                <Pick label="Loại" value={a.kind} options={Object.entries(KINDS)} onChange={(v) => edit(a.id, (x) => { x.kind = v as Kind; if (v === 'supply') x.stock ??= 100; else x.stock = null; if (v !== 'queue') x.is_gate = false; if (v === 'queue' || v === 'supply') x.max_desks = Math.max(x.max_desks, x.staff.length, 1) })} />
                <Time label="Bắt đầu" value={a.start} onChange={(v) => edit(a.id, (x) => { x.start = v })} /><Time label="Kết thúc" value={a.end} onChange={(v) => edit(a.id, (x) => { x.end = v })} />
                <Pick label="Địa điểm" value={a.venue} options={venues} onChange={(v) => edit(a.id, (x) => { x.venue = v })} />
                <Percent label="Khách muốn tham gia" value={a.appeal} onChange={(v) => edit(a.id, (x) => { x.appeal = v })} />
                <Num label="Cần bao nhiêu người trực" value={a.staff_needed} onChange={(v) => edit(a.id, (x) => { x.staff_needed = v })} />
              </div>
              <details className="more"><summary>Tinh chỉnh thêm</summary><div className="grid">
                <Pick label="Kỹ năng cần có" value={a.skill} options={skills} empty="Không yêu cầu" onChange={(v) => edit(a.id, (x) => { x.skill = v || null })} />
                {station && <><Num label="Tối đa bao nhiêu quầy" min={1} value={a.max_desks} onChange={(v) => edit(a.id, (x) => { x.max_desks = v })} /><Num label="Phục vụ mỗi khách (giây)" min={1} value={a.service_seconds} onChange={(v) => edit(a.id, (x) => { x.service_seconds = v })} /><Num label="Báo động khi chờ quá (người)" min={1} value={a.alert_threshold} onChange={(v) => edit(a.id, (x) => { x.alert_threshold = v })} /></>}
                {a.kind === 'supply' && <><Num label="Số phần chuẩn bị" value={a.stock} onChange={(v) => edit(a.id, (x) => { x.stock = v })} /><Num label="Giá mỗi phần (đ)" value={a.unit_cost_vnd} onChange={(v) => edit(a.id, (x) => { x.unit_cost_vnd = v })} /></>}
              </div>
              <Multi label="Người trực" value={a.staff} options={staff} onChange={(v) => edit(a.id, (x) => { x.staff = v; if (station) x.max_desks = Math.max(x.max_desks, v.length) })} />
              {t.equipment.length > 0 && <Multi label="Thiết bị cần có" value={a.equipment} options={t.equipment.map((e) => [e.id, e.name])} onChange={(v) => edit(a.id, (x) => { x.equipment = v })} />}
              <Multi label="Chỉ bắt đầu sau khi xong" value={a.depends_on} options={t.activities.filter((x) => x.id !== a.id).map((x) => [x.id, x.name])} onChange={(v) => edit(a.id, (x) => { x.depends_on = v })} />
              </details>
              <div className="checks">
                {a.kind === 'session' && <Check label="Có diễn giả hoặc nghệ sĩ chính" value={a.has_speaker} onChange={(v) => edit(a.id, (x) => { x.has_speaker = v })} />}
                {a.kind === 'queue' && <Check label="Là cổng vào, khách phải qua đây trước" value={a.is_gate} onChange={(v) => set((d) => d.activities.forEach((x) => { x.is_gate = v && x.id === a.id }))} />}
                <button className="quiet danger" disabled={t.activities.length < 2} onClick={() => set((d) => { d.activities = d.activities.filter((x) => x.id !== a.id); d.activities.forEach((x) => { x.depends_on = x.depends_on.filter((y) => y !== a.id) }) })}>Xóa hoạt động</button>
              </div>
            </details>
          )
        })}
      </div>
      <div className="adders"><span>Thêm hoạt động:</span>{(Object.keys(KINDS) as Kind[]).map((k) => <button className="secondary small" key={k} title={KIND_HINT[k]} onClick={() => add(k)}><Plus size={16} aria-hidden />{KINDS[k]}</button>)}</div>
    </>
  )
}

function StaffTable({ t, set }: { t: Template; set: Set }) {
  const load = useMemo(() => new Map(t.staff.map((s) => [s.id, t.activities.filter((a) => a.staff.includes(s.id)).map((a) => a.name)])), [t])
  const parse = (v: string) => [...new Set(v.split(',').map((x) => x.trim()).filter(Boolean))]
  return (
    <>
      <table className="edit"><thead><tr><th>Tên</th><th>Nhóm</th><th>Kỹ năng</th><th>Đang trực</th><th /></tr></thead><tbody>
        {t.staff.map((s, i) => <tr key={s.id}>
          <td><input aria-label="Tên" value={s.name} onChange={(e) => set((d) => { d.staff[i].name = e.target.value })} /></td><td><input aria-label="Nhóm" value={s.team} onChange={(e) => set((d) => { d.staff[i].team = e.target.value })} /></td>
          <td><SkillInput value={s.skills} parse={parse} onChange={(v) => set((d) => { d.staff[i].skills = v })} /></td><td className="muted">{load.get(s.id)?.join(', ') || 'Dự phòng'}</td>
          <td><button className="quiet danger" aria-label={`Xóa ${s.name}`} disabled={t.staff.length < 2} onClick={() => set((d) => { d.staff.splice(i, 1); d.activities.forEach((a) => { a.staff = a.staff.filter((x) => x !== s.id) }) })}>Xóa</button></td></tr>)}
      </tbody></table>
    </>
  )
}
function SkillInput({ value, parse, onChange }: { value: string[]; parse: (v: string) => string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState(value.join(', '))
  return <input aria-label="Kỹ năng" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => { const next = parse(text); if (next.join() !== value.join()) onChange(next) }} />
}


function Departments({ t, set, meta }: { t: Template; set: Set; meta: Meta }) {
  const owner = (c: string) => t.departments.find((d) => d.capabilities.includes(c))
  const add = (d: Omit<Department, 'id'>) => set((x) => x.departments.push({ ...d, id: slug(d.name, [...x.departments.map((y) => y.id), 'chaos', 'system', 'bootstrap']), capabilities: d.capabilities.filter((c) => !x.departments.some((y) => y.capabilities.includes(c))) }))
  return (
    <>
      <div className="list">
        {t.departments.map((d, i) => {
          const required = meta.required_roles[d.id]
          return (
            <details key={d.id}>
              <summary><b>{d.name}</b><span>{required ? 'Bắt buộc' : 'Tự chọn'}</span><span className="wide">{d.capabilities.map((c) => meta.capabilities[c]).join('; ') || 'Tư vấn, cảnh báo'}</span></summary>
              <div className="grid"><Text label="Tên ban" value={d.name} onChange={(v) => set((x) => { x.departments[i].name = v })} /></div>
              <div className="grid two"><Text area label="Mục tiêu" value={d.mission} onChange={(v) => set((x) => { x.departments[i].mission = v })} /><Text area label="Cách làm việc" value={d.style} onChange={(v) => set((x) => { x.departments[i].style = v })} /></div>
              <fieldset><legend>Quyền</legend>{Object.entries(meta.capabilities).map(([c, label]) => {
                const who = owner(c), lockedBy = Object.entries(meta.required_roles).find(([, cap]) => cap === c)?.[0]
                return <Check key={c} label={label} value={d.capabilities.includes(c)} disabled={!!lockedBy} hint={lockedBy && lockedBy !== d.id ? `cố định cho ${t.departments.find((x) => x.id === lockedBy)?.name}` : lockedBy ? 'cố định' : who && who.id !== d.id ? `đang thuộc ${who.name}, chọn để chuyển sang` : undefined}
                  onChange={(v) => set((x) => { x.departments.forEach((y) => { y.capabilities = y.capabilities.filter((z) => z !== c) }); if (v) x.departments[i].capabilities.push(c) })} />
              })}</fieldset>
              {!required && <button className="quiet danger" onClick={() => set((x) => { x.departments.splice(i, 1) })}>Xóa ban này</button>}
            </details>
          )
        })}
      </div>
      <div className="adders"><span>Thêm ban:</span>
        {SUGGEST.filter(([n]) => !t.departments.some((d) => d.name === n)).map(([name, mission, style, capabilities]) => <button className="secondary small" key={name} disabled={t.departments.length >= 12} onClick={() => add({ name, mission, style, capabilities })}>{name}</button>)}
        <button className="secondary small" disabled={t.departments.length >= 12} onClick={() => add({ name: 'New Team', mission: '', style: '', capabilities: [] })}>Ban khác</button></div>
    </>
  )
}

function Places({ t, set }: { t: Template; set: Set }) {
  const venues = t.venues.map((v) => [v.id, v.name] as [string, string])
  return (
    <>
      <h2>Địa điểm</h2>
      <table className="edit"><thead><tr><th>Tên</th><th>Sức chứa</th><th /></tr></thead><tbody>{t.venues.map((v, i) => {
        const used = t.activities.some((a) => a.venue === v.id) || t.equipment.some((e) => e.venue === v.id)
        return <tr key={v.id}><td><input aria-label="Tên địa điểm" value={v.name} onChange={(e) => set((d) => { d.venues[i].name = e.target.value })} /></td><td><input aria-label="Sức chứa" type="number" min={1} value={v.capacity} onChange={(e) => set((d) => { d.venues[i].capacity = Number(e.target.value) })} /></td>
          <td><button className="quiet danger" disabled={used} title={used ? 'Đang có hoạt động hoặc thiết bị ở đây' : undefined} onClick={() => set((d) => { d.venues.splice(i, 1) })}>Xóa</button></td></tr>
      })}</tbody></table>
      <button className="secondary small" onClick={() => set((d) => { d.venues.push({ id: slug('dia diem', d.venues.map((v) => v.id)), name: 'Địa điểm mới', capacity: 100 }) })}>Thêm địa điểm</button>
      <h2>Thiết bị</h2>
      {t.equipment.length > 0 && <table className="edit"><thead><tr><th>Tên</th><th>Ở đâu</th><th>Dự phòng</th><th>Sửa mất (phút)</th><th>Phí sửa (đ)</th><th>Nguồn điện chung</th><th /></tr></thead><tbody>{t.equipment.map((g, i) => <tr key={g.id}>
        <td><input aria-label="Tên thiết bị" value={g.name} onChange={(e) => set((d) => { d.equipment[i].name = e.target.value })} /></td>
        <td><select aria-label="Ở đâu" value={g.venue} onChange={(e) => set((d) => { d.equipment[i].venue = e.target.value })}>{venues.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
        <td><input aria-label="Dự phòng" type="number" min={0} value={g.spares} onChange={(e) => set((d) => { d.equipment[i].spares = Number(e.target.value) })} /></td><td><input aria-label="Sửa mất bao nhiêu phút" type="number" min={1} value={g.repair_min} onChange={(e) => set((d) => { d.equipment[i].repair_min = Number(e.target.value) })} /></td>
        <td><input aria-label="Phí sửa" type="number" min={0} value={g.repair_cost_vnd} onChange={(e) => set((d) => { d.equipment[i].repair_cost_vnd = Number(e.target.value) })} /></td><td><input aria-label="Nguồn điện chung" value={g.power_source ?? ''} placeholder="không" onChange={(e) => set((d) => { d.equipment[i].power_source = e.target.value || null })} /></td>
        <td><button className="quiet danger" onClick={() => set((d) => { d.equipment.splice(i, 1); d.activities.forEach((a) => { a.equipment = a.equipment.filter((x) => x !== g.id) }) })}>Xóa</button></td></tr>)}</tbody></table>}
      <button className="secondary small" onClick={() => set((d) => { d.equipment.push({ id: slug('thiet bi', d.equipment.map((e) => e.id)), name: 'Thiết bị mới', venue: d.venues[0].id, spares: 0, power_source: null, repair_min: 20, repair_cost_vnd: 0 }) })}>Thêm thiết bị</button>
    </>
  )
}

function Money({ t, set }: { t: Template; set: Set }) {
  const planned = t.budget.items.reduce((s, i) => s + i.planned_vnd, 0), left = t.budget.cap_vnd - planned
  return (
    <>
      <div className="grid"><Num label="Hạn mức ngân sách (đ)" value={t.budget.cap_vnd} step={100000} onChange={(v) => set((d) => { d.budget.cap_vnd = v })} hint={vnd(t.budget.cap_vnd)} /></div>
      <p className={left < 0 ? 'bad-text' : ''}>Dự chi {vnd(planned)}, {left < 0 ? `vượt ${vnd(-left)}` : `còn dự phòng ${vnd(left)}`}</p>
      <table className="edit"><thead><tr><th>Hạng mục</th><th>Dự chi (đ)</th><th>Cắt được</th><th /></tr></thead><tbody>{t.budget.items.map((x, i) => <tr key={x.id}>
        <td><input aria-label="Hạng mục" value={x.name} onChange={(e) => set((d) => { d.budget.items[i].name = e.target.value })} /></td><td><input aria-label="Dự chi" type="number" min={0} step={100000} value={x.planned_vnd} onChange={(e) => set((d) => { d.budget.items[i].planned_vnd = Number(e.target.value) })} /></td>
        <td><input aria-label="Cắt được" type="checkbox" checked={x.cuttable} onChange={(e) => set((d) => { d.budget.items[i].cuttable = e.target.checked })} /></td><td><button className="quiet danger" onClick={() => set((d) => { d.budget.items.splice(i, 1) })}>Xóa</button></td></tr>)}</tbody></table>
      <button className="secondary small" onClick={() => set((d) => { d.budget.items.push({ id: slug('hang muc', d.budget.items.map((x) => x.id)), name: 'Hạng mục mới', planned_vnd: 0, cuttable: true }) })}>Thêm hạng mục</button>
    </>
  )
}

function Risks({ t, set }: { t: Template; set: Set }) {
  const value = (k: string) => t.risks.find((r) => r.type === k)?.probability ?? 0
  return (
    <>
      <h3>Khả năng xảy ra từng chuyện</h3><p className="muted">Ước lượng của bạn, dùng khi phân tích rủi ro. Đặt 0 để bỏ qua.</p>
      <div className="grid">{Object.entries(RISKS).map(([k, label]) => <Percent key={k} label={label} value={value(k)} onChange={(v) => set((d) => { d.risks = d.risks.filter((r) => r.type !== k); if (v > 0) d.risks.push({ type: k, probability: v }) })} />)}</div>
      {t.incidents.length > 0 && <><h3>Sự cố đặt sẵn</h3><ul className="plain">{t.incidents.map((x, i) => <li key={x.id}>{x.day === 0 ? 'Ngày sự kiện' : `Trước ${-x.day} ngày`} {x.time}: {x.title} <button className="quiet danger" onClick={() => set((d) => { d.incidents.splice(i, 1) })}>Bỏ</button></li>)}</ul></>}
      <h3>Các ban AI</h3>
      <div className="grid"><Num label="Số lần gọi AI tối đa" min={20} max={600} value={t.agents.max_calls} onChange={(v) => set((d) => { d.agents.max_calls = v })} hint="Càng nhiều càng bàn kỹ nhưng tốn hạn mức hơn." /><Num label="Mã ngẫu nhiên" value={t.seed} onChange={(v) => set((d) => { d.seed = v })} hint="Giữ nguyên để khách cư xử giống lần trước." /></div>
    </>
  )
}
