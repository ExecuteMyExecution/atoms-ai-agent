import type { FileRecord } from '../types'

const CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  'img-src data: blob:',
  'font-src data:',
  "connect-src 'none'",
  "media-src data: blob:",
  "frame-src 'none'",
].join('; ')

export function buildPreview(files: FileRecord[]): string {
  const byPath = new Map(files.map((file) => [file.path, file.content]))
  let html = byPath.get('index.html') ?? '<!doctype html><html><head></head><body></body></html>'
  const styles = (byPath.get('src/styles.css') ?? '').replace(/<\/style/gi, '<\\/style')
  const script = (byPath.get('src/main.js') ?? '').replace(/<\/script/gi, '<\\/script')
  const head = `<meta http-equiv="Content-Security-Policy" content="${CSP}"><style>${styles}</style>`
  const body = `<script>${script}</script>`

  html = html.includes('</head>') ? html.replace('</head>', `${head}</head>`) : `${head}${html}`
  html = html.includes('</body>') ? html.replace('</body>', `${body}</body>`) : `${html}${body}`
  return html
}

export function buildIncrementalReplace(path: string, previous: string, next: string) {
  if (previous === next) return null
  if (!previous) return null

  let prefix = 0
  while (prefix < previous.length && prefix < next.length && previous[prefix] === next[prefix]) prefix++

  let suffix = 0
  while (
    suffix < previous.length - prefix &&
    suffix < next.length - prefix &&
    previous[previous.length - suffix - 1] === next[next.length - suffix - 1]
  ) {
    suffix++
  }

  let start = prefix
  let end = previous.length - suffix
  if (start === end) {
    if (start > 0) start--
    else end++
  }

  const occurrenceCount = (fragment: string) => previous.split(fragment).length - 1
  while (occurrenceCount(previous.slice(start, end)) !== 1 && (start > 0 || end < previous.length)) {
    if (start > 0) start--
    if (end < previous.length) end++
  }

  const oldText = previous.slice(start, end)
  const matchingSuffixLength = previous.length - end
  const newText = next.slice(start, next.length - matchingSuffixLength)
  return { type: 'replace' as const, path, old_text: oldText, new_text: newText }
}
