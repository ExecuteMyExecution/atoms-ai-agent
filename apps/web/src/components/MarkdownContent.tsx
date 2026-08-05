import { Fragment, type ReactElement, type ReactNode } from 'react'
import { CopyButton } from './CopyButton'

const inlinePattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)]+\))/g

function inline(value: string): ReactNode[] {
  return value.split(inlinePattern).filter(Boolean).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={index} className="font-semibold text-slate-100">{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={index} className="rounded bg-black/35 px-1.5 py-0.5 font-mono text-[0.9em] text-acid">{part.slice(1, -1)}</code>
    }
    const link = /^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/.exec(part)
    if (link) {
      return <a key={index} href={link[2]} target="_blank" rel="noreferrer" className="text-violet underline decoration-violet/40 underline-offset-2">{link[1]}</a>
    }
    return <Fragment key={index}>{part}</Fragment>
  })
}

function textBlock(block: string, index: number): ReactElement {
  const lines = block.split('\n')
  const heading = /^(#{1,3})\s+(.+)$/.exec(lines[0])
  if (heading && lines.length === 1) {
    const level = heading[1].length
    const className = level === 1 ? 'text-lg' : level === 2 ? 'text-base' : 'text-sm'
    return <h3 key={index} className={`${className} border-b border-line/60 pb-1.5 pt-1 font-semibold tracking-[-.01em] text-slate-100`}>{inline(heading[2])}</h3>
  }
  if (lines.every((line) => /^[-*]\s+/.test(line))) {
    return <ul key={index} className="space-y-1.5 pl-1">{lines.map((line, item) => <li key={item} className="flex items-start gap-2.5"><span className="mt-[9px] size-1.5 shrink-0 rounded-full bg-violet/80" /><span className="min-w-0 flex-1">{inline(line.replace(/^[-*]\s+/, ''))}</span></li>)}</ul>
  }
  if (lines.every((line) => /^\d+\.\s+/.test(line))) {
    return <ol key={index} className="space-y-1.5">{lines.map((line, item) => <li key={item} className="flex items-start gap-2.5"><span className="grid size-5 shrink-0 place-items-center rounded-full bg-white/5 font-mono text-[10px] text-violet">{item + 1}</span><span className="min-w-0 flex-1">{inline(line.replace(/^\d+\.\s+/, ''))}</span></li>)}</ol>
  }
  if (lines.every((line) => /^>\s?/.test(line))) {
    return <blockquote key={index} className="border-l-2 border-violet/50 pl-3 text-slate-400">{inline(lines.map((line) => line.replace(/^>\s?/, '')).join('\n'))}</blockquote>
  }
  return <p key={index} className="whitespace-pre-wrap text-slate-300">{inline(block)}</p>
}

export function MarkdownContent({ value }: { value: string }) {
  const segments = value.split(/(```[\w-]*\n[\s\S]*?```)/g).filter(Boolean)
  return (
    <div className="space-y-3 text-[14px] leading-6 text-slate-300">
      {segments.flatMap((segment, segmentIndex) => {
        if (segment.startsWith('```')) {
          const match = /^```([\w-]*)\n([\s\S]*?)```$/.exec(segment)
          if (!match) return []
          return [
            <div key={segmentIndex} className="overflow-hidden rounded-lg border border-line bg-[#090b10]">
              <div className="flex items-center gap-2 border-b border-line px-3 py-1 font-mono text-[11px] text-slate-400">
                <span className="min-w-0 flex-1 truncate">{match[1] || 'code'}</span>
                <CopyButton value={match[2]} label="复制代码" />
              </div>
              <pre className="overflow-x-auto p-3 font-mono text-[12px] leading-5 text-slate-300"><code>{match[2]}</code></pre>
            </div>,
          ]
        }
        return segment.trim().split(/\n{2,}/).filter(Boolean).map((block, blockIndex) => textBlock(block, segmentIndex * 100 + blockIndex))
      })}
    </div>
  )
}
