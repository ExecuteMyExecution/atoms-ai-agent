import type { ConversationMessage } from '../types'

export type ImportedConversationMessage = ConversationMessage

type UnknownRecord = Record<string, unknown>

const asRecord = (value: unknown): UnknownRecord | null =>
  value !== null && typeof value === 'object' ? value as UnknownRecord : null

function normalizeMessage(value: unknown): ImportedConversationMessage | null {
  const record = asRecord(value)
  if (!record) return null
  const author = asRecord(record.author)
  const rawRole = String(record.role ?? author?.role ?? '')
  const role = rawRole === 'user' ? 'user' : rawRole === 'assistant' ? 'assistant' : null
  if (!role) return null

  const contentRecord = asRecord(record.content)
  const parts = Array.isArray(contentRecord?.parts) ? contentRecord.parts : null
  const content = typeof record.content === 'string'
    ? record.content
    : parts
      ? parts.filter((part) => typeof part === 'string').join('\n')
      : typeof record.text === 'string'
        ? record.text
        : ''
  const trimmed = content.trim().slice(0, 20_000)
  return trimmed ? { role, content: trimmed } : null
}

function messagesFromJson(value: unknown): ImportedConversationMessage[] {
  if (Array.isArray(value)) return value.map(normalizeMessage).filter(Boolean) as ImportedConversationMessage[]
  const record = asRecord(value)
  if (!record) return []
  if (Array.isArray(record.messages)) {
    return record.messages.map(normalizeMessage).filter(Boolean) as ImportedConversationMessage[]
  }
  const mapping = asRecord(record.mapping)
  if (!mapping) return []
  return Object.values(mapping)
    .map((node) => {
      const nodeRecord = asRecord(node)
      const message = normalizeMessage(nodeRecord?.message)
      const messageRecord = asRecord(nodeRecord?.message)
      return message ? { message, createdAt: Number(messageRecord?.create_time ?? 0) } : null
    })
    .filter(Boolean)
    .sort((a, b) => a!.createdAt - b!.createdAt)
    .map((item) => item!.message)
}

function messagesFromText(text: string): ImportedConversationMessage[] {
  const marker = /^(user|assistant|用户|助手)\s*[:：]\s*(.*)$/i
  const messages: ImportedConversationMessage[] = []
  let current: ImportedConversationMessage | null = null
  for (const line of text.split(/\r?\n/)) {
    const match = marker.exec(line)
    if (match) {
      if (current?.content.trim()) messages.push({ ...current, content: current.content.trim() })
      current = {
        role: /^(user|用户)$/i.test(match[1]) ? 'user' : 'assistant',
        content: match[2],
      }
    } else if (current) {
      current.content += `\n${line}`
    }
  }
  if (current?.content.trim()) messages.push({ ...current, content: current.content.trim() })
  if (messages.length) return messages
  const trimmed = text.trim()
  return trimmed ? [{ role: 'user', content: trimmed.slice(0, 20_000) }] : []
}

export function parseConversationFile(name: string, text: string): ImportedConversationMessage[] {
  const lowerName = name.toLowerCase()
  let messages: ImportedConversationMessage[] = []
  if (lowerName.endsWith('.json')) {
    messages = messagesFromJson(JSON.parse(text))
  } else if (lowerName.endsWith('.jsonl')) {
    messages = text
      .split(/\r?\n/)
      .filter((line) => line.trim())
      .flatMap((line) => messagesFromJson(JSON.parse(line)))
  } else {
    messages = messagesFromText(text)
  }
  if (!messages.length) throw new Error('No user or assistant messages were found in this file')
  return messages.slice(-100)
}

export function conversationContext(messages: ImportedConversationMessage[]): string {
  const transcript = messages
    .map((message) => `${message.role === 'user' ? 'User' : 'Assistant'}: ${message.content}`)
    .join('\n\n')
  return transcript.slice(-12_000)
}

export function boundedConversationHistory(
  messages: ConversationMessage[],
  maxMessages = 16,
  maxCharacters = 24_000,
): ConversationMessage[] {
  const result: ConversationMessage[] = []
  let remaining = maxCharacters
  for (let index = messages.length - 1; index >= 0 && result.length < maxMessages && remaining > 0; index -= 1) {
    const content = messages[index].content.trim().slice(-6_000)
    if (!content) continue
    const bounded = content.slice(-remaining)
    result.unshift({ role: messages[index].role, content: bounded })
    remaining -= bounded.length
  }
  return result
}
