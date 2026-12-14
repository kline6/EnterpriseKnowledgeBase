<template>
  <div class="app-top-bar-container user-bar">
    <div class="logo">
      <AdminWordmark />
    </div>
    <slot />
    <div v-if="hasPermission(EditionConst.IS_EE, 'OR')" class="workspace-picker">
      <WorkspaceDropdown
        :data="user.workspace_list"
        :currentWorkspace="currentWorkspace"
        @changeWorkspace="changeWorkspace"
      />
    </div>
    <TopMenu />
    <div class="toolbar">
      <Avatar>
        <TopAbout />
      </Avatar>
    </div>
  </div>
</template>

<script setup lang="ts">
import AdminWordmark from './AdminWordmark.vue'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import TopMenu from './top-menu/index.vue'
import Avatar from './avatar/index.vue'
import TopAbout from './top-about/index.vue'
import { EditionConst } from '@/utils/permission/data'
import { hasPermission } from '@/utils/permission/index'
import type { WorkspaceItem } from '@/api/type/workspace'
import useStore from '@/stores'
const router = useRouter()
const route = useRoute()

const { user } = useStore()
const currentWorkspace = computed(() => {
  return user.workspace_list.find((w) => w.id == user.workspace_id)
})

function changeWorkspace(item: WorkspaceItem) {
  const {
    meta: { activeMenu },
  } = route as any
  if (item.id === user.workspace_id) return
  user.setWorkspaceId(item.id || 'default')
  if (activeMenu.includes('application') && route.path != '/application') {
    router.push('/application')
  } else if (activeMenu.includes('knowledge') && route.path != '/knowledge') {
    router.push('/knowledge')
  } else {
    window.location.reload()
  }
}
</script>

<style lang="scss" scoped>
@use './top-bar.scss';
</style>
