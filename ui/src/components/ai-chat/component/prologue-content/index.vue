<template>
  <!-- 开场白组件 -->
  <div v-if="plainIntro" class="chat-intro">
    <div class="chat-intro__icon" v-if="showAvatar">
      <img v-if="application.avatar" :src="application.avatar" height="48" width="48" alt="" />
      <LogoIcon v-else height="48px" width="48px" />
    </div>
    <h2>{{ plainIntro }}</h2>
  </div>
  <div v-else-if="prologue" class="item-content mb-16" :class="{ 'chat-welcome': reader }">
    <div class="avatar mr-8" v-if="showAvatar">
      <img v-if="application.avatar" :src="application.avatar" height="28px" width="28px" />
      <LogoIcon v-else height="28px" width="28px" />
    </div>
    <div
      class="content"
      :style="{
        'padding-right': showUserAvatar ? 'var(--padding-left)' : '0',
      }"
    >
      <component
        :is="reader ? 'div' : 'el-card'"
        :shadow="reader ? undefined : 'always'"
        class="border-r-8 welcome-paper"
        style="--el-card-padding: 10px 16px 12px"
      >
        <MdRenderer
          :source="prologue"
          :send-message="chatMessage"
          reasoning_content=""
          :type="type"
          :selection="selection"
        ></MdRenderer>
      </component>
    </div>
  </div>
</template>
<script setup lang="ts">
import { type chatType } from '@/api/type/application'
import { computed } from 'vue'
import MdRenderer from '@/components/markdown/MdRenderer.vue'
import { t } from '@/locales'
const props = defineProps<{
  application: any
  available: boolean
  type: 'log' | 'ai-chat' | 'debug-ai-chat' | 'share'
  sendMessage: (question: string, other_params_data?: any, chat?: chatType) => void
  selection?: boolean
  initial?: boolean
}>()
const chatMessage = (question: string, type: 'old' | 'new', other_params_data?: any) => {
  props.sendMessage(question, other_params_data)
}

const showAvatar = computed(() => {
  return props.application.show_avatar == undefined ? true : props.application.show_avatar
})
const showUserAvatar = computed(() => {
  return props.application.show_user_avatar == undefined ? true : props.application.show_user_avatar
})

const toQuickQuestion = (match: string, offset: number, input: string) => {
  return `<quick_question>${match.replace('- ', '')}</quick_question>`
}
const prologue = computed(() => {
  const temp = props.available ? props.application?.prologue : t('aiChat.tip.prologueMessage')
  if (temp) {
    const tag_list = [
      /<html_rander>.*?<\/html_rander>/gs,
      /<echarts_rander>.*?<\/echarts_rander>/gs,
      /<quick_question>.*?<\/quick_question>/gs,
      /<form_rander>.*?<\/form_rander>/gs,
    ]
    let _temp = temp
    for (const index in tag_list) {
      _temp = _temp.replaceAll(tag_list[index], '')
    }
    const quick_question_list = _temp.match(/-\s.+/g)
    let result = temp
    for (const index in quick_question_list) {
      const quick_question = quick_question_list[index]
      result = result.replace(quick_question, toQuickQuestion)
    }
    return result
  }
  return ''
})
const reader = computed(() => props.type === 'ai-chat' || props.type === 'share')
const plainIntro = computed(() => {
  if (props.type !== 'ai-chat' || !props.available || !props.initial) return ''
  // Keep rich Markdown, workflows and quick-question tags on their existing renderer.
  const text = (prologue.value || '').trim()
  if (!text) return props.application?.name || ''
  return text.length <= 72 && !/[\n<>\[\]*#_`~$\\]|:\/\//.test(text) ? text : ''
})
</script>
<style lang="scss" scoped>
.chat-intro {
  min-height: 54vh;
  min-height: clamp(140px, 58dvh, 620px);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  text-align: center;
  &__icon {
    line-height: 0;
    img {
      border-radius: 14px;
      object-fit: cover;
    }
  }
  h2 {
    margin: 0;
    font-size: clamp(22px, 2.2vw, 28px);
    line-height: 1.4;
    font-weight: 600;
    letter-spacing: -0.02em;
    color: var(--el-text-color-primary);
    overflow-wrap: anywhere;
    max-width: 100%;
    text-wrap: balance;
  }
}

.chat-welcome {
  display: flex;
  align-items: flex-start;
  padding-block: 8px;
  .content {
    flex: 1 1 auto;
    overflow-wrap: anywhere;
  }
  :deep(.problem-button) {
    width: fit-content;
    max-width: 100%;
    margin-block: 8px;
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-light);
    border-radius: 10px;
    padding: 9px 14px;
    word-break: normal;
    overflow-wrap: anywhere;
    &:hover {
      border-color: var(--el-color-primary);
      color: var(--el-color-primary);
    }
  }
}

.ai-chat--wallpaper {
  .welcome-paper,
  .chat-intro h2 {
    padding: 12px 14px;
    border-radius: 12px;
    background: var(--el-bg-color);
  }
}
</style>
