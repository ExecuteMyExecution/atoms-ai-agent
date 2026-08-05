import { ExternalLink, RefreshCcw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { buildPreview } from '../lib/preview'
import type { FileRecord } from '../types'

export function Preview({ files, version, publishedUrl }: { files: FileRecord[]; version: number; publishedUrl?: string }) {
  const [nonce, setNonce] = useState(0)
  // buildPreview is pure, so refreshing does not need a new srcDoc — the iframe
  // key below remounts the frame, which is what actually re-runs the page.
  const srcDoc = useMemo(() => buildPreview(files), [files])
  return (
    <section className="relative isolate flex h-full min-h-0 min-w-0 flex-col overflow-hidden bg-[#dfe2e8]">
      <div className="relative z-10 flex h-11 shrink-0 items-center gap-2 border-b border-black/10 bg-[#f6f7f9] px-3 text-slate-600">
        <button className="rounded-md p-1.5 hover:bg-black/5" onClick={() => setNonce((value) => value + 1)} aria-label="Refresh preview"><RefreshCcw size={14} /></button>
        <div className="flex-1 truncate rounded-lg border border-black/10 bg-white px-3 py-1.5 text-center font-mono text-[11px]">{publishedUrl ?? `preview.atoms.local · v${version}`}</div>
        {publishedUrl ? <a href={publishedUrl} target="_blank" rel="noreferrer" className="rounded-md p-1.5 hover:bg-black/5" aria-label="Open published site"><ExternalLink size={14} /></a> : <ExternalLink size={14} />}
      </div>
      <iframe
        title="Project preview"
        key={nonce}
        srcDoc={srcDoc}
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        className="relative z-0 block min-h-0 min-w-0 flex-1 self-stretch border-0 bg-white"
      />
    </section>
  )
}
