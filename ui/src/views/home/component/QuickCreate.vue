<template>
  <section class="quick-create" v-if="Object.values(canCreate).some(Boolean)">
    <h2 class="home-section-title">{{ $t('home.quickCreate') }}</h2>
    <div class="quick-create-grid" v-loading.fullscreen.lock="importLoading">
      <div class="quick-create-item" v-if="canCreate.application">
        <el-dropdown
          :trigger="['hover', 'click']"
          class="w-full"
          @visible-change="(visible: boolean) => handleVisibleChange('application', visible)"
        >
          <button
            type="button"
            class="quick-create-card"
            :class="{ 'is-open': isDropdownVisible === 'application' }"
            :title="$t('home.createAgentDescribe')"
          >
            <svg
              class="create-symbol"
              viewBox="0 0 64 64"
              fill="none"
              stroke="currentColor"
              stroke-width="3.25"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="10" y="22" width="44" height="31" rx="5" />
              <path
                d="M10 29H5a3 3 0 0 0-3 3v10a3 3 0 0 0 3 3h5m44-16h5a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3h-5M32 22V11"
              />
              <circle cx="32" cy="6" r="5" />
              <circle cx="22" cy="37" r="2" fill="currentColor" />
              <circle cx="42" cy="37" r="2" fill="currentColor" />
            </svg>
            <span>{{ $t('home.createAgent') }}</span>
            <svg
              class="arrow-icon"
              viewBox="0 0 28 28"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
            >
              <path d="M4 24 24 4M10 4h14v14" />
            </svg>
          </button>
          <template #dropdown>
            <el-dropdown-menu class="create-dropdown">
              <el-dropdown-item @click="openCreateApplicationDialog('SIMPLE')">
                <div class="flex">
                  <el-avatar shape="square" class="avatar-blue mt-4" :size="32">
                    <img
                      src="@/assets/application/icon_simple_application.svg"
                      style="width: 65%"
                      alt=""
                    />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">
                      {{ $t('views.application.simpleAgent') }}
                    </div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.application.simplePlaceholder') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateApplicationDialog('WORK_FLOW')">
                <div class="flex">
                  <el-avatar shape="square" class="avatar-orange mt-4" :size="32">
                    <img
                      src="@/assets/application/icon_workflow_application.svg"
                      style="width: 65%"
                      alt=""
                    />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">{{ $t('views.application.AdvancedAgent') }}</div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.application.advancedPlaceholder') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-upload
                class="import-button"
                ref="ApplicationUploadRef"
                :file-list="[]"
                action="#"
                multiple
                :auto-upload="false"
                :show-file-list="false"
                :limit="1"
                :on-change="(file: any, fileList: any) => importApplication(file)"
              >
                <el-dropdown-item>
                  <div class="flex align-center w-full">
                    <el-avatar shape="square" :size="32" style="background: none">
                      <img src="@/assets/icon_import.svg" alt="" />
                    </el-avatar>
                    <div class="pre-wrap ml-8">
                      <div class="lighter">
                        {{ $t('views.application.importApplication') }}
                      </div>
                    </div>
                  </div>
                </el-dropdown-item>
              </el-upload>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
      <div class="quick-create-item" v-if="canCreate.knowledge">
        <el-dropdown
          :trigger="['hover', 'click']"
          class="w-full"
          @visible-change="(visible: boolean) => handleVisibleChange('knowledge', visible)"
        >
          <button
            type="button"
            class="quick-create-card"
            :class="{ 'is-open': isDropdownVisible === 'knowledge' }"
            :title="$t('home.createKnowledgeDescribe')"
          >
            <svg
              class="create-symbol"
              viewBox="0 0 64 64"
              fill="none"
              stroke="currentColor"
              stroke-width="3.25"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <path
                d="M32 17c-8-5-17-6-26-2v34c9-4 18-3 26 2 8-5 17-6 26-2V15c-9-4-18-3-26 2Zm0 0v34"
              />
            </svg>
            <span>{{ $t('home.createKnowledge') }}</span>
            <svg
              class="arrow-icon"
              viewBox="0 0 28 28"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
            >
              <path d="M4 24 24 4M10 4h14v14" />
            </svg>
          </button>
          <template #dropdown>
            <el-dropdown-menu class="create-dropdown">
              <el-dropdown-item @click="openCreateKnowledgeDialog(CreateKnowledgeDialog)">
                <div class="flex">
                  <el-avatar class="avatar-blue mt-4" shape="square" :size="32">
                    <img src="@/assets/knowledge/icon_document.svg" style="width: 58%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">
                      {{ $t('views.knowledge.knowledgeType.generalKnowledge') }}
                    </div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.knowledge.knowledgeType.generalInfo') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateKnowledgeDialog(CreateWebKnowledgeDialog)">
                <div class="flex">
                  <el-avatar class="avatar-purple mt-4" shape="square" :size="32">
                    <img src="@/assets/knowledge/icon_web.svg" style="width: 58%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">
                      {{ $t('views.knowledge.knowledgeType.webKnowledge') }}
                    </div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.knowledge.knowledgeType.webInfo') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item
                @click="openCreateKnowledgeDialog(CreateLarkKnowledgeDialog)"
                v-if="user.isPE() || user.isEE()"
              >
                <div class="flex">
                  <el-avatar
                    class="avatar-purple mt-4"
                    shape="square"
                    :size="32"
                    style="background: none"
                  >
                    <img src="@/assets/knowledge/logo_lark.svg" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">
                      {{ $t('views.knowledge.knowledgeType.larkKnowledge') }}
                    </div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.knowledge.knowledgeType.larkInfo') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateKnowledgeDialog(CreateWorkflowKnowledgeDialog)">
                <div class="flex">
                  <el-avatar class="avatar-purple mt-4" shape="square" :size="32">
                    <img src="@/assets/workflow/logo_workflow.svg" style="width: 60%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">
                      {{ $t('views.knowledge.knowledgeType.workflowKnowledge') }}
                    </div>
                    <el-text type="info" size="small" class="color-secondary"
                      >{{ $t('views.knowledge.knowledgeType.workflowInfo') }}
                    </el-text>
                  </div>
                </div>
              </el-dropdown-item>
              <el-upload
                ref="importKnowledgeUploadRef"
                :file-list="[]"
                action="#"
                multiple
                :auto-upload="false"
                :show-file-list="false"
                :limit="1"
                accept=".zip"
                :on-change="(file: any) => importKnowledgeBundle(file)"
                class="import-button"
              >
                <el-dropdown-item>
                  <div class="flex align-center w-full">
                    <el-avatar shape="square" :size="32" style="background: none">
                      <img src="@/assets/icon_import.svg" alt="" />
                    </el-avatar>
                    <div class="pre-wrap ml-8">
                      <div class="lighter">{{ $t('common.importCreate') }}</div>
                    </div>
                  </div>
                </el-dropdown-item>
              </el-upload>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
      <div class="quick-create-item" v-if="canCreate.tool">
        <el-dropdown
          :trigger="['hover', 'click']"
          class="w-full"
          @visible-change="(visible: boolean) => handleVisibleChange('tool', visible)"
        >
          <button
            type="button"
            class="quick-create-card"
            :class="{ 'is-open': isDropdownVisible === 'tool' }"
            :title="$t('home.createToolDescribe')"
          >
            <svg
              class="create-symbol"
              viewBox="0 0 64 64"
              fill="none"
              stroke="currentColor"
              stroke-width="3.25"
              stroke-linecap="round"
              stroke-linejoin="round"
              aria-hidden="true"
            >
              <rect x="5" y="18" width="54" height="38" rx="4" />
              <path d="M21 18v-6q0-4 4-4h14q4 0 4 4v6M5 32h22v4q0 2 2 2h6q2 0 2-2v-4h22" />
            </svg>
            <span>{{ $t('home.createTool') }}</span>
            <svg
              class="arrow-icon"
              viewBox="0 0 28 28"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
            >
              <path d="M4 24 24 4M10 4h14v14" />
            </svg>
          </button>
          <template #dropdown>
            <el-dropdown-menu class="create-dropdown">
              <el-dropdown-item @click="openCreateToolDialog()">
                <div class="flex align-center">
                  <el-avatar class="avatar-green" shape="square" :size="32">
                    <img src="@/assets/tool/icon_tool.svg" style="width: 58%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">{{ $t('views.tool.title') }}</div>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateWorkflowDialog()">
                <div class="flex align-center">
                  <el-avatar class="avatar-green mt-4" shape="square" :size="32">
                    <img src="@/assets/workflow/logo_workflow.svg" style="width: 60%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">{{ $t('workflow.workflow') }}</div>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateSkillDialog()">
                <div class="flex align-center">
                  <el-avatar shape="square" :size="32">
                    <img src="@/assets/tool/icon_skill.svg" style="width: 58%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">Skills</div>
                  </div>
                </div>
              </el-dropdown-item>
              <el-dropdown-item @click="openCreateMcpDialog()">
                <div class="flex align-center">
                  <el-avatar shape="square" :size="32">
                    <img src="@/assets/tool/icon_mcp.svg" style="width: 75%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">MCP</div>
                  </div>
                </div>
              </el-dropdown-item>

              <el-dropdown-item @click="openCreateDataSourceDialog()">
                <div class="flex align-center">
                  <el-avatar class="avatar-purple" shape="square" :size="32">
                    <img src="@/assets/tool/icon_datasource.svg" style="width: 58%" alt="" />
                  </el-avatar>
                  <div class="pre-wrap ml-8">
                    <div class="lighter">{{ $t('views.tool.dataSource.title') }}</div>
                  </div>
                </div>
              </el-dropdown-item>
              <el-upload
                ref="ToolUploadRef"
                :file-list="[]"
                action="#"
                multiple
                :auto-upload="false"
                :show-file-list="false"
                :limit="1"
                :on-change="(file: any, fileList: any) => importTool(file)"
                class="import-button"
              >
                <el-dropdown-item>
                  <div class="flex align-center w-full">
                    <el-avatar shape="square" :size="32" style="background: none">
                      <img src="@/assets/icon_import.svg" alt="" />
                    </el-avatar>
                    <div class="pre-wrap ml-8">
                      <div class="lighter">{{ $t('common.importCreate') }}</div>
                    </div>
                  </div>
                </el-dropdown-item>
              </el-upload>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
      <div class="quick-create-item" v-if="canCreate.model">
        <button
          type="button"
          class="quick-create-card"
          @click="openCreateModel(allObj)"
          :title="$t('home.createModelDescribe')"
        >
          <svg
            class="create-symbol"
            viewBox="0 0 64 64"
            fill="none"
            stroke="currentColor"
            stroke-width="3.25"
            stroke-linecap="round"
            stroke-linejoin="round"
            aria-hidden="true"
          >
            <path d="m32 5 23 13v26L32 57 9 44V18L32 5Zm0 26 23-13M9 18l23 13v26" />
          </svg>
          <span>{{ $t('home.createModel') }}</span>
          <svg
            class="arrow-icon"
            viewBox="0 0 28 28"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
          >
            <path d="M4 24 24 4M10 4h14v14" />
          </svg>
        </button>
      </div>
    </div>
  </section>
  <!-- 智能体dialog -->
  <CreateApplicationDialog ref="CreateApplicationDialogRef" />

  <!-- 知识库dialog -->
  <component :is="currentCreateDialog" ref="CreateKnowledgeDialogRef" />
  <!-- 工具Drawer-->
  <ToolFormDrawer ref="ToolFormDrawerRef" @refresh="toolRefresh" :title="ToolDrawertitle" />
  <WorkflowFormDialog
    ref="workflowFormDialogRef"
    :title="workflowFormDialogTitle"
  ></WorkflowFormDialog>
  <SkillToolFormDrawer
    ref="SkillToolFormDrawerRef"
    @refresh="toolRefresh"
    :title="SkillToolDrawertitle"
  />
  <McpToolFormDrawer
    ref="McpToolFormDrawerRef"
    @refresh="toolRefresh"
    :title="McpToolDrawertitle"
  />
  <DataSourceToolFormDrawer
    ref="DataSourceToolFormDrawerRef"
    @refresh="toolRefresh"
    :title="DataSourceToolDrawertitle"
  />
  <!-- 模型dialog-->
  <CreateModelDialog
    ref="createModelRef"
    @submit="modelRefresh"
    @change="openCreateModel($event)"
  ></CreateModelDialog>

  <SelectProviderDialog
    ref="selectProviderRef"
    @change="(provider, modelType) => openCreateModel(provider, modelType)"
  ></SelectProviderDialog>
