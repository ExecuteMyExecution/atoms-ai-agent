import { LoaderCircle } from 'lucide-react'
import { Suspense, lazy } from 'react'

// Monaco and its language workers are the bulk of the bundle. Loading them only when the
// code panel opens keeps the initial chat view small; the chat flow never needs an editor.
const MonacoEditor = lazy(() =>
  import('./MonacoEditor').then((module) => ({ default: module.MonacoEditor })),
)

export function CodeEditor(props: { path: string; value: string; onChange: (value: string) => void }) {
  return (
    <Suspense
      fallback={
        <div className="grid h-full place-items-center text-xs text-slate-400">
          <span className="flex items-center gap-2"><LoaderCircle size={13} className="animate-spin text-violet" /> 正在加载编辑器…</span>
        </div>
      }
    >
      <MonacoEditor {...props} />
    </Suspense>
  )
}
