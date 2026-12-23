export interface Progress { percent: number; minutes_left: number }
export const ProgressBar = ({ p }: { p: Progress }) => (
  <span className="progress-line" role="progressbar" aria-label="Tiến độ mô phỏng" aria-valuenow={p.percent} aria-valuemin={0} aria-valuemax={100}><div><i style={{ width: `${p.percent}%` }} /></div>{p.percent}%, còn khoảng {p.minutes_left} phút</span>
)