</template>
<script setup lang="ts">
import { ref, shallowRef, nextTick, computed } from 'vue'
import CreateApplicationDialog from '@/views/application/component/CreateApplicationDialog.vue'
import ApplicationApi from '@/api/application/application'
import CreateKnowledgeDialog from '@/views/knowledge/create-component/CreateKnowledgeDialog.vue'
import CreateWebKnowledgeDialog from '@/views/knowledge/create-component/CreateWebKnowledgeDialog.vue'
import CreateLarkKnowledgeDialog from '@/views/knowledge/create-component/CreateLarkKnowledgeDialog.vue'
import CreateWorkflowKnowledgeDialog from '@/views/knowledge/create-component/CreateWorkflowKnowledgeDialog.vue'
import knowledgeApi from '@/api/knowledge/knowledge'
import ToolFormDrawer from '@/views/tool/ToolFormDrawer.vue'
import WorkflowFormDialog from '@/views/tool/WorkflowFormDialog.vue'
import McpToolFormDrawer from '@/views/tool/McpToolFormDrawer.vue'
import SkillToolFormDrawer from '@/views/tool/SkillToolFormDrawer.vue'
import DataSourceToolFormDrawer from '@/views/tool/DataSourceToolFormDrawer.vue'
import toolApi from '@/api/tool/tool'
import CreateModelDialog from '@/views/model/component/CreateModelDialog.vue'
import SelectProviderDialog from '@/views/model/component/SelectProviderDialog.vue'
import type { Provider, Model } from '@/api/type/model'
import { allObj } from '@/views/model/component/data'
import { MsgSuccess, MsgConfirm, MsgError } from '@/utils/message'
import { useRouter, useRoute } from 'vue-router'
import useStore from '@/stores'
import { t } from '@/locales'
import permissionMap from '@/permission'
const { user, tool } = useStore()
const router = useRouter()
const props = defineProps({
  data: {
    type: Array,
    default: () => [],
  },
  tokenUsage: {
    type: Array,
    default: () => [],
  },
  topQuestions: {
    type: Array,
    default: () => [],
  },
})

