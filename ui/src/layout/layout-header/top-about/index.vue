<template>
  <el-dropdown-item
    v-if="
      hasPermission(
        [
          RoleConst.WORKSPACE_MANAGE.getWorkspaceRole,
          PermissionConst.TRIGGER_READ.getWorkspacePermissionWorkspaceManageRole,
        ],
        'OR',
      ) && type === 'workspace'
    "
    :class="{ primary: route.path.includes('trigger') }"
    @click="router.push({ name: 'trigger' })"
  >
    {{ $t('views.trigger.title') }}
  </el-dropdown-item>
  <el-dropdown-item
    v-if="theme.themeInfo?.showProject"
    @click="toUrl(theme.themeInfo?.projectUrl)"
  >
    {{ $t('layout.github') }}
  </el-dropdown-item>
  <el-dropdown-item
    v-if="theme.themeInfo?.showUserManual"
    @click="toUrl(theme.themeInfo?.userManualUrl)"
  >
    {{ $t('layout.wiki') }}
  </el-dropdown-item>
  <el-dropdown-item
    v-if="theme.themeInfo?.showForum"
    @click="toUrl(theme.themeInfo?.forumUrl)"
  >
    {{ $t('layout.forum') }}
  </el-dropdown-item>
</template>
<script setup lang="ts">
import useStore from '@/stores'
import { hasPermission } from '@/utils/permission'
import { PermissionConst, RoleConst } from '@/utils/permission/data'
import { useRoute, useRouter } from 'vue-router'
const route = useRoute()
const router = useRouter()
const { theme } = useStore()

withDefaults(defineProps<{ type?: 'workspace' | 'system' }>(), {
  type: 'workspace',
})
function toUrl(url: string) {
  window.open(url, '_blank')
}
</script>
