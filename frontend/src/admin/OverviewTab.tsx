import { pct, time } from './shared'

// Shapes returned by GET /api/admin/stats (backend/admin.py).
interface Brief {
  id: string; ts: string; question: string; answer: string; route: string; guard: string; error: string | null
  level: string; prompt_version: string; feedback_reason: string | null; feedback_comment: string | null
}
export interface Stats {
  window_days: number; include_internal: boolean; generated_at: string
  overview: {
    questions: number; questions_today: number; devices: number; latency_p50_s: number | null
    latency_p95_s: number | null; error_rate: number; guard_rate: number; thumbs_down_rate: number | null; rated: number
    open_findings?: number
    quality?: { judge_pass: number | null; runs: number | null; prompt_version: string | null; agreement: number | null }
  }
  budget: {
    budget_usd: number; spent_usd: number; since: string | null; per_day_usd: number; projected_runout: string | null
    rates: { input_per_m: number; output_per_m: number; per_search: number }
  }
  daily: { date: string; questions: number; cost: number; routes: Record<string, number> }[]
  routes: Record<string, number>
  help_coverage: number | null
  help_gaps: { question: string; count: number }[]
  tools: Record<string, { calls: number; ok: number | null; p50_ms: number | null; p95_ms: number | null; hosted?: boolean }>
  market: {
    modes: Record<string, number>; cache_hit_ratio: number | null
    top_tickers: { symbol: string; count: number }[]; unsupported: { symbol: string; count: number }[]
  }
  guard_events: [string, number][]
  errors: Brief[]
  tool_errors: { ts: string; tool: string; args: string; error: string | null }[]
  feedback: { up: number; down: number; reasons: Record<string, number>; queue: Brief[] }
}

// [route, label, colour, tooltip]. Each answer gets the first label that applies, in the order out of scope,
// market data, Blink site search, web search, help file, support referral, general (backend/agent.py _route).
const ROUTES: [string, string, string, string][] = [
  ['help_file', 'Help file', 'var(--a-green)',
    'Answered from the Blink help summary in the prompt, with no tool call; the answer links a Blink help page.'],
  ['blink_site_search', 'Blink site search', 'var(--a-teal)',
    "The help file didn't cover it, so Blinky searched heyblink.com. Counted here whatever the search found (an answer or a referral to support); each one is also a help-file gap in Findings."],
  ['web_search', 'Web search', 'var(--a-blue)',
    "Current information from OpenAI's built-in web search: exchange hours, holidays, news."],
  ['market_data', 'Market data', 'var(--a-yellow)',
    'Stock or ETF numbers from get_market_data (Yahoo, cache or the recorded snapshot). Takes priority if web search was also used.'],
  ['general', 'General knowledge', 'var(--a-grey)',
    "Explained from the model's own knowledge, e.g. what an ETF is: no tool and no Blink link."],
  ['support_fallback', 'Support referral', 'var(--a-pink)',
    "No tool, and the answer gives Blink's support contact: Blinky couldn't answer and referred the user to support."],
  ['out_of_scope', 'Out of scope', 'var(--a-muted)',
    'The scope check found the question unrelated (weather, recipes); the user got the fixed redirect, with no tools.'],
  ['error', 'Error', 'var(--a-red)',
    'The answer failed: a network or OpenAI error, or no answer after 5 tool rounds. The user saw the general error message.'],
]
const MODE_COLORS: Record<string, string> = {
  live: 'var(--a-green)', cache: 'var(--a-blue)', snapshot: 'var(--a-yellow)', synthetic: 'var(--a-grey)',
  failed: 'var(--a-red)',
}

const usd = (v: number) => `$${v.toFixed(2)}`
// The backend already sends the Israel date; show it as is, in any browser time zone.
const day = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' })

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

interface BarItem { key: string; label: string; value: number; color?: string; note?: string; help?: string }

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
          <div className="hbar-label">
            {r.label}{r.note && <span className="muted small"> · {r.note}</span>}
            {r.help && <span className="hbar-help" tabIndex={0} role="note" aria-label={r.help} data-tip={r.help}>ⓘ</span>}
          </div>
          <div className="hbar-track">
            <div className="hbar-fill" style={{ width: `${(r.value / max) * 100}%`, background: r.color ?? 'var(--a-blue)' }} />
          </div>
          <div className="hbar-value"><b>{r.value}</b> <span className="muted">{pct(r.value / sum)}</span></div>
        </div>
      ))}
    </div>
  )
}

