import { useEffect, useState } from 'react'
import { UserRound } from 'lucide-react'
import { api, getUser, go, useLocation } from './lib'
import { Arena } from './pages/Arena'
import { Compare } from './pages/Compare'
import { Wizard } from './pages/Wizard'
import { Home } from './pages/Home'
import { NamePage } from './pages/Name'
import { ReportPage } from './pages/Report'
import type { Meta } from './types'

export function App() {
  const url = useLocation()
  const [path, query] = url.split('?')
  const params = new URLSearchParams(query)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [error, setError] = useState(''), [naming, setNaming] = useState(!getUser())
  const user = getUser()
  useEffect(() => { api<Meta>('/api/meta').then(setMeta).catch((e) => setError(e.message)) }, [])
  const parts = path.split('/').filter(Boolean)
  let page = <Home />
  if (parts[0] === 'events' && parts[1] && meta) page = <Wizard key={url} id={parts[1]} fromRun={params.get('run')} meta={meta} />
  else if (parts[0] === 'runs' && parts[2] === 'report') page = <ReportPage key={parts[1]} id={parts[1]} />
  else if (parts[0] === 'runs' && parts[1]) page = <Arena key={parts[1]} id={parts[1]} at={Number(params.get('seq')) || undefined} />
  else if (parts[0] === 'compare') page = <Compare key={url} a={params.get('a') ?? ''} b={params.get('b') ?? ''} />
  if (naming) page = <NamePage current={user} onDone={() => setNaming(false)} />
  return (
    <>
      {meta?.fake && <div className="fake-banner" role="alert">MODEL GIẢ: chế độ kiểm thử giao diện, hội thoại không phải do AI tạo</div>}
      <header className={`site ${!naming && parts[0] === 'runs' && parts[2] !== 'report' ? 'dark' : ''}`}>
        <button className="brand" onClick={() => go('/')}>Event<i>Lab</i></button>
        <div className="site-side">{meta && <span className="model">{meta.problem ? <b className="bad-text">{meta.problem}</b> : <>AI: {meta.model}</>}</span>}
          {user && !naming && <button className="who" onClick={() => setNaming(true)} aria-label={`Đổi tên, đang là ${user}`}><UserRound size={16} aria-hidden /><span>{user}</span></button>}</div>
      </header>
      {error && <p className="notice bad" role="alert">{error}</p>}
      {page}
    </>
  )
}
