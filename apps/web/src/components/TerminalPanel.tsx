import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { useEffect, useRef } from 'react'

export function TerminalPanel({ version, fileCount }: { version: number; fileCount: number }) {
  const host = useRef<HTMLDivElement>(null)
  const terminal = useRef<Terminal | null>(null)

  useEffect(() => {
    if (!host.current || terminal.current) return
    const instance = new Terminal({
      disableStdin: true,
      convertEol: true,
      fontSize: 12,
      rows: 5,
      theme: { background: '#090b10', foreground: '#aeb7c8', green: '#b6ff6a', cyan: '#8c7cff' },
    })
    instance.open(host.current)
    instance.writeln('\x1b[36mAtoms preview runtime\x1b[0m')
    instance.writeln('\x1b[32m✓\x1b[0m sandbox policy active · network blocked')
    terminal.current = instance
    return () => {
      instance.dispose()
      terminal.current = null
    }
  }, [])

  useEffect(() => {
    terminal.current?.writeln(`\x1b[90m↻ snapshot v${version} · ${fileCount} files\x1b[0m`)
  }, [fileCount, version])

  return <div ref={host} className="h-full overflow-hidden px-3 py-2" />
}

