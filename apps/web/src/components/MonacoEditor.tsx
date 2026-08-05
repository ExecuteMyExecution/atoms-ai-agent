import Editor, { loader } from '@monaco-editor/react'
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

loader.config({ monaco })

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
  if (path.endsWith('.html')) return 'html'
  if (path.endsWith('.json')) return 'json'
  if (path.endsWith('.ts') || path.endsWith('.tsx')) return 'typescript'
  if (path.endsWith('.js') || path.endsWith('.jsx')) return 'javascript'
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
      loading={<div className="grid h-full place-items-center text-xs text-slate-500">Loading editor…</div>}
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
