import { create } from 'zustand'
import { api } from './lib'
import { absorb, empty, reduce, type RunState } from './reducer'
import type { RunEvent, Template } from './types'

interface Store {
  runId: string | null; template: Template | null; events: RunEvent[]; live: RunState; view: RunState; cursor: number | null; connected: boolean; historyEnd: number; loadError: string | null
  open: (id: string, at?: number) => void; close: () => void; seek: (seq: number | null) => void
}
let source: EventSource | null = null
let poll: ReturnType<typeof setInterval> | undefined
let pending = new Map<number, RunEvent>()
let filling = false
const upTo = (events: RunEvent[], seq: number) => { let s = empty(); for (const e of events) { if (e.seq > seq) break; s = reduce(s, e) } return s }

export const useRun = create<Store>((set, get) => {
  const receive = (batch: RunEvent[]) => {
    const { events, live, runId } = get()
    let next = events
    for (const e of batch) if (e.run_id === runId) next = absorb(next, pending, e)
    if (next !== events) {
      let state = live
      for (const e of next.slice(events.length)) state = reduce(state, e)
      set({ events: next, live: state, ...(get().cursor === null ? { view: state } : {}) })
    }
    if (pending.size && !filling && runId) {
      filling = true
      void api<{ events: RunEvent[] }>(`/api/runs/${runId}/events?after=${get().events.length}&limit=1000`).then((r) => { filling = false; receive(r.events) }).catch(() => { filling = false })
    }
  }
  return {
    runId: null, template: null, events: [], live: empty(), view: empty(), cursor: null, connected: false, historyEnd: 0, loadError: null,
    open: (id, at) => {
      get().close()
      set({ runId: id })
      void (async () => {
        try {
          const template = await api<Template>(`/api/runs/${id}/template`)
          const past: RunEvent[] = []
          let closed = false
          for (;;) {
            const page: { events: RunEvent[]; last_seq: number; closed: boolean } = await api(`/api/runs/${id}/events?after=${past.length}&limit=1000`)
            past.push(...page.events)
            closed = page.closed
            if (past.length >= page.last_seq || !page.events.length) break
          }
          if (get().runId !== id) return
          set({ template, historyEnd: past.length })
          receive(past)
          if (at) get().seek(at)
          if (closed) return
          source = new EventSource(`/api/runs/${id}/stream?after=${past.length}`)
          source.onopen = () => set({ connected: true })
          source.onerror = () => set({ connected: false })
          let heard = Date.now()
          source.onmessage = (m) => { heard = Date.now(); receive([JSON.parse(m.data) as RunEvent]) }
          // Vài dịch vụ đưa trang lên mạng chặn luồng trực tiếp. Im lặng 5 giây thì tự hỏi lại máy chủ.
          poll = setInterval(() => {
            if (Date.now() - heard < 5000 || filling) return
            void api<{ events: RunEvent[]; last_seq: number; closed: boolean }>(`/api/runs/${id}/events?after=${get().events.length}&limit=1000`).then((r) => {
              if (get().runId !== id) return
              receive(r.events)
              if (r.closed && get().events.length >= r.last_seq) { clearInterval(poll); source?.close(); set({ connected: false }) }
            }).catch(() => {})
          }, 3000)
          source.addEventListener('end', () => { clearInterval(poll); source?.close(); set({ connected: false }) })
        } catch (error) {
          if (get().runId === id) set({ loadError: (error as Error).message })
        }
      })()
    },
    close: () => {
      clearInterval(poll); source?.close(); source = null; pending = new Map(); filling = false
      set({ runId: null, template: null, events: [], live: empty(), view: empty(), cursor: null, connected: false, historyEnd: 0, loadError: null })
    },
    seek: (seq) => {
      const { events, live } = get()
      if (seq === null || seq >= events.length && !['FINISHED', 'FAILED', 'STOPPED'].includes(live.status)) set({ cursor: null, view: live })
      else { const at = Math.max(1, Math.min(seq, events.length)); set({ cursor: at, view: upTo(events, at) }) }
    },
  }
})
