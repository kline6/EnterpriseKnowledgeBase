<template>
  <div
    class="chat-pc"
    :class="classObj"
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
    }"
  >
    <div class="flex h-full w-full">
      <div class="chat-pc__left" id="chat-history-sidebar">
        <HistoryPanel
          :application-detail="applicationDetail"
          :chat-log-data="chatLogData"
          :left-loading="left_loading"
          :currentChatId="currentChatId"
          @new-chat="newChat"
          @clickLog="clickListHandle"
          @delete-log="deleteLog"
          @clear-chat="clearChat"
          @refreshFieldTitle="refreshFieldTitle"
          @clickShare="clickShareHandle"
          :isPcCollapse="isPcCollapse"
          @expand="isPcCollapse = false"
          :chat-loading="AiChatRef?.loading"
        >
          <div class="user-info p-16 cursor">
            <el-avatar
              :size="32"
              v-if="
                !chatUser.chat_profile?.authentication ||
                chatUser.chat_profile.authentication_type === 'password'
              "
            >
              <img src="@/assets/user-icon.svg" style="width: 54%" alt="" />
            </el-avatar>
            <el-dropdown v-else trigger="click" type="primary" class="w-full">
              <div class="flex align-center">
                <el-avatar :size="32">
                  <img src="@/assets/user-icon.svg" style="width: 54%" alt="" />
                </el-avatar>
                <span v-show="!isPcCollapse" class="ml-8 color-text-primary">{{
                  chatUser.chatUserProfile?.nick_name
                }}</span>
              </div>

              <template #dropdown>
                <el-dropdown-menu style="min-width: 260px">
                  <div class="flex align-center p-8">
                    <div class="mr-8 flex align-center">
                      <el-avatar :size="40">
                        <img src="@/assets/user-icon.svg" style="width: 54%" alt="" />
                      </el-avatar>
                    </div>
                    <div>
                      <h4 class="medium mb-4">{{ chatUser.chatUserProfile?.nick_name }}</h4>
                      <div class="color-secondary">
                        {{ `${t('common.username')}: ${chatUser.chatUserProfile?.username}` }}
                      </div>
                    </div>
                  </div>
                  <el-dropdown-item
                    v-if="chatUser.chatUserProfile?.source === 'LOCAL'"
                    class="border-t"
                    style="padding-top: 8px; padding-bottom: 8px"
                    @click="openResetPassword"
                  >
                    <AppIcon iconName="app-key" class="color-secondary"></AppIcon>
                    {{ $t('views.login.resetPassword') }}
                  </el-dropdown-item>
                  <el-dropdown-item
                    class="border-t"
                    style="padding-top: 8px; padding-bottom: 8px"
                    @click="logout"
                  >
                    <AppIcon iconName="app-export" class="color-secondary" />
                    {{ $t('layout.logout') }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
        </HistoryPanel>
      </div>
      <div
        class="chat-pc__right chat-background"
        :style="{
          backgroundImage: applicationDetail?.chat_background
            ? `url(${applicationDetail.chat_background})`
            : undefined,
          '--execution-detail-panel-width': rightPanelSize + 'px',
        }"
      >
        <div class="chat-pc__conversation">
          <header class="chat-pc__toolbar">
            <el-button
              text
              class="pc-collapse"
              aria-controls="chat-history-sidebar"
              :aria-expanded="!isPcCollapse"
              :aria-label="
                $t(isPcCollapse ? 'common.expand' : 'common.collapse') +
                ' · ' +
                $t('aiChat.history')
              "
              :title="$t(isPcCollapse ? 'common.expand' : 'common.collapse')"
              @click="isPcCollapse = !isPcCollapse"
            >
              <AppIcon iconName="app-mobile-open-history" />
            </el-button>
            <h4 class="ellipsis-1" :title="currentChatName">
              {{ currentChatName }}
            </h4>

            <span class="chat-actions flex align-center" v-if="currentRecordList.length">
              <AppIcon
                v-if="paginationConfig.total"
                iconName="app-chat-record"
                class="chat-count color-secondary mr-8"
                style="font-size: 16px"
              ></AppIcon>
              <span v-if="paginationConfig.total" class="chat-count lighter">
                {{ paginationConfig.total }} {{ $t('aiChat.question_count') }}
              </span>
              <el-tooltip
                effect="dark"
                :content="$t('aiChat.share')"
                placement="top"
                v-if="!showSelection && applicationDetail.show_share"
              >
                <el-button
                  text
                  class="ml-12"
                  :aria-label="$t('aiChat.share')"
                  @click="clickShareHandle"
                  :disabled="AiChatRef?.loading"
                >
                  <AppIcon iconName="app-share"></AppIcon>
                </el-button>
              </el-tooltip>
              <el-dropdown class="ml-8" v-if="!showSelection">
                <el-button text :aria-label="$t('aiChat.exportRecords')">
                  <AppIcon iconName="app-export" :title="$t('aiChat.exportRecords')"></AppIcon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item @click="exportMarkdown"
                      >{{ $t('common.export') }} Markdown</el-dropdown-item
                    >
                    <el-dropdown-item @click="exportHTML"
                      >{{ $t('common.export') }} HTML</el-dropdown-item
                    >
                    <el-dropdown-item @click="openPDFExport"
                      >{{ $t('common.export') }} PDF</el-dropdown-item
                    >
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </span>
          </header>
          <div class="right-height chat-width">
            <AiChat
              ref="AiChatRef"
              v-model:applicationDetails="applicationDetail"
              :available="applicationAvailable"
              type="ai-chat"
              :appId="applicationDetail?.id"
              :record="currentRecordList"
              :chatId="currentChatId"
              executionIsRightPanel
              @refresh="refresh"
              @openChat="refresh"
              @scroll="handleScroll"
              @open-execution-detail="openExecutionDetail"
              @openParagraph="openKnowledgeSource"
              @openParagraphDocument="openParagraphDocument"
              v-model:selection="showSelection"
            >
            </AiChat>
          </div>
        </div>
        <div
          class="execution-detail-panel"
          :class="{ 'is-open': rightPanelSize > 0 }"
          v-if="rightPanelSize > 0"
        >
          <div class="p-16 flex-between border-b">
            <h4 class="medium ellipsis" style="max-width: 300px" :title="rightPanelTitle">
              {{ rightPanelTitle }}
            </h4>

            <div class="flex align-center">
              <span v-if="rightPanelType === 'paragraphDocument'" class="mr-4">
                <a
                  :href="
                    getFileUrl(rightPanelDetail?.meta?.source_file_id) ||
                    rightPanelDetail?.meta?.source_url
                  "
                  target="_blank"
                  class="ellipsis-1"
                  :title="rightPanelDetail?.document_name?.trim()"
                >
                  <el-button text>
                    <AppIcon iconName="app-pdf-export" class="cursor"></AppIcon>
                  </el-button>
                </a>
              </span>
              <!-- <span v-if="rightPanelType === 'paragraphDocument'">
                <el-button text> <app-icon iconName="app-export" size="20" /></el-button>
              </span> -->
              <span>
                <el-button text :aria-label="$t('common.close')" @click="closeExecutionDetail">
                  <el-icon size="20"><Close /></el-icon
                ></el-button>
              </span>
            </div>
          </div>

          <div class="execution-detail-content mb-8" v-loading="rightPanelLoading">
            <el-scrollbar>
              <ParagraphSourceContent
                v-if="rightPanelType === 'knowledgeSource'"
                :detail="rightPanelDetail"
              />
              <ExecutionDetailContent
                v-if="rightPanelType === 'executionDetail'"
                :detail="executionDetail"
                :appType="applicationDetail?.type"
              />
              <ParagraphDocumentContent
                :detail="rightPanelDetail"
                v-if="rightPanelType === 'paragraphDocument'"
              />
            </el-scrollbar>
          </div>
        </div>
      </div>
    </div>

    <ResetPassword
      ref="resetPasswordRef"
      emitConfirm
      @confirm="handleResetPassword"
    ></ResetPassword>
    <PdfExport ref="pdfExportRef"></PdfExport>
  </div>
