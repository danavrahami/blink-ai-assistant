import type { ChatMessage, Level } from './types'

// Per-device conveniences only: the conversation, the knowledge level, an anonymous device id and dev mode.
const KEY = 'blinky.v1'
// Saved conversation length: well above what the server reads (12) and sends (20), small enough for storage.
const MAX_SAVED = 40

interface Stored {
  messages: ChatMessage[]
  level: Level
  deviceId: string
  dev: boolean
}

function newId(): string {
  return crypto.randomUUID().replace(/-/g, '').slice(0, 16)
}

export function load(): Stored {
  let stored: Partial<Stored> = {}
  try {
    stored = JSON.parse(localStorage.getItem(KEY) || '{}')
  } catch {
    stored = {}
  }
  const params = new URLSearchParams(location.search)
  const dev = params.has('dev') ? params.get('dev') !== '0' : Boolean(stored.dev)
  return {
    // An interrupted stream from a previous visit is shown as finished.
    messages: (stored.messages || []).map((m) => ({ ...m, streaming: false, status: undefined })),
    level: stored.level || 'beginner',
    deviceId: stored.deviceId || newId(),
    dev,
  }
}

export function save(state: Stored): void {
  // If storage is full, try again with fewer messages rather than silently keeping an older conversation.
  for (const keep of [MAX_SAVED, 10, 0]) {
    try {
      const messages = keep ? state.messages.slice(-keep) : [] // last resort: keep the level and device id
      localStorage.setItem(KEY, JSON.stringify({ ...state, messages }))
      return
    } catch {
      // storage full or blocked; the chat still works for this session
    }
  }
}

export { newId }
