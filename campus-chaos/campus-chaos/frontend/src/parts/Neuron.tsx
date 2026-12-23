import { useGSAP } from '@gsap/react'
import gsap from 'gsap'
import { BarChart3, Boxes, CircleDollarSign, Flame, HeartHandshake, ListMusic, Megaphone, ShieldCheck, Sparkles, Users, Waypoints, Wrench, type LucideIcon } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'

export const KIND: Record<string, string> = { REQUEST: 'hỏi', RESPONSE: 'trả lời', PROPOSAL: 'đề nghị', OBJECTION: 'phản đối', NOTIFICATION: 'báo' }
const ICONS: Record<string, LucideIcon> = { director: Waypoints, finance: CircleDollarSign, hr: Users, logistics: Boxes, program: ListMusic, marketing: Megaphone, technical: Wrench, experience: HeartHandshake, analytics: BarChart3, security: ShieldCheck, chaos: Flame }
export interface Cell { id: string; name: string; status: string; busy?: boolean; failed?: boolean; alarmed?: boolean; session?: string }
export interface Signal { id: string; from: string; to: string; kind: string; text: string; discussion?: string }
interface P { x: number; y: number }

export function arrange(ids: string[], w: number, h: number): Record<string, P> {
  const ring = ids.filter((r) => r !== 'director' && r !== 'chaos'), out: Record<string, P> = {}, small = w < 620
  const cx = w / 2, cy = h / 2 - 6, rx = Math.min(w / 2 - (small ? 48 : 96), 520), ry = Math.max(110, h / 2 - 78)
  if (ids.includes('director')) out.director = { x: cx, y: cy }
  if (ids.includes('chaos')) out.chaos = { x: w - (small ? 44 : 78), y: 50 }
  ring.forEach((r, i) => { const a = ((i + 0.5) / ring.length) * Math.PI * 2 - Math.PI / 2; out[r] = { x: cx + Math.cos(a) * rx * (ids.includes('chaos') && Math.cos(a) > 0.3 && Math.sin(a) < -0.55 ? 0.8 : 1), y: cy + Math.sin(a) * ry } })
  return out
}
/** Đường cong nối hai ban, luôn uốn ra xa tâm để không đè lên Director. */
export function curve(a: P, b: P, center: P) {
  const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, d = Math.hypot(b.x - a.x, b.y - a.y) || 1
  let nx = -(b.y - a.y) / d, ny = (b.x - a.x) / d
  if ((mx - center.x) * nx + (my - center.y) * ny < 0) { nx = -nx; ny = -ny }
  const near = Math.min(Math.hypot(a.x - center.x, a.y - center.y), Math.hypot(b.x - center.x, b.y - center.y)) < 5
  const k = near ? d * 0.12 : Math.max(d * 0.16, 190 - Math.hypot(mx - center.x, my - center.y)), c = { x: mx + nx * k, y: my + ny * k }
  return { path: `M${a.x} ${a.y}Q${c.x} ${c.y} ${b.x} ${b.y}`, at: (t: number): P => ({ x: (1 - t) ** 2 * a.x + 2 * t * (1 - t) * c.x + t * t * b.x, y: (1 - t) ** 2 * a.y + 2 * t * (1 - t) * c.y + t * t * b.y }) }
}
function dendrites(id: string, p: P, big: boolean) {
  let seed = [...id].reduce((s, ch) => (s * 31 + ch.charCodeAt(0)) >>> 0, 7)
  const rnd = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 2 ** 32), r = big ? 40 : 32
  return Array.from({ length: 7 }, (_, i) => {
    const a = (i / 7) * Math.PI * 2 + rnd() * 0.6, l = r + 18 + rnd() * 26, bend = a + (rnd() - 0.5) * 0.9, e = { x: p.x + Math.cos(bend) * l, y: p.y + Math.sin(bend) * l }
    return { d: `M${p.x + Math.cos(a) * r * 0.8} ${p.y + Math.sin(a) * r * 0.8}Q${p.x + Math.cos(a) * l * 0.75} ${p.y + Math.sin(a) * l * 0.75} ${e.x} ${e.y}`, e }
  })
}

