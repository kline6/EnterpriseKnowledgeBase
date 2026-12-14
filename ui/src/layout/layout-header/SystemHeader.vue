<template>
  <div class="app-top-bar-container system-bar">
    <div class="logo">
      <AdminWordmark />
    </div>
    <slot />
    <h4 class="bar-title">{{ $t('views.system.title') }}</h4>
    <div class="toolbar">
      <el-button
        v-if="
          hasPermission(
            [
              RoleConst.USER.getWorkspaceRole,
              RoleConst.EXTENDS_USER.getWorkspaceRole,
              RoleConst.EXTENDS_WORKSPACE_MANAGE.getWorkspaceRole,
              RoleConst.WORKSPACE_MANAGE.getWorkspaceRole,
            ],
            'OR',
          )
        "
        class="switch-workspace"
        :aria-label="$t('views.workspace.toWorkspace')"
        :title="$t('views.workspace.toWorkspace')"
        text
        @click="goHome"
      >
        <AppIcon iconName="app-workspace" aria-hidden="true" />
        <span>{{ $t('views.workspace.toWorkspace') }}</span>
      </el-button>
      <Avatar>
        <TopAbout type="system" />
      </Avatar>
    </div>
  </div>
</template>

<script setup lang="ts">
import AdminWordmark from './AdminWordmark.vue'
import { RoleConst } from '@/utils/permission/data'
import Avatar from './avatar/index.vue'
import TopAbout from './top-about/index.vue'
import { useRouter } from 'vue-router'
import { hasPermission } from '@/utils/permission'

const router = useRouter()
const goHome = () => {
  router.push('/')
}
</script>

<style lang="scss" scoped>
@use './top-bar.scss';
</style>
