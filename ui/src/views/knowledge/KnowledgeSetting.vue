<template>
  <div class="p-16-24">
    <h2 class="mb-16">{{ $t('common.setting') }}</h2>
    <el-card style="--el-card-padding: 0">
      <div class="knowledge-setting main-calc-height">
        <el-scrollbar>
          <div class="p-24" v-loading="loading">
            <h4 class="title-decoration-1 mb-16">
              {{ $t('common.info') }}
            </h4>
            <BaseForm ref="BaseFormRef" :data="detail" :apiType="apiType" />

            <el-form
              ref="webFormRef"
              :rules="rules"
              :model="form"
              label-position="top"
              require-asterisk-position="right"
            >
              <el-form-item :label="$t('views.knowledge.knowledgeType.label')" required>
                <el-card
                  shadow="never"
                  class="mb-8 w-full layout-bg"
                  style="line-height: 22px"
                  v-if="detail?.type === 0"
                >
                  <div class="flex align-center">
                    <el-avatar class="mr-8 avatar-blue" shape="square" :size="32">
                      <img src="@/assets/knowledge/icon_document.svg" style="width: 58%" alt="" />
                    </el-avatar>
                    <div>
                      <div>{{ $t('views.knowledge.knowledgeType.generalKnowledge') }}</div>
                      <el-text type="info"
                        >{{ $t('views.knowledge.knowledgeType.generalInfo') }}
                      </el-text>
                    </div>
                  </div>
                </el-card>
                <el-card
                  shadow="never"
                  class="mb-8 w-full layout-bg"
                  style="line-height: 22px"
                  v-if="detail?.type === 1"
                >
                  <div class="flex align-center">
                    <el-avatar class="mr-8 avatar-purple" shape="square" :size="32">
                      <img src="@/assets/knowledge/icon_web.svg" style="width: 58%" alt="" />
                    </el-avatar>
                    <div>
                      <div>{{ $t('views.knowledge.knowledgeType.webKnowledge') }}</div>
                      <el-text type="info">
                        {{ $t('views.knowledge.knowledgeType.webInfo') }}
                      </el-text>
                    </div>
                  </div>
                </el-card>
                <el-card
                  shadow="never"
                  class="mb-8 w-full layout-bg"
                  style="line-height: 22px"
                  v-if="detail?.type === 2"
                >
                  <div class="flex align-center">
                    <el-avatar
                      class="mr-8"
                      shape="square"
                      :size="32"
                      style="background: none"
                    >
                      <img src="@/assets/knowledge/logo_lark.svg" style="width: 100%" alt="" />
                    </el-avatar>
                    <div>
                      <p>
                        <el-text>{{ $t('views.knowledge.knowledgeType.larkKnowledge') }}</el-text>
                      </p>
                      <el-text type="info"
                        >{{ $t('views.knowledge.knowledgeType.larkInfo') }}
                      </el-text>
                    </div>
                  </div>
                </el-card>
                <el-card
                  shadow="never"
                  class="mb-8 w-full layout-bg"
                  style="line-height: 22px"
                  v-if="detail?.type === 4"
                >
                  <div class="flex align-center">
                    <el-avatar class="mr-8 avatar-purple" shape="square" :size="32">
                      <img src="@/assets/workflow/logo_workflow.svg" style="width: 60%" alt="" />
                    </el-avatar>
                    <div>
                      <p>
                        <el-text>{{
                          $t('views.knowledge.knowledgeType.workflowKnowledge')
                        }}</el-text>
                      </p>
                      <el-text type="info">
                        {{ $t('views.knowledge.knowledgeType.workflowInfo') }}
                      </el-text>
                    </div>
                  </div>
                </el-card>
              </el-form-item>
              <el-form-item
                :label="$t('views.knowledge.form.source_url.label')"
                prop="source_url"
                v-if="detail?.type === 1"
              >
                <el-input
                  v-model="form.source_url"
                  :placeholder="$t('views.knowledge.form.source_url.placeholder')"
                  @blur="form.source_url = form.source_url.trim()"
                />
              </el-form-item>
              <el-form-item
                :label="$t('views.knowledge.form.selector.label')"
                v-if="detail?.type === 1"
              >
                <el-input
                  v-model="form.selector"
                  :placeholder="$t('views.knowledge.form.selector.placeholder')"
                  @blur="form.selector = form.selector.trim()"
                />
              </el-form-item>
              <el-form-item label="App ID" prop="app_id" v-if="detail?.type === 2">
                <el-input
                  v-model="form.app_id"
                  :placeholder="
                    $t('views.application.applicationAccess.larkSetting.appIdPlaceholder')
                  "
                />
              </el-form-item>
              <el-form-item label="App Secret" prop="app_id" v-if="detail?.type === 2">
                <el-input
                  v-model="form.app_secret"
                  type="password"
                  show-password
                  :placeholder="
                    $t('views.application.applicationAccess.larkSetting.appSecretPlaceholder')
                  "
                />
              </el-form-item>
              <el-form-item label="Folder Token" prop="folder_token" v-if="detail?.type === 2">
                <el-input
                  v-model="form.folder_token"
                  :placeholder="
                    $t('views.application.applicationAccess.larkSetting.folderTokenPlaceholder')
                  "
                />
              </el-form-item>

              <div v-if="detail?.type === 0">
                <h4 class="title-decoration-1 mb-16">
                  {{ $t('common.otherSetting') }}
                </h4>
                <el-form-item :label="$t('views.knowledge.form.file_count_limit.label')">
                  <el-slider
                    v-model="form.file_count_limit"
                    show-input
                    :show-input-controls="false"
                    :min="1"
                    :max="1000"
                    class="custom-slider"
                  />
                </el-form-item>
                <el-form-item>
                  <template #label>
                    <div class="flex align-center">
                      <span class="mr-4"
                        >{{ $t('views.knowledge.form.file_size_limit.label') }}
                      </span>
                      <el-tooltip
                        effect="dark"
                        :content="$t('views.knowledge.form.file_size_limit.placeholder')"
                        placement="right"
                      >
                        <AppIcon iconName="app-warning" class="app-warning-icon"></AppIcon>
                      </el-tooltip>
                    </div>
                  </template>
                  <el-slider
                    v-model="form.file_size_limit"
                    show-input
                    :show-input-controls="false"
                    :min="1"
                    :max="1000"
                    class="custom-slider"
                  />
                </el-form-item>
              </div>
              <section v-if="supportsRetrieval" class="retrieval-settings">
                <h4 class="title-decoration-1 mb-8">{{ $t('views.knowledge.retrieval.title') }}</h4>
                <el-text v-if="!retrieval" type="warning">
                  {{ $t('views.knowledge.retrieval.invalid') }}
                </el-text>
                <template v-else>
                  <p class="mb-8">{{ $t('views.knowledge.retrieval.hint') }}</p>
                  <el-text type="info">{{ $t('views.knowledge.retrieval.format') }}</el-text>
                  <div v-for="(pair, i) in retrieval.pairs" :key="i" class="mt-16">
                    <div class="flex-between mb-8">
                      <strong>{{ $t('views.knowledge.retrieval.group', { row: i + 1 }) }}</strong>
                      <el-button
                        v-if="canEdit"
                        link
                        type="danger"
                        @click="retrieval?.pairs.splice(i, 1)"
                      >
                        {{ $t('common.remove') }}
                      </el-button>
                    </div>
                    <el-row :gutter="16">
                      <el-col v-for="field in anchors" :key="field" :xs="24" :sm="12">
                        <el-form-item :label="$t('views.knowledge.retrieval.' + field)">
                          <el-input
                            v-model="pair[field]"
                            type="textarea"
                            :autosize="{ minRows: 2, maxRows: 6 }"
                            :placeholder="$t('views.knowledge.retrieval.' + field + 'Example')"
                            :readonly="!canEdit"
                          />
                        </el-form-item>
                      </el-col>
                    </el-row>
                  </div>
                  <div v-if="canEdit" class="mt-8">
                    <el-button
                      :disabled="retrieval.pairs.length >= MAX_ALIAS_PAIRS"
                      @click="retrieval?.pairs.push({ entity: '', topic: '' })"
                    >
                      {{ $t('views.knowledge.retrieval.add') }}
                      ({{ retrieval.pairs.length }}/{{ MAX_ALIAS_PAIRS }})
                    </el-button>
                  </div>
                  <el-checkbox v-model="retrieval.compound" :disabled="!canEdit" class="mt-8">
                    {{ $t('views.knowledge.retrieval.compound') }}
                  </el-checkbox>
                  <p>
                    <el-text type="info">{{
                      $t('views.knowledge.retrieval.compoundHint')
                    }}</el-text>
                  </p>
                  <p v-if="showErrors && retrievalError" role="alert" class="mt-8">
                    <el-text type="danger">{{ retrievalError }}</el-text>
                  </p>
                </template>
              </section>
            </el-form>
            <div class="text-right">
              <el-button @click="submit" type="primary" v-if="canEdit">
                {{ $t('common.save') }}
              </el-button>
            </div>
          </div>
        </el-scrollbar>
      </div>
    </el-card>
  </div>
