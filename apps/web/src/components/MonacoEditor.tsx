import Editor, { loader } from '@monaco-editor/react'
import { LoaderCircle } from 'lucide-react'
import * as monaco from 'monaco-editor/esm/vs/editor/editor.api'
import cssWorker from 'monaco-editor/esm/vs/language/css/css.worker?worker'
import editorWorker from 'monaco-editor/esm/vs/editor/editor.worker?worker'
import htmlWorker from 'monaco-editor/esm/vs/language/html/html.worker?worker'
import jsonWorker from 'monaco-editor/esm/vs/language/json/json.worker?worker'
import tsWorker from 'monaco-editor/esm/vs/language/typescript/ts.worker?worker'
import 'monaco-editor/esm/vs/language/css/monaco.contribution'
import 'monaco-editor/esm/vs/language/html/monaco.contribution'
import 'monaco-editor/esm/vs/language/json/monaco.contribution'
import 'monaco-editor/esm/vs/language/typescript/monaco.contribution'
// Colorization comes from the Monarch grammars in basic-languages, not from the language
// services above — hand-picking the ESM entry points left every file rendered as plain
// text. The `*.contribution` modules attach those grammars lazily, which highlighted a
// file only after switching away and back, because the first model was already tokenized
// by the time the grammar arrived. Registering them synchronously removes that race.
import { conf as cssConf, language as cssLanguage } from 'monaco-editor/esm/vs/basic-languages/css/css'
import { conf as htmlConf, language as htmlLanguage } from 'monaco-editor/esm/vs/basic-languages/html/html'
import { conf as jsConf, language as jsLanguage } from 'monaco-editor/esm/vs/basic-languages/javascript/javascript'
import { conf as mdConf, language as mdLanguage } from 'monaco-editor/esm/vs/basic-languages/markdown/markdown'
import { conf as pyConf, language as pyLanguage } from 'monaco-editor/esm/vs/basic-languages/python/python'
import { conf as shellConf, language as shellLanguage } from 'monaco-editor/esm/vs/basic-languages/shell/shell'
import { conf as sqlConf, language as sqlLanguage } from 'monaco-editor/esm/vs/basic-languages/sql/sql'
import { conf as tsConf, language as tsLanguage } from 'monaco-editor/esm/vs/basic-languages/typescript/typescript'
import { conf as xmlConf, language as xmlLanguage } from 'monaco-editor/esm/vs/basic-languages/xml/xml'
import { conf as yamlConf, language as yamlLanguage } from 'monaco-editor/esm/vs/basic-languages/yaml/yaml'

loader.config({ monaco })

const GRAMMARS = [
  { id: 'css', extensions: ['.css'], conf: cssConf, language: cssLanguage },
  { id: 'html', extensions: ['.html', '.htm'], conf: htmlConf, language: htmlLanguage },
  { id: 'javascript', extensions: ['.js', '.jsx', '.mjs'], conf: jsConf, language: jsLanguage },
  { id: 'markdown', extensions: ['.md'], conf: mdConf, language: mdLanguage },
  { id: 'python', extensions: ['.py'], conf: pyConf, language: pyLanguage },
  { id: 'shell', extensions: ['.sh'], conf: shellConf, language: shellLanguage },
  { id: 'sql', extensions: ['.sql'], conf: sqlConf, language: sqlLanguage },
  { id: 'typescript', extensions: ['.ts', '.tsx'], conf: tsConf, language: tsLanguage },
  { id: 'xml', extensions: ['.xml', '.svg'], conf: xmlConf, language: xmlLanguage },
  { id: 'yaml', extensions: ['.yml', '.yaml'], conf: yamlConf, language: yamlLanguage },
]

const registered = new Set(monaco.languages.getLanguages().map((item) => item.id))
for (const grammar of GRAMMARS) {
  if (!registered.has(grammar.id)) {
    monaco.languages.register({ id: grammar.id, extensions: grammar.extensions })
  }
  monaco.languages.setLanguageConfiguration(grammar.id, grammar.conf)
  monaco.languages.setMonarchTokensProvider(grammar.id, grammar.language)
}

self.MonacoEnvironment = {
  getWorker: (_moduleId: string, label: string) => {
    if (label === 'json') return new jsonWorker()
    if (label === 'css' || label === 'scss' || label === 'less') return new cssWorker()
    if (label === 'html' || label === 'handlebars' || label === 'razor') return new htmlWorker()
    if (label === 'typescript' || label === 'javascript') return new tsWorker()
    return new editorWorker()
  },
}

const languageFor = (path: string) => {
  if (path.endsWith('.css')) return 'css'
  if (path.endsWith('.html') || path.endsWith('.htm')) return 'html'
  if (path.endsWith('.json')) return 'json'
  if (path.endsWith('.ts') || path.endsWith('.tsx')) return 'typescript'
  if (path.endsWith('.js') || path.endsWith('.jsx') || path.endsWith('.mjs')) return 'javascript'
  if (path.endsWith('.md')) return 'markdown'
  if (path.endsWith('.py')) return 'python'
  if (path.endsWith('.sh')) return 'shell'
  if (path.endsWith('.sql')) return 'sql'
  if (path.endsWith('.xml') || path.endsWith('.svg')) return 'xml'
  if (path.endsWith('.yml') || path.endsWith('.yaml')) return 'yaml'
  return 'plaintext'
}

export function MonacoEditor({ path, value, onChange }: { path: string; value: string; onChange: (value: string) => void }) {
  return (
    <Editor
      path={path}
      language={languageFor(path)}
      value={value}
      theme="vs-dark"
      onChange={(next) => onChange(next ?? '')}
      loading={
        <div className="grid h-full place-items-center text-xs text-slate-400">
          <span className="flex items-center gap-2"><LoaderCircle size={13} className="animate-spin text-violet" /> 正在加载编辑器…</span>
        </div>
      }
      options={{
        automaticLayout: true,
        minimap: { enabled: false },
        fontFamily: 'JetBrains Mono, Cascadia Code, monospace',
        fontSize: 14,
        lineHeight: 23,
        padding: { top: 18 },
        renderLineHighlight: 'gutter',
        scrollBeyondLastLine: false,
        smoothScrolling: true,
        tabSize: 2,
      }}
    />
  )
}
