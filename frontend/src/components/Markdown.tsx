import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

interface HastNode {
  type: string
  tagName?: string
  value?: string
  properties?: Record<string, unknown>
  children?: HastNode[]
}

// Numbers, prices, percents, times and ranges ("-0.35%", "$349.46", "38.33–41.09", "20:00",
// "1:00 p.m.", "UTC-05:00", "16:30–23:00") are wrapped in <bdi dir="ltr"> so signs, colons and
// range order stay correct inside right-to-left text. Times must match before plain numbers.
const UTC_OFFSET = String.raw`(?:UTC|GMT)\s?[-+−]\s?\d{1,2}(?::\d{2})?`
const TIME = String.raw`\d{1,2}:\d{2}(?::\d{2})?(?:\s?(?:[ap]\.m\.|[ap]m))?`
// A sign right after a letter is a Hebrew prefix hyphen ("כ-3%", "ב-24"), not a minus.
const PLAIN = String.raw`(?:(?<!\p{L})[-+−])?\$?\d+(?:,\d{3})*(?:\.\d+)?%?`
const ATOM = `(?:${UTC_OFFSET}|${TIME}|${PLAIN})`
const NUMBER = new RegExp(`${ATOM}(?:\\s?[–-]\\s?${ATOM})?`, 'giu')

function splitNumbers(value: string): HastNode[] {
  const out: HastNode[] = []
  let last = 0
  for (const match of value.matchAll(NUMBER)) {
    const start = match.index ?? 0
    if (start > last) out.push({ type: 'text', value: value.slice(last, start) })
    out.push({ type: 'element', tagName: 'bdi', properties: { dir: 'ltr' }, children: [{ type: 'text', value: match[0] }] })
    last = start + match[0].length
  }
  if (last < value.length) out.push({ type: 'text', value: value.slice(last) })
  return out
}

// Code is left as is; bdi elements are the ones this pass creates.
const SKIP = new Set(['code', 'pre', 'bdi'])

function isolateNumbers(node: HastNode): void {
  if (!node.children || (node.tagName && SKIP.has(node.tagName))) return
  node.children = node.children.flatMap((child) =>
    child.type === 'text' && child.value ? splitNumbers(child.value) : [child],
  )
  node.children.forEach(isolateNumbers)
}

function rehypeIsolateNumbers() {
  return (tree: HastNode) => isolateNumbers(tree)
}

// Links the model sometimes emits with no text or target: "([]())", "[](...)".
const EMPTY_LINKS = /\s*\(\s*\[\]\([^)]*\)\s*\)|\[\]\([^)]*\)/g

export function Markdown({ text }: { text: string }) {
  text = text.replace(EMPTY_LINKS, '')
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeIsolateNumbers]}
        components={{
          a: ({ node: _node, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer" />,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
}
