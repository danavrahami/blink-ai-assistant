import { useEffect, useRef, useState } from 'react'
import { getConfig, streamChat } from './api'
import { DevInfo, Feedback, Sources } from './components/AnswerExtras'
import { MarketCharts } from './components/MarketCharts'
import { Markdown } from './components/Markdown'
import { load, newId, save } from './storage'
import type { ChatMessage, Level, ServerEvent, Tone } from './types'

// One card per demo scenario, colored like Blink's strategy cards.
const SUGGESTIONS = [
  { tone: 'pink', label: 'איך עושים את זה בבלינק', text: 'מה ההבדל בין פקודת Market לפקודת Limit בבלינק?' },
  { tone: 'green', label: 'מידע עדכני מהרשת', text: 'באיזו שעה לפי שעון ישראל נסגר המסחר הרגיל בנאסד״ק ב־24 בדצמבר 2026?' },
  { tone: 'purple', label: 'נתוני שוק', text: 'איך השתנו המחירים של AAPL ושל MSFT בחודש האחרון?' },
]
const LEVELS: Level[] = ['beginner', 'intermediate', 'advanced']
const SIMPLER = 'אפשר להסביר את זה בצורה פשוטה יותר?'
const MORE_DETAIL = 'אפשר יותר פרטים?'
const TONES: Tone[] = ['pink', 'green', 'purple']
// Pixel 9 screen in CSS pixels, for demos on a desktop.
const PIXEL_9 = { width: 412, height: 923 }

/** Resize the app window so its content area is exactly a Pixel 9 screen. Resolves false when the browser refuses
 *  (a normal tab ignores resizeTo; an installed app window allows it). */
function sizeToPixel9(): Promise<boolean> {
  window.resizeTo(PIXEL_9.width + window.outerWidth - window.innerWidth,
    PIXEL_9.height + window.outerHeight - window.innerHeight)
  return new Promise((resolve) => setTimeout(() => resolve(window.innerWidth === PIXEL_9.width), 300))
}

/** Card colors in turn: pink, green, purple, then pink again. */
function nextTone(previous?: Tone): Tone {
  return previous ? TONES[(TONES.indexOf(previous) + 1) % TONES.length] : TONES[0]
}

/** Messages saved before colors existed get a stable color from their id. */
function toneOf(m: ChatMessage): Tone {
  return m.tone ?? TONES[[...m.id].reduce((a, c) => a + c.charCodeAt(0), 0) % TONES.length]
}

const NETWORK_ERROR = 'אין חיבור לשרת כרגע. כדאי לבדוק שהשרת רץ ולנסות שוב.'

const initial = load()