</template>

<script setup lang="ts">
import AiChat from '@/components/ai-chat/index.vue'
import { computed, nextTick, onMounted, provide, ref } from 'vue'
import { marked } from 'marked'
import { saveAs } from 'file-saver'
import sanitizeHtml from 'sanitize-html'
import chatAPI from '@/api/chat/chat'
import useStore from '@/stores'
import useResize from '@/layout/hooks/useResize'
import { hexToRgba } from '@/utils/theme'
import { useRoute, useRouter } from 'vue-router'
import ResetPassword from '@/layout/layout-header/avatar/ResetPassword.vue'
import { t } from '@/locales'
import type { ResetCurrentUserPasswordRequest } from '@/api/type/user'
import ExecutionDetailContent from '@/components/ai-chat/component/knowledge-source-component/ExecutionDetailContent.vue'
import ParagraphSourceContent from '@/components/ai-chat/component/knowledge-source-component/ParagraphSourceContent.vue'
import ParagraphDocumentContent from '@/components/ai-chat/component/knowledge-source-component/ParagraphDocumentContent.vue'
import HistoryPanel from '@/views/chat/component/HistoryPanel.vue'
import { ChatManagement } from '@/api/type/application'
import { cloneDeep } from 'lodash'
import { getFileUrl } from '@/utils/common'
import PdfExport from '@/components/pdf-export/index.vue'
import JSEncrypt from 'jsencrypt'

