<template>
  <div>
    <el-drawer
      v-model="show"
      :with-header="false"
      class="chat-history-drawer"
      body-class="chat-history-body"
      direction="ltr"
      size="min(320px, 90vw)"
      :title="$t('aiChat.history')"
      style="--el-drawer-padding-primary: 0"
    >
      <HistoryPanel
        :application-detail="applicationDetail"
        :chat-log-data="chatLogData"
        :left-loading="leftLoading"
        :chat-loading="chatLoading"
        :currentChatId="currentChatId"
        @new-chat="newChat"
        @clickLog="handleClickList"
        @delete-log="deleteChatLog"
        @refreshFieldTitle="refreshFieldTitle"
        @clear-chat="clearChat"
        @clickShare="clickShareHandle"
      >
        <template #dismiss
          ><button
            type="button"
            class="history-close"
            :aria-label="$t('common.close')"
            @click="show = false"
          >
            <el-icon><Close /></el-icon></button
        ></template>
        <button
          type="button"
          class="flex align-center user-info p-16"
          :disabled="!hasUserCenter"
          :aria-label="$t('aiChat.mine')"
          @click="toUserCenter"
        >
          <el-avatar
            :size="32"
            :class="`${!chatUser.chat_profile?.authentication || chatUser.chat_profile.authentication_type === 'password' ? 'cursor-default' : ''}`"
          >
            <img src="@/assets/user-icon.svg" style="width: 54%" alt="" />
          </el-avatar>
          <span v-if="chatUser.chat_profile?.authentication" class="ml-8 color-text-primary">
            {{ chatUser.chatUserProfile?.nick_name }}
          </span>
        </button>
      </HistoryPanel>
    </el-drawer>

    <UserCenterDrawer v-model:show="userCenterDrawerShow" />
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { Close } from '@element-plus/icons-vue'
import useStore from '@/stores'
import UserCenterDrawer from './UserCenterDrawer.vue'
import HistoryPanel from '@/views/chat/component/HistoryPanel.vue'

const show = defineModel<boolean>('show')

const props = defineProps<{
  applicationDetail: any
  chatLogData: any[]
  leftLoading?: boolean
  currentChatId: string
  chatLoading?: boolean
}>()

const emit = defineEmits([
  'newChat',
  'clickLog',
  'deleteLog',
  'refreshFieldTitle',
  'clearChat',
  'clickShare',
])

const { chatUser } = useStore()

const clickShareHandle = () => {
  emit('clickShare')
}

const clearChat = () => {
  emit('clearChat')
}

const newChat = () => {
  emit('newChat')
}

const handleClickList = (item: any) => {
  emit('clickLog', item)
}

const deleteChatLog = (row: any) => {
  emit('deleteLog', row)
}
function refreshFieldTitle(chatId: string, abstract: string) {
  emit('refreshFieldTitle', chatId, abstract)
}

const userCenterDrawerShow = ref(false)
const hasUserCenter = computed(() =>
  Boolean(
    chatUser.chat_profile?.authentication &&
      chatUser.chat_profile.authentication_type !== 'password',
  ),
)
function toUserCenter() {
  if (!hasUserCenter.value) return
  userCenterDrawerShow.value = true
}
</script>

<style lang="scss" scoped>
.user-info {
  width: 100%;
  border: 0;
  text-align: left;
  background: transparent;
  color: inherit;
  font: inherit;
  &:not(:disabled) {
    cursor: pointer;
  }
}
.history-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 8px;
  flex: 0 0 40px;
  min-height: 40px;
  width: 40px;
  height: 40px;
  padding: 0;
  font-size: 18px;
  color: inherit;
  &:focus-visible {
    outline: 2px solid currentColor !important;
    outline-offset: -3px;
  }
}
</style>
