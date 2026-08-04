import { describe, expect, it } from 'vitest'
import { isRepairJobTerminal } from './repair'

describe('isRepairJobTerminal', () => {
  it('keeps polling queued, running, and cancelling jobs', () => {
    expect(isRepairJobTerminal('queued')).toBe(false)
    expect(isRepairJobTerminal('running')).toBe(false)
    expect(isRepairJobTerminal('cancelling')).toBe(false)
  })

  it('stops polling every final repair outcome', () => {
    for (const status of ['cancelled', 'succeeded', 'exhausted', 'blocked', 'failed'] as const) {
      expect(isRepairJobTerminal(status)).toBe(true)
    }
  })
})