// [label, short note, tooltip]. Counted per price lookup, not per answer: comparing two stocks is two lookups.
const MODE_LABELS: Record<string, [string, string, string]> = {
  live: ['Live', 'fetched from Yahoo now', 'No fresh cached copy, so the tool called Yahoo Finance and got data.'],
  cache: ['Cache', 'reused within 10 min',
    'The same symbol and period were fetched less than 10 minutes earlier; the stored result was reused without calling Yahoo.'],
  snapshot: ['Snapshot', 'recorded backup, Yahoo failed',
    "Yahoo didn't answer (timeout or rate limit), so the tool used the prices recorded by scripts/record_snapshot.py. The answer is labelled as saved data."],
  synthetic: ['Synthetic', 'test tickers', 'Fictional test symbols (DEMOA, DEMOB) used by the evaluation set; never real prices.'],
  failed: ['Failed', 'unknown or unsupported ticker',
    'No data: a ticker that does not exist, or one the tool rejects (Tel Aviv listing, crypto, an index such as SNP). Also listed under Unsupported ticker requests and in Findings.'],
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
            <td className={t.ok != null && t.ok < t.calls ? 'warn-text' : ''}>{t.ok == null || !t.calls ? '—' : pct(t.ok / t.calls)}</td>
            <td>
              {t.hosted ? (
                // Built into the model call: OpenAI runs it, so there is no separate timing or success flag.
                <span className="muted small">inside OpenAI's model call</span>
              ) : !t.calls ? (
                <span className="muted small">not called in this window</span>
              ) : (
                <>
                  <div className="lat">
                    <div className="lat-p95" style={{ width: `${((t.p95_ms ?? 0) / max) * 100}%` }} />
                    <div className="lat-p50" style={{ width: `${((t.p50_ms ?? 0) / max) * 100}%` }} />
                  </div>
                  <span className="muted small">{t.p50_ms ?? '—'} / {t.p95_ms ?? '—'} ms</span>
                </>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** The Overview tab: tiles, budget and usage charts for the selected window. */
export default function OverviewTab({ stats, onOpen }: { stats: Stats; onOpen: (tab: 'review' | 'quality') => void }) {
  const o = stats.overview
  return (
    <main className="grid">
      <div className="tiles wide">
        <Tile label="Questions" value={String(o.questions)} note={`${o.questions_today} today · ${o.devices} devices`} />
        <Tile label="Median response" value={o.latency_p50_s == null ? '—' : `${o.latency_p50_s.toFixed(1)} s`} note={`p95 ${o.latency_p95_s?.toFixed(1) ?? '—'} s`} />
        <Tile label="Errors" value={pct(o.error_rate, 1)} tone={o.error_rate > 0.05 ? 'bad' : undefined} />
        <Tile label="Guard stepped in" value={pct(o.guard_rate, 1)} note="regenerated or patched" tone={o.guard_rate > 0.1 ? 'warn' : undefined} />
        <Tile label="Help-file coverage" value={pct(stats.help_coverage)} note="Blink questions answered from the file" />
        <Tile label="👎 rate" value={pct(o.thumbs_down_rate)} note={`${o.rated} rated answers`} tone={(o.thumbs_down_rate ?? 0) > 0.3 ? 'warn' : undefined} />
        <button type="button" className={`tile tile-link ${o.open_findings ? 'warn' : ''}`} onClick={() => onOpen('review')}>
          <div className="tile-label">Open findings</div>
          <div className="tile-value">{o.open_findings ?? 0}</div>
          <div className="tile-note">👎, help-file gaps, errors → Findings</div>
        </button>
        <button type="button" className="tile tile-link" onClick={() => onOpen('quality')}>
          <div className="tile-label">Calibrate LLM Judge</div>
          <div className="tile-value">{o.quality?.runs ? pct((o.quality.judge_pass ?? 0) / o.quality.runs) : '—'}</div>
          <div className="tile-note">
            {o.quality?.runs ? `${o.quality.judge_pass}/${o.quality.runs} evaluation runs pass · prompt ${o.quality.prompt_version}` : 'No evaluation run yet'}
            {o.quality?.agreement != null ? ` · judge agreement ${pct(o.quality.agreement)}` : ''}
          </div>
        </button>
      </div>

      <Panel title="Budget" note="Spend against the OpenAI key's budget, all traffic">
        <Budget b={stats.budget} daily={stats.daily} />
      </Panel>
      <Panel title="Answer sources" note="Where each answer came from, worked out in code per answer">
        <HBars label="Answers by source" items={ROUTES.map(([k, label, color, help]) => ({ key: k, label, value: stats.routes[k] ?? 0, color, help }))} />
      </Panel>
      <Panel title="Market data" note="Where each price lookup got its data">
        <HBars label="Market data by source" items={Object.entries(stats.market.modes).map(([mode, n]) => ({
          key: mode, label: MODE_LABELS[mode]?.[0] ?? mode, note: MODE_LABELS[mode]?.[1], help: MODE_LABELS[mode]?.[2], value: n,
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
      <Panel title="Tools" note="Every tool, with its calls, success rate and response time in this window">
        <ToolTimes tools={stats.tools} />
        {stats.guard_events.length > 0 && (
          <>
            <h3>Guard events</h3>
            <ul className="plain">{stats.guard_events.map(([k, n]) => <li key={k}><b>{n}×</b> {k}</li>)}</ul>
          </>
        )}
      </Panel>
      <p className="muted small wide">Updated {time(stats.generated_at)} · last {stats.window_days} days{stats.include_internal ? ' · including evaluation and test runs' : ''}</p>
    </main>
  )
}
