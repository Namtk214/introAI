import { useEffect, useId, useRef, type ReactNode } from 'react'

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return <div className="field"><label htmlFor={id}>{label}</label>{children(id)}{hint && <small>{hint}</small>}</div>
}
export const Text = ({ label, value, onChange, hint, area, placeholder }: { label: string; value: string; onChange: (v: string) => void; hint?: string; area?: boolean; placeholder?: string }) => (
  <Field label={label} hint={hint}>{(id) => area ? <textarea id={id} rows={3} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} /> : <input id={id} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />}</Field>
)
export const Num = ({ label, value, onChange, hint, min = 0, max, step }: { label: string; value: number | null; onChange: (v: number) => void; hint?: string; min?: number; max?: number; step?: number }) => (
  <Field label={label} hint={hint}>{(id) => <input id={id} type="number" inputMode="numeric" min={min} max={max} step={step} value={value ?? ''} onChange={(e) => onChange(e.target.value === '' ? min : Number(e.target.value))} />}</Field>
)
export const Percent = ({ label, value, onChange, hint }: { label: string; value: number; onChange: (v: number) => void; hint?: string }) => <Num label={`${label} (%)`} value={Math.round(value * 100)} max={100} onChange={(v) => onChange(Math.min(100, v) / 100)} hint={hint} />
export const Time = ({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) => (
  <Field label={label}>{(id) => <input id={id} type="time" value={value} onChange={(e) => e.target.value && onChange(e.target.value)} />}</Field>
)
export const Pick = ({ label, value, options, onChange, empty, hint }: { label: string; value: string | null; options: [string, string][]; onChange: (v: string) => void; empty?: string; hint?: string }) => (
  <Field label={label} hint={hint}>{(id) => <select id={id} value={value ?? ''} onChange={(e) => onChange(e.target.value)}>{empty !== undefined && <option value="">{empty}</option>}{options.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>}</Field>
)
export const Check = ({ label, value, onChange, disabled, hint }: { label: string; value: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: string }) => (
  <label className="check"><input type="checkbox" checked={value} disabled={disabled} onChange={(e) => onChange(e.target.checked)} /><span>{label}{hint && <small>{hint}</small>}</span></label>
)
export function Multi({ label, value, options, onChange, hint }: { label: string; value: string[]; options: [string, string][]; onChange: (v: string[]) => void; hint?: string }) {
  const names = new Map(options)
  return (
    <Field label={label} hint={hint}>{(id) => (
      <div className="multi">
        {value.map((v) => <button type="button" className="chip" key={v} onClick={() => onChange(value.filter((x) => x !== v))} aria-label={`Bỏ ${names.get(v) ?? v}`}>{names.get(v) ?? v}<span aria-hidden>×</span></button>)}
        <select id={id} value="" onChange={(e) => e.target.value && onChange([...value, e.target.value])}><option value="">Thêm…</option>{options.filter(([k]) => !value.includes(k)).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      </div>)}
    </Field>
  )
}
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog ref={ref} onClose={onClose} aria-label={title}><div className="dialog-head"><h2>{title}</h2><button className="quiet" onClick={() => ref.current?.close()}>Đóng</button></div>{children}</dialog>
}
export function Bar({ value, bad, label }: { value: number; bad?: boolean; label?: string }) {
  return <div className={`bar ${bad ? 'bad' : ''}`} role="img" aria-label={label}><i style={{ width: `${Math.min(100, Math.max(0, value * 100))}%` }} /></div>
}
export const Verdict = ({ ok, children }: { ok: boolean; children: ReactNode }) => <span className={`verdict ${ok ? 'ok' : 'no'}`}><b aria-hidden>{ok ? '✓' : '!'}</b>{children}</span>
