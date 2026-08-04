import { describe, expect, it } from 'vitest'
import { boundedConversationHistory, conversationContext, parseConversationFile } from './conversation'

describe('conversation import', () => {
  it('reads a regular messages JSON export', () => {
    const messages = parseConversationFile('chat.json', JSON.stringify({
      messages: [
        { role: 'user', content: 'Build a dashboard' },
        { role: 'assistant', content: 'I can help.' },
      ],
    }))
    expect(messages).toEqual([
      { role: 'user', content: 'Build a dashboard' },
      { role: 'assistant', content: 'I can help.' },
    ])
  })

  it('reads ChatGPT-style mapping exports in timestamp order', () => {
    const messages = parseConversationFile('chat.json', JSON.stringify({
      mapping: {
        b: { message: { author: { role: 'assistant' }, content: { parts: ['Done'] }, create_time: 2 } },
        a: { message: { author: { role: 'user' }, content: { parts: ['Start'] }, create_time: 1 } },
      },
    }))
    expect(messages.map((message) => message.content)).toEqual(['Start', 'Done'])
  })

  it('parses labelled text and builds bounded model context', () => {
    const messages = parseConversationFile('chat.md', '用户：你好\n助手：你好，有什么可以帮你？')
    expect(messages).toHaveLength(2)
    expect(conversationContext(messages)).toContain('Assistant: 你好')
  })

  it('keeps the newest conversation turns within the context budget', () => {
    const history = boundedConversationHistory([
      { role: 'user', content: 'old message' },
      { role: 'assistant', content: '中文回复' },
      { role: 'user', content: '继续刚才的对话' },
    ], 2, 100)
    expect(history).toEqual([
      { role: 'assistant', content: '中文回复' },
      { role: 'user', content: '继续刚才的对话' },
    ])
  })
})
