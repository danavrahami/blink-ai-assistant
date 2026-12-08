import { useCallback, useEffect, useState } from 'react'

// Shapes returned by GET /api/admin/review (backend/review.py: findings()).
type Kind = 'thumbs_down' | 'help_gap' | 'error' | 'tool_error'
interface Finding {
  id: string; kind: Kind; status: string; note: string; eval_case: string | null
  ts: string; question: string; answer: string; route: string; prompt_version: string; detail: string; comment?: string | null
}
interface Review {
  statuses: Record<string, string>; counts: Record<string, number>; items: Finding[]
  added_cases: { id: string; source: string }[]
}

const KIND_LABEL: Record<Kind, string> = {
  thumbs_down: '👎 Feedback', help_gap: 'Help-file gap', error: 'Failed answer', tool_error: 'Tool error',
}
const KIND_HINT: Record<Kind, string> = {
  thumbs_down: 'A user marked the answer as bad',
  help_gap: 'The help file didn’t cover it; Blink’s site was searched',
  error: 'The answer failed',
  tool_error: 'A tool returned no data',
}
const STATUS_HINT: Record<string, string> = {
  open: 'No decision yet. Only these count as open findings.',
  fixed: 'Fixed in code, prompt or help file; ideally added to the evaluation set.',
  content: 'Answer was right, but Blink’s help content is missing or outdated.',
  wont_fix: 'Checked: the answer was right, e.g. a 👎 for refusing to say “buy”.',
  test: 'From someone testing, not a real user.',
}
const time = (iso: string) => new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
const plain = (md: string) => md.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/\*\*|__/g, '')

function FindingCard({ f, statuses, code, onChange }: {
  f: Finding; statuses: Record<string, string>; code: string; onChange: () => void
}) {
  const [note, setNote] = useState(f.note)
  const [adding, setAdding] = useState(false)
  const [question, setQuestion] = useState(f.question)
  const [expected, setExpected] = useState('')
  const [error, setError] = useState('')

  async function post(path: string, body: object) {
    setError('')
    const res = await fetch(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Admin-Code': code }, body: JSON.stringify(body),
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    onChange()
  }

  const triage = (status: string) =>
    post('/api/admin/triage', { finding_id: f.id, kind: f.kind, status, note: note || null }).catch(() => setError('Could not save the status.'))

  const addCase = () =>
    post('/api/admin/eval-case', { finding_id: f.id, question, expected, category: f.kind })
      .then(() => setAdding(false))
      .catch(() => setError('Could not add the case. Is the expected behaviour at least a few words?'))

  return (
    <article className={`finding ${f.status === 'open' ? 'is-open' : ''}`}>
      <div className="finding-head">
        <span className={`kind kind-${f.kind}`} title={KIND_HINT[f.kind]}>{KIND_LABEL[f.kind]}</span>
        <span className="muted small">{time(f.ts)} · prompt {f.prompt_version} · <code>{f.route}</code></span>
      </div>
      <p className="finding-q" dir="rtl">{f.question}</p>
      {f.answer && <div className="finding-a" dir="rtl">{plain(f.answer)}</div>}
      <p className="small" dir="auto"><b>{f.detail}</b>{f.comment ? ` · “${f.comment}”` : ''}</p>

      <div className="finding-actions">
        <label className="small">Status
          <select id={`status-${f.id}`} value={f.status} onChange={(e) => void triage(e.target.value)}>
            {Object.entries(statuses).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <input id={`note-${f.id}`} aria-label="Note" placeholder="Decision note, e.g. fixed in v4 by the time-format rule"
          value={note} onChange={(e) => setNote(e.target.value)}
          onBlur={() => { if (note !== f.note) void triage(f.status) }} />
        {f.eval_case
          ? <span className="chip ok">In evaluation set: {f.eval_case}</span>
          : <button type="button" onClick={() => setAdding(!adding)}>Add to evaluation set</button>}
      </div>

      {adding && (
        <div className="add-case">
          <label htmlFor={`q-${f.id}`} className="small">Question for the test</label>
          <input id={`q-${f.id}`} dir="auto" value={question} onChange={(e) => setQuestion(e.target.value)} />
          <label htmlFor={`e-${f.id}`} className="small">Expected behaviour (for the LLM judge)</label>
          <textarea id={`e-${f.id}`} rows={2} value={expected} onChange={(e) => setExpected(e.target.value)}
            placeholder="e.g. Explains the S&P 500 is an index and reports SPY or VOO with USD and dates." />
          <div><button type="button" className="primary" disabled={expected.trim().length < 5} onClick={() => void addCase()}>Add case</button></div>
        </div>
      )}
      {error && <p className="error-text small">{error}</p>}
    </article>
  )
}

export default function ReviewTab({ code, onCountsChange }: { code: string; onCountsChange?: () => void }) {
  const [data, setData] = useState<Review | null>(null)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState<string>('open') // 'open' | 'handled' | 'all' | a status key
  const [internal, setInternal] = useState(false)

  const load = useCallback(async () => {
    try {
      const res = await fetch(`/api/admin/review?days=30&include_internal=${internal}`, { headers: { 'X-Admin-Code': code } })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      setData(await res.json())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load the review queue.')
    }
  }, [code, internal])

  useEffect(() => { void load() }, [load])

  if (error) return <p className="error-text banner">{error}</p>
  if (!data) return <p className="muted banner">Loading…</p>

  const handled = data.items.length - (data.counts.open ?? 0)
  const shown = data.items.filter((f) =>
    filter === 'all' || (filter === 'handled' ? f.status !== 'open' : f.status === filter))
  const refresh = () => { void load(); onCountsChange?.() }

  return (
    <main className="grid">
      <section className="panel wide">
        <header>
          <h2>Review</h2>
          <p>Findings from real usage in the last 30 days. Give each a decision; turn the ones worth keeping into evaluation cases, so the same problem is tested on every future change.</p>
        </header>
        <div className="tiles status-tiles">
          {Object.entries(data.statuses).map(([k, v]) => (
            <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}
              className={`tile tile-link ${k === 'open' && data.counts[k] ? 'warn' : ''}`}>
              <div className="tile-label">{v}</div><div className="tile-value">{data.counts[k] ?? 0}</div>
              {STATUS_HINT[k] && <div className="tile-note">{STATUS_HINT[k]}</div>}
            </button>
          ))}
        </div>
        <div className="review-controls">
          <div className="filter-group">
          <div role="tablist" aria-label="Filter findings" className="seg">
            {(['open', 'handled', 'all'] as const).map((f) => (
              <button key={f} type="button" role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}>
                {f === 'open' ? `Open (${data.counts.open ?? 0})` : f === 'handled' ? `Handled (${handled})` : `All (${data.items.length})`}
              </button>
            ))}
          </div>
          {filter !== 'all' && <button type="button" onClick={() => setFilter('all')}>Show all</button>}
          </div>
          <label className="check small"><input id="review-internal" type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Include evaluation and test runs</label>
        </div>
      </section>

      <section className="panel wide">
        {shown.length === 0
          ? <p className="muted">{filter === 'open' ? 'Nothing open. Every finding has a decision.' : filter === 'handled' ? 'No decisions yet.' : filter === 'all' ? 'No findings in this window.' : `No findings marked “${data.statuses[filter] ?? filter}”.`}</p>
          : shown.map((f) => <FindingCard key={`${f.id}-${f.status}-${f.eval_case}`} f={f} statuses={data.statuses} code={code} onChange={refresh} />)}
      </section>
    </main>
  )
}