const canCreate = computed(() => ({
  application: permissionMap.application.workspace.create(),
  knowledge: permissionMap.knowledge.workspace.create(),
  tool: permissionMap.tool.workspace.create(),
  model: permissionMap.model.workspace.create(),
}))

const importLoading = ref(false)

// 智能体快捷方式

const isDropdownVisible = ref('')

const handleVisibleChange = (val: string, visible: boolean) => {
  isDropdownVisible.value = visible ? val : ''
}
const CreateApplicationDialogRef = ref()

function openCreateApplicationDialog(type?: string) {
  CreateApplicationDialogRef.value.open(user.getWorkspaceId() ?? 'default', type)
}
const ApplicationUploadRef = ref()
const importApplication = (file: any) => {
  const formData = new FormData()
  formData.append('file', file.raw, file.name)
  ApplicationUploadRef.value.clearFiles()
  ApplicationApi.importApplication(user.getWorkspaceId() ?? 'default', formData)
    .then(async (res: any) => {
      if (res?.data) {
        user.profile()
        router.push({ path: `/application` })
      }
    })
    .catch((e) => {
      if (e.code === 400) {
        MsgConfirm(t('common.tip'), t('views.application.tip.professionalMessage'), {
          cancelButtonText: t('common.confirm'),
          confirmButtonText: t('common.professional'),
        }).then(() => {
          window.open('https://kline.local/pricing.html', '_blank')
        })
      }
    })
}

