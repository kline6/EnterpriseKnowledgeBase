<template>
  <div class="system-directory workspace-manage">
    <header class="directory-heading">
      <h2>{{ $t('views.workspace.title') }}</h2>
      <span class="directory-count">{{ filterList.length }}</span>
    </header>

    <div class="directory-toolbar">
      <div class="directory-filter" role="search" :aria-label="$t('views.workspace.title')">
        <span class="directory-label">{{ $t('common.search') }}</span>
        <el-input
          v-model="filterText"
          :aria-label="$t('views.workspace.name')"
          :placeholder="$t('common.searchBar.placeholder')"
          prefix-icon="Search"
          clearable
        />
      </div>
      <div class="directory-actions">
        <el-button
          type="primary"
          icon="Plus"
          @click="createOrUpdateWorkspace()"
          v-hasPermission="[RoleConst.ADMIN, PermissionConst.WORKSPACE_CREATE]"
        >
          {{ $t('common.create') }} {{ $t('views.workspace.title') }}
        </el-button>
      </div>
    </div>

    <div class="directory-grid">
      <el-card class="directory-card directory-list" shadow="never">
        <el-scrollbar v-loading="loading">
          <h5 class="directory-group">
            {{ $t('views.workspace.list') }}
          </h5>
          <common-list
            :data="filterList"
            @click="clickWorkspace"
            :default-active="currentWorkspace?.id"
            @mouseenter="mouseenter"
            @mouseleave="mouseId = ''"
          >
            <template #default="{ row }">
              <div class="directory-row flex-between">
                <button
                  class="directory-choice"
                  type="button"
                  :aria-pressed="row.id === currentWorkspace?.id"
                >
                  <span class="ellipsis" :title="row.name">{{ i18n_name(row.name) }}</span>
                </button>
                <div class="directory-row-menu" @click.stop v-show="mouseId === row.id">
                  <el-dropdown
                    trigger="click"
                    v-if="row.id !== 'default' && (editPermission() || deletePermission())"
                  >
                    <el-button text :aria-label="$t('common.moreSettings')">
                      <AppIcon iconName="app-more"></AppIcon>
                    </el-button>
                    <template #dropdown>
                      <el-dropdown-menu style="min-width: 80px">
                        <el-dropdown-item
                          @click.stop="createOrUpdateWorkspace(row)"
                          class="p-8"
                          v-if="editPermission()"
                        >
                          <AppIcon iconName="app-edit" class="color-secondary"></AppIcon>
                          {{ $t('common.rename') }}
                        </el-dropdown-item>
                        <el-dropdown-item
                          @click.stop="deleteWorkspace(row)"
                          class="border-t p-8"
                          v-if="deletePermission()"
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
        <template v-if="currentWorkspace?.id">
          <div class="directory-context">
            <h4>{{ i18n_name(currentWorkspace.name) }}</h4>
            <span class="directory-members">
              <el-icon><UserFilled /></el-icon>
              {{ $t('views.role.member.title') }} {{ currentWorkspace.user_count }}
            </span>
          </div>
          <Member :currentWorkspace="currentWorkspace" @refresh="refresh" />
        </template>
        <el-empty v-else-if="!loading" :description="$t('common.noData')" :image-size="72" />
      </el-card>
    </div>

    <CreateOrUpdateWorkspaceDialog ref="createOrUpdateWorkspaceDialogRef" @refresh="refresh" />
  </div>
</template>

<script lang="ts" setup>
import { onMounted, ref, watch } from 'vue'
import { t } from '@/locales'
import { i18n_name } from '@/utils/common'
import Member from './component/Member.vue'
import CreateOrUpdateWorkspaceDialog from './component/CreateOrUpdateWorkspaceDialog.vue'
import type { WorkspaceItem } from '@/api/type/workspace'
import { MsgSuccess, MsgConfirm } from '@/utils/message'
import { PermissionConst, RoleConst } from '@/utils/permission/data'
import { hasPermission } from '@/utils/permission/index'
import { loadPermissionApi } from '@/utils/dynamics-api/permission-api.ts'

const filterText = ref('')
const loading = ref(false)
const list = ref<WorkspaceItem[]>([])
const filterList = ref<WorkspaceItem[]>([]) // 搜索过滤后列表
const currentWorkspace = ref<WorkspaceItem>()

async function getWorkspace() {
  try {
    const res = await loadPermissionApi('workspace').getSystemWorkspaceList(loading)
    list.value = res.data
    filterList.value = filter(list.value, filterText.value)
  } catch (error) {
    console.error(error)
  }
}

onMounted(async () => {
  await getWorkspace()
  currentWorkspace.value = list.value[0]
})

const editPermission = () => {
  return hasPermission([RoleConst.ADMIN, PermissionConst.WORKSPACE_EDIT], 'OR')
}

const deletePermission = () => {
  return hasPermission([RoleConst.ADMIN, PermissionConst.WORKSPACE_DELETE], 'OR')
}

async function refresh(workspace?: WorkspaceItem) {
  await getWorkspace()
  const selectedId = workspace?.id ?? currentWorkspace.value?.id
  currentWorkspace.value = list.value.find((item) => item.id === selectedId) ?? list.value[0]
}

function filter(list: WorkspaceItem[], filterText: string) {
  if (!filterText.length) {
    return list
  }
  return list.filter((v: WorkspaceItem) => v.name.toLowerCase().includes(filterText.toLowerCase()))
}

watch(filterText, (val: string) => {
  filterList.value = filter(list.value, val)
})

function clickWorkspace(item: WorkspaceItem) {
  currentWorkspace.value = item
}

const createOrUpdateWorkspaceDialogRef = ref<InstanceType<typeof CreateOrUpdateWorkspaceDialog>>()

function createOrUpdateWorkspace(item?: WorkspaceItem) {
  if (item?.id === 'default') return
  createOrUpdateWorkspaceDialogRef.value?.open(item)
}

async function deleteWorkspace(item: WorkspaceItem) {
  if (!item.id || item.id === 'default') return
  const api = loadPermissionApi('workspace')
  try {
    const res = await api.deleteWorkspaceCheck(item.id, loading)
    const title = `${t('views.workspace.delete.confirmTitle')}${item.name} ?`
    if (res?.data?.can_delete !== true) {
      await MsgConfirm(title, res?.data?.message || t('common.notFound.NoService'), {
        showConfirmButton: false,
        cancelButtonText: t('common.close'),
      })
      return
    }
    await MsgConfirm(title, t('views.workspace.delete.confirmContent'), {
      confirmButtonText: t('common.confirm'),
      confirmButtonClass: 'danger',
    })
    await api.deleteWorkspace(item.id, loading)
    MsgSuccess(t('common.deleteSuccess'))
    await refresh()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') console.error(error)
  }
}
const mouseId = ref('')

function mouseenter(row: any) {
  mouseId.value = row.id
}
</script>

<style lang="scss" scoped src="../system-directory.scss"></style>
