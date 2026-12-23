import gsap from 'gsap'
import { useEffect, useRef } from 'react'

export type Scene = 'beams' | 'shapes' | 'stars' | 'dots'
const COLORS = ['#1f4bff', '#ff4f9a', '#ffd43b', '#17c795']

/** Nền chuyển động vẽ bằng canvas. Mỗi trang một cảnh; tự dừng khi tab ẩn hoặc người dùng chọn giảm chuyển động. */
export function Backdrop({ scene, tint }: { scene: Scene; tint?: string }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const el = ref.current!, c = el.getContext('2d')
    if (!c) return
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    let w = 0, h = 0
    const mouse = { x: 0.5, y: 0.5 }, eased = { x: 0.5, y: 0.5 }
    const rnd = (i: number, k: number) => { const v = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return v - Math.floor(v) }
    const draw = (t: number) => {
      c.clearRect(0, 0, w, h)
      eased.x += (mouse.x - eased.x) * 0.05; eased.y += (mouse.y - eased.y) * 0.05
      if (scene === 'beams') {
        c.globalCompositeOperation = 'multiply'
        COLORS.forEach((color, i) => {
          const x = w * (0.12 + i * 0.25), a = Math.PI / 2 + Math.sin(t * (0.22 + i * 0.05) + i * 1.7) * 0.42 + (0.5 - eased.x) * 0.35, len = h * 1.5, spread = 0.13 + 0.03 * Math.sin(t * 0.5 + i)
          const g = c.createLinearGradient(x, -20, x + Math.cos(a) * len, Math.sin(a) * len)
          g.addColorStop(0, color + '66'); g.addColorStop(0.75, color + '00')
          c.fillStyle = g; c.beginPath(); c.moveTo(x, -30)
          c.lineTo(x + Math.cos(a - spread) * len, Math.sin(a - spread) * len); c.lineTo(x + Math.cos(a + spread) * len, Math.sin(a + spread) * len); c.fill()
        })
        c.globalCompositeOperation = 'source-over'
      } else if (scene === 'shapes') {
        for (let i = 0; i < 12; i++) {
          const left = i % 2 === 0, size = 16 + rnd(i, 1) * 44, x = (left ? rnd(i, 2) * 0.13 : 1 - rnd(i, 2) * 0.13) * w + (eased.x - 0.5) * size, y = ((rnd(i, 3) + t * (0.006 + rnd(i, 4) * 0.008)) % 1.2) * h * 1.1 - 60
          c.save(); c.translate(x, h - y); c.rotate(t * 0.15 * (left ? 1 : -1) + i); c.fillStyle = c.strokeStyle = i % 3 ? COLORS[i % 4] : tint ?? COLORS[0]; c.lineWidth = 5; c.beginPath()
          if (i % 4 === 0) { c.arc(0, 0, size / 2, 0, 7); c.fill() } else if (i % 4 === 1) { c.arc(0, 0, size / 2, 0, 7); c.stroke() }
          else if (i % 4 === 2) { for (let k = 0; k < 16; k++) { const r = k % 2 ? size / 2 : size / 3.2, a = (k / 16) * Math.PI * 2; c.lineTo(Math.cos(a) * r, Math.sin(a) * r) } c.fill() }
          else { c.moveTo(-size, 0); c.bezierCurveTo(-size / 2, -size / 1.5, -size / 4, size / 1.5, 0, 0); c.bezierCurveTo(size / 4, -size / 1.5, size / 2, size / 1.5, size, 0); c.lineCap = 'round'; c.stroke() }
          c.restore()
        }
      } else if (scene === 'stars') {
        for (let i = 0; i < 90; i++) {
          const depth = 0.3 + rnd(i, 1) * 0.7, x = ((rnd(i, 2) + t * 0.003 * depth) % 1) * w + (0.5 - eased.x) * 26 * depth, y = rnd(i, 3) * h + (0.5 - eased.y) * 18 * depth
          c.globalAlpha = 0.18 + 0.4 * Math.abs(Math.sin(t * 0.6 * depth + i)) * depth; c.fillStyle = i % 9 ? '#c9cfff' : COLORS[i % 4]; c.beginPath(); c.arc(x, y, 0.7 + depth * 1.3, 0, 7); c.fill()
        }
        c.globalAlpha = 1
      } else {
        const gap = 26
        c.fillStyle = tint ?? '#ffffff'
        for (let x = gap / 2; x < w; x += gap) for (let y = gap / 2; y < h; y += gap) {
          const wave = Math.sin(x * 0.011 + t * 0.8) + Math.cos(y * 0.018 - t * 0.6 + x * 0.004), r = 1 + Math.max(0, wave) * 3.4 * (x / w)
          c.globalAlpha = 0.28; c.beginPath(); c.arc(x, y, r, 0, 7); c.fill()
        }
        c.globalAlpha = 1
      }
    }
    const tick = (time: number) => { if (!document.hidden) draw(time) }
    const fit = () => { const r = el.getBoundingClientRect(), d = Math.min(devicePixelRatio, 2); w = r.width; h = r.height; el.width = w * d; el.height = h * d; c.setTransform(d, 0, 0, d, 0, 0); draw(still ? 3 : gsap.ticker.time) }
    const watch = new ResizeObserver(fit); watch.observe(el); fit()
    const move = (e: PointerEvent) => { mouse.x = e.clientX / innerWidth; mouse.y = e.clientY / innerHeight }
    if (!still) { gsap.ticker.add(tick); addEventListener('pointermove', move) }
    return () => { watch.disconnect(); gsap.ticker.remove(tick); removeEventListener('pointermove', move) }
  }, [scene, tint])
  return <canvas ref={ref} className="backdrop" aria-hidden />
}
