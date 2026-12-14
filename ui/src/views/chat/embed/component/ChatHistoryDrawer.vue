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
              <span class="ml-8 color-text-primary">{{ chatUser.chatUserProfile?.nick_name }}</span>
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
                      {{ `${$t('common.username')}: ${chatUser.chatUserProfile?.username}` }}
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
    </el-drawer>

    <ResetPassword
      ref="resetPasswordRef"
      emitConfirm
      @confirm="handleResetPassword"
    ></ResetPassword>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { Close } from '@element-plus/icons-vue'
import useStore from '@/stores'
import HistoryPanel from '@/views/chat/component/HistoryPanel.vue'
import ResetPassword from '@/layout/layout-header/avatar/ResetPassword.vue'
import type { ResetCurrentUserPasswordRequest } from '@/api/type/user'
import chatAPI from '@/api/chat/chat'
import { useRoute, useRouter } from 'vue-router'
import JSEncrypt from 'jsencrypt'

const router = useRouter()
const route = useRoute()
const show = defineModel<boolean>('show')

const props = defineProps<{
  applicationDetail: any
  chatLogData: any[]
  leftLoading: boolean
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

const logout = () => {
  chatUser.logout().then(() => {
    router.push({
      name: 'login',
      params: { accessToken: chatUser.accessToken },
      query: route.query,
    })
  })
}
</script>

<style lang="scss" scoped>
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
