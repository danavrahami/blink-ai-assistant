import { useCallback, useEffect, useState } from 'react'
import './admin.css'
import QualityTab from './QualityTab'

// Shapes returned by GET /api/admin/stats (backend/admin.py).
interface Brief {
  id: string; ts: string; question: string; answer: string; route: string; guard: string; error: string | null
  level: string; prompt_version: string; feedback_reason: string | null; feedback_comment: string | null
}
interface Stats {
  window_days: number; include_internal: boolean; generated_at: string
  overview: {
    questions: number; questions_today: number; devices: number; latency_p50_s: number | null
    latency_p95_s: number | null; error_rate: number; guard_rate: number; thumbs_down_rate: number | null; rated: number
  }
  budget: {
    budget_usd: number; spent_usd: number; since: string | null; per_day_usd: number; projected_runout: string | null
    rates: { input_per_m: number; output_per_m: number; per_search: number }
  }
  daily: { date: string; questions: number; cost: number; routes: Record<string, number> }[]
  routes: Record<string, number>
  help_coverage: number | null
  help_gaps: { question: string; count: number }[]
  tools: Record<string, { calls: number; ok: number; p50_ms: number | null; p95_ms: number | null }>
  market: {
    modes: Record<string, number>; cache_hit_ratio: number | null
    top_tickers: { symbol: string; count: number }[]; unsupported: { symbol: string; count: number }[]
  }
  guard_events: [string, number][]
  errors: Brief[]
  tool_errors: { ts: string; tool: string; args: string; error: string | null }[]
  feedback: { up: number; down: number; reasons: Record<string, number>; queue: Brief[] }
}

const ROUTES: [string, string, string][] = [
  ['help_file', 'Help file', 'var(--a-green)'],
  ['blink_site_search', 'Blink site search', 'var(--a-teal)'],
  ['web_search', 'Web search', 'var(--a-blue)'],
  ['market_data', 'Market data', 'var(--a-yellow)'],
  ['general', 'General knowledge', 'var(--a-grey)'],
  ['support_fallback', 'Support referral', 'var(--a-pink)'],
  ['error', 'Error', 'var(--a-red)'],
]
const MODE_COLORS: Record<string, string> = {
  live: 'var(--a-green)', cache: 'var(--a-blue)', snapshot: 'var(--a-yellow)', synthetic: 'var(--a-grey)',
  failed: 'var(--a-red)',
}
const CODE_KEY = 'blinky.admin.code'

