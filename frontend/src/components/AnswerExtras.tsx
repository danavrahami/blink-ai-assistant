import { useState } from 'react'
import { sendFeedback } from '../api'
import type { AnswerMeta, Feedback as FeedbackValue, Source } from '../types'

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

// A malformed escape ('50%-off') must not throw during render.
function safeDecode(segment: string): string {
  try {
    return decodeURIComponent(segment)
  } catch {
    return segment
  }
}

/** Host name, plus the last path segment when several sources share a host (finance.yahoo.com · AAPL). */
function sourceLabels(items: Source[]): string[] {
  const hosts = items.map((s) => hostOf(s.url))
  return items.map((s, i) => {
    if (hosts.filter((h) => h === hosts[i]).length < 2) return hosts[i]
    const segment = s.url.replace(/[?#].*$/, '').replace(/\/+$/, '').split('/').pop() || ''
    return segment && segment !== hosts[i] ? `${hosts[i]} · ${safeDecode(segment)}` : hosts[i]
  })
}

export function Sources({ items }: { items: Source[] }) {
  const shown = items.slice(0, 5)
  const labels = sourceLabels(shown)
  return (
    <div className="sources">
      <span className="sources-label">מקורות</span>
      {shown.map((s, i) => (
        <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" className="source-chip" title={s.title || s.url}>
          {labels[i]}
        </a>
      ))}
    </div>
  )
}

const REASONS = ['לא נכון', 'לא ברור', 'לא ענה על השאלה', 'חסר מקור']

export function Feedback({ answerId, value, onChange }: {
  answerId: string
  value?: FeedbackValue
  onChange: (value: FeedbackValue) => void
}) {
  const [askingReason, setAskingReason] = useState(false)
  const [comment, setComment] = useState('')
  const [failed, setFailed] = useState(false)

  if (value && !askingReason) return <div className="feedback-done">תודה על המשוב!</div>

  // Thank the user only once the feedback is saved; on failure the buttons stay, so they can try again.
  async function send(next: FeedbackValue, note?: string) {
    setFailed(false)
    try {
      await sendFeedback(answerId, next.rating, next.reason, note)
      setAskingReason(false)
      onChange(next)
    } catch {
      setFailed(true)
    }
  }
  const rateUp = () => void send({ rating: 'up' })
  const submitDown = (reason?: string) => void send({ rating: 'down', reason }, comment.trim() || undefined)
  const failure = failed && <span className="error" role="alert">לא הצלחנו לשמור את המשוב. אפשר לנסות שוב.</span>

  if (askingReason) {
    return (
      <div className="feedback-reasons">
        <span>מה לא היה טוב?</span>
        <div className="chips">
          {REASONS.map((r) => (
            <button key={r} type="button" className="chip" onClick={() => submitDown(r)}>{r}</button>
          ))}
        </div>
        <div className="feedback-comment">
          <input id={`fb-${answerId}`} value={comment} onChange={(e) => setComment(e.target.value)}
            placeholder="הערה (לא חובה)" maxLength={500} />
          <button type="button" className="chip" onClick={() => submitDown()}>שליחה</button>
        </div>
        {failure}
      </div>
    )
  }

  return (
    <div className="feedback">
      <button type="button" aria-label="תשובה טובה" onClick={rateUp}>👍</button>
      <button type="button" aria-label="תשובה לא טובה" onClick={() => setAskingReason(true)}>👎</button>
      {failure}
    </div>
  )
}

const ROUTE_LABEL: Record<string, string> = {
  help_file: 'מקור: קובץ העזרה',
  blink_site_search: 'חיפוש באתר בלינק',
  web_search: 'חיפוש ברשת',
  market_data: 'נתוני שוק (Yahoo)',
  general: 'ידע כללי של המודל',
  support_fallback: 'הפניה לתמיכה',
  out_of_scope: 'מחוץ לתחום',
  error: 'שגיאה',
}

export function DevInfo({ meta }: { meta: AnswerMeta }) {
  return (
    <div className="dev-info" dir="ltr">
      <span className="dev-route" dir="rtl">{ROUTE_LABEL[meta.route] || meta.route}</span>
      <span>level: {meta.level}</span>
      <span>tokens {meta.tokens.in.toLocaleString()} / {meta.tokens.out.toLocaleString()}</span>
      {meta.searches > 0 && <span>searches {meta.searches}</span>}
      <span>{(meta.latency_ms / 1000).toFixed(1)}s</span>
      <span className={meta.guard === 'pass' ? '' : 'dev-guard'}>guard: {meta.guard}</span>
      <span>{meta.model} · {meta.prompt_version}</span>
      <a href={`/admin#trace=${encodeURIComponent(meta.answer_id)}`} target="_blank" rel="noopener noreferrer">trace</a>
    </div>
  )
}
