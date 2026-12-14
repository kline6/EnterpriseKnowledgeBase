<template>
  <div
    class="kline-admin login-warp"
    :class="{ 'custom-theme': !theme.isDefaultTheme(), 'paper-login': theme.isDefaultTheme() && !theme.themeInfo?.loginImage }"
  >
    <div class="login-container w-full h-full">
      <el-row class="container w-full h-full">
        <el-col :xs="0" :sm="0" :md="10" :lg="10" :xl="10" class="left-container">
          <div
            v-if="!theme.isDefaultTheme() || theme.themeInfo?.loginImage"
            class="login-image"
            :style="{ backgroundImage: `url(${loginImage})` }"
            aria-hidden="true"
          ></div>
        </el-col>
        <el-col :xs="24" :sm="24" :md="14" :lg="14" :xl="14" class="right-container flex-center">
          <el-dropdown trigger="click" type="primary" class="lang" v-if="lang">
            <template #dropdown>
              <el-dropdown-menu class="w-180">
                <el-dropdown-item
                  v-for="(lang, index) in langList"
                  :key="index"
                  :value="lang.value"
                  @click="changeLang(lang.value)"
                  class="flex-between"
                >
                  <span :class="lang.value === user.getLanguage() ? 'primary' : ''">{{
                    lang.label
                  }}</span>

                  <el-icon
                    :class="lang.value === user.getLanguage() ? 'primary' : ''"
                    v-if="lang.value === user.getLanguage()"
                  >
                    <Check />
                  </el-icon>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
            <el-button>
              {{ currentLanguage }}<el-icon class="el-icon--right"><arrow-down /></el-icon>
            </el-button>
          </el-dropdown>
          <slot></slot>
        </el-col>
      </el-row>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { getThemeImg } from '@/utils/theme'
import useStore from '@/stores'
import { useLocalStorage } from '@vueuse/core'
import { langList, localeConfigKey, getBrowserLang } from '@/locales/index'
defineProps({
  lang: {
    type: Boolean,
    default: true,
  },
})
const { user, theme } = useStore()

const changeLang = (lang: string) => {
  useLocalStorage(localeConfigKey, getBrowserLang()).value = lang
  window.location.reload()
}

const currentLanguage = computed(() => {
  return langList.value?.filter((v: any) => v.value === user.getLanguage())?.[0]?.label
})

const fileURL = computed(() => {
  if (theme.themeInfo?.loginImage) {
    if (typeof theme.themeInfo?.loginImage === 'string') {
      return theme.themeInfo?.loginImage
    } else {
      return URL.createObjectURL(theme.themeInfo?.loginImage)
    }
  } else {
    return ''
  }
})

const loginImage = computed(() => {
  if (theme.themeInfo?.loginImage) {
    return `${fileURL.value}`
  } else {
    const imgName = getThemeImg(theme.themeInfo?.theme)
    const imgPath = `${window.Kline.prefix}/theme/${imgName}.jpg`
    const imageUrl = new URL(imgPath, import.meta.url).href
    return imageUrl
  }
})
</script>
<style lang="scss" scoped>
.login-warp.kline-admin {
  --kline-border-strong: #cbc9c6;
  --kline-radius-md: 6px;
  --el-text-color-placeholder: #716c69;
  --el-color-info: var(--kline-admin-muted);
  --kline-brand: var(--el-color-primary);
  --kline-brand-ring: var(--el-color-primary-light-9);

  height: 100vh;
  height: 100dvh;
  position: relative;
  background: #fff;
  color: var(--kline-admin-ink);
  overflow: auto;

  &::before,
  .login-image::after {
    content: none;
  }
  .login-image {
    width: 100%;
    height: 100%;
    background: no-repeat center / cover;
    border-radius: 8px;
    box-shadow: none;
  }
  .right-container {
    position: relative;
    min-height: 100%;
    padding-block: 68px 30px;
    .lang {
      position: absolute;
      right: 20px;
      top: 18px;
      :deep(.el-button) {
        min-height: 36px;
        border: 1px solid var(--kline-admin-line);
        border-radius: 5px;
      }
    }
  }
  &.paper-login {
    background: #fff url('@/assets/kline-reference/mountain-sun.svg') right bottom /
      min(85vw, 1260px) auto no-repeat;
    .left-container {
      display: none;
    }
    .right-container {
      max-width: 100%;
      flex-basis: 100%;
      padding-bottom: clamp(38px, 9vh, 96px);
    }
  }
  :deep(button:focus-visible) {
    outline: 2px solid var(--el-color-primary);
    outline-offset: 2px;
  }
  @media (max-height: 660px) {
    .container {
      height: auto !important;
      min-height: 100%;
    }
    .right-container {
      padding-bottom: 16px;
    }
  }
}
</style>
