<template>
  <div
    class="chat-embed chat-background"
    v-loading="loading"
    :style="{
      '--el-color-primary': applicationDetail?.custom_theme?.theme_color || '#2563EB',
      '--el-color-primary-light-9': hexToRgba(
        applicationDetail?.custom_theme?.theme_color || '#2563EB',
        0.1,
      ),
      '--el-color-primary-light-6': hexToRgba(
        applicationDetail?.custom_theme?.theme_color || '#2563EB',
        0.4,
      ),
      '--el-color-primary-light-06': hexToRgba(
        applicationDetail?.custom_theme?.theme_color || '#2563EB',
        0.04,
      ),
      backgroundImage: applicationDetail?.chat_background
        ? `url(${applicationDetail.chat_background})`
        : undefined,
    }"
  >
    <CompactChatHeader
      embedded
      :application-detail="applicationDetail"
      :current-chat-id="currentChatId"
      :selection="showSelection"
      :open="show"
      :loading="AiChatRef?.loading"
      @history="show = true"
      @new-chat="newChat"
      @share="clickShareHandle"
    />
    <div class="chat-embed__main">
      <AiChat
        ref="AiChatRef"
        v-model:applicationDetails="applicationDetail"
        :available="applicationAvailable"
        :appId="applicationDetail?.id"
        :record="currentRecordList"
        :chatId="currentChatId"
        type="ai-chat"
        @refresh="refresh"
        @openChat="refresh"
        @scroll="handleScroll"
        class="AiChat-embed"
        v-model:selection="showSelection"
      >
      </AiChat>
    </div>

    <ChatHistoryDrawer
      v-model:show="show"
      :application-detail="applicationDetail"
      :chat-log-data="chatLogData"
      :left-loading="left_loading"
      :chat-loading="AiChatRef?.loading"
      :currentChatId="currentChatId"
      @new-chat="newChat"
      @clickLog="clickListHandle"
      @delete-log="deleteLog"
      @refreshFieldTitle="refreshFieldTitle"
      @clear-chat="clearChat"
      @clickShare="clickShareHandle"
    />
  </div>
</template>
<script setup lang="ts">
import AiChat from '@/components/ai-chat/index.vue'
import { ref, onMounted, reactive, nextTick, computed, provide } from 'vue'
import CompactChatHeader from '../component/CompactChatHeader.vue'
import { hexToRgba } from '@/utils/theme'
import { t } from '@/locales'
import ChatHistoryDrawer from './component/ChatHistoryDrawer.vue'
import chatAPI from '@/api/chat/chat'
import { ChatManagement } from '@/api/type/application'

provide('scrollData', loadInfiniteScroll)
provide('chatLogPagination', () => chatLogPagination)

const AiChatRef = ref()
const loading = ref(false)
const left_loading = ref(false)
const chatLogData = ref<any[]>([])
const show = ref(false)
const props = defineProps<{
  application_profile: any
  applicationAvailable: boolean
}>()
const applicationDetail = computed({
  get: () => {
    return props.application_profile
  },
  set: (v) => {},
})
const paginationConfig = reactive({
  current_page: 1,
  page_size: 20,
  total: 0,
})

const currentRecordList = ref<any>([])
const currentChatId = ref('new') // 当前历史记录Id 默认为'new'

const showSelection = ref(false)
const clickShareHandle = () => {
  showSelection.value = true
  show.value = false
}

function clearChat() {
  chatAPI.clearChat(left_loading).then(() => {
    currentChatId.value = 'new'
    paginationConfig.current_page = 1
    paginationConfig.total = 0
    currentRecordList.value = []
    chatLogPagination.value.current_page = 1
    chatLogData.value = []
    getChatLog()
  })
}

function deleteLog(row: any) {
  chatAPI.deleteChat(row.id).then(() => {
    if (currentChatId.value === row.id) {
      currentChatId.value = 'new'
      paginationConfig.current_page = 1
      paginationConfig.total = 0
      currentRecordList.value = []
    }
    chatLogData.value = chatLogData.value.filter((item) => item.id !== row.id)
    chatLogPagination.value.total = Math.max(0, chatLogPagination.value.total - 1)
  })
}

function handleScroll(event: any) {
  if (
    currentChatId.value !== 'new' &&
    event.scrollTop === 0 &&
    paginationConfig.total > currentRecordList.value.length
  ) {
    const history_height = event.dialogScrollbar.offsetHeight
    paginationConfig.current_page += 1
    getChatRecord().then(() => {
      event.scrollDiv.setScrollTop(event.dialogScrollbar.offsetHeight - history_height)
    })
  }
}