function Pulse({ path, kind }: { path: string; kind: string }) {
  const line = useRef<SVGPathElement>(null), group = useRef<SVGGElement>(null)
  useGSAP(() => {
    const length = line.current!.getTotalLength(), dots = [...group.current!.children] as SVGCircleElement[], state = { p: 0 }
    const place = () => dots.forEach((dot, i) => { const at = Math.max(0, state.p - i * 0.035), q = line.current!.getPointAtLength(at * length); dot.setAttribute('cx', String(q.x)); dot.setAttribute('cy', String(q.y)) })
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) { state.p = 1; place(); return }
    gsap.fromTo(line.current, { strokeDasharray: length, strokeDashoffset: length }, { strokeDashoffset: 0, duration: 0.7, ease: 'power2.out' })
    gsap.to(state, { p: 1, duration: 1.5, ease: 'power1.inOut', repeat: -1, repeatDelay: 0.25, onUpdate: place })
  }, [path])
  return <g className={`signal ${kind}`}><path ref={line} d={path} /><g ref={group}>{[6, 4.6, 3.4, 2.4].map((r, i) => <circle key={r} r={r} opacity={1 - i * 0.22} />)}</g></g>
}

const CHIP = { w: 236, h: 78 }
type Box = { x: number; y: number; w: number; h: number }
const overlap = (a: Box, b: Box) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y))

