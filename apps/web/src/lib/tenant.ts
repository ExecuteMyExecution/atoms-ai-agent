/**
 * Per-visitor workspace identity.
 *
 * The deployment runs as a shared development tenant, which meant every visitor saw —
 * and could delete — everyone else's projects. Each browser now asserts its own tenant
 * id, so workspaces, conversations and the token quota are separate.
 *
 * This is a soft boundary: the id is client-asserted, not authenticated. It is
 * unguessable (128 random bits), but clearing site data loses access to that workspace
 * and another browser cannot reach it. Real isolation needs the Supabase login flow.
 */
const TENANT_KEY = 'atoms.tenant'

type StorageLike = Pick<Storage, 'getItem' | 'setItem'>

const storage = (): StorageLike | null => {
  try {
    return globalThis.localStorage ?? null
  } catch {
    // Storage can be blocked entirely; the id then lives for this session only.
    return null
  }
}

const randomTenantId = () => {
  const bytes = new Uint8Array(16)
  crypto.getRandomValues(bytes)
  return `v-${[...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('')}`
}

let sessionTenantId: string | null = null

export function visitorTenantId(): string {
  if (sessionTenantId) return sessionTenantId
  const store = storage()
  const stored = (() => {
    try {
      return store?.getItem(TENANT_KEY) ?? null
    } catch {
      return null
    }
  })()
  sessionTenantId = stored ?? randomTenantId()
  if (!stored) {
    try {
      store?.setItem(TENANT_KEY, sessionTenantId)
    } catch {
      // Falling back to the shared default tenant would put this visitor back in
      // everyone else's workspace, so an unwritable store keeps the id in memory.
    }
  }
  return sessionTenantId
}

export function tenantHeaders(): Record<string, string> {
  return { 'X-Atoms-Tenant': visitorTenantId() }
}
