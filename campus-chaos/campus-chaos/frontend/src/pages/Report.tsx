import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { Download, FileText, History, PencilRuler } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, CHECKS, clock, go, incidentNames, named, pct, tod, vnd } from '../lib'
import { Backdrop } from '../parts/Backdrop'
import { Gantt, type Actual } from '../parts/Gantt'
import { Blame, Findings, Fixes, Stress } from '../parts/Insights'
import { Line } from '../parts/Line'
import { KIND } from '../parts/Neuron'
import { empty, reduce, type Message } from '../reducer'
import type { Report, Result, RunEvent, Template } from '../types'
import { pretty } from './Arena'
import { RiskList } from './Wizard'

const mins = (s: number | null) => (s === null ? 'chưa có' : `${(s / 60).toLocaleString('vi-VN', { maximumFractionDigits: 1 })} phút`)
const num = (n: number | null) => (n === null ? 'chưa có' : n.toLocaleString('vi-VN'))
export const ROWS: [string, (r: Result) => string, (r: Result) => number | null, boolean][] = [
  ['Khách vào được cổng', (r) => num(r.checked_in), (r) => r.checked_in, true], ['95% khách chờ cổng dưới', (r) => mins(r.wait_p95_s), (r) => r.wait_p95_s, false], ['Hàng dài nhất ở cổng', (r) => num(r.max_queue), (r) => r.max_queue, false],
  ['Khách chán bỏ về', (r) => num(r.abandoned), (r) => r.abandoned, false], ['Phiên trễ nhiều nhất', (r) => mins(r.worst_delay_s), (r) => r.worst_delay_s, false], ['Phiên bị hủy', (r) => num(r.sessions_cancelled), (r) => r.sessions_cancelled, false],
  ['Lượt không vào được phiên', (r) => num(r.unmet), (r) => r.unmet, false], ['Tổng phút khách bị mất', (r) => num(r.guest_minutes_lost), (r) => r.guest_minutes_lost, false],
]
const OUT: Record<string, string> = { applied: 'Đã làm', scheduled: 'Đang làm', refused: 'Bị chặn', failed: 'Không làm được' }
const CHAPTERS = [['ket-luan', 'Kết luận'], ['phat-hien', 'Phát hiện chính'], ['nen-sua', 'Đề xuất cải thiện'], ['dien-bien', 'Diễn biến sự cố'], ['so-sanh', 'Hiệu quả xử lý'], ['lich', 'Lịch thực tế'], ['rui-ro', 'Rủi ro khác'], ['quyet-dinh', 'Các quyết định']]

