import { Check, Copy, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

type CopyState = 'idle' | 'copied' | 'failed'

/**
 * Copy-to-clipboard with visible feedback.
 *
 * The clipboard API needs a secure context, so a blocked copy reports itself instead of
 * looking like nothing happened.
 */
export function CopyButton({
  value,
  label = '复制',
  className = '',
}: {
  value: string
  label?: string
  className?: string
}) {
  const [state, setState] = useState<CopyState>('idle')
  const timer = useRef<number | null>(null)

  useEffect(() => () => {
    if (timer.current !== null) window.clearTimeout(timer.current)
  }, [])

  const copy = async () => {
    let next: CopyState = 'copied'
    try {
      await navigator.clipboard.writeText(value)
    } catch {
      next = 'failed'
    }
    setState(next)
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setState('idle'), 1600)
  }

  const Icon = state === 'copied' ? Check : state === 'failed' ? X : Copy
  const text = state === 'copied' ? '已复制' : state === 'failed' ? '复制失败' : label
  return (
    <button
      onClick={() => void copy()}
      className={`flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] transition-colors ${
        state === 'copied' ? 'text-acid' : state === 'failed' ? 'text-red-300' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
      } ${className}`}
      aria-label={text}
    >
      <Icon size={12} />
      <span>{text}</span>
    </button>
  )
}
