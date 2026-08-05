import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api'

const originalFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = originalFetch
  vi.restoreAllMocks()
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
