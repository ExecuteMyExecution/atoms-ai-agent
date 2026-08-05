import { useCallback, useEffect, useRef, useState } from 'react'

export type ToastTone = 'error' | 'success' | 'info'
export type Toast = { id: string; tone: ToastTone; message: string }

const AUTO_DISMISS_MS = 6000

/**
 * Transient notifications.
 *
 * Errors used to render only in a banner at the top of the page, so anything that failed
 * while the user was scrolled down in the conversation was effectively silent. Errors here
 * stay until dismissed; success and info fade on their own.
 */
export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([])
  const timers = useRef(new Map<string, number>())

  useEffect(() => {
    const pending = timers.current
    return () => pending.forEach((timer) => window.clearTimeout(timer))
  }, [])

  const dismiss = useCallback((id: string) => {
    const timer = timers.current.get(id)
    if (timer !== undefined) {
      window.clearTimeout(timer)
      timers.current.delete(id)
    }
    setToasts((current) => current.filter((item) => item.id !== id))
  }, [])

  const notify = useCallback((tone: ToastTone, message: string) => {
    const id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
    // Repeating the same message would stack duplicates during a retry loop.
    setToasts((current) => [...current.filter((item) => item.message !== message), { id, tone, message }])
    if (tone !== 'error') {
      timers.current.set(id, window.setTimeout(() => dismiss(id), AUTO_DISMISS_MS))
    }
    return id
  }, [dismiss])

  return { toasts, notify, dismiss }
}
