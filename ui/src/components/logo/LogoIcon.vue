<template>
  <svg
    v-if="!isDefaultTheme"
    class="custom-logo-color"
    :height="height"
    xmlns="http://www.w3.org/2000/svg"
    viewBox="0 0 36 36"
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
  </svg>
  <img v-else src="@/assets/logo/logo.png" alt="Kline" :height="height" />
</template>
<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import useStore from '@/stores'
defineOptions({ name: 'LogoIcon' })

defineProps({
  height: {
    type: String,
    default: '36px'
  }
})
const { theme } = useStore()
const isDefaultTheme = computed(() => {
  return theme.isDefaultTheme()
})
</script>
<style lang="scss" scoped>
.custom-logo-color {
  color: var(--el-color-primary);
}
</style>
