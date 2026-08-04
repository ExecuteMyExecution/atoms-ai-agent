import type { BuildRepairJobStatus } from '../types'

const terminalStatuses = new Set<BuildRepairJobStatus>([
  'cancelled',
  'succeeded',
  'exhausted',
  'blocked',
  'failed',
])

export function isRepairJobTerminal(status: BuildRepairJobStatus): boolean {
  return terminalStatuses.has(status)
}
