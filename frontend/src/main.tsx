import '@fontsource/outfit/400.css'
import '@fontsource/outfit/500.css'
import '@fontsource/outfit/600.css'
import './styles.css'
import './theme'
import { Component, StrictMode, useEffect, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, onSignedOut, refresh, type Job, type Me, type Status, useApi } from './api'
import { today } from './format'
import { tr } from './i18n'
import { Accounts } from './pages/Accounts'
import { Connect, finishEnable } from './pages/Connect'
import { Contracts } from './pages/Contracts'
import { Login } from './pages/Login'
import { More } from './pages/More'
import { Overview } from './pages/Overview'
import { Transactions } from './pages/Transactions'
import { SyncDialog } from './sync'
import { Button, go, Link, Problem, Toasts, usePath, usePhone } from './ui'
import { ViewContext } from './view'

/** Without this, one mistake while drawing would leave an empty page. */
class Guard extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false }
  static getDerivedStateFromError = () => ({ broken: true })
  render() {
    if (!this.state.broken) return this.props.children
    return <main className="page"><h1>{tr('Da ist etwas schiefgelaufen')}</h1><p>{tr('Diese Seite lässt sich gerade nicht anzeigen. Deine Daten sind davon nicht betroffen.')}</p><Button look="main" onClick={() => location.reload()}>{tr('Neu laden')}</Button></main>
  }
}

function App() {
  const [state, setState] = useState<'loading' | 'setup' | 'login' | 'in' | 'offline'>('loading')
  const [status, setStatus] = useState<Status | null>(null)
  const check = async () => {
    try {
      const found = await api<Status>('GET', '/status')
      setStatus(found)
      if (!found.ready) return setState('setup')
      await api('GET', '/me')
      setState('in')
    } catch (e) {
      setState(e instanceof ApiError && e.status === 401 ? 'login' : 'offline')
    }
  }
  useEffect(() => {
    onSignedOut(() => setState('login'))
    check()
  }, [])
  if (state === 'loading') return null
  if (state === 'offline') return <main className="page"><p>{tr('BankGuru ist gerade nicht erreichbar.')}</p><Button look="main" onClick={check}>{tr('Noch einmal versuchen')}</Button></main>
  if (state !== 'in') return <Login key={state} status={status!} first={state === 'setup'} done={() => setState('in')} restored={check} />
  return <Shell signOut={async () => { await api('POST', '/logout').catch(() => {}); setState('login') }} />
}

const NAV: [string, string][] = [['/', tr('Übersicht')], ['/umsaetze', tr('Umsätze')], ['/vertraege', tr('Verträge')], ['/konten', tr('Konten')], ['/mehr', tr('Mehr')]]

function Shell({ signOut }: { signOut: () => void }) {
  const { data: me, error } = useApi<Me>('/me')
  const phone = usePhone()
  const url = new URL(usePath(), location.origin)
  const [stored, setStored] = useState(() => localStorage.getItem('space') ?? '')
  const [month, setMonth] = useState(today().slice(0, 7))
  const [sync, setSync] = useState<{ key: number; start: () => Promise<Job> } | null>(null)
  if (!me) return error ? <main className="page"><Problem text={error} /><Button look="main" onClick={refresh}>{tr('Noch einmal versuchen')}</Button></main> : null
  const valid = stored === 'all' || me.spaces.some((s) => String(s.id) === stored)
  const space = valid ? stored : String(me.start)
  const setSpace = (s: string) => {
    localStorage.setItem('space', s)
    setStored(s)
  }
  const open = (start: () => Promise<Job>) => setSync({ key: Date.now(), start })
  const view = {
    me, space, setSpace, month, setMonth,
    startSync: (id: number) => open(() => api<Job>('POST', `/connections/${id}/sync`)),
    showJob: (id: string) => open(() => api<Job>('GET', `/jobs/${id}`)),
  }
  const path = url.pathname
  const home = path === '/'
  const here = (to: string) => (to === '/' ? home : path.startsWith(to))
  const links = NAV.map(([to, name]) => <Link key={to} to={to} aria-current={here(to) ? 'page' : undefined}>{name}</Link>)
  return (
    <ViewContext value={view}>
      {!phone && (
        <header className="top">
          <Link to="/" className="brand">BankGuru</Link>
          <nav aria-label={tr('Hauptmenü')}>{links}</nav>
          {me.spaces.length > 1 && (
            <div className="switch" role="group" aria-label={tr('Bereich')}>
              {[...me.spaces.map((s) => [String(s.id), s.name]), ['all', tr('Alles')]].map(([id, name]) => <button key={id} type="button" aria-pressed={space === id} onClick={() => setSpace(id)}>{name}</button>)}
            </div>
          )}
        </header>
      )}
      {phone && !home && me.spaces.length > 1 && (
        <div className="phone-top">
          <select className="quiet-select" aria-label={tr('Bereich')} value={space} onChange={(e) => setSpace(e.target.value)}>
            {me.spaces.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}<option value="all">{tr('Alles')}</option>
          </select>
        </div>
      )}
      <Guard key={path}>{home ? <Overview />
        : path === '/umsaetze' ? <Transactions key={url.searchParams.get('id')} query={url.searchParams} />
        : path === '/konten' ? <Accounts />
        : path === '/konten/verbinden' ? <Connect query={url.searchParams} />
        : path === '/vertraege' ? <Contracts />
        : path.startsWith('/mehr') ? <More section={path.split('/')[2] ?? ''} item={path.split('/')[3] ?? ''} signOut={signOut} />
        : path === '/eb' ? <BackFromBank query={url.search} />
        : <main className="page"><h1>{tr('Diese Seite gibt es nicht')}</h1><Link to="/">{tr('Zur Übersicht')}</Link></main>}</Guard>
      {phone && <nav className="bottom" aria-label={tr('Hauptmenü')}>{links}</nav>}
      {sync && <SyncDialog key={sync.key} start={sync.start} onClose={() => setSync(null)} />}
    </ViewContext>
  )
}

/** Where Enable Banking sends the user after the login at the bank. */
function BackFromBank({ query }: { query: string }) {
  const [error, setError] = useState('')
  useEffect(() => {
    // The code works only once; taking it out of the address keeps a reload from trying again.
    if (!query) return go('/konten')
    history.replaceState(null, '', '/eb')
    finishEnable(query).then((job) => go(`/konten/verbinden?job=${job.id}`), (e) => setError(e.message))
    // eslint-disable-next-line
  }, [])
  return <main className="page"><h1>{tr('Bank verbinden')}</h1>{error ? <><Problem text={error} /><Link to="/konten">{tr('Zu den Konten')}</Link></> : <p className="waiting">{tr('Schließe die Verbindung ab …')}</p>}</main>
}

createRoot(document.getElementById('root')!).render(<StrictMode><Guard><Toasts><App /></Toasts></Guard></StrictMode>)