useResize()

provide('scrollData', loadInfiniteScroll)
provide('chatLogPagination', () => chatLogPagination)
const pdfExportRef = ref<InstanceType<typeof PdfExport>>()
const { chatUser } = useStore()
const router = useRouter()
const openPDFExport = () => {
  pdfExportRef.value?.open(document.getElementById('chatListId'))
}
const route = useRoute()
const isPcCollapse = ref(window.matchMedia?.('(max-width: 1024px)').matches ?? false)

const logout = () => {
  chatUser.logout().then(() => {
    router.push({
      name: 'login',
      query: route.query,
    })
  })
}
const showSelection = ref(false)
const clickShareHandle = () => {
  showSelection.value = true
}

const resetPasswordRef = ref<InstanceType<typeof ResetPassword>>()
const openResetPassword = () => {
  resetPasswordRef.value?.open()
}

const handleResetPassword = (param: ResetCurrentUserPasswordRequest) => {
  const JSEncryptCtor = (JSEncrypt as any)?.default ? (JSEncrypt as any).default : JSEncrypt
  const js = new (JSEncryptCtor as any)()
  js.setPublicKey(chatUser?.chat_profile?.rsaKey)
  const jsonData = JSON.stringify(param)
  const encryptedBase64 = js.encrypt(jsonData)
  chatAPI.resetCurrentPassword({ encryptedData: encryptedBase64 }).then(() => {
    router.push({ name: 'login' })
  })
}

const classObj = computed(() => {
  return {
    hideLeft: isPcCollapse.value,
    openLeft: !isPcCollapse.value,
  }
})

const newObj = {
  id: 'new',
  abstract: t('aiChat.createChat'),
}
const props = defineProps<{
  application_profile: any
  applicationAvailable: boolean
}>()
const AiChatRef = ref()
const loading = ref(false)
const left_loading = ref(false)

const applicationDetail = computed({
  get: () => {
    return props.application_profile
  },
  set: (v) => {},
})

const chatLogData = ref<any[]>([])

const paginationConfig = ref({
  current_page: 1,
  page_size: 20,
  total: 0,
})

const currentRecordList = ref<any>([])
const currentChatId = ref('new') // 当前历史记录Id 默认为'new'
const currentChatName = ref(t('aiChat.createChat'))

function refreshFieldTitle(chatId: string, abstract: string) {
  const find = chatLogData.value.find((item: any) => item.id == chatId)
  if (find) {
    find.abstract = abstract
    if (currentChatId.value === chatId) currentChatName.value = abstract
  }
}

function deleteLog(row: any) {
  chatAPI.deleteChat(row.id).then(() => {
    if (currentChatId.value === row.id) {
      currentChatId.value = 'new'
      currentChatName.value = t('aiChat.createChat')
      paginationConfig.value.current_page = 1
      paginationConfig.value.total = 0
      currentRecordList.value = []
    }
    chatLogData.value = chatLogData.value.filter((item) => item.id !== row.id)
    chatLogPagination.value.total = Math.max(0, chatLogPagination.value.total - 1)
  })
}

function clearChat() {
  chatAPI.clearChat(left_loading).then(() => {
    currentChatId.value = 'new'
    currentChatName.value = t('aiChat.createChat')
    paginationConfig.value.current_page = 1
    paginationConfig.value.total = 0
    currentRecordList.value = []
    chatLogPagination.value.current_page = 1
    chatLogData.value = []
    getChatLog()
  })
}

