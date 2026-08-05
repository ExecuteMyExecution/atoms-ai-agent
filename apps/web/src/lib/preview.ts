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

const EMPTY_PREVIEW = `<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="${CSP}"><style>
body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0b0e13;
  color: #94a3b8; font: 14px/1.6 ui-sans-serif, system-ui, sans-serif; }
</style></head><body>这个工作区还没有文件。让 Agent 生成代码后即可预览。</body></html>`

const isLocalRef = (ref: string) => Boolean(ref) && !/^(https?:|\/\/|data:|#)/i.test(ref)

/** Resolve a reference in an HTML file against the workspace, relative to that file. */
function resolveRef(ref: string, fromPath: string, paths: string[]): string | null {
  const clean = ref.replace(/^\.\//, '').split(/[?#]/)[0]
  const dir = fromPath.includes('/') ? fromPath.slice(0, fromPath.lastIndexOf('/') + 1) : ''
  for (const candidate of [clean, `${dir}${clean}`, clean.replace(/^\//, '')]) {
    if (paths.includes(candidate)) return candidate
  }
  return null
}

/**
 * Work out which files make up the page.
 *
 * The entry document, styles and scripts used to be the fixed paths index.html /
 * src/styles.css / src/main.js, so anything an agent named differently silently
 * previewed as a blank page. References in the HTML decide now, and an unreferenced
 * workspace falls back to every stylesheet and script it contains.
 */
export function resolveEntry(files: FileRecord[]): {
  htmlPath: string | null
  html: string
  styles: string[]
  scripts: string[]
} {
  const paths = files.map((file) => file.path)
  const htmlPath =
    paths.find((path) => path === 'index.html') ??
    [...paths].sort().find((path) => path.endsWith('.html')) ??
    null
  const html = htmlPath ? (files.find((file) => file.path === htmlPath)?.content ?? '') : ''

  const referenced = (pattern: RegExp) => {
    const found: string[] = []
    for (const match of html.matchAll(pattern)) {
      const ref = match[1]
      if (!isLocalRef(ref)) continue
      const resolved = resolveRef(ref, htmlPath ?? '', paths)
      if (resolved && !found.includes(resolved)) found.push(resolved)
    }
    return found
  }

  const linkedStyles = referenced(/<link[^>]+href=["']([^"']+)["'][^>]*>/gi)
  const linkedScripts = referenced(/<script[^>]+src=["']([^"']+)["'][^>]*>/gi)
  const byExtension = (extension: string) =>
    [...paths].filter((path) => path.endsWith(extension)).sort()

  return {
    htmlPath,
    html,
    styles: linkedStyles.length ? linkedStyles : byExtension('.css'),
    scripts: linkedScripts.length ? linkedScripts : byExtension('.js'),
  }
}

export function buildPreview(files: FileRecord[]): string {
  if (!files.length) return EMPTY_PREVIEW
  const byPath = new Map(files.map((file) => [file.path, file.content]))
  const entry = resolveEntry(files)
  const inline = (paths: string[], closing: RegExp, escaped: string) =>
    paths
      .map((path) => (byPath.get(path) ?? '').replace(closing, escaped))
      .join('\n')
  const styles = inline(entry.styles, /<\/style/gi, '<\\/style')
  const script = inline(entry.scripts, /<\/script/gi, '<\\/script')

  // The inlined files are already in the document, so their tags would only trigger
  // blocked network requests.
  const paths = files.map((file) => file.path)
  const dropIfLocal = (tag: string, ref: string) =>
    isLocalRef(ref) && resolveRef(ref, entry.htmlPath ?? '', paths) ? '' : tag
  let html = (entry.html || '<!doctype html><html><head></head><body></body></html>')
    .replace(/<link[^>]+href=["']([^"']+)["'][^>]*>/gi, dropIfLocal)
    .replace(/<script[^>]+src=["']([^"']+)["'][^>]*>(?:\s*<\/script>)?/gi, dropIfLocal)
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
