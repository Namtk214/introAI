import { useState } from 'react'

/** Biểu đồ đường một chuỗi, có con trỏ đọc giá trị. */
export function Line({ points, label, unit, limit, limitLabel, x }: { points: [number, number][]; label: string; unit: string; limit?: number; limitLabel?: string; x: (v: number) => string }) {
  const [hover, setHover] = useState<number | null>(null)
  if (points.length < 2) return null
  const W = 720, H = 200, L = 40, B = 24, T = 12, x0 = points[0][0], x1 = points.at(-1)![0], top = Math.max(limit ?? 0, ...points.map((p) => p[1]), 1) * 1.1
  const px = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - 8), py = (v: number) => T + (1 - v / top) * (H - T - B)
  const peak = points.reduce((a, b) => (b[1] > a[1] ? b : a)), h = hover === null ? null : points[hover]
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((v) => top / v <= 4) ?? 1000
  return (
    <figure className="line"><figcaption>{label}{h && <b>{x(h[0])}: {h[1]} {unit}</b>}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}, cao nhất ${peak[1]} ${unit} lúc ${x(peak[0])}`} onPointerLeave={() => setHover(null)} onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), v = x0 + ((((e.clientX - r.left) / r.width) * W - L) / (W - L - 8)) * (x1 - x0); let best = 0; points.forEach((p, i) => { if (Math.abs(p[0] - v) < Math.abs(points[best][0] - v)) best = i }); setHover(best) }}>
        {Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => i * step).map((v) => <g key={v}><line className="grid-line" x1={L} x2={W - 8} y1={py(v)} y2={py(v)} /><text x={L - 6} y={py(v) + 4} textAnchor="end">{v}</text></g>)}
        {[0, 0.25, 0.5, 0.75, 1].map((f) => <text key={f} x={px(x0 + f * (x1 - x0))} y={H - 4} textAnchor={f === 0 ? 'start' : f === 1 ? 'end' : 'middle'}>{x(x0 + f * (x1 - x0))}</text>)}
        {limit !== undefined && <><line className="limit" x1={L} x2={W - 8} y1={py(limit)} y2={py(limit)} /><text x={W - 8} y={py(limit) - 5} textAnchor="end">{limitLabel}</text></>}
        <polyline points={points.map((p) => `${px(p[0])},${py(p[1])}`).join(' ')} />
        {!h && <><circle cx={px(peak[0])} cy={py(peak[1])} r="4" /><text className="strong" x={px(peak[0]) + 8} y={py(peak[1]) + 4}>{peak[1]}</text></>}
        {h && <><line className="cross" x1={px(h[0])} x2={px(h[0])} y1={T} y2={H - B} /><circle cx={px(h[0])} cy={py(h[1])} r="4.5" /></>}
      </svg></figure>
  )
}
