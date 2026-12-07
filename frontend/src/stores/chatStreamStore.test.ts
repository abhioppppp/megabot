import { afterEach, describe, expect, it } from 'vitest'

import { useChatStreamStore } from '@/stores/chatStreamStore'

afterEach(() => {
  useChatStreamStore.getState().clearDraft()
})

describe('chat stream store', () => {
  it('drops the streamed draft when the server resets the answer', () => {
    const store = useChatStreamStore.getState()
    store.appendToken('First draft that the critic ')
    store.appendToken('rejected.')
    store.resetAnswer()
    useChatStreamStore.getState().appendToken('Second draft.')

    expect(useChatStreamStore.getState().assistantText).toBe('Second draft.')
  })
})
