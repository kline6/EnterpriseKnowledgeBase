<template>
  <el-alert v-if="localRole" type="info" :closable="false" show-icon class="mb-12">
    <template #title>
      <span v-if="currentRole?.internal">{{ $t('views.role.permission.fixed') }}</span>
      <span v-else-if="directoryRole">{{ $t('views.role.permission.localScope') }}</span>
      <span v-else>{{ $t('views.role.permission.legacy') }}</span>
    </template>
  </el-alert>
  <el-scrollbar v-if="!localRole || !currentRole?.internal" v-loading="loading">
    <app-table
      :data="tableData"
      :empty-text="$t('common.noData')"
      border
      :span-method="objectSpanMethod"
      :maxTableHeight="280"
    >
      <el-table-column prop="module" :width="150" :label="$t('views.role.permission.moduleName')"/>
      <el-table-column
        v-if="!directoryRole"
        prop="name"
        :width="150"
        :label="$t('views.role.permission.operationTarget')"
      />
      <el-table-column
        prop="permission"
        min-width="192"
        :label="$t('views.model.modelForm.permissionType.label')"
      >
        <template #default="{ row }">
          <el-checkbox
            v-for="item in row.permission"
            :key="item.id"
            v-model="item.enable"
            :disabled="disabled"
            @change="(val: boolean) => handleCellChange(val, item, row)"
          >
            <div class="ellipsis" style="width: 96px">{{ directoryRole ? $t('views.role.permission.read') : item.name }}</div>
          </el-checkbox>
        </template>
      </el-table-column>
      <el-table-column :width="40">
        <template #header>
          <el-checkbox
            :model-value="allChecked"
            :aria-label="$t('common.allCheck')"
            :indeterminate="allIndeterminate"
            :disabled="disabled"
            @change="handleCheckAll"
          />
        </template>
        <template #default="{ row }">
          <el-checkbox
            v-model="row.enable"
            :aria-label="(row.name || row.module) + ' ' + $t('common.allCheck')"
            :indeterminate="row.indeterminate"
            :disabled="disabled"
            @change="(value: boolean) => handleRowChange(value, row)"
          />
        </template>
      </el-table-column>
    </app-table>
  </el-scrollbar>
  <div v-if="!localRole || canEditLocal" class="footer border-t">
    <el-button type="primary" :disabled="disabled" :loading="loading" @click="handleSave">
      {{ $t('common.save') }}
    </el-button>
  </div>
</template>

<script setup lang="ts">
import {ref, watch, computed} from 'vue'
import useStore from '@/stores'
import type {
  RoleItem,
  RolePermissionItem,
  RoleTableDataItem,
  ChildrenPermissionItem,
} from '@/api/type/role'
import {loadPermissionApi} from '@/utils/dynamics-api/permission-api'
import RoleApi from '@/api/system/role'
import {MsgSuccess} from '@/utils/message'
import {t} from '@/locales'
import {hasPermission} from "@/utils/permission";
import {FeatureConst, RoleConst} from "@/utils/permission/data.ts";

const props = defineProps<{
  currentRole?: RoleItem
}>()

const { user } = useStore()
const localRole = computed(() => user.hasLocalCapability('role_management'))
const directoryRole = computed(() => localRole.value && props.currentRole?.local_policy === 'directory_v1')
const canEditLocal = computed(() => directoryRole.value && user.is_admin() && !props.currentRole?.internal)
const loadedRoleId = ref('')
const loading = ref(false)
const tableData = ref<RoleTableDataItem[]>([])
const needDisable = computed(() => {
  const hasRoleManagement = hasPermission(FeatureConst.ROLE_MANAGEMENT, 'OR')
  const isAdminOrExtendAdmin = hasPermission([RoleConst.ADMIN, RoleConst.EXTENDS_ADMIN], 'OR')
  const isWorkspaceManage =
    hasPermission(
    [
      RoleConst.WORKSPACE_MANAGE.getWorkspaceRole,
      RoleConst.EXTENDS_WORKSPACE_MANAGE.getWorkspaceRole,
    ],
      'OR'
  )

  if (!hasRoleManagement) {
    return false
  }

  if (isAdminOrExtendAdmin) {
    return false
  }

  return isWorkspaceManage
})
const disabled = computed(() =>
  loading.value || !loadedRoleId.value || loadedRoleId.value !== props.currentRole?.id ||
  (localRole.value ? !canEditLocal.value : props.currentRole?.internal || needDisable.value),
)