// 知识库快捷方式
const CreateKnowledgeDialogRef = ref()
const currentCreateDialog = shallowRef<any>(null)

function openCreateKnowledgeDialog(data: any) {
  currentCreateDialog.value = data
  nextTick(() => {
    CreateKnowledgeDialogRef.value.open({ id: user.getWorkspaceId() ?? 'default' })
  })
}

const importKnowledgeUploadRef = ref()

function importKnowledgeBundle(file: any) {
  const formData = new FormData()
  formData.append('file', file.raw)
  const folderId = user.getWorkspaceId() ?? 'default'
  formData.append('folder_id', folderId)
  importKnowledgeUploadRef.value.clearFiles()

  knowledgeApi
    .importKnowledgeBundle(formData, importLoading)
    .then(async (res: any) => {
      if (res?.data) {
        const knowledgeId = res.data.knowledge_id
        const knowledgeType = res.data.type
        const folderId = user.getWorkspaceId() ?? 'default'
        await user.profile()
        router.push({
          path: `/knowledge/${knowledgeId}/${folderId}/${knowledgeType}/document`,
          query: { imported: 'true' },
        })
      }
    })
    .catch((e: any) => {
      if (e.code === 400) {
        MsgConfirm(t('common.tip'), t('views.application.tip.professionalMessage'), {
          cancelButtonText: t('common.confirm'),
          confirmButtonText: t('common.professional'),
        }).then(() => {
          window.open('https://kline.local/pricing.html', '_blank')
        })
      }
    })
}

