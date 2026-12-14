<!-- Local visual fixture: production message/composer SFCs, synthetic conversation.
     The preview server substitutes Markdown, actions, sources, navigation and HTTP. -->
<template>
  <div class="ai-chat ai-chat--reader" :class="{ 'ai-chat--wallpaper': app.chat_background }">
    <el-scrollbar ref="scroll" class="ai-chat__scroll">
      <div class="ai-chat__content p-16">
        <PrologueContent
          v-if="!selection && !records.length"
          initial
          :type="type"
          :application="app"
          :available="available"
          :send-message="send"
        />
        <template v-for="(item, index) in records" :key="item.id">
          <div class="ai-chat__turn mt-24">
            <QuestionContent
              :type="type"
              :application="app"
              :chat-management="{}"
              :chat-record="item"
              :is-last="index === records.length - 1"
              :selection="selection"
              :send-message="send"
            />
          </div>
          <AnswerContent
            :type="type"
            :application="app"
            :chat-management="{}"
            :chat-record="item"
            :selection="selection"
            :loading="loading"
            :send-message="send"
          />
        </template>
      </div>
    </el-scrollbar>
    <div class="ai-chat__dock">
      <ChatInputOperate
        v-if="type === 'ai-chat' && !selection"
        :application-details="app"
        :is-mobile="narrow"
        :type="type"
        :loading="loading"
        :app-id="app.id"
        :chat-id="chatId"
        :chat-management="{}"
        :send-message="send"
        :open-chat-id="async () => 'preview'"
        :validate="async () => true"
      />
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import AnswerContent from '@/components/ai-chat/component/answer-content/index.vue'
import QuestionContent from '@/components/ai-chat/component/question-content/index.vue'
import PrologueContent from '@/components/ai-chat/component/prologue-content/index.vue'
import ChatInputOperate from '@/components/ai-chat/component/chat-input-operate/index.vue'
import bus from '@/bus'
import '@/components/ai-chat/index.scss'

const props = withDefaults(
  defineProps<{
    applicationDetails?: Record<string, any>
    type?: 'ai-chat' | 'share'
    available?: boolean
    selection?: boolean
    chatId?: string
    record?: any[]
  }>(),
  { type: 'ai-chat', available: true, chatId: 'preview' },
)

const app = computed(() => ({
  id: 'preview',
  name: 'Kline',
  prologue: '你好，今天想了解什么？',
  file_upload_enable: true,
  file_upload_setting: { document: true, image: true, maxFiles: 4, fileLimit: 10 },
  ...props.applicationDetails,
}))
const narrow = window.matchMedia('(max-width: 768px)').matches
const scroll = ref()
const records = ref<any[]>([])
const loading = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
const setScrollBottom = () => scroll.value?.setScrollTop(scroll.value.wrapRef.scrollHeight)
const stop = () => {
  clearTimeout(timer)
  if (loading.value) Object.assign(records.value.at(-1), { is_stop: true, write_ed: true })
  loading.value = false
}
watch(
  () => [props.chatId, props.record],
  () => {
    stop()
    records.value = (props.record ?? []).map((r, i) => ({
      id: r.id ?? i,
      problem_text: r.problem_text ?? '',
      write_ed: true,
      ...r,
      answer_text_list: r.answer_text_list ?? [r.answer_text ?? ''],
    }))
  },
  { immediate: true },
)

async function send(text: string, attachments?: any) {
  if (loading.value) return false
  records.value.push({
    id: records.value.length,
    problem_text: text,
    upload_meta: attachments,
    write_ed: false,
    answer_text_list: [[]],
  })
  loading.value = true
  await nextTick()
  setScrollBottom()
  timer = setTimeout(() => {
    Object.assign(records.value.at(-1), {
      write_ed: true,
      answer_text_list: ['已收到这条预览消息。'],
    })
    loading.value = false
    nextTick(setScrollBottom)
  }, 1500)
  return true
}
bus.on('chat:stop', stop)
onBeforeUnmount(() => {
  bus.off('chat:stop', stop)
  clearTimeout(timer)
})
defineExpose({ loading, setScrollBottom })
</script>
