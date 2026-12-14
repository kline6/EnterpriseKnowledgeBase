<template>
  <header
    class="compact-header"
    :class="{ 'is-embed': embedded }"
    :style="{
      backgroundColor: applicationDetail?.custom_theme?.theme_color,
      color: applicationDetail?.custom_theme?.header_font_color,
    }"
  >
    <button
      type="button"
      class="history-trigger"
      :aria-expanded="open"
      :aria-label="$t('aiChat.history')"
      @click="emit('history')"
    >
      <AppIcon iconName="app-mobile-open-history" />
    </button>
    <div class="compact-identity" :title="applicationDetail?.name">
      <el-avatar
        v-if="isAppIcon(applicationDetail?.icon)"
        :src="applicationDetail?.icon"
        shape="square"
        :size="28"
      />
      <LogoIcon v-else height="30px" />
      <div>
        <strong>Kline</strong>
        <span v-if="applicationDetail?.name && applicationDetail.name.toLowerCase() !== 'kline'">{{
          applicationDetail.name
        }}</span>
      </div>
    </div>
    <button
      type="button"
      v-if="!selection"
      :aria-label="$t('aiChat.createChat')"
      @click="emit('newChat')"
    >
      <AppIcon iconName="app-create-chat" />
    </button>
    <button
      type="button"
      v-if="!selection && currentChatId !== 'new' && applicationDetail?.show_share"
      :disabled="loading"
      :aria-label="$t('aiChat.share')"
      @click="emit('share')"
    >
      <AppIcon iconName="app-share" />
    </button>
  </header>
</template>
<script setup lang="ts">
import { isAppIcon } from '@/utils/common'

defineProps<{
  applicationDetail: any
  currentChatId: string
  selection: boolean
  open: boolean
  loading?: boolean
  embedded?: boolean
}>()
const emit = defineEmits(['history', 'newChat', 'share'])
</script>
<style lang="scss" scoped>
.compact-header {
  display: flex;
  align-items: center;
  flex: none;
  box-sizing: border-box;
  padding: env(safe-area-inset-top) 8px 0;
  height: calc(56px + env(safe-area-inset-top));
  background-color: var(--el-bg-color);
  color: var(--el-text-color-primary);
  border-bottom: 1px solid var(--el-border-color-lighter);
  &.is-embed {
    padding-right: 85px;
  }
  button {
    display: inline-grid;
    place-items: center;
    flex: 0 0 44px;
    height: 44px;
    color: inherit;
    font-size: 20px;
    background: transparent;
    border: 0;
    border-radius: 8px;
    cursor: pointer;
    &:disabled {
      cursor: default;
      opacity: 0.5;
    }
    &:focus-visible {
      outline: 2px solid currentColor !important;
      outline-offset: -3px;
    }
  }
}
.compact-identity {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 8px;
  flex: 1;
  :deep(img),
  :deep(svg),
  :deep(.el-avatar) {
    flex-shrink: 0;
  }
  div {
    min-width: 0;
  }
  strong,
  span {
    display: block;
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
    line-height: 1.35;
  }
  strong {
    font-size: 15px;
  }
  span {
    font-size: 12px;
  }
}
@media (max-width: 370px) {
  .is-embed .compact-identity > :first-child {
    display: none;
  }
}
</style>
