import type { Level, ServerEvent } from './types'

interface ChatRequest {
  messages: { role: 'user' | 'assistant'; content: string }[]
  level: Level
  device_id: string
}

/** POST /api/chat and call onEvent for every server-sent event until the stream ends. */
export async function streamChat(
  body: ChatRequest,
  onEvent: (event: ServerEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const chunk = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      for (const line of chunk.split('\n')) {
        if (line.startsWith('data: ')) onEvent(JSON.parse(line.slice(6)) as ServerEvent)
      }
    }
  }
}

export async function sendFeedback(answerId: string, rating: 'up' | 'down', reason?: string, comment?: string) {
  await fetch('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ answer_id: answerId, rating, reason, comment }),
  })
}

export async function getConfig(): Promise<{ assistant_name: string }> {
  try {
    const res = await fetch('/api/config')
    if (res.ok) return await res.json()
  } catch {
    // backend not reachable; fall back to the default name
  }
  return { assistant_name: 'Blinky' }
}