const newObj = {
  id: 'new',
  abstract: t('aiChat.createChat'),
}

function newChat() {
  showSelection.value = false
  paginationConfig.total = 0
  paginationConfig.current_page = 1
  currentRecordList.value = []
  if (!chatLogData.value.some((v) => v.id === 'new')) {
    chatLogData.value.unshift(newObj)
  }
  currentChatId.value = 'new'
  show.value = false
}

const chatLogPagination = ref({
  total: 0,
  page_size: 20,
  current_page: 1,
})
function getChatLog(refresh?: boolean) {
  chatAPI
    .pageChat(chatLogPagination.value.current_page, chatLogPagination.value.page_size, left_loading)
    .then((res: any) => {
      chatLogPagination.value.total = res.data.total
      chatLogData.value = [...chatLogData.value, ...res.data.records]
      if (!refresh) {
        paginationConfig.current_page = 1
        paginationConfig.total = 0
        currentRecordList.value = []
        currentChatId.value = 'new'
      }
    })
}

function loadInfiniteScroll() {
  getChatLog(true)
}

/**
 * 切回会话时, 把内存中属于该会话、仍在后台流式输出的在途消息接回列表,
 * 这样切走时没被打断的流, 切回来能继续实时显示。
 * - 与 DB 记录 record_id 相同的, 用 live 对象覆盖(否则会显示落库前的空答案)
 * - DB 里还没有的(尚未落库), 追加到末尾
 */
function attachActiveStreams() {
  const activeChats = ChatManagement.getActiveByChatId(currentChatId.value)
  if (!activeChats.length) {
    return
  }
  const activeMap = new Map(activeChats.map((chat) => [chat.record_id, chat]))
  const existIds = new Set(currentRecordList.value.map((v: any) => v.record_id))
  const merged = currentRecordList.value.map((v: any) =>
    activeMap.has(v.record_id) ? activeMap.get(v.record_id) : v,
  )
  const appendList = activeChats.filter((chat) => !existIds.has(chat.record_id))
  currentRecordList.value = [...merged, ...appendList]
}

function getChatRecord() {
  return chatAPI
    .pageChatRecord(
      currentChatId.value,
      paginationConfig.current_page,
      paginationConfig.page_size,
      loading,
    )
    .then((res: any) => {
      paginationConfig.total = res.data.total
      const list = res.data.records
      list.map((v: any) => {
        v['write_ed'] = true
        v['record_id'] = v.id
      })
      currentRecordList.value = [...list, ...currentRecordList.value].sort((a, b) =>
        a.create_time.localeCompare(b.create_time),
      )
      if (paginationConfig.current_page === 1) {
        attachActiveStreams()
        nextTick(() => {
          // 将滚动条滚动到最下面
          AiChatRef.value.setScrollBottom()
        })
      }
    })
}

const clickListHandle = (item: any) => {
  show.value = false
  if (item.id !== currentChatId.value) {
    showSelection.value = false
    paginationConfig.current_page = 1
    currentRecordList.value = []
    currentChatId.value = item.id
    if (currentChatId.value !== 'new') {
      getChatRecord()
    }
  }
}

function refreshFieldTitle(chatId: string, abstract: string) {
  const find = chatLogData.value.find((item: any) => item.id == chatId)
  if (find) {
    find.abstract = abstract
  }
}

function refresh(id: string) {
  currentChatId.value = id
  chatLogPagination.value.current_page = 1
  chatLogData.value = []
  getChatLog(true)
}
/**
 *初始化历史对话记录
 */
const init = () => {
  getChatLog()
}

onMounted(() => {
  init()
})
</script>
<style lang="scss">
.chat-embed {
  --kline-chat-width: 800px;
  --app-header-height: calc(56px + env(safe-area-inset-top));
  background-color: var(--el-bg-color);
  height: 100vh;
  height: 100dvh;
  display: flex;
  flex-direction: column;
  overflow: hidden;

  &__main {
    min-height: 0;
    flex: 1;
    overflow: hidden;
  }
  &.chat-embed--popup {
    .chat-popover-button {
      right: 85px;
    }
  }
  .chat-popover-mask {
    background-color: var(--el-overlay-color-lighter);
    bottom: 0;
    height: 100%;
    left: 0;
    overflow: auto;
    position: fixed;
    right: 0;
    top: var(--app-header-height);
    z-index: 2008;
  }

  .AiChat-embed {
    .ai-chat__operate {
      padding-top: 12px;
    }
  }
}
</style>
