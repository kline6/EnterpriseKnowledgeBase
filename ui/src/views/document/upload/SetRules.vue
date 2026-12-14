<template>
  <div class="set-rules">
    <el-row>
      <el-col :span="10" class="p-24">
        <h4 class="title-decoration-1 mb-16">{{ $t('views.document.setRules.title.setting') }}</h4>
        <div class="set-rules__right">
          <el-scrollbar>
            <div class="left-height" @click.stop>
              <el-radio-group v-model="radio" class="card__radio">
                <el-card shadow="never" class="mb-16" :class="radio === '1' ? 'border-active' : ''">
                  <el-radio value="1" size="large">
                    <p class="mb-4">{{ $t('views.document.setRules.intelligent.label') }}</p>
                    <el-text type="info">{{
                      $t('views.document.setRules.intelligent.text')
                    }}</el-text>
                  </el-radio>
                </el-card>
                <el-card shadow="never" class="mb-16" :class="radio === '2' ? 'border-active' : ''">
                  <el-radio value="2" size="large">
                    <p class="mb-4">{{ $t('views.document.setRules.advanced.label') }}</p>
                    <el-text type="info">
                      {{ $t('views.document.setRules.advanced.text') }}
                    </el-text>
                  </el-radio>

                  <el-card
                    v-if="radio === '2'"
                    shadow="never"
                    class="card-never mt-16"
                    style="margin-left: 30px"
                  >
                    <div class="set-rules__form">
                      <div class="form-item mb-16">
                        <div class="title flex align-center mb-8">
                          <span style="margin-right: 4px">{{
                            $t('views.document.setRules.patterns.label')
                          }}</span>
                          <el-tooltip
                            effect="dark"
                            :content="$t('views.document.setRules.patterns.tooltip')"
                            placement="right"
                          >
                            <AppIcon iconName="app-warning" class="app-warning-icon"></AppIcon>
                          </el-tooltip>
                        </div>
                        <div @click.stop>
                          <el-select
                            v-model="form.patterns"
                            multiple
                            :reserve-keyword="false"
                            allow-create
                            default-first-option
                            filterable
                            :placeholder="$t('views.document.setRules.patterns.placeholder')"
                          >
                            <el-option
                              v-for="(item, index) in splitPatternList"
                              :key="index"
                              :label="item.key"
                              :value="item.value"
                            >
                            </el-option>
                          </el-select>
                        </div>
                      </div>
                      <div class="form-item mb-16">
                        <div class="title mb-8">
                          {{ $t('views.document.setRules.limit.label') }}
                        </div>
                        <el-slider
                          v-model="form.limit"
                          show-input
                          :show-input-controls="false"
                          :min="50"
                          :max="100000"
                        />
                      </div>
                      <div class="form-item mb-16">
                        <div class="title mb-8">
                          {{ $t('views.document.setRules.with_filter.label') }}
                        </div>
                        <el-switch size="small" v-model="form.with_filter" />
                        <div style="margin-top: 4px">
                          <el-text type="info">
                            {{ $t('views.document.setRules.with_filter.text') }}</el-text
                          >
                        </div>
                      </div>
                    </div>
                  </el-card>
                </el-card>
              </el-radio-group>
            </div>
          </el-scrollbar>
          <div>
            <el-checkbox
              v-model="checkedConnect"
              @change="changeHandle"
              style="white-space: normal"
            >
              {{ $t('views.document.setRules.checkedConnect.label') }}
            </el-checkbox>
          </div>
          <div class="text-right mt-8">
            <el-button @click="splitDocument" :disabled="loading">
              {{ $t('views.document.buttons.preview') }}</el-button
            >
          </div>
        </div>
      </el-col>

      <el-col :span="14" class="p-24 border-l">
        <div v-loading="loading">
          <h4 class="title-decoration-1 mb-8">{{ $t('views.document.setRules.title.preview') }}</h4>
          <el-alert
            v-if="needsPreview"
            type="warning"
            :title="$t('views.document.upload.ocrRepreview')"
            :closable="false"
            show-icon
          />
          <el-alert
            v-for="(notice, index) in notices"
            :key="index"
            :type="notice.blocking ? 'error' : 'warning'"
            class="mb-8 parse-notice"
            :class="{ 'ocr-notice': notice.ocr }"
            :description="ocrSummary(notice)"
            :closable="false"
            show-icon
            :title="
              (notice.name ? notice.name + ': ' : '') + $t('views.document.upload.' + notice.key)
            "
          />
          <template v-for="(file, i) in paragraphList" :key="file.preview_id || i">
            <OcrNameReview
              v-if="file.ocr?.pages?.length && Array.isArray(file.warnings) && file.warnings.includes('ocr_applied')"
              v-show="!needsPreview"
              v-model="paragraphList[i]"
              :files="documentsFiles"
              :disabled="loading || needsPreview"
            />
          </template>
          <ParagraphPreview
            v-if="paragraphList.length && !needsPreview"
            v-model:data="paragraphList"
            :isConnect="checkedConnect"
            :knowledge-id="id"
          />
        </div>
      </el-col>
    </el-row>
  </div>
