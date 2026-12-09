import { useCallback, useEffect, useState } from 'react'
import { adminFetch, plain, time } from './shared'

// Shapes returned by GET /api/admin/trace/{id} and GET /api/admin/answers (backend/monitoring.py).
interface Step { step: string; start_ms: number; ms: number; detail: string; tokens_in: number; tokens_out: number }
interface ToolCall { ts: string; tool: string; args: string; ok: number; latency_ms: number | null; data_mode: string | null; error: string | null }
interface Trace {
  answer: {
    id: string; ts: string; question: string; answer: string; route: string; guard: string; level: string
    prompt_version: string; model: string; latency_ms: number | null; tokens_in: number; tokens_out: number
    error: string | null; device_id: string | null
  }
  steps: Step[]
  tool_calls: ToolCall[]
}
interface Recent { id: string; ts: string; device_id: string | null; question: string; route: string; guard: string; latency_ms: number | null; error: string | null }

// Bar colour per kind of step, so model calls, tools and guard decisions read apart at a glance.
const kindOf = (step: string) =>
  step.startsWith('guard') || step.startsWith('patch') ? 'guard'
    : step.startsWith('tool') ? 'tool'
      : step.startsWith('model') || step === 'regenerate' || step === 'scope check' ? 'model'
        : 'event'

/** One answer, step by step: what ran, in which order, for how long, and what each step decided. */
export default function TraceTab({ code, answerId, onSelect }: {
  code: string; answerId: string; onSelect: (id: string) => void
}) {
  const [trace, setTrace] = useState<Trace | null>(null)
  const [recent, setRecent] = useState<Recent[] | null>(null)
  const [internal, setInternal] = useState(false)
  const [error, setError] = useState('')
  const [draft, setDraft] = useState(answerId)

  useEffect(() => { setDraft(answerId) }, [answerId])

  const loadRecent = useCallback(async () => {
    try {
      const res = await adminFetch(`/api/admin/answers?include_internal=${internal}`, code)
      setRecent(await res.json())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the latest answers.')
    }
  }, [code, internal])

  useEffect(() => { void loadRecent() }, [loadRecent])

  useEffect(() => {
    if (!answerId) { setTrace(null); return }
    setError('')
    let stale = false
    adminFetch(`/api/admin/trace/${encodeURIComponent(answerId)}`, code)
      .then((res) => res.json())
      .then((data: Trace) => { if (!stale) setTrace(data) })
      .catch((e) => { if (!stale) { setTrace(null); setError(e instanceof Error ? e.message : 'Could not load the trace.') } })
    return () => { stale = true }
  }, [answerId, code])

  const a = trace?.answer
  const total = Math.max(a?.latency_ms ?? 0, ...(trace?.steps ?? []).map((s) => s.start_ms + s.ms), 1)

  return (
    <main className="grid">
      <section className="panel wide">
        <header>
          <h2>Trace</h2>
          <p>Every step of one answer: the scope check, each model round, each tool call, the guard's decisions and any regeneration, with when it started and how long it took.</p>
        </header>
        <form className="trace-open" onSubmit={(e) => { e.preventDefault(); if (draft.trim()) onSelect(draft.trim()) }}>
          <label htmlFor="trace-id" className="small">Answer id</label>
          <input id="trace-id" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="e.g. 7f3a2c9e1b04" />
          <button type="submit" className="primary" disabled={!draft.trim()}>Show trace</button>
        </form>
        {error && <p className="error-text" role="alert">{error}</p>}

        {trace && a && (
          <>
            <p className="trace-q" dir="auto">{a.question}</p>
            <p className="muted small">
              {time(a.ts)} · <code>{a.id}</code> · {a.route} · level {a.level} · {a.model} · prompt {a.prompt_version}
              {' '}· {((a.latency_ms ?? 0) / 1000).toFixed(1)} s · {a.tokens_in.toLocaleString()} / {a.tokens_out.toLocaleString()} tokens
              {' '}· guard <span className={a.guard === 'pass' ? '' : 'warn-text'}>{a.guard}</span>
              {a.error ? <> · <span className="warn-text">{a.error}</span></> : null}
            </p>
            {trace.steps.length ? (
              <div className="table-scroll">
                <table className="trace">
                  <thead><tr><th>Step</th><th className="trace-time">When and how long</th><th>Detail</th></tr></thead>
                  <tbody>
                    {trace.steps.map((s, i) => (
                      <tr key={i}>
                        <td><span className={`trace-kind k-${kindOf(s.step)}`} />{s.step}</td>
                        <td className="trace-time">
                          <div className="trace-track">
                            <div className={`trace-bar k-${kindOf(s.step)}`}
                              style={{ left: `${(s.start_ms / total) * 100}%`, width: `max(3px, ${(s.ms / total) * 100}%)` }} />
                          </div>
                          <span className="muted small">
                            {(s.start_ms / 1000).toFixed(1)} s{s.ms ? ` · ${s.ms.toLocaleString()} ms` : ''}
                            {s.tokens_in || s.tokens_out ? ` · ${s.tokens_in.toLocaleString()} / ${s.tokens_out.toLocaleString()} tokens` : ''}
                          </span>
                        </td>
                        <td className="trace-detail" dir="auto">{s.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="muted small">No step trace: this answer was logged before tracing was added. Its tool calls are below.</p>
            )}
            {!trace.steps.length && trace.tool_calls.length > 0 && (
              <ul className="plain">
                {trace.tool_calls.map((c, i) => (
                  <li key={i}><code>{c.tool}</code> {c.args} · {c.ok ? 'ok' : `failed: ${c.error}`} · {c.latency_ms} ms</li>
                ))}
              </ul>
            )}
            <h3>Final answer</h3>
            <div className="finding-a" dir="rtl">{plain(a.answer || '')}</div>
          </>
        )}
      </section>

      <section className="panel wide">
        <header className="trace-recent-head">
          <div><h2>Latest answers</h2><p>Pick one to see its trace.</p></div>
          <label className="check small"><input id="trace-internal" type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Include evaluation and test runs</label>
        </header>
        {!recent ? <p className="muted small">Loading…</p> : !recent.length ? <p className="muted small">No answers yet.</p> : (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Time</th><th>Question</th><th>Source</th><th>Guard</th><th>Time to answer</th></tr></thead>
              <tbody>
                {recent.map((r) => (
                  <tr key={r.id} className={r.id === answerId ? 'trace-current' : ''}>
                    <td className="small">{time(r.ts)}</td>
                    <td dir="auto"><button type="button" className="link" dir="auto" onClick={() => onSelect(r.id)}>{r.question}</button></td>
                    <td className="small">{r.error ? 'error' : r.route}</td>
                    <td className={`small ${r.guard === 'pass' ? '' : 'warn-text'}`}>{r.guard}</td>
                    <td className="small">{r.latency_ms == null ? '—' : `${(r.latency_ms / 1000).toFixed(1)} s`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </main>
  )
}
