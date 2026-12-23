import { useEffect, useRef, useState } from 'react'
import type { Message } from '../reducer'

const duration = (m: Message) => Math.min(7000, Math.max(3200, m.summary.length * 60))
/** Hiện tối đa hai lời thoại cùng lúc; tin mới xếp hàng, không chặn mô phỏng. */
export function useBubbles(messages: Message[], from: number) {
  const [shown, setShown] = useState<{ m: Message; until: number }[]>([])
  const [waiting, setWaiting] = useState(0)
  const queue = useRef<Message[]>([]), seen = useRef(from), pinned = useRef<string | null>(null)
  useEffect(() => {
    const last = messages.at(-1)?.seq ?? 0
    if (last < seen.current) { seen.current = last; queue.current = []; setShown([]) }
    for (const m of messages) if (m.seq > Math.max(seen.current, from)) queue.current.push(m)
    seen.current = Math.max(seen.current, last, from)
    if (queue.current.length > 8) queue.current = queue.current.slice(-4)
  }, [messages, from])
  useEffect(() => {
    const timer = setInterval(() => {
      const now = Date.now()
      setShown((old) => {
        let next = old.filter((b) => b.until > now || pinned.current === b.m.id)
        while (next.length < 2 && queue.current.length) {
          const i = queue.current.findIndex((m) => !next.some((b) => b.m.sender === m.sender))
          if (i < 0) break
          const [m] = queue.current.splice(i, 1)
          next = [...next, { m, until: now + duration(m) / (queue.current.length > 2 ? 1.8 : 1) }]
        }
        return next.length === old.length && next.every((b, i) => b === old[i]) ? old : next
      })
      setWaiting(queue.current.length)
    }, 150)
    return () => clearInterval(timer)
  }, [])
  return { bubbles: shown.map((b) => b.m), waiting, pin: useRef((id: string | null) => { pinned.current = id }).current, catchUp: () => { queue.current = queue.current.slice(-1); setShown([]) } }
}
