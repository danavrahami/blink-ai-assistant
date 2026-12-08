export type Level = 'beginner' | 'intermediate' | 'advanced'

export interface Source {
  url: string
  title: string | null
}

export interface MarketSeries {
  symbol: string
  name: string
  currency: string | null
  period: string
  data_mode: 'live' | 'cache' | 'snapshot' | 'synthetic'
  points: [string, number][]
}

export interface AnswerMeta {
  answer_id: string
  route: string
  level: Level
  model: string
  prompt_version: string
  tools: string[]
  guard: string
  tokens: { in: number; out: number }
  searches: number
  latency_ms: number
}

export type ServerEvent =
  | { type: 'status'; text: string }
  | { type: 'text'; delta: string }
  | { type: 'replace'; text: string }
  | { type: 'sources'; items: Source[] }
  | { type: 'market'; data: MarketSeries }
  | { type: 'level'; level: Level; reason?: string }
  | ({ type: 'meta' } & AnswerMeta)
  | { type: 'error'; message: string }
  | { type: 'done' }

export type Tone = 'pink' | 'green' | 'purple'

export type Feedback = { rating: 'up' | 'down'; reason?: string }

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  /** User bubbles only: one of the welcome cards' colors, picked at random. */
  tone?: Tone
  streaming?: boolean
  status?: string
  sources?: Source[]
  charts?: MarketSeries[]
  meta?: AnswerMeta
  error?: string
  feedback?: Feedback
}
