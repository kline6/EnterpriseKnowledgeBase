<template>
  <el-skeleton :loading="loading" animated>
    <div class="resource-list">
      <button
        v-for="item in resources"
        :key="item.path"
        class="resource-card"
        type="button"
        @click="router.push(item.path)"
      >
        <span class="resource-title">{{ $t(item.title) }}</span>
        <span class="large-number" :class="{ 'is-positive': item.total > 0 }">{{
          display(item.total)
        }}</span>
        <span class="resource-detail" :class="{ 'two-rows': item.details.length === 2 }">
          <span v-for="[key, count] in item.details" :key="key" class="resource-line">
            <span>{{ $t(key) }}</span>
            <span>{{ display(count) }}</span>
          </span>
        </span>
      </button>
    </div>
  </el-skeleton>
</template>
<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import homeApi from '@/api/home-page/home'
import { toThousands } from '@/utils/common'

const router = useRouter()
const loading = ref(true)
type Counts = Record<string, number>
const application = ref<Counts>({})
const knowledge = ref<Counts>({})
const tool = ref<Counts>({})
const model = ref<Counts>({})

function display(value: number) {
  return Number.isFinite(value) ? toThousands(value) : '—'
}

function otherCount(total: number, first: number, second: number) {
  return [total, first, second].every(Number.isFinite) ? total - first - second : NaN
}

type Resource = { path: string; title: string; total: number; details: [string, number][] }
const resources = computed<Resource[]>(() => [
  {
    title: 'views.application.title',
    path: '/application',
    total: application.value.total,
    details: [
      ['common.status.published', application.value.publish_count],
      ['common.status.unpublished', application.value.un_publish_count],
    ],
  },
  {
    title: 'views.knowledge.title',
    path: '/knowledge',
    total: knowledge.value.total,
    details: [
      ['common.fileUpload.document', knowledge.value.document_count],
      ['common.status.fail', knowledge.value.failure_count],
    ],
  },
  {
    title: 'views.tool.title',
    path: '/tool',
    total: tool.value.total,
    details: [
      ['views.tool.title', tool.value.custom_count],
      ['workflow.workflow', tool.value.workflow_count],
      [
        'common.other',
        otherCount(tool.value.total, tool.value.custom_count, tool.value.workflow_count),
      ],
    ],
  },
  {
    title: 'views.model.title',
    path: '/model',
    total: model.value.total,
    details: [
      ['home.llm', model.value.llm_count],
      ['home.embedding', model.value.embedding_count],
      [
        'common.other',
        otherCount(model.value.total, model.value.llm_count, model.value.embedding_count),
      ],
    ],
  },
])
onMounted(async () => {
  // Let the other totals render when a single aggregation is unavailable. A failed request is not zero.
  await Promise.allSettled([
    homeApi.getApplicationAggregation().then(({ data }) => {
      application.value = data || {}
    }),
    homeApi.getKnowledgeAggregation().then(({ data }) => {
      knowledge.value = data || {}
    }),
    homeApi.getToolAggregation().then(({ data }) => {
      tool.value = data || {}
    }),
    homeApi.getModelAggregation().then(({ data }) => {
      model.value = data || {}
    }),
  ])
  loading.value = false
})
</script>
<style lang="scss" scoped>
.resource-list {
  display: grid;
  grid-template-columns: 0.975fr 1.025fr 1.025fr 0.975fr;
  margin-top: clamp(16px, 1.33vw, 22px);
}
.resource-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  margin: 0;
  padding: 0 var(--home-indent);
  color: var(--home-ink);
  background: none;
  border: none;
  text-align: left;
  cursor: pointer;
  font: inherit;
  font-variant-numeric: tabular-nums;
  &:first-child {
    padding-inline: clamp(10px, 1.19vw, 20px) clamp(16px, 2.65vw, 44px);
  }
  &:last-child {
    padding-right: clamp(12px, 1.72vw, 29px);
  }
  & + .resource-card {
    border-inline-start: 2px solid var(--home-line);
  }
  &:hover .resource-title,
  &:focus-visible .resource-title {
    color: var(--kline-admin-primary, #ba1711);
  }
  &:focus-visible {
    outline: 2px solid var(--kline-admin-primary, #ba1711) !important;
    outline-offset: -2px;
  }
}
.resource-title {
  font-size: var(--home-label);
  line-height: 1.2;
  font-weight: 700;
  letter-spacing: 0.03em;
  transition: color 0.16s;
}
.large-number {
  font-family: Arial, sans-serif;
  font-size: var(--home-value);
  font-weight: 700;
  line-height: 1.17;
  max-width: 100%;
  overflow-wrap: anywhere;
  &.is-positive {
    color: var(--home-accent);
  }
}
.resource-detail {
  width: 100%;
  display: grid;
  font-size: clamp(17px, 1.69vw, 28px);
  line-height: 1.42;
  letter-spacing: 0.04em;
  &.two-rows {
    padding-top: 0.09em;
    line-height: 1.86;
  }
}
.resource-line {
  display: flex;
  gap: 8px;
  align-items: baseline;
  justify-content: space-between;
  > span {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  > span:last-child {
    font-family: Arial, sans-serif;
    font-weight: 600;
    letter-spacing: 0;
    font-size: 1.07em;
    line-height: 1;
    text-align: right;
  }
}
@media (max-width: 960px) {
  .resource-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 24px;
  }
  .resource-card:nth-child(odd) {
    border: 0;
    padding-inline: 0 var(--home-indent);
  }
  .resource-card:nth-child(even) {
    padding-inline: var(--home-indent) 0;
  }
}
@media (max-width: 610px) {
  .resource-detail {
    font-size: clamp(14px, 3.65vw, 17px);
  }
  .resource-card + .resource-card {
    border-width: 1px;
  }
}
</style>
