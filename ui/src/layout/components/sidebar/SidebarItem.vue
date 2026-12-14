<template>
  <div v-if="(!menu.meta || !menu.meta.hidden) && showMenu()" class="sidebar-item" role="none">
    <el-sub-menu
      v-if="menu?.children && menu?.children.length > 0"
      class="sidebar-group"
      :index="menu.path"
      :data-group="menu.path"
      :aria-label="label"
      :title="collapsed ? label : undefined"
      tabindex="0"
      popper-class="sidebar-container-popper"
      @click.capture="onGroupClick"
      @keydown.enter.self.prevent="activateGroup"
      @keydown.space.self.prevent="activateGroup"
    >
      <template #title>
        <AppIcon v-if="menu.meta?.icon" :iconName="menuIcon" class="sidebar-icon" />
        <span class="sidebar-label">{{ label }}</span>
      </template>
      <sidebar-item
        v-for="child in menu.children"
        :key="child.path"
        v-hasPermission="child.meta?.permission"
        :menu="child"
        :activeMenu="activeMenu"
        nested
      />
    </el-sub-menu>
    <el-menu-item
      v-else
      ref="subMenu"
      :index="menu.path"
      :class="{ 'nested-item': nested }"
      :aria-label="label"
      :aria-current="activeMenu === menu.path ? 'page' : undefined"
      tabindex="0"
      popper-class="sidebar-popper"
      @click="clickHandle(menu)"
      @keydown.enter.self.prevent="activateItem"
      @keydown.space.self.prevent="activateItem"
    >
      <AppIcon v-if="menu.meta?.icon" :iconName="menuIcon" class="sidebar-icon" />
      <template #title>
        <span v-if="menu.meta?.title" class="sidebar-label">{{ label }}</span>
      </template>
    </el-menu-item>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRouter, useRoute, type RouteRecordRaw } from 'vue-router'
import { t } from '@/locales'
import { isWorkFlow } from '@/utils/application'
const props = defineProps<{
  menu: RouteRecordRaw
  activeMenu: any
  collapsed?: boolean
  nested?: boolean
}>()
const emit = defineEmits<{ reveal: [path: string] }>()
const label = computed(() => (props.menu.meta?.title ? t(props.menu.meta.title as string) : ''))

function onGroupClick(event: MouseEvent) {
  if (props.collapsed && (event.target as HTMLElement).closest('.el-sub-menu__title')) {
    event.stopPropagation()
    emit('reveal', props.menu.path)
  }
}

function activateGroup(event: KeyboardEvent) {
  const item = event.currentTarget as HTMLElement
  item.querySelector<HTMLElement>('.el-sub-menu__title')?.click()
}

function activateItem(event: KeyboardEvent) {
  ;(event.currentTarget as HTMLElement).click()
}

const router = useRouter()
const route = useRoute()
const {
  params: { id, type, from, folderId },
} = route as any

function showMenu() {
  if (isWorkFlow(type)) {
    return props.menu.name !== 'AppHitTest'
  } else {
    return true
  }
}

function clickHandle(item?: any) {
  if (isWorkFlow(type) && item?.name === 'AppSetting') {
    router.push({ path: `/application/${from}/${id}/workflow` })
  } else if (type === '4' && item?.name === 'knowledgeWorkflowSetting') {
    router.push({ path: `/knowledge/${id}/${folderId}/workflow` })
  }
}
const menuIcon = computed(() => {
  if (props.activeMenu === props.menu.path) {
    return props.menu.meta?.iconActive || props.menu?.meta?.icon
  } else {
    return props.menu?.meta?.icon
  }
})
</script>

<style lang="scss" scoped>
.sidebar-item {
  margin-bottom: 4px;
  .sidebar-icon {
    font-size: 18px;
    flex-shrink: 0;
    margin-right: 10px;
  }
  .sidebar-label {
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .el-menu-item,
  :deep(.el-sub-menu__title) {
    height: 42px;
    line-height: 42px;
    padding: 0 12px !important;
    margin: 0;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    color: var(--shell-secondary, #475569);

    &:hover {
      color: var(--shell-text, #0f172a);
      background: var(--kline-surface-2, #f1f5f9);
    }
    &::before {
      display: none;
    }
  }
  :deep(.el-sub-menu__title) {
    padding-right: 30px !important;
    .el-sub-menu__icon-arrow {
      right: 12px;
    }
  }
  .el-menu-item.is-active,
  :deep(.el-sub-menu.is-active > .el-sub-menu__title) {
    color: var(--shell-accent, #2563eb);
    background: var(--shell-selection, #eff6ff);
    font-weight: 600;
    &::before {
      display: none;
    }
  }
  .el-menu-item.is-active {
    box-shadow: inset 3px 0 currentColor;
  }
  .el-menu-item.nested-item {
    height: 36px;
    margin: 2px 0;
    padding-left: 40px !important;
    font-size: 13px;
    &.is-active {
      box-shadow: none;
    }
  }
  .el-sub-menu.is-opened > :deep(.el-sub-menu__title) {
    background: transparent;
    font-weight: 600;
  }
  .el-sub-menu:focus-visible {
    border-radius: 8px;
  }
  .el-menu-item:focus-visible,
  .el-sub-menu:focus-visible {
    outline: 2px solid var(--shell-accent, #2563eb) !important;
    outline-offset: -2px;
  }
}

.el-menu--collapse > .sidebar-item {
  :deep(.el-sub-menu__title),
  .el-menu-item {
    padding: 0 !important;
    justify-content: center;
    .sidebar-icon {
      margin-right: 0;
    }
  }
  :deep(.el-sub-menu__title .sidebar-label),
  :deep(.el-sub-menu__icon-arrow) {
    display: none;
  }
  :deep(.el-menu-tooltip__trigger) {
    box-sizing: border-box;
    padding: 0 !important;
    justify-content: center;
  }
}
</style>
