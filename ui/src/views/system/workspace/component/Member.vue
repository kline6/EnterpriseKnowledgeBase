<template>
  <div class="directory-member-tools flex-between mb-16">
    <el-button
      v-if="canModify"
      type="primary"
      @click="handleAdd"
      v-hasPermission="
        new ComplexPermission(
          [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE.getWorkspaceRole],
          [
            PermissionConst.WORKSPACE_ADD_MEMBER,
            PermissionConst.WORKSPACE_WORKSPACE_ADD_MEMBER
              .getWorkspacePermissionWorkspaceManageRole,
          ],
          [],
          'OR',
        )
      "
    >
      {{ $t('views.role.member.add') }}
    </el-button>
    <div class="flex complex-search">
      <el-select
        class="complex-search__left"
        v-model="searchType"
        :aria-label="$t('common.search')"
        style="width: 120px"
        @change="reload"
      >
        <el-option :label="$t('views.login.loginForm.username.label')" value="username" />
        <el-option :label="$t('views.userManage.userForm.nick_name.label')" value="nick_name" />
      </el-select>
      <el-input
        v-if="searchType === 'username'"
        v-model="searchForm.username"
        :aria-label="$t('views.login.loginForm.username.label')"
        @change="reload"
        :placeholder="$t('common.inputPlaceholder')"
        style="width: 220px"
        clearable
      />
      <el-input
        v-else-if="searchType === 'nick_name'"
        v-model="searchForm.nick_name"
        :aria-label="$t('views.userManage.userForm.nick_name.label')"
        @change="reload"
        :placeholder="$t('common.inputPlaceholder')"
        style="width: 220px"
        clearable
      />
    </div>
  </div>
  <app-table
    :empty-text="$t('common.noData')"
    :data="tableData"
    :pagination-config="paginationConfig"
    @sizeChange="reload"
    @changePage="getList"
    v-loading="loading"
    class="member-table"
    :span-method="objectSpanMethod"
    :maxTableHeight="320"
  >
    <el-table-column prop="nick_name" :label="$t('views.userManage.userForm.nick_name.label')" />
    <el-table-column prop="username" :label="$t('views.login.loginForm.username.label')" />
    <el-table-column prop="role_name" :label="$t('views.role.member.role')" />
    <el-table-column v-if="canModify" :label="$t('common.operation')" width="100" fixed="right">
      <template #default="{ row }">
        <el-tooltip
          effect="dark"
          :content="`${$t('views.role.member.delete.button')}`"
          placement="top"
        >
          <el-button
            type="primary"
            text
            @click.stop="handleDelete(row)"
            :aria-label="$t('views.role.member.delete.button') + ' ' + row.username"
            v-hasPermission="
              new ComplexPermission(
                [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE.getWorkspaceRole],
                [
                  PermissionConst.WORKSPACE_REMOVE_MEMBER,
                  PermissionConst.WORKSPACE_WORKSPACE_REMOVE_MEMBER
                    .getWorkspacePermissionWorkspaceManageRole,
                ],
                [],
                'OR',
              )
            "
          >
            <AppIcon iconName="app-delete-users"></AppIcon>
          </el-button>
        </el-tooltip>
      </template>
    </el-table-column>
  </app-table>
  <AddMemberDrawer
    v-if="canModify"
    ref="addMemberDrawerRef"
    :currentWorkspace="props.currentWorkspace"
    @refresh="membersChanged"
  />
</template>

<script setup lang="ts">
import { computed, ref, reactive, watch } from 'vue'
import { MsgSuccess, MsgConfirm } from '@/utils/message'
import { t } from '@/locales'
import AddMemberDrawer from './AddMemberDrawer.vue'
import type { WorkspaceMemberItem, WorkspaceItem } from '@/api/type/workspace'
import { PermissionConst, RoleConst } from '@/utils/permission/data'
import { ComplexPermission } from '@/utils/permission/type'
import { loadPermissionApi } from '@/utils/dynamics-api/permission-api.ts'
import { i18n_name } from '@/utils/common'

const props = defineProps<{
  currentWorkspace?: WorkspaceItem
}>()
const emit = defineEmits<{ (e: 'refresh'): void }>()
const canModify = computed(() => !!props.currentWorkspace?.id && props.currentWorkspace.id !== 'default')
let latestRequest = 0

const loading = ref(false)

const searchType = ref('username')
const searchForm = ref<Record<string, any>>({
  username: '',
  nick_name: '',
})
const paginationConfig = reactive({
  current_page: 1,
  page_size: 20,
  total: 0,
})

const tableData = ref<WorkspaceMemberItem[]>([])

async function getList() {
  const request = ++latestRequest
  const workspaceId = props.currentWorkspace?.id
  if (!workspaceId) return
  loading.value = true
  try {
    const params = {
      [searchType.value]: searchForm.value[searchType.value],
    }
    const res = await loadPermissionApi('workspace').getWorkspaceMemberList(
      workspaceId,
      paginationConfig,
      params,
    )
    if (request !== latestRequest) return
    tableData.value = res.data.records.map((item: any) => ({
      ...item,
      nick_name: i18n_name(item.nick_name),
      role_name: i18n_name(item.role_name),
    }))
    paginationConfig.total = res.data.total
  } catch (error) {
    console.error(error)
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function reload() {
  paginationConfig.current_page = 1
  return getList()
}

function membersChanged() {
  emit('refresh')
  return reload()
}

watch(
  () => props.currentWorkspace?.id,
  () => {
    tableData.value = []
    paginationConfig.total = 0
    reload()
  },
  { immediate: true },
)

const objectSpanMethod = ({ row, column, rowIndex, columnIndex }: any) => {
  if (column.property === 'nick_name' || column.property === 'username') {
    const sameUserRows = tableData.value.filter((item) => item.user_id === row.user_id)
    if (rowIndex === tableData.value.findIndex((item) => item.user_id === row.user_id)) {
      return {
        rowspan: sameUserRows.length,
        colspan: 1,
      }
    } else {
      return {
        rowspan: 0,
        colspan: 0,
      }
    }
  }
}

const addMemberDrawerRef = ref<InstanceType<typeof AddMemberDrawer>>()

function handleAdd() {
  addMemberDrawerRef.value?.open()
}

async function handleDelete(row: WorkspaceMemberItem) {
  const workspaceId = props.currentWorkspace?.id
  if (!canModify.value || !workspaceId) return
  try {
    await MsgConfirm(`${t('views.workspace.member.delete.confirmTitle')}${row.nick_name} ?`, '', {
      confirmButtonText: t('common.confirm'),
      confirmButtonClass: 'danger',
    })
    if (props.currentWorkspace?.id !== workspaceId) return
    await loadPermissionApi('workspace').deleteWorkspaceMember(workspaceId, row.user_relation_id, loading)
    MsgSuccess(t('common.deleteSuccess'))
    await membersChanged()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') console.error(error)
  }
}
</script>

<style lang="scss" scoped>
.member-table :deep(.el-table__cell):nth-child(2) {
  border-right: 1px solid var(--el-table-border-color);
}
</style>