export function ReportPage({ id }: { id: string }) {
  const [d, setD] = useState<Report | null>(null), [t, setT] = useState<Template | null>(null), [events, setEvents] = useState<RunEvent[]>([]), [error, setError] = useState(''), [here, setHere] = useState(CHAPTERS[0][0])
  const page = useRef<HTMLElement>(null)
  useEffect(() => {
    void (async () => {
      try {
        const [report, template] = await Promise.all([api<Report>(`/api/runs/${id}/report`), api<Template>(`/api/runs/${id}/template`)])
        const all: RunEvent[] = []
        for (;;) { const p = await api<{ events: RunEvent[]; last_seq: number }>(`/api/runs/${id}/events?after=${all.length}&limit=1000`); all.push(...p.events); if (all.length >= p.last_seq || !p.events.length) break }
        setEvents(all); setT(template); setD(report)
      } catch (e) { setError((e as Error).message) }
    })()
  }, [id])
  const talks = useMemo(() => { const out: Record<string, Message[]> = {}; for (const m of events.reduce(reduce, empty()).messages) (out[m.discussion] ??= []).push(m); return out }, [events])
  const ready = !!d && !!t
  useGSAP(() => {
    if (!ready) return
    CHAPTERS.forEach(([key]) => ScrollTrigger.create({ trigger: `#${key}`, start: 'top 40%', end: 'bottom 40%', onToggle: (self) => { if (self.isActive) setHere(key) } }))
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    gsap.from('.verdict-hero h1, .verdict-hero .lead, .verdict-hero .story-text, .verdict-hero .actions', { y: 40, opacity: 0, duration: 0.8, stagger: 0.1, ease: 'power4.out', clearProps: 'all' })
    gsap.from('.scores > *', { y: 50, rotate: 3, duration: 0.7, stagger: 0.07, ease: 'back.out(1.7)', delay: 0.25, clearProps: 'all' })
    gsap.utils.toArray<HTMLElement>('.finding, .advice li, .story-card').forEach((el) => gsap.from(el, { y: 44, duration: 0.7, ease: 'power3.out', clearProps: 'transform', scrollTrigger: { trigger: el, start: 'top 92%', once: true } }))
    gsap.utils.toArray<HTMLElement>('.shift .span').forEach((el) => gsap.from(el, { scaleX: 0, transformOrigin: 'left', duration: 0.9, ease: 'power3.out', scrollTrigger: { trigger: el, start: 'top 92%', once: true } }))
  }, { scope: page, dependencies: [ready] })
  if (error) return <main className="page"><p className="notice bad" role="alert">{error}</p></main>
  if (!d || !t) return <main className="page"><div className="scan" aria-hidden /><p className="muted">Đang mở báo cáo. Lần chạy cũ mở lần đầu mất khoảng 1 phút để thử các cách sửa.</p></main>
  const d0 = t.prep_days * 86400, r = d.result, s = d.success, gate = t.activities.find((a) => a.is_gate), n = (text: string) => named(t, incidentNames(text, d.incidents).replace(/\bp95\b/g, 'mức chờ của 95% khách'))
  const when = (time: string) => time.startsWith('D0 ') ? time.slice(3) : time.replace(/^D−(\d+) .*/, 'Trước $1 ngày')
  const who = (x: string) => t.departments.find((y) => y.id === x)?.name ?? x
  const actual: Record<string, Actual> = Object.fromEntries(r.activities.map((a) => [a.id, { status: a.status, start: a.actual_start === null ? null : a.actual_start - d0, end: a.actual_end === null ? null : a.actual_end - d0, note: `${a.attended} lượt tham gia${a.unmet ? `, ${a.unmet} không vào được` : ''}` }]))
  const gateEnd = gate ? tod(gate.end) - tod(t.open) : 0
  const queue = gate ? events.filter((e) => e.event_type === 'WORLD_STATE_UPDATED').map((e) => [e.sim_s - d0, e.payload.activities[gate.id]?.waiting ?? 0] as [number, number]).filter(([x]) => x >= 0 && x <= gateEnd) : []
  const failed = Object.entries(r.checks).filter(([, ok]) => !ok).map(([k]) => CHECKS[k].toLowerCase())
  const scores: [string, string, string][] = [['on_time', r.sessions_cancelled ? `hủy ${r.sessions_cancelled}` : `trễ ${mins(r.worst_delay_s)}`, `cho phép ${s.max_delay_min} phút`], ['queue', mins(r.wait_p95_s), `cho phép ${s.max_wait_p95_min} phút`], ['attendance', `${num(r.checked_in)} khách`, `cần ${num(Math.round(d.target * s.min_attendance_ratio))}`], ['demand', `${num(r.unmet)} lượt lỡ`, `cho phép ${pct(s.max_unmet_ratio)}`], ['budget', vnd(r.budget.available), 'còn lại']]
  const ids = new Set(d.incidents.map((i) => i.id)), roots = d.incidents.filter((i) => !i.parents.some((p) => ids.has(p)))
  const chain = (id0: string, seen = new Set<string>()): Report['incidents'] => d.incidents.filter((x) => x.parents.includes(id0) && !seen.has(x.id)).flatMap((x) => { seen.add(x.id); return [x, ...chain(x.id, seen)] })
  const done = (disc: string | null) => d.decisions.filter((x) => disc && x.discussion === disc && ['applied', 'scheduled'].includes(x.outcome))
  const what = (x: Report['decisions'][number]) => `${x.label}${Object.values(x.params).some((v) => typeof v !== 'boolean') ? ` (${Object.entries(x.params).filter(([, v]) => typeof v !== 'boolean' && v !== null).map(([k, v]) => k.endsWith('_vnd') ? vnd(Number(v)) : pretty(t, String(v))).join(', ')})` : ''}`
  return (
    <main className="report" ref={page}>
      <section className={`verdict-hero ${r.on_plan ? 'ok' : 'no'}`} id="ket-luan">
        <Backdrop scene="dots" />
        <div className="inner"><p className="event-name">{d.name}</p><h1>{r.on_plan ? 'Kế hoạch đạt yêu cầu' : 'Kế hoạch cần điều chỉnh'}</h1>
          <p className="lead">{(d.insight && n(d.insight.headline)) ?? (r.on_plan ? 'Đạt mọi tiêu chí trong lần chạy này.' : `Chưa đạt: ${failed.join(', ')}.`)}</p>
          {d.insight?.story && <p className="story-text">{n(d.insight.story)}</p>}
          <div className="actions"><a className="button primary big" href={`/api/runs/${id}/report.docx`} download><Download size={18} aria-hidden />Tải file Word</a><a className="button secondary" href={`/api/runs/${id}/report.html?print=1`} target="_blank" rel="noreferrer"><FileText size={18} aria-hidden />Lưu PDF</a><button className="secondary" onClick={() => go(`/events/again?run=${id}`)}><PencilRuler size={18} aria-hidden />Sửa kế hoạch, chạy lại</button><button className="quiet" onClick={() => go(`/runs/${id}?seq=1`)}><History size={18} aria-hidden />Xem lại diễn biến</button></div></div>
        <div className="scores">{scores.map(([k, value, limit]) => <div key={k} className={r.checks[k] ? 'ok' : 'no'}><span>{CHECKS[k]}</span><b>{value}</b><small>{limit}</small><em>{r.checks[k] ? 'Đạt' : 'Không đạt'}</em></div>)}</div>
      </section>
      <div className="report-body">
        <nav className="toc" aria-label="Mục lục">{CHAPTERS.map(([key, label], i) => <a key={key} href={`#${key}`} aria-current={here === key ? 'true' : undefined}><i>{i + 1}</i>{label}</a>)}</nav>
        <div className="chapters">
          {d.agents.ran_out_of_calls && <p className="notice warn">Các ban AI đã hết số lần gọi trước khi sự kiện kết thúc, nên vài sự cố cuối không có ai xử lý.</p>}
          <section id="phat-hien"><h2>Phát hiện chính</h2><p className="muted">Hệ thống bỏ thử {d.deep.probed} người, thiết bị và người dẫn, tăng dần lượng khách, thử {d.deep.fixes.length} cách sửa, mỗi phương án {d.deep.runs} lần.</p><Findings items={[...(d.ripples ?? []), ...d.deep.findings]} /></section>
          <section id="nen-sua"><h2>Đề xuất cải thiện trước ngày diễn ra</h2>
            {d.insight ? <ol className="advice">{d.insight.recommendations.map((x) => <li key={x.text}><b>{n(x.text)}</b>{x.why && <span>{n(x.why)}</span>}</li>)}</ol> : <p className="notice warn">AI chưa viết được khuyến nghị cho lần chạy này. Các phép thử bên dưới vẫn đầy đủ.</p>}
            <h3>Đã thử từng cách sửa trong kế hoạch</h3><p className="muted">Con số là tỷ lệ lần chạy đạt mọi tiêu chí, trước và sau khi sửa.</p><Fixes deep={d.deep} />
            {d.deep.blame.length > 0 && <><h3>Nếu chặn được hẳn từng loại rủi ro</h3><Blame deep={d.deep} /></>}
          </section>
          <section id="dien-bien"><h2>Diễn biến sự cố</h2>
            {roots.length === 0 && <p className="muted">Lần chạy này không có sự cố nào.</p>}
            <ol className="story">{roots.map((i) => { const after = chain(i.id), all = [i, ...after], said = all.flatMap((x) => talks[x.discussion ?? ''] ?? []), acts = all.flatMap((x) => done(x.discussion)); return (
              <li key={i.id} className={`story-card ${i.status}`}><time>{when(i.time)}</time><div><h3>{n(i.title)}</h3><span className="tag">{i.origin_label}</span>
                {i.why && roots.find((x) => x.why === i.why) === i && <p>{n(i.why)}</p>}
                {after.length > 0 && <p><b>Kéo theo:</b> {after.map((x) => n(x.title)).join('; ')}.</p>}
                {said.length > 0 && <div className="said"><b>Trao đổi giữa các ban</b><ul>{said.slice(0, 5).map((m) => <li key={m.id} className={m.kind}><b>{who(m.sender)} {KIND[m.kind]} {who(m.recipient)}:</b> {n(m.summary)}</li>)}</ul>{said.length > 5 && <details><summary>Xem thêm {said.length - 5} tin</summary><ul>{said.slice(5).map((m) => <li key={m.id} className={m.kind}><b>{who(m.sender)} {KIND[m.kind]} {who(m.recipient)}:</b> {n(m.summary)}</li>)}</ul></details>}</div>}
                <p><b>Đã xử lý:</b> {acts.length ? acts.map((x) => `${who(x.actor)}: ${what(x)}`).join('; ') : 'không có hành động nào được thực hiện'}.</p>
                <p><b>Kết quả:</b> <span className={i.status === 'resolved' ? 'good-text' : 'bad-text'}>{i.status === 'resolved' ? `${acts.length ? 'đã xử lý xong' : 'tự kết thúc'} sau ${num(Math.round(i.minutes_open))} phút` : 'chưa xử lý được'}</span></p>
                <button className="cite" onClick={() => go(`/runs/${id}?seq=${i.seq}`)}>Xem lại đoạn này</button></div></li>) })}</ol>
          </section>
          <section id="so-sanh"><h2>Hiệu quả xử lý sự cố</h2><p className="muted">Cùng một lượng khách. Hai cột sau cùng sự cố ban đầu, chỉ khác việc có các ban xử lý hay không.</p>
            <div className="scroll"><table><thead><tr><th>Chỉ số</th><th>Không có sự cố</th><th>Có sự cố, không ai xử lý</th><th>Có sự cố, các ban xử lý</th></tr></thead><tbody>{ROWS.map(([label, show, value, more]) => { const a = value(d.no_reaction), b = value(r), better = a !== null && b !== null && a !== b ? (b > a) === more : null; return <tr key={label}><td>{label}</td><td>{show(d.quiet)}</td><td>{show(d.no_reaction)}</td><td><b>{show(r)}</b>{better !== null && <small className={better ? 'good-text' : 'bad-text'}>{better ? 'tốt hơn' : 'kém hơn'}</small>}</td></tr> })}</tbody></table></div></section>
          <section id="lich"><h2>Lịch thực tế so với kế hoạch</h2><p className="legend"><i className="k-plan" />kế hoạch<i className="k-real" />diễn ra trong mô phỏng</p><Gantt t={t} actual={actual} />
            {gate && queue.length > 1 && <Line points={queue} label={`Số người chờ ở ${gate.name}`} unit="người" limit={gate.alert_threshold} limitLabel={`ngưỡng báo động ${gate.alert_threshold}`} x={(x) => clock(tod(t.open) + x)} />}</section>
          <section id="rui-ro"><h2>Rủi ro khác nên chuẩn bị</h2>
            <h3>Nếu khách đông hơn dự kiến</h3><p className="muted">Tỷ lệ lần chạy đạt mọi tiêu chí.</p><Stress deep={d.deep} />
            {d.deep.fragile.length > 0 && <><h3>Những thứ không thể thiếu</h3><div className="scroll"><table><thead><tr><th>Nếu không có</th><th>Phiên bị ảnh hưởng</th><th>Khách mất thêm</th><th>Khi có dự phòng</th></tr></thead><tbody>{d.deep.fragile.map((f) => <tr key={f.id}><td><b>{f.name}</b></td><td>{[...f.hurt, ...(f.missed ?? []).map((x) => `${x} (mất khách)`)].join('; ') || 'nhiều phiên trễ nhẹ'}</td><td>{num(f.extra)} phút</td><td>{f.extra_fixed === undefined ? 'chưa thử' : `${num(f.extra_fixed)} phút`}</td></tr>)}</tbody></table></div></>}
            <h3>Chuyện hay gặp nhất qua {d.layer1.runs} lần chạy ngẫu nhiên</h3><RiskList risks={d.layer1.risks.slice(0, 8)} />
            {d.unmodelled.length > 0 && <><h3>AI lưu ý thêm, hệ thống chưa mô phỏng được</h3><ul>{d.unmodelled.map((u) => <li key={u.title}><b>{n(u.title)}.</b> {n(u.reason)}</li>)}</ul></>}
            {d.insight && <><h3>Nhận xét của AI</h3><ul>{d.insight.insights.map((x) => <li key={x.text}>{n(x.text)}</li>)}</ul></>}
          </section>
          <section id="quyet-dinh"><h2>Toàn bộ quyết định của các ban</h2>
            <details className="more"><summary>Mở {d.decisions.length} đề xuất, {d.decisions.filter((x) => x.outcome === 'refused').length} bị chặn</summary><div className="scroll"><table><thead><tr><th>Lúc</th><th>Ban</th><th>Đề xuất</th><th>Kết quả</th></tr></thead><tbody>{d.decisions.map((x) => <tr key={x.proposal_id}><td><button className="cite" onClick={() => go(`/runs/${id}?seq=${x.seq}`)}>{when(x.time)}</button></td><td>{who(x.actor)}</td><td>{what(x)}{x.cost > 0 && `, ${vnd(x.cost)}`}<small>{n(x.reason)}</small></td><td>{OUT[x.outcome]}{x.note && <small>{n(x.note)}</small>}</td></tr>)}</tbody></table></div></details>
            <p className="muted">Kết quả phụ thuộc vào giả định bạn nhập, dùng để tìm điểm yếu chứ không phải dự báo. {d.source_note}</p><p className="muted">AI {d.model}, mã ngẫu nhiên {d.seed}, {d.agents.calls} lượt gọi, {d.agents.messages} tin nhắn{d.agents.agent_failures ? `, ${d.agents.agent_failures} lượt AI lỗi` : ''}. Mọi con số do chương trình tính, không phải AI viết.</p></section>
        </div>
      </div>
    </main>
  )
}
