<template>
  <div class="system-directory role-manage">
    <header class="directory-heading">
      <h2>{{ $t('views.role.title') }}</h2>
      <span class="directory-count">{{ filterInternalRole.length + filterCustomRole.length }}</span>
    </header>

    <div class="directory-toolbar">
      <div class="directory-filter" role="search" :aria-label="$t('views.role.title')">
        <span class="directory-label">{{ $t('common.search') }}</span>
        <el-input
          v-model="filterText"
          :aria-label="$t('views.role.roleName')"
          :placeholder="$t('common.searchBar.placeholder')"
          prefix-icon="Search"
          clearable
        />
      </div>
      <div class="directory-actions">
        <el-button
          type="primary"
          icon="Plus"
          @click="createOrUpdateRole()"
          v-hasPermission="
            new ComplexPermission([RoleConst.ADMIN], [PermissionConst.ROLE_CREATE], [], 'OR')
          "
        >
          {{ $t('common.create') }} {{ $t('views.role.customRole') }}
        </el-button>
      </div>
    </div>

    <div class="directory-grid">
      <el-card class="directory-card directory-list" shadow="never">
        <el-scrollbar v-loading="loading">
          <h5 class="directory-group">
            {{ $t('views.role.internalRole') }}
            <span>{{ filterInternalRole.length }}</span>
          </h5>
          <common-list
            :data="filterInternalRole"
            @click="clickRole"
            :default-active="currentRole?.id"
            @mouseenter="mouseenter"
            @mouseleave="mouseId = ''"
          >
            <template #default="{ row }">
              <button
                type="button"
                class="directory-choice"
                :aria-pressed="row.id === currentRole?.id"
              >
                <span class="ellipsis-1" :title="row.role_name">{{ i18n_name(row.role_name) }}</span>
              </button>
            </template>
            <template #empty>
              <p v-if="!loading" class="directory-empty">{{ $t('common.noData') }}</p>
            </template>
          </common-list>
          <h5 class="directory-group">
            {{ $t('views.role.customRole') }}
            <span>{{ filterCustomRole.length }}</span>
          </h5>
          <common-list
            :data="filterCustomRole"
            @click="clickRole"
            :default-active="currentRole?.id"
            @mouseenter="mouseenter"
            @mouseleave="mouseId = ''"
          >
            <template #default="{ row }">
              <div class="directory-row flex-between">
                <button
                  class="directory-choice directory-role"
                  type="button"
                  :aria-pressed="row.id === currentRole?.id"
                >
                  <span class="ellipsis" :title="row.role_name">{{ row.role_name }}</span>
                  <span class="directory-type">{{ roleTypeMap[row.type as RoleTypeEnum] }}</span>
                </button>
                <div
                  class="directory-row-menu"
                  @click.stop
                  v-show="mouseId === row.id"
                  v-if="editPermission() || delPermission()"
                >
                  <el-dropdown trigger="click">
                    <el-button text :aria-label="$t('common.moreSettings')">
                      <AppIcon iconName="app-more"></AppIcon>
                    </el-button>
                    <template #dropdown>
                      <el-dropdown-menu style="min-width: 80px">
                        <el-dropdown-item
                          @click.stop="createOrUpdateRole(row)"
                          class="p-8"
                          v-if="editPermission()"
                        >
                          <AppIcon iconName="app-edit" class="color-secondary"></AppIcon>
                          {{ $t('common.rename') }}
                        </el-dropdown-item>
                        <el-dropdown-item
                          @click.stop="deleteRole(row)"
                          class="border-t p-8"
                          v-if="delPermission()"
                        >
                          <AppIcon iconName="app-delete" class="color-secondary"></AppIcon>
                          {{ $t('common.delete') }}
                        </el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                </div>
              </div>
            </template>
            <template #empty>
              <p v-if="!loading" class="directory-empty">{{ $t('common.noData') }}</p>
            </template>
          </common-list>
        </el-scrollbar>
      </el-card>

      <el-card class="directory-card directory-detail" shadow="never" v-loading="loading">
        <template v-if="currentRole?.id">
          <div class="directory-context">
            <div class="directory-heading">
              <h4>{{ i18n_name(currentRole.role_name) }}</h4>
              <span v-if="currentRole.type && !currentRole.internal" class="directory-type">
                {{ roleTypeMap[currentRole.type as RoleTypeEnum] }}
              </span>
              <span class="directory-members">
                <el-icon><UserFilled /></el-icon>
                {{ $t('views.role.member.title') }} {{ currentRole.user_count }}
              </span>
            </div>
            <el-radio-group v-model="currentTab" class="app-radio-button-group">
              <el-radio-button
                v-for="item in tabList"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-radio-group>
          </div>
          <PermissionConfiguration v-if="currentTab === 'permission'" :currentRole="currentRole" />
          <Member v-else :currentRole="currentRole" @refresh="refresh" />
        </template>
        <el-empty v-else-if="!loading" :description="$t('common.noData')" :image-size="72" />
      </el-card>
    </div>

    <CreateOrUpdateRoleDialog ref="createOrUpdateRoleDialogRef" @refresh="refresh" />
  </div>
