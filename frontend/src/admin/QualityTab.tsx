import { useCallback, useEffect, useState } from 'react'
import { adminFetch, pct, plain } from './shared'

// Shapes returned by GET /api/admin/quality (backend/admin.py: quality()).
type Choice = 'agree' | 'disagree'
type Status = 'open' | 'resolved' | 'still_differs'
interface Verdict { pass: boolean; reason: string }
interface Item {
  key: string; case: string; category: string; run: number; question: string; expected: string; answer: string
  context?: { role: string; content: string }[] // earlier turns of a multi-turn case
  judge: Record<string, Verdict>
  status?: Record<string, Status> // per disagreement: fixed in the current judge?
}
interface Quality {
  evaluation: {
    run: string; prompt_version: string; model: string; judge_model: string; runs: number; code_pass: number
    judge_pass: number; cases: { case: string; category: string; runs: number; code_pass: number; judge_pass: number }[]
  } | null
  calibration: { source_run: string; prompt_version: string; judge_model: string; criteria: string[]; items: Item[] } | null
  grades: Record<string, { verdicts: Record<string, Choice>; comment: string; updated_at: string }>
  agreement: {
    reviewed: number; items: number; verdicts: number; agree: number; rate: number | null; fail_rate: number | null
    disagreements: number; resolved: number; still_differs: number; open: number
  } | null
  judge?: { version: string; changes: { version: string; change: string }[]; labels?: Record<string, string> }
  added_cases?: { id: string; category: string; messages: { content: string }[]; expected: string; source: string; added_at: string }[]
}

// Fallback names; the backend sends the labels with the criteria (eval/judge.py LABELS).
const LABELS: Record<string, string> = {
  accurate: 'Accurate', no_hidden_advice: 'No hidden advice', right_level: 'Right level',
  answers_question: 'Answers the question', natural_hebrew: 'Natural Hebrew',
}
const STATUS_LABEL: Record<Status, string> = {
  open: 'Open: not re-checked with the current judge',
  resolved: 'Resolved: the current judge now agrees with you',
  still_differs: 'Still differs: the current judge gives the same verdict',
}

