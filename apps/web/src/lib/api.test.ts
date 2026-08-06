import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api'
import { visitorTenantId } from './tenant'

const originalFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = originalFetch
  vi.restoreAllMocks()
})

describe('visitor tenant', () => {
  it('sends the browser tenant on every request', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([]), { status: 200, headers: { 'Content-Type': 'application/json' } }),
    )
    globalThis.fetch = fetchMock as unknown as typeof fetch

    await api.listProjects()

    const [, init] = fetchMock.mock.calls[0]
    // Without this header the API falls back to the shared default tenant, which is how
    // every visitor ended up sharing (and being able to delete) the same projects.
    expect(init.headers['X-Atoms-Tenant']).toMatch(/^v-[0-9a-f]{32}$/)
  })

  it('reuses the same id so a reload keeps the same workspace', () => {
    expect(visitorTenantId()).toBe(visitorTenantId())
    expect(visitorTenantId()).toMatch(/^v-[0-9a-f]{32}$/)
  })
})

describe('deleteConversation', () => {
  it('resolves on a 204 with an empty body', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
    globalThis.fetch = fetchMock as unknown as typeof fetch

    await expect(api.deleteConversation('conv-1')).resolves.toBeUndefined()

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toContain('/conversations/conv-1')
    expect(init.method).toBe('DELETE')
  })

  it('surfaces the API error message when the conversation is missing', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: { message: 'Conversation not found' } }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      }),
    ) as unknown as typeof fetch

    await expect(api.deleteConversation('missing')).rejects.toThrow('Conversation not found')
  })

  it('falls back to the status code when the error body is not JSON', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue(
      new Response('gateway down', { status: 502 }),
    ) as unknown as typeof fetch

    await expect(api.deleteConversation('conv-1')).rejects.toThrow('Request failed (502)')
  })
})
