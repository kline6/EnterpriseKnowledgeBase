<template>
  <div>
    <div class="directory-member-tools flex-between mb-16">
      <el-button
        type="primary"
        :disabled="!props.currentRole?.id || props.currentRole.members_read_only"
        @click="handleAdd"
        v-hasPermission="
          new ComplexPermission(
            [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE],
            [PermissionConst.WORKSPACE_ROLE_ADD_MEMBER, PermissionConst.ROLE_ADD_MEMBER],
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
        >
          <el-option :label="$t('views.login.loginForm.username.label')" value="username" />
          <el-option :label="$t('views.userManage.userForm.nick_name.label')" value="nick_name" />
        </el-select>
        <el-input
          v-if="searchType === 'username'"
          v-model="searchForm.username"
          :aria-label="$t('views.login.loginForm.username.label')"
          @change="handleSizeChange"
          :placeholder="$t('common.inputPlaceholder')"
          style="width: 220px"
          clearable
        />
        <el-input
          v-else-if="searchType === 'nick_name'"
          v-model="searchForm.nick_name"
          :aria-label="$t('views.userManage.userForm.nick_name.label')"
          @change="handleSizeChange"
          :placeholder="$t('common.inputPlaceholder')"
          style="width: 220px"
          clearable
        />
      </div>
    </div>
    <app-table
      :empty-text="$t('common.noData')"
      :class="`${props.currentRole?.type !== RoleTypeEnum.ADMIN ? 'member-table' : ''} mt-16`"
      :data="tableData"
      :pagination-config="paginationConfig"
      @sizeChange="handleSizeChange"
      @changePage="getList"
      v-loading="loading"
      :span-method="objectSpanMethod"
      :maxTableHeight="330"
    >
      <el-table-column prop="nick_name" :label="$t('views.userManage.userForm.nick_name.label')" />
      <el-table-column prop="username" :label="$t('views.login.loginForm.username.label')" />
      <el-table-column
        v-if="props.currentRole?.type !== RoleTypeEnum.ADMIN"
        prop="workspace_name"
        :label="$t('views.role.member.workspace')"
      />
      <el-table-column :label="$t('common.operation')" width="100" fixed="right">
        <template #default="{ row }">
          <el-tooltip
            effect="dark"
            :content="`${$t('views.role.member.delete.button')}`"
            placement="top"
          >
            <el-button
              type="primary"
              text
              :disabled="!row.user_relation_id"
              @click.stop="handleDelete(row)"
              :aria-label="$t('views.role.member.delete.button') + ' ' + row.username"
              v-hasPermission="
                new ComplexPermission(
                  [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE],
                  [
                    PermissionConst.ROLE_REMOVE_MEMBER,
                    PermissionConst.WORKSPACE_ROLE_REMOVE_MEMBER,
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
  </div>
  <AddMemberDrawer ref="addMemberDrawerRef" :currentRole="props.currentRole" @refresh="refreshMembers" />
</template>

<script setup lang="ts">
import { onMounted, ref, reactive, watch } from 'vue'
import type { RoleItem, RoleMemberItem } from '@/api/type/role'
import { MsgSuccess, MsgConfirm } from '@/utils/message'
import { t } from '@/locales'
import AddMemberDrawer from './AddMemberDrawer.vue'
import { RoleTypeEnum } from '@/enums/system'
import { loadPermissionApi } from '@/utils/dynamics-api/permission-api'
import { PermissionConst, RoleConst } from '@/utils/permission/data'
import { ComplexPermission } from '@/utils/permission/type'
const props = defineProps<{
  currentRole?: RoleItem
}>()

const emit = defineEmits<{ (e: 'refresh'): void }>()

function refreshMembers() {
  emit('refresh')
  getList()
}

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

const tableData = ref<RoleMemberItem[]>([])

let latestRequest = 0

async function getList() {
  const generation = ++latestRequest
  if (!props.currentRole?.id) return
  try {
    const params = {
      [searchType.value]: searchForm.value[searchType.value],
    }
    const res = await loadPermissionApi('role').getRoleMemberList(
      props.currentRole?.id as string,
      paginationConfig,
      params,
      loading,
    )
    if (generation !== latestRequest) return
    tableData.value = res.data.records
    paginationConfig.total = res.data.total
  } catch (error) {
    console.error(error)
  }
}

function handleSizeChange() {
  paginationConfig.current_page = 1
  getList()
}

onMounted(() => {
  getList()
})

watch(
  () => props.currentRole?.id,
  () => {
    tableData.value = []
    paginationConfig.total = 0
    handleSizeChange()
  },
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

function handleDelete(row: RoleMemberItem) {
  MsgConfirm(`${t('views.role.member.delete.confirmTitle')}${row.nick_name} ?`, '', {
    confirmButtonText: t('common.confirm'),
    confirmButtonClass: 'danger',
  })
    .then(() => {
      loading.value = true
      loadPermissionApi('role')
        .deleteRoleMember(props.currentRole?.id as string, row.user_relation_id, loading)
        .then(() => {
          MsgSuccess(t('common.deleteSuccess'))
          refreshMembers()
        })
    })
    .catch(() => {})
}
</script>

<style lang="scss" scoped>
.member-table :deep(.el-table__cell):nth-child(2) {
  border-right: 1px solid var(--el-table-border-color);
}
</style>
