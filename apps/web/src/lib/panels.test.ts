import { describe, expect, it } from 'vitest'
import { nextMountedConversations } from './panels'

describe('nextMountedConversations', () => {
  it('keeps every panel until the cap is reached', () => {
    expect(nextMountedConversations(['a', 'b'], 'c', [], 5)).toEqual(['a', 'b', 'c'])
  })

  it('does not duplicate a panel that is already mounted', () => {
    expect(nextMountedConversations(['a', 'b'], 'a', [], 5)).toEqual(['a', 'b'])
  })

  it('drops the oldest idle panel once the cap is exceeded', () => {
    expect(nextMountedConversations(['a', 'b'], 'c', [], 2)).toEqual(['b', 'c'])
  })

  it('never evicts a conversation that is still streaming', () => {
    expect(nextMountedConversations(['a', 'b'], 'c', ['a'], 2)).toEqual(['a', 'c'])
  })

  it('keeps every panel when they are all streaming', () => {
    expect(nextMountedConversations(['a', 'b'], 'c', ['a', 'b'], 2)).toEqual(['a', 'b', 'c'])
  })
})
