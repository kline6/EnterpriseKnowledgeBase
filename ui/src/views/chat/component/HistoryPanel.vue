<template>
  <aside
    class="history-component"
    :class="{ 'is-compact': isPcCollapse }"
    :aria-label="$t('aiChat.history')"
  >
    <div class="history-brand" :style="brandStyle">
      <el-avatar
        v-if="isAppIcon(applicationDetail?.icon)"
        shape="square"
        :size="32"
        :src="applicationDetail.icon"
      />
      <LogoIcon v-else height="34px" />
      <div class="history-brand__text" v-show="!isPcCollapse">
        <strong>Kline</strong>
        <span
          v-if="applicationDetail?.name && applicationDetail.name.toLowerCase() !== 'kline'"
          :title="applicationDetail.name"
          >{{ applicationDetail.name }}</span
        >
      </div>
      <slot name="dismiss" />
    </div>
    <div class="history-controls">
      <button
        type="button"
        class="history-new"
        :aria-label="$t('aiChat.createChat')"
        :title="$t('aiChat.createChat')"
        @click="newChat"
      >
        <AppIcon iconName="app-create-chat" />
        <span v-show="!isPcCollapse">{{ $t('aiChat.createChat') }}</span>
      </button>
      <button
        v-if="showHistory && isPcCollapse"
        class="history-expand"
        type="button"
        :title="$t('aiChat.history')"
        :aria-label="$t('aiChat.history')"
        @click="emit('expand')"
      >
        <AppIcon iconName="app-history-outlined" />
      </button>
      <template v-if="showHistory && !isPcCollapse">
        <label class="history-search">
          <el-icon aria-hidden="true"><Search /></el-icon>
          <input
            v-model="query"
            type="search"
            :placeholder="$t('common.search')"
            :aria-label="$t('aiChat.history') + ' · ' + $t('common.search')"
            @keydown.esc="clearSearch"
          />
        </label>
        <div class="history-heading">
          <span>{{ $t('aiChat.history') }}</span>
          <button
            type="button"
            :title="$t('aiChat.clearChat')"
            :aria-label="$t('aiChat.clearChat')"
            :disabled="!savedCount || leftLoading"
            @click.stop="clearChat"
          >
            <AppIcon iconName="app-delete" />
          </button>
        </div>
      </template>
    </div>
    <div v-if="showHistory && !isPcCollapse" class="history-scroll">
      <el-scrollbar :distance="48" @end-reached="onListEnd">
        <div class="history-list" v-loading="leftLoading">
          <div
            class="history-row"
            v-for="row in visibleRows"
            :key="row.id"
            :class="{ 'is-current': row.id === currentChatId }"
          >
            <button
              type="button"
              class="history-link"
              :aria-current="row.id === currentChatId ? 'page' : undefined"
              :title="row.abstract"
              @click="handleClickList(row)"
            >
              <span>{{ row.abstract }}</span>
            </button>
            <el-dropdown v-if="row.id !== 'new'" trigger="click">
              <button
                type="button"
                class="history-row__actions"
                :aria-label="$t('common.operation') + ': ' + row.abstract"
              >
                <AppIcon iconName="app-more" />
              </button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-if="applicationDetail?.show_share"
                    :disabled="currentChatId !== row.id || chatLoading || chat_loading"
                    @click.stop="shareHandle"
                  >
                    <AppIcon iconName="app-share" class="color-secondary" />{{ $t('aiChat.share') }}
                  </el-dropdown-item>
                  <el-dropdown-item @click.stop="editLogTitle(row)">
                    <AppIcon iconName="app-edit" class="color-secondary" />{{ $t('common.edit') }}
                  </el-dropdown-item>
                  <el-dropdown-item @click.stop="deleteChatLog(row)">
                    <AppIcon iconName="app-delete" class="color-secondary" />{{
                      $t('common.delete')
                    }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
          <p v-if="!visibleRows.length && !leftLoading" class="history-empty">
            {{ filter ? $t('common.noData') : $t('aiChat.noHistory') }}
          </p>
          <button
            type="button"
            class="history-more"
            v-if="canLoad"
            :disabled="leftLoading"
            @click="nextPage"
          >
            {{ $t('common.pages.next') }} · {{ savedCount }} / {{ _chatLogPagination.total }}
          </button>
        </div>
      </el-scrollbar>
    </div>
    <div class="history-account"><slot /></div>
    <EditTitleDialog ref="EditTitleDialogRef" @refresh="refreshFieldTitle" />
  </aside>
</template>
<script setup lang="ts">
import { ref, computed, inject } from 'vue'
import { Search } from '@element-plus/icons-vue'
import { isAppIcon } from '@/utils/common'
import { t } from '@/locales'
import { MsgConfirm } from '@/utils/message'
import EditTitleDialog from './EditTitleDialog.vue'

const scrollData = inject('scrollData') as any
// 子组件
const chatLogPagination = inject('chatLogPagination') as any
const _chatLogPagination = chatLogPagination()

const props = defineProps<{
  applicationDetail: any
  chatLogData: any[]
  leftLoading?: boolean
  currentChatId: string
  isPcCollapse?: boolean
  chat_loading?: boolean
  chatLoading?: boolean
}>()
const emit = defineEmits([
  'newChat',
  'clickLog',
  'deleteLog',
  'refreshFieldTitle',
  'clearChat',
  'clickShare',
  'expand',
])

const showHistory = computed(() => props.applicationDetail?.show_history ?? true)
const brandStyle = computed(() => {
  const theme = props.applicationDetail?.custom_theme
  return theme?.header_font_color
    ? { color: theme.header_font_color, backgroundColor: theme.theme_color }
    : {}
})
const EditTitleDialogRef = ref()
const query = ref('')
const filter = computed(() => query.value.trim().toLocaleLowerCase())
const savedCount = computed(() => props.chatLogData.filter((row) => row.id !== 'new').length)
const visibleRows = computed(() =>
  filter.value
    ? props.chatLogData.filter((row) => row.abstract?.toLocaleLowerCase().includes(filter.value))
    : props.chatLogData,
)

const canLoad = computed(() => savedCount.value < _chatLogPagination.value.total)

function clearSearch(event: KeyboardEvent) {
  if (!query.value) return
  event.stopPropagation()
  query.value = ''
}
function onListEnd(direction: string) {
  if (direction === 'bottom' && !filter.value) nextPage()
}
function nextPage() {
  if (props.leftLoading || !canLoad.value) return
  _chatLogPagination.value.current_page += 1
  scrollData()
}

const shareHandle = () => {
  emit('clickShare')
}
const newChat = () => {
  query.value = ''
  emit('newChat')
}

const handleClickList = (item: any) => {
  emit('clickLog', item)
}

const deleteChatLog = (row: any) => {
  MsgConfirm(t('aiChat.deleteChat.title'), t('aiChat.deleteChat.message'), {
    confirmButtonText: t('common.confirm'),
    confirmButtonClass: 'danger',
  })
    .then(() => {
      emit('deleteLog', row)
    })
    .catch(() => {})
}

const clearChat = () => {
  MsgConfirm(t('aiChat.clearChatConfirm.title'), t('aiChat.clearChatConfirm.message'), {
    confirmButtonText: t('common.confirm'),
    confirmButtonClass: 'danger',
  })
    .then(() => {
      query.value = ''
      emit('clearChat')
    })
    .catch(() => {})
}

function editLogTitle(row: any) {
  EditTitleDialogRef.value.open(row, props.applicationDetail.id)
}

function refreshFieldTitle(chatId: string, abstract: string) {
  emit('refreshFieldTitle', chatId, abstract)
}
</script>
<style lang="scss" scoped>
:global(.el-drawer__body.chat-history-body) {
  padding: 0 !important;
  overflow: hidden;
}
.history-component {
  width: var(--kline-history-width, 100%);
  max-width: 100%;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--el-fill-color-lighter, #f5f7fa);
  padding-top: env(safe-area-inset-top);
  color: var(--el-text-color-primary);
  border-right: 1px solid var(--el-border-color-lighter);
  box-sizing: border-box;

  &,
  * {
    box-sizing: border-box;
  }
  button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 8px;
    background: transparent;
    border: 0;
    cursor: pointer;
    color: inherit;
    font: inherit;
    padding: 0;
    &:disabled {
      opacity: 0.45;
      cursor: default;
    }
    &:focus-visible {
      outline: 2px solid var(--el-color-primary) !important;
      outline-offset: -2px;
    }
  }
  &.is-compact {
    width: 64px;
    .history-controls {
      padding: 12px;
    }
    .history-brand {
      padding: 0;
      justify-content: center;
    }
    .history-new,
    .history-expand {
      height: 40px;
    }
    .history-expand {
      width: 100%;
      margin-top: 8px;
      font-size: 18px;
    }
    .history-expand:hover {
      background: var(--el-fill-color);
    }
  }
}
.history-brand {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 10px;
  height: 60px;
  padding: 0 18px;
  &__text {
    flex: 1;
    min-width: 0;
    line-height: 1.35;
    strong {
      font-size: 17px;
      letter-spacing: -0.45px;
    }
    span {
      display: block;
      font-size: 12px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }
}
.history-controls {
  padding: 14px 14px 0;
}
.history-component .history-new {
  background: var(--el-color-primary);
  color: var(--el-color-white, white);
  font-weight: 600;
  font-size: 14px;
  width: 100%;
  height: 40px;
  gap: 8px;
  &:hover {
    filter: brightness(0.95);
  }
  &:focus-visible {
    outline-color: currentColor !important;
    outline-offset: -4px;
  }
  :deep(.app-icon) {
    font-size: 18px;
  }
}
.history-search {
  margin-top: 12px;
  background-color: var(--el-bg-color);
  display: flex;
  align-items: center;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  padding: 0 12px;
  height: 38px;
  gap: 8px;
  color: var(--el-text-color-secondary);
  &:focus-within {
    border-color: var(--el-color-primary);
    box-shadow: 0 0 0 2px var(--el-color-primary-light-9);
  }
  input {
    color: var(--el-text-color-primary);
    background: transparent;
    border: 0;
    font: inherit;
    width: 100%;
    min-width: 0;
    outline: none;
  }
}
.history-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-left: 10px;
  margin: 18px 0 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-color-secondary);
  button {
    height: 32px;
    width: 32px;
    font-size: 16px;
  }
  button:not(:disabled):hover {
    color: var(--el-color-danger);
    background: var(--el-fill-color);
  }
}
.history-scroll {
  min-height: 0;
  flex: 1;
}
.history-list {
  padding: 0 14px;
  min-height: 52px;
}
.history-row {
  display: flex;
  align-items: center;
  font-size: 14px;
  padding-right: 4px;
  border-radius: 8px;
  margin-bottom: 2px;
  &:hover,
  &:focus-within {
    background: var(--el-fill-color);
  }
  &.is-current {
    background: var(--el-color-primary-light-9);
    color: var(--el-color-primary);
    color: color-mix(in srgb, var(--el-color-primary) 82%, var(--el-text-color-primary));
    font-weight: 500;
  }
  .history-link {
    flex: 1;
    min-width: 0;
    justify-content: flex-start;
    padding: 0 10px;
    height: 40px;
    span {
      overflow: hidden;
      white-space: nowrap;
      text-overflow: ellipsis;
    }
  }
  .history-row__actions {
    width: 32px;
    height: 32px;
    color: var(--el-text-color-regular);
  }
  .history-row__actions:hover {
    background: var(--el-bg-color);
  }
  @media (hover: hover) and (pointer: fine) {
    &:not(:hover, :focus-within, .is-current) .history-row__actions {
      opacity: 0;
    }
  }
  @media (pointer: coarse) {
    .history-link {
      min-height: 44px;
    }
    .history-row__actions {
      width: 40px;
      height: 40px;
    }
  }
}
.history-empty {
  color: var(--el-text-color-secondary);
  text-align: center;
  margin: 18px 0;
}
.history-component .history-more {
  width: 100%;
  min-height: 36px;
  color: var(--el-color-primary);
}
.history-account {
  :deep(:focus-visible) {
    outline: 2px solid var(--el-color-primary) !important;
    outline-offset: -3px;
  }
  margin-top: auto;
  border-top: 1px solid var(--el-border-color-lighter);
  padding-bottom: env(safe-area-inset-bottom);
  :deep(.user-info) {
    min-width: 0;
    overflow: hidden;
  }
  :deep(.el-avatar) {
    flex-shrink: 0;
  }
  :deep(.el-dropdown > .flex) {
    max-width: 100%;
  }
  :deep(.color-text-primary) {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
</style>
