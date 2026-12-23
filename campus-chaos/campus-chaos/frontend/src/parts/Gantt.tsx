import { clock, tod } from '../lib'
import type { Template } from '../types'

export interface Actual { start: number | null; end: number | null; status: string; note?: string }
const LABEL: Record<string, string> = { scheduled: 'chưa bắt đầu', blocked: 'đang kẹt', running: 'đang diễn ra', paused: 'tạm dừng', done: 'đã xong', cancelled: 'đã hủy' }

/** Lịch chạy: khung viền là kế hoạch, thanh đặc là diễn biến thật trong mô phỏng. Giây tính từ giờ mở cửa. */
export function Gantt({ t, actual, now, compact }: { t: Template; actual?: Record<string, Actual>; now?: number | null; compact?: boolean }) {
  const open = tod(t.open), ends = Object.values(actual ?? {}).map((a) => a.end ?? 0)
  const span = Math.max(tod(t.close) - open, ...ends, 1)
  const x = (s: number) => `${Math.min(100, Math.max(0, (s / span) * 100))}%`
  const step = span > 6 * 3600 ? 7200 : 3600
  const first = Math.ceil(open / step) * step - open
  const marks = Array.from({ length: Math.floor((span - first) / step) + 1 }, (_, i) => first + i * step)
  return (
    <div className={`gantt ${compact ? 'compact' : ''}`} role="table" aria-label="Lịch chạy chương trình">
      <div className="gantt-axis" aria-hidden><span /><div>{marks.map((m) => <i key={m} style={{ left: x(m) }}>{clock(open + m)}</i>)}</div></div>
      {[...t.activities].sort((a, b) => a.start.localeCompare(b.start)).map((a) => {
        const plan = [tod(a.start) - open, tod(a.end) - open], real = actual?.[a.id]
        const status = real?.status ?? 'scheduled'
        const to = real?.end ?? (now != null ? Math.max(now, real?.start ?? 0) : null)
        const text = `${a.name}: kế hoạch ${a.start}–${a.end}, ${LABEL[status]}${real?.start != null ? `, bắt đầu ${clock(open + real.start)}` : ''}${real?.note ? `. ${real.note}` : ''}`
        return (
          <div className="gantt-row" role="row" key={a.id} title={text} aria-label={text}>
            <span className="gantt-name" role="cell">{a.name}</span>
            <div className="gantt-track" role="cell">
              <i className={`plan ${status === 'cancelled' ? 'dead' : ''}`} style={{ left: x(plan[0]), width: x(plan[1] - plan[0]) }} />
              {real?.start != null && to != null && <i className={`real ${status}`} style={{ left: x(real.start), width: x(Math.max(to - real.start, span / 250)) }} />}
              {(status === 'blocked' || status === 'cancelled' || status === 'paused') && <em style={{ left: x(plan[0]) }}>{LABEL[status]}</em>}
            </div>
          </div>
        )
      })}
      {now != null && now >= 0 && now <= span && <div className="gantt-now" aria-hidden><span /><div><i style={{ left: x(now) }} /></div></div>}
    </div>
  )
}