</template>
<script setup lang="ts">
import { ref, onMounted, reactive, computed } from 'vue'
import { isEqual } from 'lodash'
import {
  MAX_ALIAS_PAIRS,
  prepareRetrieval,
  readRetrieval,
  type RetrievalDraft,
} from './retrieval-settings'
import { useRoute } from 'vue-router'
import BaseForm from '@/views/knowledge/component/BaseForm.vue'
import { MsgSuccess, MsgConfirm } from '@/utils/message'
import { t } from '@/locales'
import permissionMap from '@/permission'

import { loadSharedApi } from '@/utils/dynamics-api/shared-api'

const route = useRoute()
const {
  params: { id, folderId },
} = route as any

const apiType = computed(() => {
  if (route.path.includes('shared')) {
    return 'systemShare'
  } else if (route.path.includes('resource-management')) {
    return 'systemManage'
  } else {
    return 'workspace'
  }
})

const permissionPrecise = computed(() => {
  return permissionMap['knowledge'][apiType.value]
})

const isShared = computed(() => {
  return folderId === 'share'
})

const webFormRef = ref()
const BaseFormRef = ref()
const loading = ref(false)
const detail = ref<any>({})
const cloneModelId = ref('')
const canEdit = computed(() => !route.path.includes('share/') && permissionPrecise.value.edit(id))
const supportsRetrieval = computed(() => detail.value?.type === 0 || detail.value?.type === 1)
const anchors = ['entity', 'topic'] as const
const retrieval = ref<RetrievalDraft | null>(null)
const showErrors = ref(false)

