<template>
  <details class="ocr-name-review mb-12" :open="hasSuggestions">
    <summary>{{ modelValue.name }} · {{ $t('views.document.upload.reviewNames') }}</summary>
    <p class="mt-8 mb-8">{{ $t('views.document.upload.nameHint') }}</p>
    <el-input
      v-model="term"
      clearable
      :disabled="disabled"
      :placeholder="$t('views.document.upload.verifiedName')"
      :aria-label="$t('views.document.upload.verifiedName')"
    />
    <p role="status" v-if="term.trim() && !hits.length" class="mt-8">
      {{ $t('views.document.upload.nameNotFound') }}
    </p>
    <div
      v-for="hit in hits.slice(0, 8)"
      :key="[hit.row, hit.start, hit.source, hit.candidate].join(':')"
      class="name-hit mt-8"
    >
      <a v-if="pdf" :href="pdf + '#page=' + hit.page" target="_blank" rel="noopener noreferrer">
        {{ $t('views.document.upload.originalPage', { page: hit.page }) }}
      </a>
      <span v-else>PDF p. {{ hit.page }}</span>
      <span class="context">
        {{ hit.text.slice(Math.max(0, hit.start - 16), hit.start) }}<mark>{{ hit.source }}</mark
        >{{ hit.text.slice(hit.start + hit.source.length, hit.start + hit.source.length + 16) }}
      </span>
      <span>{{ $t('views.document.upload.nameOption', { name: hit.candidate }) }}</span>
      <el-button size="small" plain :disabled="disabled" @click="apply(hit)">
        {{ $t('views.document.upload.applyName') }}
      </el-button>
    </div>
    <p v-if="hits.length > 8" class="mt-8">{{ $t('views.document.upload.nameLimit') }}</p>
    <el-button v-if="canUndo" class="mt-8" size="small" :disabled="disabled" @click="undo">
      {{ $t('views.document.upload.undoName') }}
    </el-button>
  </details>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, toRaw, watch } from 'vue'
import { ocrNameHits, type OcrNameHit } from './preview'

const props = defineProps<{
  modelValue: any
  files: { name: string; raw?: File }[]
  disabled: boolean
}>()
const emit = defineEmits(['update:modelValue'])
const term = ref('')
const hits = computed(() => ocrNameHits(props.modelValue, term.value.trim()))
const hasSuggestions = !!hits.value.length
const pdf = ref('')

// Only link to a unique local PDF. Never open a URL supplied in OCR text or guess by row order.
watch(
  () => {
    const name = props.modelValue.originalName ?? props.modelValue.name
    const matches = props.files.filter((f) => f.raw?.name === name)
    return matches.length === 1 ? matches[0].raw : undefined
  },
  (file, _, onCleanup) => {
    pdf.value = ''
    if (!(file instanceof File) || file.type !== 'application/pdf') return
    const url = URL.createObjectURL(file)
    pdf.value = url
    onCleanup(() => URL.revokeObjectURL(url))
  },
  { immediate: true },
)

const last = shallowRef<{ row: number; before: string; after: object; text: string }>()
const canUndo = computed(() => {
  const edit = last.value
  if (!edit) return false
  const paragraph = props.modelValue.content[edit.row]
  return toRaw(paragraph) === edit.after && paragraph.content === edit.text
})

function replace(row: number, text: string) {
  const content = props.modelValue.content.slice()
  const paragraph = { ...content[row], content: text }
  content[row] = paragraph
  emit('update:modelValue', { ...props.modelValue, content })
  return paragraph
}

function apply(hit: OcrNameHit) {
  if (props.disabled || !hits.value.includes(hit)) return
  const { row, start, text, source, candidate } = hit
  const after = replace(row, text.slice(0, start) + candidate + text.slice(start + source.length))
  last.value = { row, before: text, after, text: after.content }
}

function undo() {
  if (props.disabled || !canUndo.value || !last.value) return
  replace(last.value.row, last.value.before)
  last.value = undefined
}
</script>

<style scoped>
.ocr-name-review {
  padding: 12px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
  font-weight: 500;
}
.name-hit {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
}
.name-hit > .context {
  flex: 1 1 200px;
}
</style>
