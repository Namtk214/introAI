import { Ban, Flame, HeartCrack, Hammer, Users, Waypoints, type LucideIcon } from 'lucide-react'
import { pct } from '../lib'
import type { Deep, Fix } from '../types'

const LOOK: Record<string, LucideIcon> = { cause: Flame, fragile: HeartCrack, fix: Hammer, ripple: Waypoints, skip: Ban, crowd: Users }
export const Findings = ({ items }: { items: Deep['findings'] }) => (
  <div className="findings">{items.map((f) => { const Icon = LOOK[f.kind] ?? Flame; return <article key={f.title} className={`finding ${f.kind}`}><header><Icon size={22} aria-hidden /><strong>{f.big}</strong></header><h3>{f.title}</h3><p>{f.detail}</p></article> })}</div>
)

function Shift({ before, after, clear }: { before: number; after: number; clear: boolean }) {
  const lo = Math.min(before, after), up = after >= before
  return <div className={`shift ${clear ? (up ? 'up' : 'down') : ''}`} role="img" aria-label={`từ ${pct(before)} thành ${pct(after)}`}><div><i className="span" style={{ left: `${lo * 100}%`, width: `${Math.abs(after - before) * 100}%` }} /><i className="from" style={{ left: `${before * 100}%` }} /><i className="to" style={{ left: `${after * 100}%` }} /></div><b>{pct(before)} → {pct(after)}</b></div>
}
export function Fixes({ deep, onApply, busy }: { deep: Deep; onApply?: (f: Fix) => void; busy?: boolean }) {
  if (!deep.fixes.length) return <p className="muted">Chưa tìm được cách sửa nào để thử cho kế hoạch này.</p>
  return <ul className="fixes">{deep.fixes.map((f) => <li key={f.id}><div><b>{f.title}</b><small>Cái giá: {f.cost}</small></div><Shift {...f} /><span className={`tag ${f.clear && f.after > f.before ? 'good' : ''}`}>{f.verdict}</span>{onApply && <button className="secondary small" disabled={busy} onClick={() => onApply(f)}>Áp dụng</button>}</li>)}</ul>
}
export const Blame = ({ deep }: { deep: Deep }) => (
  <ul className="fixes blame">{deep.blame.map((b) => <li key={b.type}><div><b>{b.label[0].toUpperCase() + b.label.slice(1)}</b><small>{b.action}</small></div><Shift {...b} /></li>)}</ul>
)
export const Stress = ({ deep }: { deep: Deep }) => (
  <div className="stress" role="list">{deep.stress.map((s) => <div role="listitem" key={s.times}><b>{pct(s.rate)}</b><div className="column"><i className={s.rate < 0.6 * deep.stress[0].rate ? 'bad' : ''} style={{ height: `${Math.max(2, s.rate * 100)}%` }} /></div><span>{s.times === 1 ? 'Như dự kiến' : `Gấp ${s.times.toLocaleString('vi-VN')} lần`}<small>{s.guests.toLocaleString('vi-VN')} khách, chờ {s.wait_min.toLocaleString('vi-VN')} phút</small></span></div>)}</div>
)