const form = ref<any>({
  source_url: '',
  selector: '',
  app_id: '',
  app_secret: '',
  folder_token: '',
  file_count_limit: 50,
  file_size_limit: 100,
})

const prepared = computed(() =>
  retrieval.value
    ? prepareRetrieval(
        retrieval.value,
        detail.value.type === 1 ? form.value : (detail.value.meta ?? {}),
      )
    : null,
)
const retrievalError = computed(() => {
  const error = prepared.value?.error
  if (!error) return ''
  const reason = t('views.knowledge.retrieval.' + error.reason)
  if (!('anchor' in error)) return reason
  return t('views.knowledge.retrieval.problem', {
    row: error.row,
    field: t('views.knowledge.retrieval.' + error.anchor),
    reason,
  })
})

const rules = reactive({
  source_url: [
    {
      required: true,
      message: t('views.knowledge.form.source_url.requiredMessage'),
      trigger: 'blur',
    },
  ],
  app_id: [
    {
      required: true,
      message: t('views.application.applicationAccess.larkSetting.appIdPlaceholder'),
      trigger: 'blur',
    },
  ],
  app_secret: [
    {
      required: true,
      message: t('views.application.applicationAccess.larkSetting.appSecretPlaceholder'),
      trigger: 'blur',
    },
  ],
  folder_token: [
    {
      required: true,
      message: t('views.application.applicationAccess.larkSetting.folderTokenPlaceholder'),
      trigger: 'blur',
    },
  ],
})

async function submit() {
  if (!canEdit.value || loading.value) return
  showErrors.value = true
  if (retrievalError.value) return
  if (await BaseFormRef.value?.validate()) {
    await webFormRef.value.validate(async (valid: any) => {
      if (valid) {
        const obj = {
          file_count_limit: form.value.file_count_limit,
          file_size_limit: form.value.file_size_limit,
          ...BaseFormRef.value.form,
        }
        if (detail.value.type === 1 || detail.value.type === 2) {
          obj.meta = prepared.value?.meta ?? form.value
        } else if (prepared.value?.meta && !isEqual(prepared.value.meta, detail.value.meta ?? {})) {
          obj.meta = prepared.value.meta
        }
        const rebuild = cloneModelId.value !== obj.embedding_model_id
        if (rebuild) {
          const confirmed = await MsgConfirm(
            t('common.tip'),
            t('views.knowledge.tip.updateModeMessage'),
            {
              confirmButtonText: t('views.knowledge.setting.vectorization'),
            },
          ).catch(() => false)
          if (!confirmed) return
        }
        const api = loadSharedApi({ type: 'knowledge', systemType: apiType.value })
        if (detail.value.type === 2) {
          await api.putLarkKnowledge(id, obj, loading)
        } else {
          await api.putKnowledge(id, obj, loading)
        }
        if (obj.meta) detail.value.meta = obj.meta
        if (rebuild) await api.putReEmbeddingKnowledge(id)
        cloneModelId.value = obj.embedding_model_id
        showErrors.value = false
        MsgSuccess(t('common.saveSuccess'))
      }
    })
  }
}

function getDetail() {
  loadSharedApi({ type: 'knowledge', isShared: isShared.value, systemType: apiType.value })
    .getKnowledgeDetail(id, loading)
    .then((res: any) => {
      detail.value = res.data
      retrieval.value = supportsRetrieval.value ? readRetrieval(res.data.meta ?? {}) : null
      cloneModelId.value = res.data?.embedding_model_id
      if (detail.value?.type === 0) {
        form.value.file_count_limit = res.data.file_count_limit
        form.value.file_size_limit = res.data.file_size_limit
      }
      if (detail.value?.type === 1 || detail.value?.type === 2) {
        form.value = { ...res.data.meta }
      }
    })
}

onMounted(() => {
  getDetail()
})
</script>
<style lang="scss" scoped>
.knowledge-setting {
  width: 70%;
  margin: 0 auto;
}
</style>
