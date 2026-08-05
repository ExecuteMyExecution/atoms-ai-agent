import { useCallback, useEffect, useRef, useState } from 'react'

const STORAGE_KEY = 'atoms.agentPanelWidth'
const MIN_PERCENT = 28
const MAX_PERCENT = 72
const KEYBOARD_STEP = 2

const clamp = (value: number) => Math.min(MAX_PERCENT, Math.max(MIN_PERCENT, value))

const readStored = () => {
  try {
    const stored = Number(window.localStorage.getItem(STORAGE_KEY))
    return Number.isFinite(stored) && stored > 0 ? clamp(stored) : 42
  } catch {
    return 42
  }
}

const store = (value: number) => {
  try {
    window.localStorage.setItem(STORAGE_KEY, String(value))
  } catch {
    // A blocked storage quota must not break dragging.
  }
}

/**
 * Drag-to-resize split between the conversation and the workspace.
 *
 * The split used to be a hard-coded 42%, which made reading long files awkward. Keyboard
 * users can move the divider with the arrow keys because it is a focusable separator.
 */
export function useResizablePanel() {
  const [width, setWidth] = useState(readStored)
  const containerRef = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)

  useEffect(() => {
    const move = (event: PointerEvent) => {
      const container = containerRef.current
      if (!dragging.current || !container) return
      const rect = container.getBoundingClientRect()
      if (rect.width === 0) return
      event.preventDefault()
      setWidth(clamp(((event.clientX - rect.left) / rect.width) * 100))
    }
    const stop = () => {
      if (!dragging.current) return
      dragging.current = false
      document.body.style.removeProperty('cursor')
      document.body.style.removeProperty('user-select')
      setWidth((current) => {
        store(current)
        return current
      })
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', stop)
    window.addEventListener('pointercancel', stop)
    return () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', stop)
      window.removeEventListener('pointercancel', stop)
    }
  }, [])

  const onPointerDown = useCallback(() => {
    dragging.current = true
    // Dragging over the editor would otherwise select text and flip the cursor.
    document.body.style.setProperty('cursor', 'col-resize')
    document.body.style.setProperty('user-select', 'none')
  }, [])

  const onKeyDown = useCallback((event: React.KeyboardEvent) => {
    const delta = event.key === 'ArrowLeft' ? -KEYBOARD_STEP : event.key === 'ArrowRight' ? KEYBOARD_STEP : 0
    if (!delta) return
    event.preventDefault()
    setWidth((current) => {
      const next = clamp(current + delta)
      store(next)
      return next
    })
  }, [])

  return { width, containerRef, onPointerDown, onKeyDown, min: MIN_PERCENT, max: MAX_PERCENT }
}
