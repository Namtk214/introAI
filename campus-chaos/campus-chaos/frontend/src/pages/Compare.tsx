import { useEffect, useState } from 'react'
import { api, CHECKS, go, pct } from '../lib'
import { Verdict } from '../parts/ui'
import type { Result } from '../types'
import { ROWS } from './Report'

interface Side { run_id: string; name: string; seed: number; result: Result; initial: string[]; layer1: { on_plan_rate: number; checks: Record<string, number> } }
interface Data { a: Side; b: Side; changes: { path: string; before: unknown; after: unknown }[]; fair: boolean }
const NAMES: Record<string, string> = { activities: 'Hoạt động', staff: 'Nhân sự', staff_needed: 'số người cần', max_desks: 'số quầy tối đa', service_seconds: 'giây phục vụ mỗi khách', stock: 'số phần', start: 'bắt đầu', end: 'kết thúc', venue: 'địa điểm', equipment: 'Thiết bị', spares: 'dự phòng', budget: 'Ngân sách', cap_vnd: 'hạn mức', items: 'hạng mục', planned_vnd: 'dự chi', audience: 'Khách', venues: 'Địa điểm', capacity: 'sức chứa', departments: 'Ban', agents: 'AI', success: 'Tiêu chí', skills: 'kỹ năng' }
const show = (v: unknown): string => v === null || v === undefined ? 'không có' : Array.isArray(v) ? v.map(show).join(', ') || 'trống' : typeof v === 'object' ? String((v as { name?: string }).name ?? JSON.stringify(v)) : typeof v === 'boolean' ? (v ? 'có' : 'không') : typeof v === 'number' ? v.toLocaleString('vi-VN') : String(v)

export function Compare({ a, b }: { a: string; b: string }) {
  const [d, setD] = useState<Data | null>(null), [error, setError] = useState('')
  useEffect(() => { api<Data>(`/api/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`).then(setD).catch((e) => setError(e.message)) }, [a, b])
  if (error) return <main className="page"><p className="notice bad" role="alert">{error}</p></main>
  if (!d) return <main className="page"><p className="muted">Đang so sánh…</p></main>
  return (
    <main className="page">
      <h1>So sánh trước và sau</h1>
      <p className={`notice ${d.fair ? '' : 'warn'}`}>{d.fair ? 'Hai lần chạy có cùng khách và cùng sự cố ban đầu, nên so được. AI vẫn có thể quyết định khác nhau ở mỗi lần, vì vậy một cặp chưa đủ để chắc chắn.' : 'Hai lần chạy có sự cố hoặc mã ngẫu nhiên khác nhau. Đừng coi chênh lệch là do thay đổi kế hoạch. Muốn so công bằng, dùng nút "Sửa kế hoạch, chạy lại" trong báo cáo.'}</p>
      <section><h2>Bạn đã sửa gì</h2>{d.changes.length ? <ul className="plain">{d.changes.map((c) => <li key={c.path}><b>{c.path.split('.').map((p) => NAMES[p] ?? p).join(' / ')}</b>: {show(c.before)} → {show(c.after)}</li>)}</ul> : <p className="muted">Hai kế hoạch giống nhau.</p>}</section>
      <table><thead><tr><th>Chỉ số</th><th><button className="cite" onClick={() => go(`/runs/${a}/report`)}>Lần 1</button></th><th><button className="cite" onClick={() => go(`/runs/${b}/report`)}>Lần 2</button></th><th>Thay đổi</th></tr></thead><tbody>
        {ROWS.map(([label, text, value, more]) => { const x = value(d.a.result), y = value(d.b.result), better = x === null || y === null || x === y ? null : (y > x) === more; return <tr key={label}><td>{label}</td><td>{text(d.a.result)}</td><td>{text(d.b.result)}</td><td className={better === null ? 'muted' : better ? 'good-text' : 'bad-text'}>{better === null ? 'như cũ' : better ? 'tốt hơn' : 'kém hơn'}</td></tr> })}
        {Object.keys(d.a.result.checks).map((k) => <tr key={k}><td>{CHECKS[k]}</td>{[d.a, d.b].map((s) => <td key={s.run_id}><Verdict ok={s.result.checks[k]}>{s.result.checks[k] ? 'đạt' : 'không đạt'}</Verdict></td>)}<td /></tr>)}
        <tr><td>Chạy nhanh 200 lần, đạt mọi tiêu chí</td><td>{pct(d.a.layer1.on_plan_rate)}</td><td>{pct(d.b.layer1.on_plan_rate)}</td><td /></tr>
      </tbody></table>
      {([['Lần 1', d.a], ['Lần 2', d.b]] as const).map(([k, s]) => <p className="muted" key={k}>Sự cố ban đầu, {k.toLowerCase()}: {s.initial.join('; ') || 'không có'}.</p>)}
    </main>
  )
}