// 工具快捷方式
const ToolUploadRef = ref()

function importTool(file: any) {
  const formData = new FormData()
  formData.append('file', file.raw, file.name)
  formData.append('folder_id', user.getWorkspaceId() ?? 'default')
  ToolUploadRef.value.clearFiles()
  toolApi
    .postImportTool(formData, importLoading)
    .then(async (res: any) => {
      if (res?.data) {
        tool.setToolList([])
        return user.profile().then(() => {
          router.push({ path: `/tool` })
        })
      }
    })
    .catch((e: any) => {
      if (e.code === 400) {
        MsgConfirm(t('common.tip'), t('views.application.tip.professionalMessage'), {
          cancelButtonText: t('common.confirm'),
          confirmButtonText: t('common.professional'),
        }).then(() => {
          window.open('https://kline.local/pricing.html', '_blank')
        })
      }
    })
}
const ToolFormDrawerRef = ref()
const ToolDrawertitle = ref('')
function openCreateToolDialog() {
  ToolDrawertitle.value = t('views.tool.createTool')
  ToolFormDrawerRef.value.open()
}

function toolRefresh() {
  router.push({ path: `/tool` })
}

const workflowFormDialogRef = ref<InstanceType<typeof WorkflowFormDialog>>()
const workflowFormDialogTitle = ref('')
const openCreateWorkflowDialog = () => {
  workflowFormDialogTitle.value = t('views.tool.toolWorkflow.creatToolWorkflow')
  workflowFormDialogRef.value?.open()
}
const SkillToolFormDrawerRef = ref()
const SkillToolDrawertitle = ref('')
function openCreateSkillDialog() {
  SkillToolDrawertitle.value = t('views.tool.skill.createSkillTool')
  SkillToolFormDrawerRef.value.open()
}
const McpToolDrawertitle = ref('')
const McpToolFormDrawerRef = ref()
function openCreateMcpDialog() {
  McpToolDrawertitle.value = t('views.tool.mcp.createMcpTool')
  McpToolFormDrawerRef.value.open()
}
const DataSourceToolDrawertitle = ref('')
const DataSourceToolFormDrawerRef = ref()
function openCreateDataSourceDialog() {
  DataSourceToolFormDrawerRef.value.open()
}

