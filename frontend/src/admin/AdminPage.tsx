import { useCallback, useEffect, useRef, useState } from 'react'
import './admin.css'
import OverviewTab, { type Stats } from './OverviewTab'
import QualityTab from './QualityTab'
import ReviewTab from './ReviewTab'
import TraceTab from './TraceTab'
import { AdminError, adminFetch } from './shared'

const CODE_KEY = 'blinky.admin.code'
type Tab = 'overview' | 'review' | 'quality' | 'trace'
// #review, #quality, #trace or #trace=<answer id> (the chat's developer line links there)
const fromHash = (): [Tab, string] => {
  const [name, id = ''] = location.hash.slice(1).split('=')
  return [(['review', 'quality', 'trace'] as string[]).includes(name) ? (name as Tab) : 'overview', decodeURIComponent(id)]
}

export default function AdminPage() {
  const [code, setCode] = useState(() => { try { return sessionStorage.getItem(CODE_KEY) || '' } catch { return '' } })
  const [draft, setDraft] = useState('')
  const [days, setDays] = useState(7)
  const [internal, setInternal] = useState(false)
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [spinning, setSpinning] = useState(false)
  const [tab, setTab] = useState<Tab>(() => fromHash()[0])
  const [traceId, setTraceId] = useState(() => fromHash()[1])
  const [qualityKey, setQualityKey] = useState(0)
  const refresh = () => { setSpinning(true); void load(code); setQualityKey((k) => k + 1) }
  const switchTab = (next: Tab, id = traceId) => {
    setTab(next)
    const hash = next === 'overview' ? '' : next === 'trace' && id ? `#trace=${encodeURIComponent(id)}` : `#${next}`
    try { history.replaceState(null, '', hash || location.pathname) } catch { /* ignore */ }
  }
  const openTrace = (id: string) => { setTraceId(id); switchTab('trace', id) }

  const latest = useRef(0) // only the newest request may update the page (window or filter changed meanwhile)
  const load = useCallback(async (adminCode: string) => {
    if (!adminCode) return
    const seq = ++latest.current
    setLoading(true)
    setError('')
    try {
      const res = await adminFetch(`/api/admin/stats?days=${days}&include_internal=${internal}`, adminCode)
      if (seq !== latest.current) return
      const data = await res.json()
      if (seq !== latest.current) return
      setStats(data)
      try { sessionStorage.setItem(CODE_KEY, adminCode) } catch { /* storage blocked */ }
    } catch (e) {
      if (seq !== latest.current) return
      setError(e instanceof Error ? e.message : 'Could not load the dashboard.')
      if (e instanceof AdminError && e.status === 401) { // back to the login form
        setCode('')
        try { sessionStorage.removeItem(CODE_KEY) } catch { /* storage blocked */ }
      }
    } finally {
      if (seq === latest.current) setLoading(false)
    }
  }, [days, internal])

  useEffect(() => { void load(code) }, [code, load])
  useEffect(() => { document.title = 'Blinky Admin' }, [])

  if (!code) {
    return (
      <div className="admin" dir="ltr" lang="en">
        <form className="login" onSubmit={(e) => { e.preventDefault(); setCode(draft.trim()) }}>
          <img src="/icon-192.png" alt="" width={48} height={48} />
          <h1>Blinky Admin</h1>
          <label htmlFor="admin-code">Admin code</label>
          <input id="admin-code" type="password" value={draft} onChange={(e) => setDraft(e.target.value)} autoFocus />
          <button type="submit" disabled={!draft.trim()}>Open dashboard</button>
          {error && <p className="error-text">{error}</p>}
          <p className="muted small">Set <code>ADMIN_CODE</code> in <code>backend/.env</code>.</p>
        </form>
      </div>
    )
  }

  const o = stats?.overview
  return (
    <div className="admin" dir="ltr" lang="en">
      <div className="admin-sticky">
      <header className="admin-top">
        <div className="brand">
          <button type="button" className="avatar-btn" aria-label="Refresh dashboard (Blinky icon)" onClick={refresh} disabled={loading}>
            <img src="/icon-192.png" alt="" width={32} height={32} className={spinning ? 'spin' : ''}
              onAnimationEnd={() => setSpinning(false)} />
          </button>
          <h1>Blinky Admin</h1>
        </div>
        <div className="controls">
          {tab === 'overview' && (
            <>
              <label>Window
                <select id="admin-days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
                  <option value={1}>24 hours</option><option value={7}>7 days</option><option value={30}>30 days</option>
                </select>
              </label>
              <label className="check"><input id="admin-internal" type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Include evaluation and test runs</label>
            </>
          )}
          <button type="button" onClick={refresh} disabled={loading}>{loading ? 'Loading…' : 'Refresh'}</button>
          <a href="/" target="_blank" rel="noopener noreferrer" className="muted">Open Blinky</a>
        </div>
      </header>

      <nav className="admin-tabs" role="tablist" aria-label="Dashboard sections">
        {(['overview', 'review', 'quality', 'trace'] as const).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => switchTab(t)}>
            {t === 'overview' ? 'Overview' : t === 'review' ? `Findings${o?.open_findings ? ` (${o.open_findings})` : ''}` : t === 'quality' ? 'Calibrate LLM Judge' : 'Trace'}
          </button>
        ))}
      </nav>
      </div>

      {tab === 'review' && <ReviewTab key={qualityKey} code={code} onCountsChange={() => void load(code)} onOpenTrace={openTrace} />}
      {tab === 'trace' && <TraceTab key={qualityKey} code={code} answerId={traceId} onSelect={openTrace} />}
      {tab === 'quality' && <QualityTab key={qualityKey} code={code} />}

      {tab === 'overview' && error && <p className="error-text banner">{error}</p>}
      {tab === 'overview' && !stats && !error && <p className="muted banner">Loading…</p>}

      {tab === 'overview' && stats && <OverviewTab stats={stats} onOpen={switchTab} />}
    </div>
  )
}
