import { ArrowRight } from 'lucide-react'
import { useState } from 'react'
import { api, ApiError, setUser } from '../lib'
import { Backdrop } from '../parts/Backdrop'

/** Bản demo không có đăng nhập: chỉ hỏi tên để ghi vào lịch sử và lưu kịch bản riêng. */
export function NamePage({ current, onDone }: { current: string; onDone: () => void }) {
  const [name, setName] = useState(current), [error, setError] = useState(''), [busy, setBusy] = useState(false)
  const enter = async () => {
    setBusy(true); setError('')
    try { setUser((await api<{ name: string }>('/api/users', { body: { name } })).name); onDone() } catch (e) { setError(e instanceof ApiError ? e.errors.join('. ') : String(e)) } finally { setBusy(false) }
  }
  return (
    <main className="welcome">
      <Backdrop scene="beams" />
      <form onSubmit={(e) => { e.preventDefault(); void enter() }}>
        <h1>{current ? 'Đổi tên hiển thị' : 'Chào mừng đến với Event Labs'}</h1>
        <p>Nhập tên để lưu kịch bản và lịch sử mô phỏng của bạn. Đây là bản demo nên không cần mật khẩu.</p>
        <div className="field"><label htmlFor="user-name">Tên của bạn</label><input id="user-name" autoFocus autoComplete="name" maxLength={40} value={name} placeholder="Ví dụ: Minh Anh" onChange={(e) => setName(e.target.value)} /></div>
        {error && <p className="notice bad" role="alert">{error}</p>}
        <div className="actions"><button className="primary big" disabled={busy || !name.trim()}>{current ? 'Lưu tên' : 'Vào Event Labs'}<ArrowRight size={18} aria-hidden /></button>{current && <button type="button" className="quiet" onClick={onDone}>Hủy</button>}</div>
        <p className="muted">Người khác dùng trang này sẽ thấy tên và các lần mô phỏng của bạn. Ai nhập cùng tên sẽ dùng chung kịch bản đã lưu.</p>
      </form>
    </main>
  )
}