function transformData(data: RolePermissionItem[]) {
  const transformedData: RoleTableDataItem[] = []
  data.forEach((module) => {
    module.children.forEach((feature) => {
      const perChecked = feature.permission.filter((p) => p.enable).map((p) => p.id)

      let title = module.name
      if (directoryRole.value) {
        if (feature.permission[0]?.id === 'ROLE:READ') title = t('views.role.title')
        if (feature.permission[0]?.id === 'USER_MANAGEMENT:READ') title = t('views.userManage.title')
      }
      transformedData.push({
        module: title,
        name: feature.name,
        permission: feature.permission,
        enable: feature.enable,
        perChecked,
        indeterminate: perChecked.length > 0 && perChecked.length < feature.permission.length,
      })
    })
  })
  return transformedData
}

async function getRolePermission() {
  const roleId = props.currentRole?.id
  loadedRoleId.value = ''
  tableData.value = []
  if (!roleId || (localRole.value && props.currentRole?.internal)) return
  try {
    const res = await RoleApi.getRolePermissionList(roleId, loading)
    if (roleId !== props.currentRole?.id) return
    tableData.value = transformData(res.data)
    if (tableData.value.length) loadedRoleId.value = roleId
  } catch (error) {
    console.error(error)
  }
}

function handleCellChange(
  value: boolean,
  item: ChildrenPermissionItem,
  row: RoleTableDataItem,
) {
  item.enable = value
  if (row.permission.some((p) => p.id.includes('OTHER'))) {
    return
  }
  const readItem = row.permission.find((p) => /:READ$/.test(p.id))
  // 如果勾选的不是 READ，则强制把 READ 也勾上
  if (value && item.id !== readItem?.id && readItem && !readItem.enable) {
    readItem.enable = true
  } else if (!value && item.id === readItem?.id) {
    // 取消 READ 整行其他权限全部取消
    row.permission.forEach((p) => (p.enable = false))
  }

  const checkedIds = row.permission.filter((p) => p.enable).map((p) => p.id)
  row.perChecked = checkedIds
  row.enable = checkedIds.length === row.permission.length
  row.indeterminate =
    checkedIds.length > 0 && checkedIds.length < row.permission.length
}

function handleRowChange(checked: boolean, row: RoleTableDataItem) {
  if (checked) {
    row.permission.forEach((p) => (p.enable = true))
  } else {
    row.permission.forEach((p) => (p.enable = false))
  }
  row.perChecked = checked ? row.permission.map((p) => p.id) : []
  row.indeterminate = false
}

const allChecked = computed(() => {
  return tableData.value.length > 0 && tableData.value.every((item) => item.enable)
})

const allIndeterminate = computed(() => {
  return !allChecked.value && tableData.value.some((item) => item.enable)
})

function handleCheckAll(checked: boolean) {
  tableData.value.forEach((item) => {
    item.enable = checked
    item.perChecked = checked ? item.permission.map((p) => p.id) : []
    item.indeterminate = false
    item.permission.forEach((p) => (p.enable = checked))
  })
}

const objectSpanMethod = ({row, column, rowIndex, columnIndex}: any) => {
  if (columnIndex === 0) {
    const sameModuleRows = tableData.value.filter((item) => item.module === row.module)
    const firstRowIndex = tableData.value.findIndex((item) => item.module === row.module)
    if (rowIndex === firstRowIndex) {
      return {
        rowspan: sameModuleRows.length,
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

watch(() => props.currentRole?.id, getRolePermission, {immediate: true})

async function handleSave() {
  if (disabled.value) return
  try {
    const permissions = tableData.value.flatMap((row) =>
      row.permission.map((p) => ({ id: p.id, enable: p.enable })),
    )
    await loadPermissionApi('role').saveRolePermission(props.currentRole?.id as string, permissions, loading)
    MsgSuccess(t('common.saveSuccess'))
  } catch (error) {
    console.log(error)
  }
}
</script>

<style lang="scss" scoped>
:deep(.el-checkbox-group) {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.footer {
  width: 100%;
  display: flex;
  justify-content: flex-end;
  padding: 16px 24px;
  box-sizing: border-box;
}
</style>