// 模型快捷方式
const createModelRef = ref<InstanceType<typeof CreateModelDialog>>()
const selectProviderRef = ref<InstanceType<typeof SelectProviderDialog>>()
const openCreateModel = (provider?: Provider, model_type?: string) => {
  if (provider && provider.provider) {
    createModelRef.value?.open(provider, model_type)
  } else {
    selectProviderRef.value?.open()
  }
}
function modelRefresh() {
  router.push({ path: `/model` })
}
</script>
<style lang="scss" scoped>
.quick-create {
  margin-bottom: clamp(26px, 2.71vw, 46px);
}
.quick-create-grid {
  display: grid;
  grid-template-columns: 0.983fr 1.036fr 1.034fr 0.947fr;
  margin-top: clamp(16px, 1.58vw, 27px);
}
.quick-create-item {
  min-width: 0;
  display: flex;
  position: relative;
  & + .quick-create-item {
    border-inline-start: 2px solid var(--home-line);
  }
  &:first-child .quick-create-card {
    padding-left: clamp(6px, 0.8vw, 14px);
  }
  &:last-child .quick-create-card {
    padding-right: clamp(10px, 1.25vw, 20px);
  }
  :deep(.el-dropdown) {
    display: flex;
    width: 100%;
    min-width: 0;
  }
}
.quick-create-card {
  cursor: pointer;
  display: flex;
  align-items: center;
  text-align: left;
  gap: clamp(9px, 1.08vw, 18px);
  padding: 0 var(--home-indent) 0 clamp(12px, 2.82vw, 46px);
  width: 100%;
  margin: 0;
  min-width: 0;
  min-height: clamp(52px, 4.23vw, 70px);
  font: inherit;
  font-size: var(--home-label);
  font-weight: 700;
  line-height: 1.28;
  letter-spacing: 0.02em;
  color: var(--home-ink);
  background: none;
  border: 0;
  transition: color 0.16s;
  span {
    min-width: 0;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  &:hover,
  &.is-open,
  &:focus-visible {
    color: var(--kline-admin-primary, #ba1711);
  }
  &:focus-visible {
    outline: 2px solid currentColor !important;
    outline-offset: -2px;
  }
}
.create-symbol {
  color: var(--home-accent);
  width: clamp(38px, 4.23vw, 70px);
  aspect-ratio: 1;
  flex: none;
  transform: translateY(-4%);
}
.arrow-icon {
  width: 1em;
  aspect-ratio: 1;
  margin-left: auto;
  flex: none;
}
@media (min-width: 961px) and (max-width: 1250px) {
  .quick-create-card {
    padding-inline: 1.8vw;
    font-size: clamp(17px, 1.82vw, 22px);
    gap: 0.8vw;
  }
}
@media (max-width: 960px) {
  .quick-create-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 20px;
  }
  .quick-create-item:nth-child(odd) {
    border-inline-start: 0;
    .quick-create-card {
      padding-left: 0;
    }
  }
  .quick-create-item:nth-child(even) .quick-create-card {
    padding-right: 0;
  }
}
@media (max-width: 610px) {
  .quick-create-grid {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 0;
  }
  .quick-create-item.quick-create-item {
    border: 0;
    & + .quick-create-item {
      border-top: 1px solid var(--home-line);
    }
    .quick-create-card {
      padding: 9px 4px;
      gap: 16px;
    }
  }
  .create-symbol {
    width: 36px;
    transform: none;
  }
}
</style>
