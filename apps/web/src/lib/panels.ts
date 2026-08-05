export const MAX_MOUNTED_CONVERSATIONS = 5

/**
 * Decide which conversation panels stay mounted after opening `conversationId`.
 *
 * A mounted panel is what keeps a background run streaming, so anything running — plus the
 * panel being opened — is never evicted; the oldest idle panels go first. Evicted panels
 * lose nothing, because their transcript lives in the conversation record.
 */
export function nextMountedConversations(
  current: string[],
  conversationId: string,
  running: Iterable<string>,
  max: number = MAX_MOUNTED_CONVERSATIONS,
): string[] {
  const next = current.includes(conversationId) ? current : [...current, conversationId]
  if (next.length <= max) return next
  const keep = new Set(running)
  keep.add(conversationId)
  const evictable = next.filter((id) => !keep.has(id))
  const dropCount = Math.min(evictable.length, next.length - max)
  if (dropCount <= 0) return next
  const dropped = new Set(evictable.slice(0, dropCount))
  return next.filter((id) => !dropped.has(id))
}
