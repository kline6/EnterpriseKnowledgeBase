<template>
  <span v-if="theme.themeInfo?.loginLogo || !theme.isDefaultTheme()" class="tenant-logo">
    <LogoFull />
  </span>
  <span v-else class="admin-wordmark">
    <img alt="" src="@/assets/kline-reference/red-candles.svg" />
    <span>{{ theme.themeInfo?.title || 'Kline' }}</span>
  </span>
</template>

<script setup lang="ts">
import useStore from '@/stores'
const { theme } = useStore()
</script>

<style scoped lang="scss">
.admin-wordmark,
.tenant-logo {
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
  flex: none;
}

.admin-wordmark {
  font: 900 var(--wordmark-size, 50px) / 1 'Times New Roman', 'Liberation Serif', serif;
  letter-spacing: -0.024em;
  color: #080808;
  gap: 0.46em;
  -webkit-text-stroke: 0.012em currentColor;

  img {
    width: 0.88em;
    height: 0.88em;
  }
  span {
    max-width: var(--wordmark-title-width, 4.5em);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
}

.tenant-logo {
  :deep(img),
  :deep(svg) {
    margin: 0;
    object-fit: contain;
    max-width: var(--tenant-logo-width, 180px);
    height: var(--wordmark-size, 45px);
  }
}
</style>
