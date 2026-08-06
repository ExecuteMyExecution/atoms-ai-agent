import { AlertCircle, ExternalLink, RefreshCcw, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { buildPreview } from '../lib/preview'
import type { FileRecord } from '../types'

export function Preview({ files, version, publishedUrl }: { files: FileRecord[]; version: number; publishedUrl?: string }) {
  const [nonce, setNonce] = useState(0)
  const [scriptError, setScriptError] = useState<{ run: string; message: string } | null>(null)
  // buildPreview is pure, so refreshing does not need a new srcDoc — the iframe
  // key below remounts the frame, which is what actually re-runs the page.
  const srcDoc = useMemo(() => buildPreview(files), [files])
  // Errors belong to the run that produced them; tagging them means a new version or a
  // refresh drops the stale message without an effect that resets state.
  const run = `${version}:${nonce}`

  // Without this, a script that throws (touching localStorage in an opaque origin, for
  // instance) just left a page that looked fine but did nothing.
  useEffect(() => {
    const listener = (event: MessageEvent) => {
      const data = event.data as { source?: string; message?: string } | null
      if (data?.source === 'atoms-preview' && data.message) {
        setScriptError({ run, message: data.message })
      }
    }
    window.addEventListener('message', listener)
    return () => window.removeEventListener('message', listener)
  }, [run])

  const visibleError = scriptError?.run === run ? scriptError.message : null

  return (
    <section className="relative isolate flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-[#dfe2e8]">
      <div className="relative z-10 flex h-11 shrink-0 items-center gap-2 border-b border-black/10 bg-[#f6f7f9] px-3 text-slate-600">
        <button className="rounded-md p-1.5 hover:bg-black/5" onClick={() => setNonce((value) => value + 1)} aria-label="刷新预览"><RefreshCcw size={14} /></button>
        <div className="flex-1 truncate rounded-lg border border-black/10 bg-white px-3 py-1.5 text-center font-mono text-[11px]">{publishedUrl ?? `preview.atoms.local · v${version}`}</div>
        {publishedUrl ? <a href={publishedUrl} target="_blank" rel="noreferrer" className="rounded-md p-1.5 hover:bg-black/5" aria-label="打开已发布站点"><ExternalLink size={14} /></a> : <ExternalLink size={14} />}
      </div>
      {visibleError && (
        <div className="relative z-10 flex items-start gap-2 border-b border-red-300 bg-[#fff1f1] px-3 py-2 text-[12px] leading-5 text-red-800" role="alert">
          <AlertCircle size={14} className="mt-0.5 shrink-0" />
          <span className="min-w-0 flex-1">
            页面脚本报错：<span className="font-mono">{visibleError}</span>
            <span className="block text-red-700/80">预览沙箱是不透明源，访问 localStorage / cookie 会直接抛错。</span>
          </span>
          <button onClick={() => setScriptError(null)} className="rounded p-0.5 hover:bg-red-200/60" aria-label="关闭错误提示"><X size={13} /></button>
        </div>
      )}
      <iframe
        title="项目预览"
        key={nonce}
        srcDoc={srcDoc}
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        className="relative z-0 block min-h-0 min-w-0 flex-1 self-stretch border-0 bg-white"
      />
    </section>
  )
}
