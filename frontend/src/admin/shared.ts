// Helpers shared by the admin dashboard's tabs.

export const pct = (v: number | null | undefined, digits = 0) => (v == null ? '—' : `${(v * 100).toFixed(digits)}%`)
export const time = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
// Answers are shown as plain text: drop link targets and Markdown emphasis.
export const plain = (md: string) => md.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/\*\*|__/g, '')

/** A failed admin API call; `status` lets the page tell a wrong admin code (401) from other failures. */
export class AdminError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/** Admin API call: sends the admin code and throws an AdminError with the server's message when the call fails. */
export async function adminFetch(path: string, code: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(path, { ...init, headers: { ...init.headers, 'X-Admin-Code': code } })
  if (!res.ok) {
    const detail = res.status === 401 ? 'Wrong admin code.' : (await res.json().catch(() => ({}))).detail
    throw new AdminError(detail || `HTTP ${res.status}`, res.status)
  }
  return res
}
