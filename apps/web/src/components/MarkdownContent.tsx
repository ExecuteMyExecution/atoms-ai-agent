import type { ComponentPropsWithoutRef, ReactNode } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { CopyButton } from './CopyButton'

/**
 * Render an agent reply as Markdown.
 *
 * This used to be a hand-written mini parser with whitelisted shapes: a heading only
 * counted when it was alone in its block, a list only when every line matched, and tables
 * were not supported at all. Anything else fell through to plain text, so a reply that
 * started with `## 已完成` followed directly by bullets showed its raw syntax. Model output
 * is not a shape we control, so a real parser does the work now.
 */

const flatten = (node: ReactNode): string => {
  if (node === null || node === undefined || node === false || node === true) return ''
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(flatten).join('')
  if (typeof node === 'object' && 'props' in node) {
    return flatten((node as { props: { children?: ReactNode } }).props.children)
  }
  return ''
}

function CodeBlock({ children }: { children?: ReactNode }) {
  // react-markdown nests <code> inside <pre>; the language lands on the code element.
  const code = Array.isArray(children) ? children[0] : children
  const className =
    typeof code === 'object' && code !== null && 'props' in code
      ? String((code as { props: { className?: string } }).props.className ?? '')
      : ''
  const language = /language-([\w-]+)/.exec(className)?.[1] ?? 'code'
  const text = flatten(children).replace(/\n$/, '')
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-[#090b10]">
      <div className="flex items-center gap-2 border-b border-line px-3 py-1 font-mono text-[11px] text-slate-400">
        <span className="min-w-0 flex-1 truncate">{language}</span>
        <CopyButton value={text} label="复制代码" />
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[12px] leading-5 text-slate-300">
        <code>{text}</code>
      </pre>
    </div>
  )
}

const components = {
  h1: (props: ComponentPropsWithoutRef<'h1'>) => (
    <h1 {...props} className="border-b border-line/60 pb-1.5 pt-1 text-lg font-semibold tracking-[-.01em] text-slate-100" />
  ),
  h2: (props: ComponentPropsWithoutRef<'h2'>) => (
    <h2 {...props} className="border-b border-line/60 pb-1.5 pt-1 text-base font-semibold tracking-[-.01em] text-slate-100" />
  ),
  h3: (props: ComponentPropsWithoutRef<'h3'>) => (
    <h3 {...props} className="pt-1 text-sm font-semibold text-slate-100" />
  ),
  h4: (props: ComponentPropsWithoutRef<'h4'>) => (
    <h4 {...props} className="pt-1 text-sm font-semibold text-slate-200" />
  ),
  p: (props: ComponentPropsWithoutRef<'p'>) => <p {...props} className="text-slate-300" />,
  strong: (props: ComponentPropsWithoutRef<'strong'>) => (
    <strong {...props} className="font-semibold text-slate-100" />
  ),
  ul: (props: ComponentPropsWithoutRef<'ul'>) => (
    <ul {...props} className="list-disc space-y-1.5 pl-5 marker:text-violet/80" />
  ),
  ol: (props: ComponentPropsWithoutRef<'ol'>) => (
    <ol {...props} className="list-decimal space-y-1.5 pl-5 marker:font-mono marker:text-[11px] marker:text-violet" />
  ),
  li: (props: ComponentPropsWithoutRef<'li'>) => <li {...props} className="[&>ul]:mt-1.5 [&>ol]:mt-1.5" />,
  blockquote: (props: ComponentPropsWithoutRef<'blockquote'>) => (
    <blockquote {...props} className="border-l-2 border-violet/50 pl-3 text-slate-400" />
  ),
  hr: (props: ComponentPropsWithoutRef<'hr'>) => <hr {...props} className="border-line/70" />,
  a: (props: ComponentPropsWithoutRef<'a'>) => (
    <a
      {...props}
      target="_blank"
      rel="noreferrer"
      className="text-violet underline decoration-violet/40 underline-offset-2"
    />
  ),
  code: (props: ComponentPropsWithoutRef<'code'>) =>
    // Fenced blocks are handled by `pre`; this only styles inline code.
    props.className?.startsWith('language-')
      ? <code {...props} />
      : <code {...props} className="rounded bg-black/35 px-1.5 py-0.5 font-mono text-[0.9em] text-acid" />,
  pre: CodeBlock,
  table: (props: ComponentPropsWithoutRef<'table'>) => (
    <div className="overflow-x-auto rounded-lg border border-line">
      <table {...props} className="w-full border-collapse text-[13px]" />
    </div>
  ),
  th: (props: ComponentPropsWithoutRef<'th'>) => (
    <th {...props} className="border-b border-line bg-white/[0.03] px-2.5 py-1.5 text-left font-semibold text-slate-200" />
  ),
  td: (props: ComponentPropsWithoutRef<'td'>) => (
    <td {...props} className="border-b border-line/60 px-2.5 py-1.5 align-top text-slate-300" />
  ),
}

export function MarkdownContent({ value }: { value: string }) {
  return (
    <div className="space-y-3 text-[14px] leading-6 text-slate-300">
      <Markdown remarkPlugins={[remarkGfm]} components={components}>
        {value}
      </Markdown>
    </div>
  )
}
