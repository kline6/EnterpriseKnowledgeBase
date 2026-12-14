<template>
  <div class="upload-document p-12-24">
    <div class="flex align-center mb-16">
      <back-button @click="back" style="margin-left: -4px"></back-button>
      <h3 style="display: inline-block">
        {{ $t(reparsing ? 'views.document.setting.reparse' : 'views.document.uploadDocument') }}
      </h3>
    </div>
    <el-card style="--el-card-padding: 0">
      <div class="upload-document__main flex" v-loading="loading">
        <div class="upload-document__component main-calc-height">
          <el-scrollbar>
            <el-alert
              v-if="reparsing"
              :title="$t('views.document.upload.reparseHint')"
              type="info"
              :closable="false"
              show-icon
            />
            <div v-if="hasPdf && active < 2" class="ocr-language">
              <span>{{ $t('views.document.upload.ocrPicker') }}</span>
              <el-select
                v-model="ocrLanguage"
                :aria-label="$t('views.document.upload.ocrPicker')"
                :disabled="loading || !!SetRulesRef?.loading"
                style="width: 260px; max-width: 100%"
              >
                <el-option value="auto" :label="$t('views.document.upload.ocrAuto')" />
                <el-option
                  value="zh-Hans"
                  :label="
                    $t('views.document.upload.ocrSimplified') +
                    ' + ' +
                    $t('views.document.upload.ocrEnglish')
                  "
                />
                <el-option
                  value="zh-Hant"
                  :label="
                    $t('views.document.upload.ocrTraditional') +
                    ' + ' +
                    $t('views.document.upload.ocrEnglish')
                  "
                />
                <el-option value="en" :label="$t('views.document.upload.ocrEnglish')" />
              </el-select>
            </div>
            <template v-if="active === 0">
              <div class="upload-component p-24">
                <!-- 上传文档 -->
                <UploadComponent ref="UploadComponentRef" />
              </div>
            </template>
            <template v-else-if="active === 1">
              <SetRules ref="SetRulesRef" :ocr-language="hasPdf ? ocrLanguage : 'auto'" />
            </template>
            <template v-else-if="active === 2">
              <ResultSuccess :data="successInfo" />
            </template>
          </el-scrollbar>
        </div>
      </div>
    </el-card>
    <div class="upload-document__footer text-right border-t" v-if="active !== 2">
      <el-text v-if="submitFailed" role="alert" type="danger" class="mr-12">
        {{ $t('views.document.upload.submitFailed') }}
      </el-text>
      <el-button @click="router.go(-1)" :disabled="SetRulesRef?.loading || loading">{{
        $t('common.cancel')
      }}</el-button>
      <el-button @click="prev" v-if="active === 1 && !reparsing" :disabled="SetRulesRef?.loading || loading">{{
        $t('common.steps.prev')
      }}</el-button>
      <el-button
        @click="next"
        type="primary"
        v-if="active === 0"
        :disabled="loading || uploadComponentUploading || !!UploadComponentRef?.errorCount"
      >
        {{
          documentsType === 'txt' ? $t('common.steps.next') : $t('views.document.buttons.import')
        }}
      </el-button>
      <el-button
        @click="submit"
        type="primary"
        v-if="active === 1"
        :disabled="loading || !SetRulesRef?.canImport"
      >
        {{ $t(reparsing ? 'views.document.upload.reparseSave' : 'views.document.buttons.import') }}
      </el-button>
    </div>
  </div>
