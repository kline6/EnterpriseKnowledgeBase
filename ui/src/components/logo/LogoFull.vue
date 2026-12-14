<template>
  <img
    v-if="theme.themeInfo?.loginLogo"
    :src="fileURL"
    :alt="theme.themeInfo?.title || ''"
    height="45px"
    class="mr-8"
  />
  <template v-else>
    <svg
      v-if="!isDefaultTheme"
      viewBox="0 0 90 36"
      xmlns="http://www.w3.org/2000/svg"
      :height="height"
      class="custom-logo-color"
    >
      <title>Kline</title>
      <rect x="2" y="4" width="28" height="28" rx="8" fill="currentColor" />
      <g stroke="#FFFFFF" stroke-width="1.6" stroke-linecap="round" opacity="0.55">
        <path d="M9.5 11V24" />
        <path d="M17 9V27" />
        <path d="M24.5 12V23" />
      </g>
      <g fill="#FFFFFF">
        <rect x="7" y="15" width="5" height="8" rx="1.5" />
        <rect x="14.5" y="11" width="5" height="13" rx="1.5" />
        <rect x="22" y="14" width="5" height="6" rx="1.5" opacity="0.85" />
      </g>
      <g stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round" fill="none">
        <path d="M41.6 10V28.5" />
        <path d="M41.6 20.6L48.4 13.2" />
        <path d="M41.6 20.6L48.8 28.5" />
        <path d="M53.2 10V28.5" />
        <path d="M59 16.6V28.5" />
        <path d="M64.6 28.5V16.6" />
        <path d="M64.6 22C64.6 17.2 67.2 15.4 69.9 15.4C72.9 15.4 74.3 17.4 74.3 21V28.5" />
        <path
          d="M84.9 22.2H75.2C75.2 17.8 77.6 15.4 80.6 15.4C83.6 15.4 84.9 17.8 84.9 21.4C84.9 24.8 83.4 28.6 78.9 28.6C76.2 28.6 74.4 26.9 74 25.2"
        />
      </g>
      <circle cx="59" cy="11.6" r="1.7" fill="currentColor" />
    </svg>
    <img v-else src="@/assets/logo/kline-logo.svg" alt="Kline" :height="height" />
  </template>
</template>
<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import useStore from '@/stores'
defineOptions({ name: 'LogoFull' })

defineProps({
  height: {
    type: String,
    default: '36px',
  },
})
const { theme } = useStore()
const isDefaultTheme = computed(() => {
  return theme.isDefaultTheme()
})

const fileURL = computed(() => {
  if (theme.themeInfo) {
    if (typeof theme.themeInfo?.loginLogo === 'string') {
      return theme.themeInfo?.loginLogo
    } else {
      return URL.createObjectURL(theme.themeInfo?.loginLogo)
    }
  } else {
    return ''
  }
})
</script>
<style lang="scss" scoped>
.custom-logo-color {
  color: var(--el-color-primary);
}
</style>