function handleScroll(event: any) {
  if (
    currentChatId.value !== 'new' &&
    event.scrollTop === 0 &&
    paginationConfig.value.total > currentRecordList.value.length
  ) {
    const history_height = event.dialogScrollbar.offsetHeight
    paginationConfig.value.current_page += 1
    getChatRecord().then(() => {
      event.scrollDiv.setScrollTop(event.dialogScrollbar.offsetHeight - history_height)
    })
  }
}

function newChat() {
  showSelection.value = false
  if (!chatLogData.value.some((v) => v.id === 'new')) {
    paginationConfig.value.current_page = 1
    paginationConfig.value.total = 0
    currentRecordList.value = []
    chatLogData.value.unshift(newObj)
  } else {
    paginationConfig.value.current_page = 1
    paginationConfig.value.total = 0
    currentRecordList.value = []
  }
  closeExecutionDetail()
  currentChatId.value = 'new'
  currentChatName.value = t('aiChat.createChat')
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
      if (refresh) {
        const selected = chatLogData.value.find((row) => row.id === currentChatId.value)
        if (selected) currentChatName.value = selected.abstract
      } else {
        paginationConfig.value.current_page = 1
        paginationConfig.value.total = 0
        currentRecordList.value = []
        currentChatId.value = 'new'
        currentChatName.value = t('aiChat.createChat')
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
      paginationConfig.value.current_page,
      paginationConfig.value.page_size,
      loading,
    )
    .then((res: any) => {
      paginationConfig.value.total = res.data.total
      const list = res.data.records
      list.map((v: any) => {
        v['write_ed'] = true
        v['record_id'] = v.id
      })
      currentRecordList.value = [...list, ...currentRecordList.value].sort((a, b) =>
        a.create_time.localeCompare(b.create_time),
      )
      if (paginationConfig.value.current_page === 1) {
        attachActiveStreams()
        nextTick(() => {
          // 将滚动条滚动到最下面
          AiChatRef.value.setScrollBottom()
        })
      }
    })
}

const clickListHandle = (item: any) => {
  if (item.id !== currentChatId.value) {
    showSelection.value = false
    paginationConfig.value.current_page = 1
    paginationConfig.value.total = 0
    currentRecordList.value = []
    currentChatId.value = item.id
    currentChatName.value = item.abstract
    closeExecutionDetail()
    if (currentChatId.value !== 'new') {
      getChatRecord()

      // 切换对话后，取消暂停的浏览器播放
      if (window.speechSynthesis?.paused && window.speechSynthesis.speaking) {
        window.speechSynthesis.resume()
        nextTick(() => {
          window.speechSynthesis.cancel()
        })
      }
    }
  }
}

function refresh(id: string) {
  currentChatId.value = id
  chatLogPagination.value.current_page = 1
  chatLogData.value = []
  getChatLog(true)
}

async function exportMarkdown(): Promise<void> {
  const suggestedName: string = `${currentChatId.value}.md`
  const markdownContent: string = currentRecordList.value
    .map((record: any) => {
      let answerText = ''
      if (Array.isArray(record.answer_text_list)) {
        answerText = record.answer_text_list
          .flat()
          .map((item: any) => item?.content || '')
          .join('\n\n')
      } else {
        answerText = record.answer_text || ''
      }
      return `# ${record.problem_text}\n\n${answerText}\n\n`
    })
    .join('\n')

  const blob: Blob = new Blob([markdownContent], { type: 'text/markdown;charset=utf-8' })
  saveAs(blob, suggestedName)
}

