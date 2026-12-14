<template>
  <div
    class="app-layout admin-shell kline-admin"
    :class="{
      'custom-theme': !theme.isDefaultTheme(),
      'workspace-header': !system,
      'sidebar-collapsed': collapsed,
      'with-sidebar': withSidebar,
    }"
  >
    <header class="app-header" :class="{ 'custom-header': !theme.isDefaultTheme() }">
      <el-alert
        v-if="user.isExpire()"
        :title="$t('layout.isExpire')"
        type="warning"
        class="border-b"
        show-icon
        :closable="false"
      />
      <component :is="system ? SystemHeader : UserHeader">
        <button
          v-if="withSidebar"
          ref="toggle"
          type="button"
          class="sidebar-toggle"
          :aria-label="toggleLabel"
          :title="toggleLabel"
          :aria-expanded="expanded"
          :aria-controls="!mobile || drawerOpen ? 'admin-sidebar' : undefined"
          @click="toggleNavigation"
        >
          <el-icon :size="19" aria-hidden="true">
            <Fold v-if="expanded" />
            <Expand v-else />
          </el-icon>
        </button>
      </component>
    </header>

    <div class="app-main" :class="{ isExpire: user.isExpire() }">
      <layout-container
        v-if="withSidebar"
        class="shell-columns"
        :show-left="!mobile"
        :min-left-width="224"
      >
        <template #left>
          <Sidebar id="admin-sidebar" :collapsed="collapsed" @expand="collapsed = false" />
        </template>
        <AppMain />
      </layout-container>
      <AppMain v-else />
    </div>

    <el-drawer
      v-if="withSidebar && mobile"
      v-model="drawerOpen"
      direction="ltr"
      size="min(86vw, 296px)"
      class="admin-navigation-drawer"
      :title="navigationTitle"
      @closed="toggle?.focus()"
    >
      <Sidebar id="admin-sidebar" @select="drawerOpen = false" />
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { t } from '@/locales'
import useStore from '@/stores'
import UserHeader from '@/layout/layout-header/UserHeader.vue'
import SystemHeader from '@/layout/layout-header/SystemHeader.vue'
import Sidebar from '@/layout/components/sidebar/index.vue'
import AppMain from '@/layout/app-main/index.vue'

const props = defineProps<{ system?: boolean; withSidebar?: boolean }>()
const { theme, user } = useStore()
const route = useRoute()
const toggle = ref<HTMLButtonElement>()
const mobileQuery = window.matchMedia('(max-width: 767px)')
const mobile = ref(mobileQuery.matches)
const collapsed = ref(false)
const drawerOpen = ref(false)
const expanded = computed(() => (mobile.value ? drawerOpen.value : !collapsed.value))
const navigationTitle = computed(() =>
  props.system ? t('views.system.title') : t('views.workspace.title'),
)
const toggleLabel = computed(() =>
  [expanded.value ? t('common.collapse') : t('common.expand'), navigationTitle.value].join(' '),
)

function toggleNavigation() {
  if (mobile.value) drawerOpen.value = !drawerOpen.value
  else collapsed.value = !collapsed.value
}

function onViewportChange() {
  mobile.value = mobileQuery.matches
  drawerOpen.value = false
}

onMounted(() => mobileQuery.addEventListener('change', onViewportChange))
onBeforeUnmount(() => mobileQuery.removeEventListener('change', onViewportChange))
watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
  },
)
</script>

<style lang="scss" scoped>
@use './index.scss';
</style>
