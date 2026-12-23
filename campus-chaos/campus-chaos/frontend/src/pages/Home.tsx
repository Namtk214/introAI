import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { SplitText } from 'gsap/SplitText'
import { ArrowRight, Plus, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, CHECKS, getUser, go } from '../lib'
import { Backdrop } from '../parts/Backdrop'
import { ProgressBar, type Progress } from '../parts/Progress'
import { Neuron, type Cell, type Signal } from '../parts/Neuron'

interface Row { id: string; name: string; description: string; own: boolean; open: string; close: string; target: number; activities: number; staff: number; departments: number }
interface Past { run_id: string; user: string | null; name: string; status: string; created: string; on_plan?: boolean; checks?: Record<string, boolean>; incidents?: number; headline?: string | null; parent: string | null; progress?: Progress | null }
export const STATUS: Record<string, string> = { STARTING: 'Đang tạo đội', RUNNING: 'Đang chạy', PAUSING: 'Sắp tạm dừng', PAUSED: 'Tạm dừng', WAITING_HUMAN: 'Chờ bạn duyệt', FINISHED: 'Đã xong', STOPPED: 'Đã dừng', FAILED: 'Bị lỗi' }

const DEMO_CELLS: Cell[] = [['director', 'Director'], ['hr', 'HR'], ['logistics', 'Logistics'], ['finance', 'Finance'], ['marketing', 'Marketing'], ['technical', 'Technical'], ['chaos', 'Chaos']].map(([id, name]) => ({ id, name, status: '' }))
const DEMO: Omit<Signal, 'id'>[] = [
  { from: 'logistics', to: 'hr', kind: 'REQUEST', text: 'Check-in có 40 người chờ, cần thêm 1 người trực' }, { from: 'hr', to: 'logistics', kind: 'RESPONSE', text: 'Có Volunteer 06, 5 phút nữa tới quầy' },
  { from: 'finance', to: 'marketing', kind: 'OBJECTION', text: 'Chỉ còn 2 triệu, chưa duyệt quảng cáo thêm' }, { from: 'technical', to: 'director', kind: 'PROPOSAL', text: 'Micro hỏng, xin đổi sang bộ dự phòng' }, { from: 'director', to: 'technical', kind: 'RESPONSE', text: 'Đổi ngay, phiên sau lùi 5 phút' },
]
const DEMO_LINKS = { 'hr|logistics': 6, 'finance|marketing': 3, 'director|technical': 4, 'director|hr': 2, 'director|finance': 2, 'logistics|technical': 1 }
function Demo() {
  const [i, setI] = useState(0)
  useEffect(() => { const timer = setInterval(() => setI((x) => x + 1), 3600); return () => clearInterval(timer) }, [])
  return <figure className="demo" aria-label="Minh họa các ban AI nhắn tin cho nhau"><Backdrop scene="stars" /><Neuron cells={DEMO_CELLS} links={DEMO_LINKS} signals={[{ ...DEMO[i % DEMO.length], id: `demo-${i}` }]} /><figcaption>Minh họa</figcaption></figure>
}