</template>
<script setup lang="ts">
import { ref, computed, onUnmounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import SetRules from './upload/SetRules.vue'
import ResultSuccess from './upload/ResultSuccess.vue'
import UploadComponent from './upload/UploadComponent.vue'
import { loadSharedApi } from '@/utils/dynamics-api/shared-api'
import { MsgConfirm, MsgError, MsgSuccess } from '@/utils/message'
import { t } from '@/locales'
import useStore from '@/stores'
const { knowledge } = useStore()
const documentsFiles = computed(() => knowledge.documentsFiles)
const documentsType = computed(() => knowledge.documentsType)
const reparsing = documentsType.value === 'pdf-reparse'
const hasPdf = computed(
  () =>
    (reparsing || documentsType.value === 'txt') &&
    documentsFiles.value.some((item) => /\.pdf$/i.test(item.name)),
)
const ocrLanguage = ref('auto')
watch(hasPdf, (present) => {
  if (!present) ocrLanguage.value = 'auto'
})

const router = useRouter()
const route = useRoute()
const {
  params: { folderId, type },
  query: { id },
  /*
  id为knowledgeID，有id的是上传文档; type为知识库类型的类型
  folderId 可以区分 resource-management shared还是 workspace
  */
} = route

const apiType = computed(() => {
  if (route.path.includes('shared')) {
    return 'systemShare'
  } else if (route.path.includes('resource-management')) {
    return 'systemManage'
  } else {
    return 'workspace'
  }
})

const SetRulesRef = ref()
const UploadComponentRef = ref()

const loading = ref(false)
const submitFailed = ref(false)
const active = ref(reparsing ? 1 : 0)
const successInfo = ref<any>(null)
const uploadComponentUploading = computed(() => UploadComponentRef.value?.uploadingCount > 0)
async function next() {
  if (loading.value || uploadComponentUploading.value || UploadComponentRef.value?.errorCount)
    return
  if (!documentsFiles.value?.length) {
    MsgError(t('views.document.upload.noSuccessFileMessage'))
    return
  }
  if (await UploadComponentRef.value.validate()) {
    if (documentsType.value === 'QA') {
      const fd = new FormData()
      documentsFiles.value.forEach((item: any) => {
        if (item?.raw) {
          fd.append('file', item?.raw)
        }
      })
      if (id) {
        // QA文档上传
        loadSharedApi({ type: 'document', systemType: apiType.value })
          .postQADocument(id as string, fd, loading)
          .then(() => {
            MsgSuccess(t('common.submitSuccess'))
            clearStore()
            router.push({
              path: `/knowledge/${id}/${folderId}/${type}/document`,
            })
          })
      }
    } else if (documentsType.value === 'table') {
      const fd = new FormData()
      documentsFiles.value.forEach((item: any) => {
        if (item?.raw) {
          fd.append('file', item?.raw)
        }
      })
      if (id) {
        // table文档上传
        loadSharedApi({ type: 'document', systemType: apiType.value })
          .postTableDocument(id as string, fd, loading)
          .then(() => {
            MsgSuccess(t('common.submitSuccess'))
            clearStore()
            router.push({
              path: `/knowledge/${id}/${folderId}/${type}/document`,
            })
          })
      }
    } else {
      if (active.value++ > 2) active.value = 0
    }
  }
}
const prev = () => {
  submitFailed.value = false
  active.value = 0
}

function clearStore() {
  knowledge.saveDocumentsFile([])
  knowledge.saveDocumentsType('')
}
async function submit() {
  const preview = SetRulesRef.value
  if (loading.value || !id || !preview?.canImport) return
  loading.value = true
  submitFailed.value = false
  const documents = preview.paragraphList.map((item: any) => ({
    name: reparsing
      ? t('views.document.upload.reparsePrefix') + item.name.slice(-104)
      : item.name,
    ...(reparsing ? { is_active: false } : {}),
    source_file_id: item.source_file_id,
    paragraphs: item.content.map((paragraph: any) => {
      const copy = { ...paragraph }
      if (!preview.checkedConnect) delete copy.problem_list
      return copy
    }),
  }))
  const finish = preview.beginCommit()
  try {
    await loadSharedApi({ type: 'document', systemType: apiType.value }).putMulDocument(
      id as string,
      documents,
    )
    finish(true)
    MsgSuccess(t(reparsing ? 'views.document.upload.reparseSaved' : 'common.submitSuccess'))
    clearStore()
    await router.push({ path: `/knowledge/${id}/${folderId}/${type}/document` })
  } catch {
    finish(false)
    submitFailed.value = true
  } finally {
    loading.value = false
  }
}
function back() {
  if (documentsFiles.value?.length > 0) {
    MsgConfirm(t('common.tip'), t('views.document.tip.saveMessage'), {
      confirmButtonText: t('common.confirm'),
    })
      .then(() => {
        router.go(-1)
        clearStore()
      })
      .catch(() => {})
  } else {
    router.go(-1)
  }
}
onUnmounted(() => {
  clearStore()
})
</script>
<style lang="scss">
@use './index.scss';

.upload-document .ocr-language {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 16px 24px 0;
}
</style>