async function exportHTML(): Promise<void> {
  const suggestedName: string = `${currentChatId.value}.html`
  const markdownContent: string = currentRecordList.value
    .map((record: any) => {
      let answerText = ''
      if (Array.isArray(record.answer_text_list)) {
        answerText = record.answer_text_list
          .flat()
          .map((item: any) => item?.content || '')
          .join('\n\n')
      } else {
        answerText = record.answer_text || ''
      }
      return `# ${record.problem_text}\n\n${answerText}\n\n`
    })
    .join('\n')
  const rawHtmlContent = await marked(markdownContent)
  const htmlContent = sanitizeHtml(rawHtmlContent, {
    allowedTags: [
      'h1',
      'h2',
      'h3',
      'h4',
      'h5',
      'h6',
      'p',
      'br',
      'hr',
      'blockquote',
      'pre',
      'code',
      'em',
      'strong',
      'del',
      'ul',
      'ol',
      'li',
      'table',
      'thead',
      'tbody',
      'tr',
      'th',
      'td',
      'a',
      'img',
    ],
    allowedAttributes: {
      a: ['href', 'name', 'target', 'title'],
      img: ['src', 'alt', 'title'],
      code: ['class'],
      th: ['align'],
      td: ['align'],
    },
    allowedSchemes: ['http', 'https', 'mailto', 'tel'],
    allowedSchemesByTag: {
      img: ['http', 'https'],
    },
    allowProtocolRelative: false,
  })

  const blob: Blob = new Blob([htmlContent], { type: 'text/html;charset=utf-8' })
  saveAs(blob, suggestedName)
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

const rightPanelSize = ref(0)
const rightPanelTitle = ref('')
const rightPanelType = ref('')
const rightPanelLoading = ref(false)
const executionDetail = ref<any[]>([])
const rightPanelDetail = ref<any>()

async function openExecutionDetail(row: any) {
  rightPanelSize.value = 400
  rightPanelTitle.value = t('aiChat.executionDetails.title')
  rightPanelType.value = 'executionDetail'
  if (row.execution_details) {
    executionDetail.value = cloneDeep(row.execution_details)
  } else {
    const res = await chatAPI.getChatRecord(row.chat_id, row.record_id, rightPanelLoading)
    executionDetail.value = cloneDeep(res.data.execution_details)
  }
}

async function openKnowledgeSource(row: any) {
  rightPanelTitle.value = t('aiChat.KnowledgeSource.title')
  rightPanelType.value = 'knowledgeSource'
  rightPanelDetail.value = row
  rightPanelSize.value = 400
}

function openParagraphDocument(detail: any, row: any) {
  rightPanelTitle.value = row.document_name
  rightPanelType.value = 'paragraphDocument'
  rightPanelSize.value = 400
  rightPanelDetail.value = row
}

function closeExecutionDetail() {
  rightPanelSize.value = 0
}
</script>
<style lang="scss" scoped>
.chat-pc {
  --kline-chat-width: 800px;
  --kline-history-width: 280px;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
  background: var(--el-bg-color);
  color: var(--el-text-color-primary);

  &__left {
    position: relative;
    z-index: 11;
    flex-shrink: 0;
  }
  &__right {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    position: relative;
    box-sizing: border-box;
    display: flex;
    background-color: var(--el-bg-color);
  }
  &__conversation {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }
  &__toolbar {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-shrink: 0;
    min-height: 60px;
    padding: 0 24px 0 16px;
    border-bottom: 1px solid var(--el-border-color-lighter);
    box-sizing: border-box;
    background: var(--app-header-bg-color, var(--el-bg-color));
    h4 {
      min-width: 0;
      flex: 1;
      font-size: 15px;
      font-weight: 550;
      line-height: 1.5;
    }
    .chat-actions {
      flex-shrink: 0;
      color: var(--app-text-color-secondary);
      font-size: 13px;
    }
    :deep(.el-button) {
      min-width: 36px;
      min-height: 36px;
      border-radius: 8px;
      padding-inline: 8px;
      &:focus-visible {
        outline: 2px solid var(--el-color-primary) !important;
      }
    }
    .pc-collapse {
      font-size: 18px;
      color: var(--el-text-color-regular);
    }
  }
  .right-height {
    min-height: 0;
    min-width: 0;
    flex: 1;
    width: 100%;
    max-width: none;
  }
  .execution-detail-panel {
    width: var(--execution-detail-panel-width);
    transition: width 0.18s;
    background: var(--el-bg-color);
    height: 100%;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    &.is-open {
      border-left: 1px solid var(--el-border-color-lighter);
    }
    .execution-detail-content {
      flex: 1;
      min-height: 0;
      overflow: hidden;
    }
    :deep(.execution-details) {
      padding: 16px;
      overflow-wrap: anywhere;
    }
  }
  @media (max-width: 1200px) {
    .execution-detail-panel {
      position: absolute;
      right: 0;
      top: 0;
      z-index: 15;
      max-width: 100%;
    }
  }
  @media (max-width: 860px) {
    &__toolbar {
      padding: 0 10px;
      gap: 6px;
      min-height: 56px;
    }
    .chat-count {
      display: none;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .execution-detail-panel {
      transition: none;
    }
  }
}
</style>