export function Home() {
  const page = useRef<HTMLElement>(null)
  const [events, setEvents] = useState<Row[] | null>(null)
  const [runs, setRuns] = useState<Past[] | null>(null)
  const [chosen, setChosen] = useState<string[]>([])
  const [error, setError] = useState(''), [only, setOnly] = useState(false)
  const me = getUser().toLowerCase(), shown = runs?.filter((r) => !only || r.user?.toLowerCase() === me)
  const load = () => {
    api<Row[]>('/api/templates').then(setEvents).catch((e) => setError(e.message))
    api<Past[]>('/api/runs').then(setRuns).catch((e) => setError(e.message))
  }
  useEffect(() => { load(); const t = setInterval(() => api<Past[]>('/api/runs').then(setRuns).catch(() => {}), 5000); return () => clearInterval(t) }, [])
  const remove = async (e: Row) => { if (window.confirm(`Xóa sự kiện "${e.name}"?`)) { await api(`/api/templates/${e.id}`, { method: 'DELETE' }).catch((x) => setError(x.message)); load() } }
  useGSAP(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const split = SplitText.create('.pitch h1', { type: 'words', mask: 'words' })
    gsap.timeline({ defaults: { ease: 'power4.out' } }).from(split.words, { yPercent: 110, rotate: 5, duration: 0.8, stagger: 0.05 }).from('.pitch p, .pitch button', { y: 24, opacity: 0, duration: 0.6, stagger: 0.1, clearProps: 'all' }, '-=0.45').from('.demo', { scale: 0.92, opacity: 0, duration: 0.8, clearProps: 'all' }, 0.15)
  }, { scope: page })
  useGSAP(() => { if (events && !matchMedia('(prefers-reduced-motion: reduce)').matches) gsap.from('.event-list article', { y: 40, rotate: 1.5, opacity: 0, duration: 0.6, stagger: 0.08, ease: 'back.out(1.5)', clearProps: 'all' }) }, { scope: page, dependencies: [!!events] })
  const toggle = (id: string) => setChosen((c) => c.includes(id) ? c.filter((x) => x !== id) : [...c.slice(-1), id])
  return (
    <main className="home" ref={page}>
      <section className="intro">
        <Backdrop scene="beams" />
        <div className="pitch"><h1>Chạy thử<br />sự kiện trước<br />khi diễn ra thật</h1>
          <p>Nhập thông tin sự kiện, mô phỏng quá trình vận hành và khám phá những rủi ro có thể xảy ra. Nhận báo cáo đánh giá cùng các đề xuất cải thiện trước ngày diễn ra.</p>
          <button className="primary big" onClick={() => go('/events/new')}><Plus size={20} aria-hidden />Tạo mô phỏng mới</button></div>
        <Demo />
      </section>
      {error && <p className="notice bad" role="alert">{error}</p>}
      <section>
        <h2>Bắt đầu từ một kịch bản</h2>
        <div className="event-list">
          {events?.map((e) => (
            <article key={e.id}>
              <div><h3>{e.name}</h3>{e.own && <span className="tag">của bạn</span>}<p>{e.description}</p></div>
              <p className="facts"><b>{e.open}–{e.close}</b><span>{e.target} khách</span><span>{e.staff} nhân sự</span><span>{e.activities} hoạt động</span></p>
              <div className="actions"><button className="secondary" onClick={() => go(`/events/${e.id}`)}>Mở kịch bản<ArrowRight size={16} aria-hidden /></button>{e.own && <button className="quiet" aria-label={`Xóa ${e.name}`} onClick={() => void remove(e)}><Trash2 size={18} aria-hidden /></button>}</div>
            </article>
          ))}
          {!events && !error && <p className="muted">Đang tải…</p>}
        </div>
      </section>
      <section>
        <div className="row-head"><h2>Lịch sử mô phỏng</h2>{chosen.length === 2 ? <button className="secondary" onClick={() => { const [a, b] = [...chosen].sort(); go(`/compare?a=${a}&b=${b}`) }}>So sánh 2 lần đã chọn</button> : <span className="muted">Chọn 2 lần đã xong để so sánh</span>}</div>
        <div className="filter" role="group" aria-label="Lọc lịch sử">{([['Tất cả', false], ['Của tôi', true]] as const).map(([label, v]) => <button key={label} aria-pressed={only === v} onClick={() => setOnly(v)}>{label}</button>)}</div>
        {shown?.length === 0 && <p className="muted">Chưa có lần chạy nào. Mở một kịch bản rồi bấm Bắt đầu mô phỏng.</p>}
        <ul className="run-list">
          {shown?.map((r) => (
            <li key={r.run_id}>
              <input type="checkbox" aria-label={`Chọn ${r.name} ${r.created} để so sánh`} disabled={r.status !== 'FINISHED'} checked={chosen.includes(r.run_id)} onChange={() => toggle(r.run_id)} />
              <button className="run-link" onClick={() => go(`/runs/${r.run_id}${r.status === 'FINISHED' ? '/report' : ''}`)}>
                <b>{r.name}</b><span>{new Date(r.created).toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' })}{r.user ? `, ${r.user}` : ''}{r.parent ? ', chạy lại sau khi sửa' : ''}</span>
              </button>
              <span className="run-outcome">{r.progress ? <ProgressBar p={r.progress} /> : r.headline ?? (r.checks ? Object.entries(r.checks).filter(([, ok]) => !ok).map(([k]) => `${CHECKS[k]}: không đạt`).join(', ') || 'Đạt mọi tiêu chí' : '')}</span>
              <span className={`state ${r.status} ${r.status === 'FINISHED' && !r.on_plan ? 'off' : ''}`}>{r.status === 'FINISHED' ? (r.on_plan ? 'Đúng kế hoạch' : 'Lệch kế hoạch') : STATUS[r.status] ?? r.status}</span>
            </li>
          ))}
        </ul>
      </section>
    </main>
  )
}