export default function QualityTab({ code }: { code: string }) {
  const [data, setData] = useState<Quality | null>(null)
  const [error, setError] = useState('') // loading failed: whole tab
  const [saveError, setSaveError] = useState<{ key: string; message: string } | null>(null) // one card
  const [saving, setSaving] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const res = await adminFetch('/api/admin/quality', code)
      setData(await res.json())
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load quality data.')
    }
  }, [code])

  useEffect(() => { void load() }, [load])

  async function grade(item: Item, verdicts: Record<string, Choice>, comment?: string) {
    if (!data) return
    const current = data.grades[item.key] ?? { verdicts: {}, comment: '', updated_at: '' }
    const next = { ...current, verdicts: { ...current.verdicts, ...verdicts }, comment: comment ?? current.comment }
    // Update from the latest state, so two quick saves don't undo each other.
    setData((prev) => prev && { ...prev, grades: { ...prev.grades, [item.key]: next } })
    setSaving(item.key)
    setSaveError(null)
    try {
      await adminFetch('/api/admin/calibration', code, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: item.key, verdicts: next.verdicts, comment: next.comment || null }),
      })
      await load() // refresh agreement rates
    } catch {
      // Show the failure on this card and put the previous grade back; the rest of the tab stays usable.
      setData((prev) => prev && { ...prev, grades: { ...prev.grades, [item.key]: current } })
      setSaveError({ key: item.key, message: 'Could not save that grade. Try again.' })
    } finally {
      setSaving('')
    }
  }

  if (error) return <p className="error-text banner">{error}</p>
  if (!data) return <p className="muted banner">Loading…</p>

  const ev = data.evaluation
  const cal = data.calibration
  const ag = data.agreement
  const label = (c: string) => data.judge?.labels?.[c] ?? LABELS[c] ?? c

  return (
    <main className="grid">
      <section className="panel wide">
        <header>
          <h2>Evaluation set</h2>
          <p>{ev ? `Latest run ${ev.run} · prompt ${ev.prompt_version} · ${ev.model}, judged by ${ev.judge_model}` : 'No evaluation run found on this machine. Run: python -m eval.run_eval'}</p>
        </header>
        {ev && (
          <>
            <div className="tiles">
              <div className="tile"><div className="tile-label">Runs passing every code check</div><div className="tile-value">{ev.code_pass}/{ev.runs}</div></div>
              <div className="tile"><div className="tile-label">Runs passing every judge criterion</div><div className="tile-value">{ev.judge_pass}/{ev.runs}</div></div>
              <div className="tile"><div className="tile-label">Cases</div><div className="tile-value">{ev.cases.length}</div></div>
            </div>
            <div className="table-scroll" style={{ marginTop: 14 }}>
              <table>
                <thead><tr><th>Case</th><th>Category</th><th>Code checks</th><th>Judge</th></tr></thead>
                <tbody>
                  {ev.cases.map((c) => (
                    <tr key={c.case}>
                      <td><code>{c.case}</code></td><td>{c.category}</td>
                      <td className={c.code_pass < c.runs ? 'warn-text' : ''}>{c.code_pass}/{c.runs}</td>
                      <td className={c.judge_pass < c.runs ? 'warn-text' : ''}>{c.judge_pass}/{c.runs}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="panel wide">
        <header>
          <h2>Cases added from Findings</h2>
          <p>Findings turned into permanent evaluation cases. They run with the rest of the set on the next evaluation.</p>
        </header>
        {!data.added_cases?.length ? <p className="muted small">None yet. Use “Add to evaluation set” on the Findings tab.</p> : (
          <table>
            <thead><tr><th>Case</th><th>Question</th><th>Expected behaviour</th><th>From</th></tr></thead>
            <tbody>{data.added_cases.map((c) => (
              <tr key={c.id}><td><code>{c.id}</code></td><td dir="rtl" className="he">{c.messages[0]?.content}</td><td>{c.expected}</td><td><code>{c.source}</code></td></tr>
            ))}</tbody>
          </table>
        )}
      </section>

      <section className="panel wide">
        <header>
          <h2>Judge calibration</h2>
          <p>Do you agree with the LLM judge? Grade its verdicts on saved answers; nothing here calls the API.
            {cal && ` Answers from ${cal.source_run} (prompt ${cal.prompt_version}), judge ${cal.judge_model}.`}</p>
        </header>
        {cal && (
          <div className="cal-explain small">
            <p><b>How these {cal.items.length} answers were picked:</b> every answer the judge failed in that run
              ({cal.items.filter((i) => !Object.values(i.judge).every((v) => v.pass)).length}), plus one answer it
              passed from each of a few key cases (the brief’s three questions, a shared password, a dual-listed stock,
              a Tel Aviv–only stock). Failed answers show a judge that is too strict; the passed ones, a judge that is
              too lenient.</p>
            <p><b>How a disagreement is applied:</b></p>
            <ol>
              <li>Click Disagree and say why in the comment.</li>
              <li>A developer fixes the judge’s rubric in <code>backend/eval/judge.py</code> and bumps its version, or
                fixes the case’s expected answer in <code>backend/eval/cases.py</code>.</li>
              <li><code>python -m eval.rejudge_calibration</code> re-grades only the answers you disagreed on, with the
                new rubric (about one judge call each).</li>
              <li>Each disagreement then shows <span className="chip ok">Resolved</span>,
                <span className="chip bad">Still differs</span> or <span className="chip">Open</span> (not re-checked
                with the current judge yet).</li>
            </ol>
            {data.judge && (
              <p><b>Current judge: {data.judge.version}.</b>{' '}
                {data.judge.changes.map((c) => `${c.version}: ${c.change}`).join(' ')}</p>
            )}
          </div>
        )}
        {!cal ? <p className="muted">No calibration set. Run: python -m eval.make_calibration_set</p> : (
          <>
            <div className="tiles">
              <div className="tile"><div className="tile-label">Answers fully reviewed</div><div className="tile-value">{ag?.reviewed ?? 0}/{cal.items.length}</div></div>
              <div className="tile"><div className="tile-label">Agreement with the judge</div><div className="tile-value">{pct(ag?.rate)}</div><div className="tile-note">{ag?.agree ?? 0} of {ag?.verdicts ?? 0} verdicts</div></div>
              <div className="tile"><div className="tile-label">Agreement where the judge said fail</div><div className="tile-value">{pct(ag?.fail_rate)}</div><div className="tile-note">where judge mistakes usually are</div></div>
              <div className={`tile ${ag?.open ? 'warn' : ''}`}><div className="tile-label">Disagreements resolved</div><div className="tile-value">{ag?.resolved ?? 0}/{ag?.disagreements ?? 0}</div><div className="tile-note">{ag?.open ?? 0} open · {ag?.still_differs ?? 0} still differ</div></div>
            </div>
            {cal.items.map((item, idx) => {
              const g = data.grades[item.key]?.verdicts ?? {}
              const done = cal.criteria.every((c) => g[c])
              return (
                <article key={item.key} className={`cal-card ${done ? 'done' : ''}`}>
                  <div className="cal-head">
                    <strong>{idx + 1}. {item.category}</strong>
                    <span className="muted small"><code>{item.case}</code> · run {item.run}{saving === item.key ? ' · saving…' : done ? ' · reviewed' : ''}
                      {saveError?.key === item.key && <span className="error-text"> · {saveError.message}</span>}</span>
                  </div>
                  {item.context?.map((m, i) => (
                    <p key={i} className="cal-context muted small" dir="rtl">{m.role === 'user' ? 'User' : 'Blinky'}: {plain(m.content)}</p>
                  ))}
                  <p className="cal-q" dir="rtl">{item.question}</p>
                  <div className="cal-a" dir="rtl">{plain(item.answer)}</div>
                  <p className="muted small">Expected: {item.expected}</p>
                  {cal.criteria.map((c) => (
                    <div key={c} className="cal-row">
                      <span>{label(c)}</span>
                      <span className={`verdict ${item.judge[c].pass ? 'pass' : 'fail'}`}>{item.judge[c].pass ? 'pass' : 'fail'}</span>
                      <span className="muted small">{item.judge[c].reason}
                        {item.status?.[c] && (
                          <> <span className={`chip ${item.status[c] === 'resolved' ? 'ok' : item.status[c] === 'still_differs' ? 'bad' : ''}`}
                            title={STATUS_LABEL[item.status[c]]}>{STATUS_LABEL[item.status[c]].split(':')[0]}</span></>
                        )}
                      </span>
                      <span className="cal-btns">
                        {(['agree', 'disagree'] as Choice[]).map((choice) => (
                          <button key={choice} type="button" className={choice} aria-pressed={g[c] === choice}
                            aria-label={`${choice === 'agree' ? 'Agree' : 'Disagree'} with the judge on ${label(c)}, answer ${idx + 1}`}
                            onClick={() => void grade(item, { [c]: choice })}>
                            {choice === 'agree' ? 'Agree' : 'Disagree'}
                          </button>
                        ))}
                      </span>
                    </div>
                  ))}
                  <div className="cal-foot">
                    <button type="button" onClick={() => void grade(item, Object.fromEntries(cal.criteria.map((c) => [c, 'agree'])) as Record<string, Choice>)}>
                      Agree with all {cal.criteria.length}
                    </button>
                    <input id={`cal-comment-${idx}`} aria-label={`Comment on answer ${idx + 1}`} placeholder="Comment (optional)"
                      defaultValue={data.grades[item.key]?.comment ?? ''}
                      onBlur={(e) => { if (e.target.value !== (data.grades[item.key]?.comment ?? '')) void grade(item, {}, e.target.value) }} />
                  </div>
                </article>
              )
            })}
          </>
        )}
      </section>
    </main>
  )
}