</template>

<script lang="ts" setup>
import { onMounted, ref, watch } from 'vue'
import { t } from '@/locales'
import { i18n_name } from '@/utils/common'
import PermissionConfiguration from './component/PermissionConfiguration.vue'
import Member from './component/Member.vue'
import CreateOrUpdateRoleDialog from './component/CreateOrUpdateRoleDialog.vue'
import type { RoleItem } from '@/api/type/role'
import { RoleTypeEnum } from '@/enums/system'
import { roleTypeMap } from './index'
import { MsgSuccess, MsgConfirm } from '@/utils/message'
import { loadPermissionApi } from '@/utils/dynamics-api/permission-api'
import { PermissionConst, RoleConst } from '@/utils/permission/data'
import { ComplexPermission } from '@/utils/permission/type'
import { hasPermission } from '@/utils/permission/index'

const filterText = ref('')
const loading = ref(false)
const internalRoleList = ref<RoleItem[]>([])
const filterInternalRole = ref<RoleItem[]>([]) // 搜索过滤后列表
const customRoleList = ref<RoleItem[]>([])
const filterCustomRole = ref<RoleItem[]>([]) // 搜索过滤后列表
const currentRole = ref<RoleItem>()

async function getRole() {
  try {
    const res = await loadPermissionApi('role').getRoleList(loading)
    internalRoleList.value = res.data.internal_role
    customRoleList.value = res.data.custom_role
    filterInternalRole.value = filter(internalRoleList.value, filterText.value)
    filterCustomRole.value = filter(customRoleList.value, filterText.value)
  } catch (error) {
    console.error(error)
  }
}

const editPermission = () => {
  return hasPermission(
    new ComplexPermission([RoleConst.ADMIN], [PermissionConst.ROLE_EDIT], [], 'OR'),
    'OR',
  )
}

const delPermission = () => {
  return hasPermission(
    new ComplexPermission([RoleConst.ADMIN], [PermissionConst.ROLE_DELETE], [], 'OR'),
    'OR',
  )
}

onMounted(async () => {
  await getRole()
  currentRole.value = internalRoleList.value[0]
})

async function refresh(role?: RoleItem) {
  await getRole()
  // 创建角色后选中新建的角色
  const selectedId = role?.id ?? currentRole.value?.id
  currentRole.value = [...internalRoleList.value, ...customRoleList.value].find(
    (item) => item.id === selectedId,
  ) ?? internalRoleList.value[0]
}

function filter(list: RoleItem[], filterText: string) {
  if (!filterText.length) {
    return list
  }
  return list.filter((v: RoleItem) => v.role_name.toLowerCase().includes(filterText.toLowerCase()))
}

watch(filterText, (val: string) => {
  filterInternalRole.value = filter(internalRoleList.value, val)
  filterCustomRole.value = filter(customRoleList.value, val)
})

function clickRole(item: RoleItem) {
  currentRole.value = item
}

const createOrUpdateRoleDialogRef = ref<InstanceType<typeof CreateOrUpdateRoleDialog>>()

function createOrUpdateRole(item?: RoleItem) {
  createOrUpdateRoleDialogRef.value?.open(item)
}

function deleteRole(item: RoleItem) {
  MsgConfirm(
    `${t('views.role.delete.confirmTitle')}${item.role_name} ?`,
    t('views.role.delete.confirmMessage'),
    {
      confirmButtonText: t('common.confirm'),
      confirmButtonClass: 'danger',
    },
  )
    .then(() => {
      loadPermissionApi('role')
        .deleteRole(item.id, loading)
        .then(async () => {
          MsgSuccess(t('common.deleteSuccess'))
          await getRole()
          currentRole.value =
            item.id === currentRole.value?.id ? internalRoleList.value[0] : currentRole.value
        })
    })
    .catch(() => {})
}

const currentTab = ref('permission')
const tabList = [
  {
    value: 'permission',
    label: t('views.role.permission.title'),
  },
  {
    value: 'member',
    label: t('views.role.member.title'),
  },
]
const mouseId = ref('')

function mouseenter(row: any) {
  mouseId.value = row.id
}
</script>

<style lang="scss" scoped src="../system-directory.scss"></style>
