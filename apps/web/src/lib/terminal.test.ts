import { describe, expect, it } from 'vitest'
import { safeTerminalText } from './terminal'

describe('safeTerminalText', () => {
  it('removes terminal control bytes while preserving readable diagnostics', () => {
    const value = '\u001b]52;c;clipboard\u0007SyntaxError:\tbroken\nline 2\u009b31m'
    const result = safeTerminalText(value)
    expect(result).toContain('SyntaxError:\tbroken\nline 2')
    expect(result).not.toContain('\u001b')
    expect(result).not.toContain('\u0007')
    expect(result).not.toContain('\u009b')
  })

  it('limits untrusted output size', () => {
    expect(safeTerminalText('x'.repeat(5_000))).toHaveLength(4_000)
  })
})