export default function App() {
  const [messages, setMessages] = useState<ChatMessage[]>(initial.messages)
  const [level, setLevel] = useState<Level>(initial.level)
  const [sizeNote, setSizeNote] = useState('')
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [spinning, setSpinning] = useState(false)
  const [name, setName] = useState('Blinky')
  const deviceId = initial.deviceId
  const [dev, setDev] = useState(initial.dev)
  const listRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    void getConfig().then((c) => setName(c.assistant_name))
  }, [])

  useEffect(() => {
    save({ messages, level, deviceId, dev })
  }, [messages, level, deviceId, dev])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  const updateMessage = (id: string, change: (m: ChatMessage) => ChatMessage) =>
    setMessages((prev) => prev.map((m) => (m.id === id ? change(m) : m)))

  async function send(text: string, nextLevel: Level = level) {
    const question = text.trim()
    if (!question || busy) return
    const previousTone = [...messages].reverse().find((m) => m.role === 'user')?.tone
    const user: ChatMessage = { id: newId(), role: 'user', content: question, tone: nextTone(previousTone) }
    const answer: ChatMessage = { id: newId(), role: 'assistant', content: '', streaming: true }
    const history = [...messages, user]
      .filter((m) => !m.error && m.content)
      .map((m) => ({ role: m.role, content: m.content }))

    setMessages((prev) => [...prev, user, answer])
    setInput('')
    setBusy(true)

    const onEvent = (event: ServerEvent) => {
      switch (event.type) {
        case 'status':
          updateMessage(answer.id, (m) => ({ ...m, status: event.text }))
          break
        case 'text':
          updateMessage(answer.id, (m) => ({ ...m, content: m.content + event.delta, status: undefined }))
          break
        case 'replace':
          updateMessage(answer.id, (m) => ({ ...m, content: event.text }))
          break
        case 'sources':
          updateMessage(answer.id, (m) => ({ ...m, sources: event.items }))
          break
        case 'market':
          updateMessage(answer.id, (m) => ({ ...m, charts: [...(m.charts || []), event.data] }))
          break
        case 'level':
          setLevel(event.level)
          break
        case 'meta': {
          const { type: _type, ...meta } = event
          updateMessage(answer.id, (m) => ({ ...m, meta }))
          break
        }
        case 'error':
          updateMessage(answer.id, (m) => ({ ...m, error: event.message, status: undefined }))
          break
        case 'done':
          break
      }
    }

    try {
      await streamChat({ messages: history, level: nextLevel, device_id: deviceId }, onEvent)
    } catch {
      updateMessage(answer.id, (m) => ({ ...m, error: NETWORK_ERROR }))
    } finally {
      updateMessage(answer.id, (m) => ({ ...m, streaming: false, status: undefined }))
      setBusy(false)
      inputRef.current?.focus()
    }
  }

  function adjustLevel(direction: -1 | 1) {
    const next = LEVELS[Math.min(LEVELS.length - 1, Math.max(0, LEVELS.indexOf(level) + direction))]
    setLevel(next)
    void send(direction < 0 ? SIMPLER : MORE_DETAIL, next)
  }

  function newChat() {
    if (busy) return
    setMessages([])
    inputRef.current?.focus()
  }

  const lastAssistantId = [...messages].reverse().find((m) => m.role === 'assistant')?.id

  return (
    <div className="app">
      <header className="top">
        <span className="shape shape-pink" aria-hidden="true" />
        <span className="shape shape-green" aria-hidden="true" />
        <div className="brand">
          <button type="button" className="avatar-btn" aria-label="רענון: שיחה חדשה" disabled={busy}
            onClick={() => { setSpinning(true); newChat() }}>
            <img src="/icon-192.png" alt="" className={`avatar${spinning ? ' spin' : ''}`}
              onAnimationEnd={() => setSpinning(false)} />
          </button>
          <div>
            <h1>{name}</h1>
            <p>עוזר ההשקעות שלך ב-Blink</p>
          </div>
        </div>
        <div className="top-actions">
          <button type="button" role="switch" aria-checked={dev} aria-label="Developer mode"
            className={`dev-switch${dev ? ' on' : ''}`} onClick={() => setDev((d) => !d)}>
            <span className="dev-track"><span className="dev-thumb" /></span>dev
          </button>
          {messages.length > 0 && (
            <button type="button" className="ghost" onClick={newChat} disabled={busy}>שיחה חדשה</button>
          )}
        </div>
      </header>

      <main className="messages" ref={listRef} aria-live="polite">
        {messages.length === 0 ? (
          <section className="welcome">
            <h2>היי, כאן {name} <img src="/icon-192.png" alt="" className="title-icon" /></h2>
            <p>
              אפשר לשאול על השימוש באפליקציה, על מושגים בעולם ההשקעות, ועל מניות וקרנות סל שנסחרות בארה״ב.
            </p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => (
                <button key={s.text} type="button" className={`suggestion tone-${s.tone}`} onClick={() => void send(s.text)}>
                  <span className="suggestion-label">{s.label}</span>
                  <span className="suggestion-text">{s.text}</span>
                </button>
              ))}
            </div>
          </section>
        ) : (
          messages.map((m) =>
            m.role === 'user' ? (
              <div key={m.id} className={`bubble user tone-${toneOf(m)}`}>{m.content}</div>
            ) : (
              <article key={m.id} className="bubble assistant">
                <img src="/icon-192.png" alt="" className="bubble-avatar" />
                {m.content ? (
                  <Markdown text={m.content} />
                ) : (
                  m.streaming && !m.error && (
                    <div className="thinking">
                      <span className="dots"><i /><i /><i /></span>
                      {m.status || 'רגע, בודקים…'}
                    </div>
                  )
                )}
                {m.content && m.streaming && m.status && <div className="thinking small">{m.status}</div>}
                {m.error && <div className="error">{m.error}</div>}
                {m.charts && m.charts.length > 0 && <MarketCharts charts={m.charts} />}
                {!m.streaming && m.sources && m.sources.length > 0 && <Sources items={m.sources} />}
                {!m.streaming && m.meta && !m.error && (
                  <div className="answer-actions">
                    <Feedback answerId={m.meta.answer_id} value={m.feedback}
                      onChange={(feedback) => updateMessage(m.id, (x) => ({ ...x, feedback }))} />
                    {m.id === lastAssistantId && (
                      <div className="level-actions">
                        <button type="button" className="chip" disabled={busy} onClick={() => adjustLevel(-1)}>
                          הסבר פשוט יותר
                        </button>
                        <button type="button" className="chip" disabled={busy} onClick={() => adjustLevel(1)}>
                          יותר פרטים
                        </button>
                      </div>
                    )}
                  </div>
                )}
                {dev && m.meta && <DevInfo meta={m.meta} />}
              </article>
            ),
          )
        )}
      </main>

      <footer className="composer-wrap">
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault()
            void send(input)
          }}
        >
          <label htmlFor="question" className="visually-hidden">שאלה</label>
          <textarea
            id="question"
            ref={inputRef}
            value={input}
            rows={1}
            placeholder="אפשר לשאול כל דבר על השקעות…"
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                void send(input)
              }
            }}
            maxLength={2000}
          />
          <button type="submit" className="send" disabled={busy || !input.trim()} aria-label="שליחה">
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
              <path d="M19 12H5m0 0 6-6m-6 6 6 6" fill="none" stroke="currentColor" strokeWidth="2.4"
                strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </form>
        <p className="disclaimer">
          המידע נועד להסבר בלבד ואינו ייעוץ השקעות. {dev && <span className="dev-flag">dev mode · {level}</span>}
          {dev && (
            <button type="button" className="dev-size" title="Size the app window to a Pixel 9 screen (412×923)"
              onClick={async () => setSizeNote((await sizeToPixel9()) ? '' : 'app window only')}>
              Pixel 9{sizeNote && ` · ${sizeNote}`}
            </button>
          )}
        </p>
      </footer>
    </div>
  )
}
