import { ClipboardCheck, Code2, Crown, Network, Palette, Waypoints } from 'lucide-react'
import type { AgentRole } from './types'

export type AgentStatus = 'idle' | 'running' | 'completed' | 'failed'

export type AgentOverview = {
  statuses: Record<AgentRole, AgentStatus>
  completedTasks: number
  totalTasks: number
}

export const roleMeta: Record<AgentRole, { name: string; short: string; icon: typeof Crown; color: string; avatar: string }> = {
  team_leader: { name: 'Team Leader', short: 'Lead', icon: Crown, color: 'text-violet', avatar: 'border-violet/30 bg-violet/15' },
  product_manager: { name: 'Product Manager', short: 'PM', icon: Waypoints, color: 'text-amber-300', avatar: 'border-amber-300/30 bg-amber-300/10' },
  architect: { name: 'Architect', short: 'Arch', icon: Network, color: 'text-cyan-300', avatar: 'border-cyan-300/30 bg-cyan-300/10' },
  ui_designer: { name: 'UI/UX Designer', short: 'UI/UX', icon: Palette, color: 'text-pink-300', avatar: 'border-pink-300/30 bg-pink-300/10' },
  engineer: { name: 'Engineer', short: 'Eng', icon: Code2, color: 'text-acid', avatar: 'border-acid/30 bg-acid/10' },
  qa_engineer: { name: 'QA Engineer', short: 'QA', icon: ClipboardCheck, color: 'text-blue-300', avatar: 'border-blue-300/30 bg-blue-300/10' },
}
