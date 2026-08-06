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

const noticePage = (title: string, lines: string[]) => `<!doctype html><html><head>
<meta http-equiv="Content-Security-Policy" content="${CSP}"><style>
body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0b0e13;
  color: #94a3b8; font: 14px/1.7 ui-sans-serif, system-ui, sans-serif; padding: 24px; }
main { max-width: 44em; }
h1 { margin: 0 0 12px; font-size: 15px; color: #e2e8f0; }
li { margin: 4px 0; }
code { color: #b7ff5a; font-family: ui-monospace, monospace; }
</style></head><body><main><h1>${title}</h1><ul>${lines
  .map((line) => `<li>${line}</li>`)
  .join('')}</ul></main></body></html>`

const NEEDS_COMPILING = /\.(tsx?|jsx|mts|cts)$/i
// `import x from 'react'` style specifiers cannot be resolved without a bundler; relative
// ones would need a real module graph, which an inlined classic script does not have.
const MODULE_SYNTAX = /^\s*(?:import\s[\s\S]*?from\s*['"]|import\s*['"]|export\s+(?:default|const|function|class|\{))/m

/**
 * Explain why a workspace cannot run here, or null when it can.
 *
 * The preview is one sandboxed iframe with inlined assets and no build step. A Vite/React
 * project is perfectly valid code that this runtime simply cannot execute, and showing a
 * blank frame made that look like a bug in the generated code.
 */
export function previewBlockers(files: FileRecord[]): string[] {
  const paths = files.map((file) => file.path)
  const blockers: string[] = []
  const compiled = paths.filter((path) => NEEDS_COMPILING.test(path))
  if (compiled.length) {
    blockers.push(
      `需要编译的源文件：<code>${compiled.slice(0, 4).join('</code>、<code>')}</code>` +
        `${compiled.length > 4 ? ' 等' : ''}。浏览器不能直接运行 JSX / TypeScript。`,
    )
  }
  if (paths.includes('package.json')) {
    blockers.push('存在 <code>package.json</code>：预览不会安装依赖，也不会执行构建脚本。')
  }
  const moduleFile = files.find(
    (file) => file.path.endsWith('.js') && MODULE_SYNTAX.test(file.content),
  )
  if (moduleFile) {
    blockers.push(
      `<code>${moduleFile.path}</code> 使用了 ES module 的 <code>import</code> / <code>export</code>：` +
        '内联脚本没有模块图，也无法联网取包。',
    )
  }
  return blockers
}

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

/**
 * Report runtime errors from the sandbox to the panel around it.
 *
 * A script that throws left the page looking half-built with no explanation — a theme
 * toggle that reads localStorage dies instantly here, because the iframe has an opaque
 * origin and storage access throws before the click handler is ever attached.
 */
export const PREVIEW_ERROR_REPORTER = `<script>
(function () {
  var send = function (message) {
    try { parent.postMessage({ source: 'atoms-preview', message: String(message) }, '*') } catch (error) {}
  };
  window.addEventListener('error', function (event) {
    send(event.message + (event.lineno ? ' (line ' + event.lineno + ')' : ''));
  });
  window.addEventListener('unhandledrejection', function (event) {
    send('Unhandled promise rejection: ' + (event.reason && event.reason.message || event.reason));
  });
})();
</script>`

export function buildPreview(files: FileRecord[]): string {
  if (!files.length) return EMPTY_PREVIEW
  const blockers = previewBlockers(files)
  if (blockers.length) {
    return noticePage('这个工作区需要构建，预览无法运行它', [
      ...blockers,
      '预览是一个沙箱 iframe：取一个 HTML 文件，把它引用的 CSS 与 JS 内联进去，没有打包和依赖安装步骤。',
      '要在这里看到效果，让 Agent 改成原生 HTML / CSS / JavaScript；这些文件本身仍可下载到本地用 Vite 运行。',
    ])
  }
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
  const head = `<meta http-equiv="Content-Security-Policy" content="${CSP}">${PREVIEW_ERROR_REPORTER}<style>${styles}</style>`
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