</template>
<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, reactive, watch } from 'vue'
import ParagraphPreview from '@/views/knowledge/component/ParagraphPreview.vue'
import OcrNameReview from './OcrNameReview.vue'
import { useRoute } from 'vue-router'
import { cutFilename } from '@/utils/common'
import useStore from '@/stores'
import type { KeyValue } from '@/api/type/common'
import { loadSharedApi } from '@/utils/dynamics-api/shared-api'
import { previewNotices, previewPairs, type PreviewNotice } from './preview'
import { t } from '@/locales'
const props = defineProps<{ ocrLanguage?: string }>()
const { knowledge } = useStore()
const documentsFiles = computed(() => knowledge.documentsFiles)
const splitPatternList = ref<Array<KeyValue<string, string>>>([])
const route = useRoute()
const {
  query: { id }, // id为knowledgeID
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

const documentApi = loadSharedApi({ type: 'document', systemType: apiType.value })
let pending: ReturnType<typeof previewPairs> = []
let closed = false
let committing = false

async function discardPreview() {
  const pairs = pending
  pending = []
  for (let i = 0; i < pairs.length; i += 100) {
    try {
      await documentApi.discardDocumentPreview(id, { previews: pairs.slice(i, i + 100) })
    } catch {
      // Keep the remaining pairs for the next retry; never fall back to a general file delete.
      pending = pairs.slice(i)
      return false
    }
  }
  return true
}

function beginCommit() {
  committing = true
  loading.value = true
  return (success: boolean) => {
    if (success) pending = []
    committing = false
    loading.value = false
    if (closed && !success) void discardPreview()
  }
}

onBeforeUnmount(() => {
  closed = true
  if (!committing) void discardPreview()
})

const radio = ref('1')
const loading = ref(false)
const paragraphList = ref<any[]>([])
const previewLanguage = ref('auto')
const needsPreview = computed(
  () => paragraphList.value.length > 0 && previewLanguage.value !== (props.ocrLanguage || 'auto'),
)
const parseFailed = ref(false)
const discardFailed = ref(false)
const languageLabels = new Map([
  ['eng', 'ocrEnglish'],
  ['chi_sim', 'ocrSimplified'],
  ['chi_tra', 'ocrTraditional'],
])
function ocrSummary({ ocr }: PreviewNotice) {
  if (!ocr) return ''
  if (ocr.variants?.length) return ocr.variants.join(' · ')
  const info: string[] = []
  if (ocr.review) info.push(t('views.document.upload.ocrReviewPages', { pages: ocr.review }))
  if (ocr.pages) info.push(t('views.document.upload.ocrPages', { pages: ocr.pages }))
  if (ocr.hybrid) info.push(t('views.document.upload.ocrHybridPages', { pages: ocr.hybrid }))
  if (ocr.skipped) info.push(t('views.document.upload.ocrSkipped', { pages: ocr.skipped }))
  if (ocr.languages.length) {
    const language = ocr.languages
      .map((code) => {
        const label = languageLabels.get(code)
        return label ? t('views.document.upload.' + label) : code
      })
      .join(' + ')
    info.push(t('views.document.upload.ocrLanguage', { language }))
  }
  for (const key of ocr.reasons) info.push(t('views.document.upload.' + key))
  return info.join(' · ')
}
const notices = computed<PreviewNotice[]>(() => {
  if (loading.value || needsPreview.value) return []
  if (discardFailed.value) return [{ name: '', key: 'discardFailed', blocking: true }]
  if (parseFailed.value) return [{ name: '', key: 'parseFailed', blocking: true }]
  return previewNotices(paragraphList.value)
})
const canImport = computed(
  () =>
    !loading.value &&
    !needsPreview.value &&
    paragraphList.value.length > 0 &&
    !notices.value.some((notice) => notice.blocking),
)
const patternLoading = ref<boolean>(false)
const checkedConnect = ref<boolean>(false)

const firstChecked = ref(true)

const form = reactive<{
  patterns: Array<string>
  limit: number
  with_filter: boolean
  [propName: string]: any
}>({
  patterns: [],
  limit: 500,
  with_filter: true,
})

function changeHandle(val: boolean) {
  if (val && firstChecked.value) {
    paragraphList.value = paragraphList.value.map((item: any) => ({
      ...item,
      content: item.content.map((v: any) => ({
        ...v,
        problem_list: v.title?.trim()
          ? [
              {
                content: v.title.trim(),
              },
            ]
          : [],
      })),
    }))
    firstChecked.value = false
  }
}
async function splitDocument() {
  if (loading.value) return
  loading.value = true
  parseFailed.value = false
  discardFailed.value = false
  paragraphList.value = []
  if (!(await discardPreview()) || closed) {
    discardFailed.value = true
    loading.value = false
    return
  }
  const fd = new FormData()
  // Preserve the original request for automatic recognition; never infer OCR language from UI locale.
  previewLanguage.value = props.ocrLanguage || 'auto'
  if (previewLanguage.value !== 'auto') fd.append('ocr_language', previewLanguage.value)
  documentsFiles.value.forEach((item) => {
    if (item?.raw) fd.append('file', item.raw)
  })
  if (radio.value === '2') {
    Object.keys(form).forEach((key) => {
      if (key === 'patterns') {
        form.patterns.forEach((item) => fd.append('patterns', item))
      } else {
        fd.append(key, form[key])
      }
    })
  }
  try {
    const res = await loadSharedApi({
      type: 'document',
      systemType: apiType.value,
    }).postSplitDocument(id, fd)
    if (!Array.isArray(res.data)) {
      parseFailed.value = true
      return
    }
    pending = previewPairs(res.data)
    if (closed) {
      await discardPreview()
      return
    }
    paragraphList.value = res.data.map((item: any) => ({
      ...item,
      name: item.name.length > 128 ? cutFilename(item.name, 128) : item.name,
      // Match the actual uploaded PDF, never a potentially colliding truncated display label.
      originalName: item.name,
      content: Array.isArray(item.content) ? item.content : [],
    }))
    firstChecked.value = true
    changeHandle(checkedConnect.value)
  } catch {
    parseFailed.value = true
  } finally {
    loading.value = false
  }
}

const initSplitPatternList = () => {
  loadSharedApi({ type: 'document', systemType: apiType.value })
    .listSplitPattern(id, patternLoading)
    .then((ok: any) => {
      splitPatternList.value = ok.data
    })
}

watch(radio, () => {
  if (radio.value === '2') {
    initSplitPatternList()
  }
})

onMounted(() => {
  splitDocument()
})

defineExpose({
  paragraphList,
  checkedConnect,
  loading,
  canImport,
  beginCommit,
})
</script>
<style scoped lang="scss">
.set-rules {
  width: 100%;

  .left-height {
    max-height: calc(var(--create-knowledge-height) - 110px);
    overflow-x: hidden;
  }
  &__form {
    .title {
      font-size: 14px;
      font-weight: 400;
    }
  }
}
</style>
