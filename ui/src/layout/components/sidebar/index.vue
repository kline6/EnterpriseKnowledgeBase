<template>
  <nav
    class="sidebar"
    :class="{ 'icon-rail': collapsed }"
    :aria-label="navigationLabel"
    @keydown="moveFocus"
  >
    <div v-if="showBreadcrumb" class="sidebar-breadcrumb">
      <AppBreadcrumb />
    </div>
    <el-scrollbar wrap-class="scrollbar-wrapper">
      <el-menu
        ref="navigation"
        :aria-label="navigationLabel"
        :default-active="activeMenu"
        :collapse="collapsed"
        :collapse-transition="false"
        router
        @select="emit('select')"
      >
        <sidebar-item
          v-for="menu in subMenuList"
          :key="menu.path"
          v-hasPermission="menu.meta?.permission"
          :menu="menu"
          :activeMenu="activeMenu"
          :collapsed="collapsed"
          @reveal="revealGroup"
        />
      </el-menu>
    </el-scrollbar>
  </nav>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { MenuInstance } from 'element-plus'
import { getChildRouteListByPathAndName } from '@/router/index'
import { t } from '@/locales'
import SidebarItem from './SidebarItem.vue'
import AppBreadcrumb from '../breadcrumb/index.vue'

defineProps<{ collapsed?: boolean }>()
const emit = defineEmits<{ expand: []; select: [] }>()
const route = useRoute()
const navigation = ref<MenuInstance>()
const navigationLabel = computed(() =>
  route.meta.parentName === 'system' ? t('views.system.title') : t('views.workspace.title'),
)
const showBreadcrumb = computed(() => route.meta?.breadcrumb)
const subMenuList = computed(() =>
  getChildRouteListByPathAndName(route.meta.parentPath, route.meta.parentName),
)
const activeMenu = computed(() => route.meta.active || route.path)

async function revealGroup(index: string) {
  emit('expand')
  await nextTick()
  navigation.value?.open(index)
  await nextTick()
  const root = navigation.value?.$el as HTMLElement | undefined
  const group = root?.querySelectorAll<HTMLElement>('.sidebar-group')
  Array.from(group || [])
    .find((item) => item.dataset.group === index)
    ?.focus()
}

function moveFocus(event: KeyboardEvent) {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
  const target = event.target as HTMLElement
  if (target.getAttribute('role') !== 'menuitem') return
  const container = event.currentTarget as HTMLElement
  const items = [
    ...container.querySelectorAll<HTMLElement>('[role="menuitem"][tabindex="0"]'),
  ].filter((item) => item.getClientRects().length)
  const current = items.indexOf(target)
  if (current < 0) return
  event.preventDefault()
  const next =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? items.length - 1
        : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
  items[next].focus()
}
</script>

<style lang="scss" scoped>
.sidebar {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding: 16px 12px;
  box-sizing: border-box;
  background: var(--kline-surface-0);
  .sidebar-breadcrumb {
    margin-bottom: 10px;
    border-bottom: 1px solid var(--shell-border);
  }
  .el-scrollbar {
    flex: 1;
    min-height: 0;
  }
  .el-menu {
    width: 100%;
    border: 0;
    background: transparent;
  }

  &.icon-rail {
    padding-inline: 10px;
    .sidebar-breadcrumb :deep(.breadcrumb > div) {
      display: none;
    }
  }
}
</style>