/** Mạng nơ-ron: mỗi ban là một tế bào, mỗi lần nhắn là một xung chạy dọc dây kèm một câu tóm tắt. */
export function Neuron({ cells, links, signals, selected, onSelect, onPair, pin }: { cells: Cell[]; links: Record<string, number>; signals: Signal[]; selected?: string | null; onSelect?: (id: string | null) => void; onPair?: (pair: [string, string]) => void; pin?: (id: string | null) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useEffect(() => { const watch = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height })); watch.observe(box.current!); return () => watch.disconnect() }, [])
  const ids = cells.map((c) => c.id).join(), at = useMemo(() => arrange(ids ? ids.split(',') : [], size.w, size.h), [ids, size])
  const center = { x: size.w / 2, y: size.h / 2 - 6 }, name = (id: string) => cells.find((c) => c.id === id)?.name ?? id
  const wire = (x: string, y: string) => { const [a, b] = [x, y].sort(); return at[a] && at[b] ? curve(at[a], at[b], center) : null }
  const chips = useMemo(() => {
    const blocks: Box[] = Object.values(at).map((p) => ({ x: p.x - 54, y: p.y - 38, w: 108, h: 112 })), out: Record<string, { x: number; y: number }> = {}, wide = Math.min(CHIP.w, size.w - 24)
    for (const s of signals) {
      const c = wire(s.from, s.to)
      if (!c) continue
      let best = { x: 0, y: 0, cost: Infinity }
      for (const t of [0.5, 0.4, 0.6, 0.3, 0.7]) for (const dy of [0, -50, 50, -90, 90, -135, 135]) for (const dx of [0, -70, 70, -140, 140, -210, 210]) {
        const p = c.at(t), x = Math.min(Math.max(12, p.x - wide / 2 + dx), size.w - wide - 12), y = Math.min(Math.max(10, p.y - CHIP.h / 2 + dy), size.h - CHIP.h - 10)
        const cost = blocks.reduce((sum, b) => sum + overlap({ x, y, w: wide, h: CHIP.h }, b), 0) + (Math.abs(dy) + Math.abs(dx) * 0.6) * 4 + Math.abs(t - 0.5) * 200
        if (cost < best.cost) best = { x, y, cost }
      }
      out[s.id] = best; blocks.push({ x: best.x - 6, y: best.y - 6, w: wide + 12, h: CHIP.h + 12 })
    }
    return out
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signals, at, size])
  const lit = new Set(signals.flatMap((s) => [s.from, s.to]))
  useGSAP(() => { if (ids && size.w) gsap.from('.agent:not([data-in])', { scale: 0, duration: 0.7, ease: 'back.out(1.8)', stagger: 0.05, clearProps: 'transform', onStart() { box.current?.querySelectorAll('.agent').forEach((n) => n.setAttribute('data-in', '')) } }) }, { scope: box, dependencies: [ids, size.w > 0] })
  return (
    <div className="neuron" ref={box} onClick={(e) => { if (e.target === e.currentTarget) onSelect?.(null) }}>
      <svg width={size.w} height={size.h} aria-hidden={!onPair}>
        {cells.map((c) => at[c.id] && <g key={c.id} className={`dendrites ${c.id === 'chaos' ? 'chaos' : ''} ${c.busy || lit.has(c.id) ? 'on' : ''}`}>{dendrites(c.id, at[c.id], c.id === 'director').map((x, i) => <g key={i}><path d={x.d} /><circle cx={x.e.x} cy={x.e.y} r="2.2" /></g>)}</g>)}
        {Object.entries(links).map(([key, n]) => {
          const [a, b] = key.split('|'), c = wire(a, b)
          return c && <g key={key} className={`wire ${selected && selected !== a && selected !== b ? 'dim' : ''}`}><path d={c.path} style={{ strokeWidth: 1.2 + Math.min(5, Math.log2(n + 1) * 1.1) }} />
            {onPair && <path className="hit" d={c.path} role="button" tabIndex={0} aria-label={`${name(a)} và ${name(b)}: ${n} tin`} onClick={() => onPair([a, b])} onKeyDown={(e) => { if (e.key === 'Enter') onPair([a, b]) }}><title>{`${name(a)} và ${name(b)}: ${n} tin. Bấm để đọc`}</title></path>}</g>
        })}
        {signals.map((s) => { const c = at[s.from] && at[s.to] && wire(s.from, s.to); if (!c) return null; const forward = s.from < s.to; return <Pulse key={s.id} kind={s.kind} path={forward ? c.path : c.path.replace(/M(\S+ \S+)Q(\S+ \S+) (\S+ \S+)/, 'M$3Q$2 $1')} /> })}
      </svg>
      {cells.map((c) => {
        const Icon = ICONS[c.id] ?? Sparkles, p = at[c.id]
        return p && <button type="button" key={c.id} className={`agent ${c.id === 'director' ? 'lead' : ''} ${c.id === 'chaos' ? 'chaos' : ''} ${c.busy ? 'busy' : ''} ${lit.has(c.id) ? 'lit' : ''} ${c.alarmed ? 'alarmed' : ''} ${selected === c.id ? 'selected' : ''} ${selected && selected !== c.id ? 'dim' : ''}`} style={{ left: p.x, top: p.y }} data-session-id={c.session} data-role={c.id} aria-pressed={selected === c.id} tabIndex={onSelect ? 0 : -1} onClick={() => onSelect?.(selected === c.id ? null : c.id)}>
          <i><Icon size={c.id === 'director' ? 30 : 24} strokeWidth={2} aria-hidden /></i><b>{c.name}</b><span className={c.failed ? 'bad-text' : ''}>{c.status}</span></button>
      })}
      {signals.map((s) => chips[s.id] && <div key={s.id} className={`bubble ${s.kind}`} style={{ left: chips[s.id].x, top: chips[s.id].y, width: Math.min(CHIP.w, size.w - 24) }} role="status" tabIndex={0} data-message-id={s.id} data-discussion-id={s.discussion} onMouseEnter={() => pin?.(s.id)} onMouseLeave={() => pin?.(null)} onFocus={() => pin?.(s.id)} onBlur={() => pin?.(null)}>
        <em>{name(s.from)} {KIND[s.kind]} {name(s.to)}</em><p>{s.text}</p></div>)}
    </div>
  )
}
