<template>
  <div class="chat-share">
    <div class="chat-share__frame">
      <header class="chat-share__header">
        <LogoIcon height="30px" /><strong>Kline</strong>
        <h4 class="ellipsis-1" :title="currentChatName">{{ currentChatName }}</h4>
      </header>
      <div class="chat-share__main">
        <AiChat ref="AiChatRef" :record="currentRecordList" type="share"> </AiChat>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import AiChat from '@/components/ai-chat/index.vue'
import { ref, onBeforeMount } from 'vue'
import { useRoute } from 'vue-router'
import { t } from '@/locales'
import chatAPI from '@/api/chat/chat'

const route = useRoute()
const {
  params: { link },
} = route as any

const currentChatName = ref(t('aiChat.createChat'))
const currentRecordList = ref<any>([])

function getShareChat() {
  chatAPI.getShareLink(link).then((res) => {
    if (res.data) {
      currentChatName.value = res.data.abstract
      currentRecordList.value = res.data.chat_record_list
    }
  })
}
onBeforeMount(() => {
  getShareChat()
})
</script>
<style lang="scss" scoped>
.chat-share {
  --kline-chat-width: 800px;
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);
  &__frame {
    height: 100vh;
    height: 100dvh;
    display: flex;
    flex-direction: column;
  }
  &__header {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: 60px;
    padding: 0 clamp(12px, 2vw, 24px);
    border-bottom: 1px solid var(--el-border-color-lighter);
    strong {
      font-size: 16px;
    }
    h4 {
      flex: 1;
      min-width: 0;
      margin-left: 12px;
      font-size: 15px;
      font-weight: 500;
    }
  }
  &__main {
    flex: 1;
    min-height: 0;
  }
}
</style>