const pct = (v: number | null | undefined, digits = 0) => (v == null ? '—' : `${(v * 100).toFixed(digits)}%`)
const usd = (v: number) => `$${v.toFixed(2)}`
const time = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
// Answer excerpts are shown as plain text: drop Markdown emphasis, headings and link targets.
const plain = (md: string) => md.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/\*\*|__|`|^#+\s*/gm, '')
const day = (iso: string) => new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

function Tile({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: 'warn' | 'bad' }) {
  return (
    <div className={`tile ${tone ?? ''}`}>
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      {note && <div className="tile-note">{note}</div>}
    </div>
  )
}

function Panel({ title, note, children, wide }: { title: string; note?: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <section className={`panel ${wide ? 'wide' : ''}`}>
      <header><h2>{title}</h2>{note && <p>{note}</p>}</header>
      {children}
    </section>
  )
}

function Budget({ b, daily }: { b: Stats['budget']; daily: Stats['daily'] }) {
  const used = Math.min(b.spent_usd / b.budget_usd, 1)
  const max = Math.max(...daily.map((d) => d.cost), 0.01)
  return (
    <>
      <div className="budget-head">
        <span className="budget-spent">{usd(b.spent_usd)}</span>
        <span className="muted">of {usd(b.budget_usd)} · {usd(b.per_day_usd)}/day recently</span>
      </div>
      <div className="meter" role="img" aria-label={`${pct(used)} of the budget used`}>
        <div className={`meter-fill ${used > 0.8 ? 'bad' : used > 0.5 ? 'warn' : ''}`} style={{ width: `${used * 100}%` }} />
      </div>
      <p className="muted small">
        {b.projected_runout ? <>At this rate the budget runs out around <strong>{day(b.projected_runout)}</strong>.</> : 'No recent spend.'}
        {' '}Estimate from logged tokens at ${b.rates.input_per_m}/M in, ${b.rates.output_per_m}/M out, ${b.rates.per_search}/search; judge calls not included.
      </p>
      <div className="bars" aria-label="Estimated cost per day">
        {daily.map((d, i) => (
          <div key={d.date} className="bar-col" title={`${day(d.date)}: ${usd(d.cost)}`}>
            <div className="bar" style={{ height: `${(d.cost / max) * 100}%` }} />
            <span>{i % Math.ceil(daily.length / 8) === 0 || i === daily.length - 1 ? day(d.date) : ''}</span>
          </div>
        ))}
      </div>
    </>
  )
}

interface BarItem { key: string; label: string; value: number; color?: string; note?: string }

/** Horizontal bars, sorted largest first, with the count and share at the end of each bar. */
function HBars({ items, total, empty = 'No data in this window.', label }: {
  items: BarItem[]; total?: number; empty?: string; label: string
}) {
  const rows = [...items].filter((i) => i.value > 0).sort((a, b) => b.value - a.value)
  if (!rows.length) return <p className="muted small">{empty}</p>
  const max = rows[0].value
  const sum = total ?? rows.reduce((a, r) => a + r.value, 0)
  return (
    <div className="hbars" role="list" aria-label={label}>
      {rows.map((r) => (
        <div key={r.key} className="hbar-row" role="listitem">
          <div className="hbar-label">{r.label}{r.note && <span className="muted small"> · {r.note}</span>}</div>
          <div className="hbar-track">
            <div className="hbar-fill" style={{ width: `${(r.value / max) * 100}%`, background: r.color ?? 'var(--a-blue)' }} />
          </div>
          <div className="hbar-value"><b>{r.value}</b> <span className="muted">{pct(r.value / sum)}</span></div>
        </div>
      ))}
    </div>
  )
}

const MODE_LABELS: Record<string, [string, string]> = {
  live: ['Live', 'fetched from Yahoo now'],
  cache: ['Cache', 'reused within 10 min'],
  snapshot: ['Snapshot', 'recorded backup, Yahoo failed'],
  synthetic: ['Synthetic', 'test tickers'],
  failed: ['Failed', 'unknown or unsupported ticker'],
}

function ToolTimes({ tools }: { tools: Stats['tools'] }) {
  const max = Math.max(...Object.values(tools).map((t) => t.p95_ms ?? 0), 1)
  return (
    <table className="tools">
      <thead><tr><th>Tool</th><th>Calls</th><th>Success</th><th>Response time (p50 / p95)</th></tr></thead>
      <tbody>
        {Object.entries(tools).map(([name, t]) => (
          <tr key={name}>
            <td><code>{name}</code></td>
            <td>{t.calls}</td>
            <td className={t.ok < t.calls ? 'warn-text' : ''}>{pct(t.ok / t.calls)}</td>
            <td>
              <div className="lat">
                <div className="lat-p95" style={{ width: `${((t.p95_ms ?? 0) / max) * 100}%` }} />
                <div className="lat-p50" style={{ width: `${((t.p50_ms ?? 0) / max) * 100}%` }} />
              </div>
              <span className="muted small">{t.p50_ms ?? '—'} / {t.p95_ms ?? '—'} ms</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function Queue({ rows, empty, showReason }: { rows: Brief[]; empty: string; showReason?: boolean }) {
  if (!rows.length) return <p className="muted">{empty}</p>
  return (
    <div className="table-scroll">
      <table>
        <thead><tr><th>When</th><th>Question</th><th>Answer</th><th>Source</th>{showReason ? <th>Reason</th> : <th>Error</th>}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="nowrap">{time(r.ts)}</td>
              <td dir="auto" className="he">{r.question}</td>
              <td dir="auto" className="he excerpt">{plain(r.answer) || '—'}</td>
              <td><span className="chip">{r.route}</span><div className="muted small">{r.prompt_version}</div></td>
              {showReason
                ? <td dir="auto">{r.feedback_reason ?? '—'}{r.feedback_comment && <div className="muted small">“{r.feedback_comment}”</div>}</td>
                : <td className="small">{r.error}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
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
  const [tab, setTab] = useState<'overview' | 'quality'>(() => (location.hash === '#quality' ? 'quality' : 'overview'))
  const [qualityKey, setQualityKey] = useState(0)
  const refresh = () => { setSpinning(true); void load(code); setQualityKey((k) => k + 1) }
  const switchTab = (next: 'overview' | 'quality') => {
    setTab(next)
    try { history.replaceState(null, '', next === 'quality' ? '#quality' : location.pathname) } catch { /* ignore */ }
  }

  const load = useCallback(async (adminCode: string) => {
    if (!adminCode) return
    setLoading(true)
    setError('')
    try {
      const res = await fetch(`/api/admin/stats?days=${days}&include_internal=${internal}`, { headers: { 'X-Admin-Code': adminCode } })
      if (res.status === 401) {
        setError('Wrong admin code.')
        setCode('')
        try { sessionStorage.removeItem(CODE_KEY) } catch { /* storage blocked */ }
        return
      }
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `HTTP ${res.status}`)
      setStats(await res.json())
      try { sessionStorage.setItem(CODE_KEY, adminCode) } catch { /* storage blocked */ }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the dashboard.')
    } finally {
      setLoading(false)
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
        {(['overview', 'quality'] as const).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => switchTab(t)}>
            {t === 'overview' ? 'Overview' : 'Quality'}
          </button>
        ))}
      </nav>

      {tab === 'quality' && <QualityTab key={qualityKey} code={code} />}

      {tab === 'overview' && error && <p className="error-text banner">{error}</p>}
      {tab === 'overview' && !stats && !error && <p className="muted banner">Loading…</p>}

      {tab === 'overview' && stats && o && (
        <main className="grid">
          <div className="tiles wide">
            <Tile label="Questions" value={String(o.questions)} note={`${o.questions_today} today · ${o.devices} devices`} />
            <Tile label="Median response" value={o.latency_p50_s == null ? '—' : `${o.latency_p50_s.toFixed(1)} s`} note={`p95 ${o.latency_p95_s?.toFixed(1) ?? '—'} s`} />
            <Tile label="Errors" value={pct(o.error_rate, 1)} tone={o.error_rate > 0.05 ? 'bad' : undefined} />
            <Tile label="Guard stepped in" value={pct(o.guard_rate, 1)} note="regenerated or patched" tone={o.guard_rate > 0.1 ? 'warn' : undefined} />
            <Tile label="Help-file coverage" value={pct(stats.help_coverage)} note="Blink questions answered from the file" />
            <Tile label="👎 rate" value={pct(o.thumbs_down_rate)} note={`${o.rated} rated answers`} tone={(o.thumbs_down_rate ?? 0) > 0.3 ? 'warn' : undefined} />
          </div>

          <Panel title="Budget" note="Spend against the OpenAI key's budget, all traffic">
            <Budget b={stats.budget} daily={stats.daily} />
          </Panel>
          <Panel title="Answer sources" note="Where each answer came from, worked out in code per answer">
            <HBars label="Answers by source" items={ROUTES.map(([k, label, color]) => ({ key: k, label, value: stats.routes[k] ?? 0, color }))} />
          </Panel>
          <Panel title="Market data" note="Where each price lookup got its data">
            <HBars label="Market data by source" items={Object.entries(stats.market.modes).map(([mode, n]) => ({
              key: mode, label: MODE_LABELS[mode]?.[0] ?? mode, note: MODE_LABELS[mode]?.[1], value: n,
              color: MODE_COLORS[mode] ?? 'var(--a-grey)',
            }))} />
            <p className="muted small" style={{ marginTop: 12 }}>
              Cache hit ratio <b>{pct(stats.market.cache_hit_ratio)}</b>: successful lookups served from the cache instead of Yahoo.
            </p>
          </Panel>
          <Panel title="Most-asked tickers" note="Successful price lookups per ticker">
            <HBars label="Most-asked tickers" items={stats.market.top_tickers.map((t) => ({ key: t.symbol, label: t.symbol, value: t.count, color: 'var(--a-yellow)' }))} />
          </Panel>
          <Panel title="Unsupported ticker requests" note="Lookups that returned no data: non-US listings, typos, guessed tickers">
            <HBars label="Unsupported ticker requests" empty="None in this window." items={stats.market.unsupported.map((t) => ({ key: t.symbol, label: t.symbol, value: t.count, color: 'var(--a-red)' }))} />
          </Panel>
          <Panel title="Tools" note="Calls, success rate and response time">
            <ToolTimes tools={stats.tools} />
            {stats.guard_events.length > 0 && (
              <>
                <h3>Guard events</h3>
                <ul className="plain">{stats.guard_events.map(([k, n]) => <li key={k}><b>{n}×</b> {k}</li>)}</ul>
              </>
            )}
          </Panel>
          <Panel title="Help-file gaps" note="Questions that needed a search of Blink's site: candidates for the help content" wide>
            {stats.help_gaps.length
              ? <table><thead><tr><th>Question</th><th>Times asked</th></tr></thead><tbody>{stats.help_gaps.map((g) => <tr key={g.question}><td dir="auto" className="he">{g.question}</td><td>{g.count}</td></tr>)}</tbody></table>
              : <p className="muted">No gaps in this window.</p>}
          </Panel>
          <Panel title={`👎 review queue (${stats.feedback.down})`} note={`Reasons: ${Object.entries(stats.feedback.reasons).map(([k, v]) => `${k} ${v}`).join(' · ') || 'none yet'} · 👍 ${stats.feedback.up}`} wide>
            <Queue rows={stats.feedback.queue} empty="No thumbs-down in this window." showReason />
          </Panel>
          <Panel title="Recent errors" note="Failed answers and failed tool calls" wide>
            <Queue rows={stats.errors} empty="No failed answers in this window." />
            {stats.tool_errors.length > 0 && (
              <div className="table-scroll">
                <table><thead><tr><th>When</th><th>Tool</th><th>Arguments</th><th>Error</th></tr></thead>
                  <tbody>{stats.tool_errors.map((t, i) => <tr key={i}><td className="nowrap">{time(t.ts)}</td><td><code>{t.tool}</code></td><td><code>{t.args}</code></td><td>{t.error}</td></tr>)}</tbody>
                </table>
              </div>
            )}
          </Panel>
          <p className="muted small wide">Updated {time(stats.generated_at)} · last {stats.window_days} days{stats.include_internal ? ' · including evaluation and test runs' : ''}</p>
        </main>
      )}
    </div>
  )
}
