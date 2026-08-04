import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { useEffect, useRef } from 'react'
import { safeTerminalText } from '../lib/terminal'
import type { BuildRepairRun } from '../types'

export function TerminalPanel({ version, fileCount, repairRun }: { version: number; fileCount: number; repairRun?: BuildRepairRun | null }) {
  const host = useRef<HTMLDivElement>(null)
  const terminal = useRef<Terminal | null>(null)
  const renderedRun = useRef<string | null>(null)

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

  useEffect(() => {
    if (!repairRun || renderedRun.current === repairRun.id || !terminal.current) return
    renderedRun.current = repairRun.id
    terminal.current.writeln(`\r\n\x1b[36mVerify & repair · ${repairRun.status}\x1b[0m`)
    repairRun.attempts.forEach((attempt) => {
      const color = attempt.build.status === 'succeeded' ? 32 : attempt.build.status === 'timed_out' ? 33 : 31
      terminal.current?.writeln(`\x1b[${color}m${attempt.build.status === 'succeeded' ? '✓' : '×'} attempt ${attempt.attempt} · ${attempt.build.status} · exit ${attempt.build.exit_code ?? '-'} · ${attempt.build.duration_ms}ms\x1b[0m`)
      if (attempt.build.stdout) terminal.current?.writeln(safeTerminalText(attempt.build.stdout))
      if (attempt.build.stderr) terminal.current?.writeln(safeTerminalText(attempt.build.stderr))
      if (attempt.applied_version) terminal.current?.writeln(`\x1b[35m↳ incremental repair applied · snapshot v${attempt.applied_version}\x1b[0m`)
      if (attempt.error) terminal.current?.writeln(`\x1b[31m${safeTerminalText(attempt.error)}\x1b[0m`)
    })
  }, [repairRun])

  return <div ref={host} className="h-full overflow-hidden px-3 py-2" />
}
