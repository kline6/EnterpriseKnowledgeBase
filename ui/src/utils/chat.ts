import { ChatManagement } from '@/api/type/application'
import { t } from '@/locales'

/** Kline sends JSON as SSE events or one JSON block. A read may end mid-character or mid-frame. */
export const getWrite = (chat: any, reader: any, stream: boolean) => {
  const decoder = new TextDecoder('utf-8')
  let pending = ''

  function consume(frame: string) {
    const data = frame
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
      .join('\n')
    if (!data) return false
    const chunk = JSON.parse(data)
    if (chunk.chat_id) chat.chat_id = chunk.chat_id
    if (chunk.chat_record_id) chat.record_id = chunk.chat_record_id

    const failed = chunk.is_end && (chunk.error === true || chunk.code === 500)
    if (failed) {
      // Error frames may also be terminal. Append rather than replacing already streamed text.
      ChatManagement.updateStatus(chat.id, 500)
      ChatManagement.appendChunk(chat.id, {
        ...chunk,
        content: chunk.content || t('aiChat.tip.error500Message'),
        node_is_end: true,
      })
    } else if (!chunk.is_end) {
      ChatManagement.appendChunk(chat.id, { ...chunk, content: chunk.content ?? '' })
    }
    return !!chunk.is_end
  }

  return async () => {
    while (true) {
      const { value, done } = await reader.read()
      pending += decoder.decode(value, { stream: !done })
      if (stream) {
        const frames = pending.split(/\r?\n\r?\n/)
        pending = done ? '' : (frames.pop() ?? '')
        if (frames.some(consume)) break
      } else if (done) {
        const response = JSON.parse(pending)
        if (response.code === 500) throw response.message
        if (response.content) ChatManagement.append(chat.id, response.content)
      }
      if (done) break
    }
    ChatManagement.close(chat.id)
  }
}
