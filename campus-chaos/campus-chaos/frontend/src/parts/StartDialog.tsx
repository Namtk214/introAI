import { Clock, Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../lib'
import { Dialog } from './ui'

export interface Estimate { low: number; high: number; samples: number; active: number; slots: number; free_in: number }
export const doneAt = (from: Date, minutes: number) => new Date(from.getTime() + minutes * 60000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })

/** Báo thời gian chạy trước khi bắt đầu, để người dùng không ngồi chờ mà không biết bao lâu. */
export function StartDialog({ busy, error, onStart, onClose }: { busy: boolean; error: string; onStart: () => void; onClose: () => void }) {
  const [e, setE] = useState<Estimate | null>(null), [failed, setFailed] = useState('')
  useEffect(() => {
    const ask = () => void api<Estimate>('/api/estimate').then((x) => { setE(x); setFailed('') }).catch((x) => setFailed(x.message))
    ask()
    const timer = setInterval(ask, 5000)
    return () => clearInterval(timer)
  }, [])
  const now = new Date(), full = !!e && e.active >= e.slots
  return (
    <Dialog title="Trước khi bắt đầu" onClose={onClose}>
      {!e ? <p className="muted">{failed || 'Đang ước tính thời gian…'}</p> : <>
        <div className="eta"><Clock size={30} aria-hidden /><p><b>Khoảng {e.low}–{e.high} phút</b><span>Nếu bắt đầu bây giờ, dự kiến có báo cáo trong khoảng {doneAt(now, e.low)}–{doneAt(now, e.high)}.</span></p></div>
        <ul className="notes">
          <li>{e.samples >= 3 ? `Ước tính từ ${e.samples} lần chạy đã xong gần đây.` : 'Ước tính ban đầu, sẽ chính xác hơn sau vài lần chạy.'} Sự kiện nhiều sự cố thường lâu hơn vì các ban phải trao đổi nhiều hơn.</li>
          <li>Bạn có thể đóng trang, mô phỏng vẫn tiếp tục. Mở lại ở mục Lịch sử mô phỏng.</li>
          <li>Cần kết quả ngay? Phần Phân tích rủi ro chỉ mất khoảng 1 đến 2 phút.</li>
        </ul>
        {full && <p className="notice warn">Đang có {e.active} mô phỏng chạy cùng lúc, đã đủ số chỗ.{e.free_in > 0 && ` Khoảng ${e.free_in} phút nữa sẽ có chỗ trống.`}</p>}
      </>}
      {error && <p className="notice bad" role="alert">{error}</p>}
      <div className="actions"><button className="primary big" disabled={busy || full || (!e && !failed)} onClick={onStart}><Play size={18} aria-hidden />{busy ? 'Đang tạo…' : 'Chạy ngay'}</button><button className="secondary" onClick={onClose}>Để sau</button></div>
    </Dialog>
  )
}
