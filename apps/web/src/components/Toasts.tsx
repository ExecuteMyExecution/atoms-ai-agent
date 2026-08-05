import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'
import type { Toast } from '../state/useToasts'

const toneMeta = {
  error: { icon: AlertCircle, frame: 'border-red-400/30 bg-[#1a0f12]', accent: 'text-red-300' },
  success: { icon: CheckCircle2, frame: 'border-acid/30 bg-[#101a0f]', accent: 'text-acid' },
  info: { icon: Info, frame: 'border-violet/30 bg-[#12111c]', accent: 'text-violet' },
} as const

export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: string) => void }) {
  if (!toasts.length) return null
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(92vw,380px)] flex-col gap-2">
      {toasts.map((toast) => {
        const meta = toneMeta[toast.tone]
        const Icon = meta.icon
        return (
          <div
            key={toast.id}
            // An error interrupts; the rest are announced without stealing focus.
            role={toast.tone === 'error' ? 'alert' : 'status'}
            aria-live={toast.tone === 'error' ? 'assertive' : 'polite'}
            className={`pointer-events-auto flex items-start gap-2.5 rounded-xl border px-3 py-2.5 shadow-[0_16px_40px_#000a] ${meta.frame}`}
          >
            <Icon size={15} className={`mt-0.5 shrink-0 ${meta.accent}`} />
            <p className="min-w-0 flex-1 text-[13px] leading-5 text-slate-300">{toast.message}</p>
            <button
              onClick={() => onDismiss(toast.id)}
              className="grid size-6 shrink-0 place-items-center rounded-md text-slate-500 hover:bg-white/[0.06] hover:text-slate-200"
              aria-label="关闭提示"
            >
              <X size={13} />
            </button>
          </div>
        )
      })}
    </div>
  )
}
