<template>
  <section class="home-monitor">
    <div class="home-section-header">
      <h2 class="home-section-title">{{ $t('home.monitoringStatistics') }}</h2>
      <div class="home-filters">
        <el-select
          v-model="history_day"
          :aria-label="$t('home.customRange')"
          @change="changeDayHandle"
        >
          <el-option
            v-for="item in dayOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-date-picker
          v-if="history_day === 'other'"
          v-model="daterangeValue"
          type="daterange"
          :start-placeholder="$t('home.startDatePlaceholder')"
          :end-placeholder="$t('home.endDatePlaceholder')"
          format="YYYY-MM-DD"
          value-format="YYYY-MM-DD"
          @change="changeDayRangeHandle"
        />
        <el-select
          class="home-agent-filter"
          v-model="application_id"
          :aria-label="$t('views.application.title')"
          @change="changeAgent"
          filterable
          remote
          remote-show-suffix
          :remote-method="getAgentList"
          value-on-clear="all"
          popper-class="max-w-350"
        >
          <el-option :label="$t('home.allAgents')" value="all" />
          <el-option v-for="u in agentOptions" :key="u.id" :value="u.id" :label="u.name">
            <el-space :size="8">
              <el-avatar shape="square" :size="24" style="background: none">
                <img :src="resetUrl(u?.icon, resetUrl('./favicon.ico'))" alt="" />
              </el-avatar>
              <span class="ellipsis" :title="u.name">{{ u.name }}</span>
            </el-space>
          </el-option>
        </el-select>
      </div>
    </div>

    <div class="monitor-grid" :aria-busy="loading" v-loading="loading">
      <div v-for="item in statisticsType" :key="item.id" class="monitor-item">
        <h3>{{ item.name }}</h3>
        <div v-if="item.id !== 'starCharts'" class="monitor-value">
          <span>{{ display(item.sum[0]) }}</span>
          <span
            class="new-users"
            v-if="!loading && !failed && item.sum[1] > 0"
            :title="$t('home.newUsers')"
            >+{{ numberFormat(item.sum[1]) }}</span
          >
        </div>
        <div v-else class="monitor-value ratings">
          <span v-for="(count, vote) in item.sum" :key="vote" class="rating">
            <span class="rating-label">{{
              $t(vote === 0 ? 'home.charts.approval' : 'home.charts.disapproval')
            }}</span>
            <svg
              class="rating-icon"
              :class="{ 'is-down': vote === 1 }"
              viewBox="0 0 44 44"
              fill="none"
              stroke="currentColor"
              stroke-width="3.25"
              stroke-linejoin="round"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <rect x="4" y="18" width="9" height="20" rx="1.5" />
              <path
                d="M13 19c5-4 8-9 10-15 1-2 6-1 6 4 0 3-1 6-2 8h9c4 0 5 2 4 6l-4 13q-1 3-4 3H16l-3-1"
              />
            </svg>
            <span>{{ display(count) }}</span>
          </span>
        </div>
      </div>
    </div>

    <div class="home-trends" v-if="data.length">
      <div v-for="item in statisticsType" :key="item.id">
        <AppCharts height="316px" :id="item.id" type="line" :option="item.option" />
      </div>
    </div>
  </section>
</template>
<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import AppCharts from '@/components/app-charts/index.vue'
import homeApi from '@/api/home-page/home'
import { nowDate, beforeDay } from '@/utils/time'
import { getAttrsArray } from '@/utils/array'
import { numberFormat } from '@/utils/common'
import ApplicationApi from '@/api/application/application'
import { resetUrl } from '@/utils/common'
import { t } from '@/locales'

const dayOptions = [
  {
    value: 7,
    label: t('home.pastDayOptions.past7Days'),
  },
  {
    value: 30,
    label: t('home.pastDayOptions.past30Days'),
  },
  {
    value: 90,
    label: t('home.pastDayOptions.past90Days'),
  },
  {
    value: 183,
    label: t('home.pastDayOptions.past183Days'),
  },
  {
    value: 'other',
    label: t('common.custom'),
  },
]

const data = ref<any>([])
const loading = ref(true)
const history_day = ref<number | string>(7)

// 日期组件时间
const daterangeValue = ref<[string, string] | null>(null)
// 提交日期时间
const daterange = ref({
  start_time: '',
  end_time: '',
})

function changeDayHandle(val: number | string) {
  if (val !== 'other') {
    daterangeValue.value = null
    daterange.value.start_time = beforeDay(val)
    daterange.value.end_time = nowDate
    getDetail()
  }
}

function changeDayRangeHandle(val: string[] | null) {
  if (!val || val.length !== 2) {
    history_day.value = 7
    changeDayHandle(7)
    return
  }
  daterange.value.start_time = val[0]
  daterange.value.end_time = val[1]
  getDetail()
}

function sum(key: string): number {
  return data.value.reduce(
    (total: number, row: Record<string, number>) =>
      Number.isFinite(row?.[key]) ? total + row[key] : NaN,
    0,
  )
}
function display(count: number) {
  return loading.value || failed.value || !Number.isFinite(count) ? '—' : numberFormat(count)
}

const statisticsType = computed(() => [
  {
    id: 'customerCharts',
    name: t('home.activeUsers'),
    sum: [sum('customer_num'), sum('customer_added_count')],
    option: {
      title: t('home.activeUsers'),
      xData: getAttrsArray(data.value, 'day'),
      yData: [
        {
          name: t('home.activeUsers'),
          area: true,
          data: getAttrsArray(data.value, 'customer_num'),
        },
        {
          name: t('home.newUsers'),
          area: true,
          data: getAttrsArray(data.value, 'customer_added_count'),
        },
      ],
    },
  },
  {
    id: 'chatRecordCharts',
    name: t('home.chatCount'),
    sum: [sum('chat_record_count')],
    option: {
      title: t('home.chatCount'),
      xData: getAttrsArray(data.value, 'day'),
      yData: [
        {
          data: getAttrsArray(data.value, 'chat_record_count'),
          area: true,
        },
      ],
    },
  },
  {
    id: 'tokensCharts',
    name: t('home.charts.tokensTotal'),
    sum: [sum('tokens_num')],
    option: {
      title: t('home.charts.tokensTotal'),
      xData: getAttrsArray(data.value, 'day'),
      yData: [
        {
          data: getAttrsArray(data.value, 'tokens_num'),
          area: true,
        },
      ],
    },
  },
  {
    id: 'starCharts',
    name: t('home.charts.userSatisfaction'),
    sum: [sum('star_num'), sum('trample_num')],
    option: {
      title: t('home.charts.userSatisfaction'),
      xData: getAttrsArray(data.value, 'day'),
      yData: [
        {
          name: t('home.charts.approval'),
          data: getAttrsArray(data.value, 'star_num'),
          area: true,
        },
        {
          name: t('home.charts.disapproval'),
          data: getAttrsArray(data.value, 'trample_num'),
          area: true,
        },
      ],
    },
  },
])

const application_id = ref('all')
const agentOptions = ref<any[]>([])

let agentsRequest = 0
async function getAgentList(query: string) {
  const current = ++agentsRequest
  try {
    const res = await ApplicationApi.getApplication(
      { current_page: 1, page_size: 200 },
      { name: query },
    )
    if (current === agentsRequest) agentOptions.value = res.data.records
  } catch {
    if (current === agentsRequest) agentOptions.value = []
  }
}

function changeAgent(val: string) {
  application_id.value = val
  getDetail()
}

const failed = ref(false)
let monitorRequest = 0
async function getDetail() {
  const current = ++monitorRequest
  loading.value = true
  try {
    const response = await homeApi.getMonitorAggregation({
      ...daterange.value,
      ...(application_id.value !== 'all' ? { application_id: application_id.value } : {}),
    })
    if (current !== monitorRequest) return
    failed.value = !Array.isArray(response.data)
    data.value = failed.value ? [] : response.data
  } catch {
    if (current === monitorRequest) {
      failed.value = true
      data.value = []
    }
  } finally {
    if (current === monitorRequest) loading.value = false
  }
}
onMounted(() => {
  changeDayHandle(history_day.value)
  getAgentList('')
})
</script>
<style lang="scss" scoped>
.monitor-grid {
  display: grid;
  grid-template-columns: 0.915fr 0.985fr 1.032fr 1.068fr;
  margin-top: clamp(24px, 2.38vw, 40px);
}
.monitor-item {
  position: relative;
  min-width: 0;
  padding-left: clamp(14px, 3.32vw, 55px);
  &:first-child {
    padding-left: clamp(10px, 1.19vw, 20px);
  }
  &:last-child {
    padding-left: clamp(14px, 3.04vw, 50px);
  }
  & + .monitor-item::before {
    content: '';
    position: absolute;
    top: 0.45em;
    bottom: 0.26em;
    left: 0;
    border-left: 2px solid var(--home-line);
  }
  h3 {
    margin: 0;
    color: var(--home-ink);
    font-size: clamp(17px, 1.68vw, 28px);
    line-height: 1.35;
    font-weight: 650;
    letter-spacing: 0.025em;
  }
}
.monitor-value {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 14px;
  min-height: 1.15em;
  color: var(--home-ink);
  font:
    700 var(--home-value) / 1.15 Arial,
    sans-serif;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  > span {
    min-width: 0;
  }
}
.new-users {
  font-size: 0.44em;
  color: var(--kline-admin-primary, #ba1711);
}
.ratings {
  align-items: center;
  column-gap: clamp(22px, 4.65vw, 78px);
}
.rating {
  display: flex;
  align-items: center;
  gap: clamp(8px, 1.12vw, 18px);
  font-size: 0.78em;
  .rating-icon {
    color: var(--home-accent);
    width: 0.85em;
    aspect-ratio: 1;
    flex: none;
  }
  .is-down {
    transform: rotate(180deg);
  }
}
.rating-label {
  position: absolute;
  clip-path: inset(50%);
  width: 1px;
  height: 1px;
  overflow: hidden;
}
.home-trends {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 30px;
  margin-top: clamp(36px, 4.2vw, 72px);
  > div {
    min-width: 0;
  }
}
@media (max-width: 960px) {
  .monitor-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 24px;
  }
  .monitor-item:nth-child(odd) {
    padding-left: 0;
    &::before {
      display: none;
    }
  }
  .monitor-item:nth-child(even) {
    padding-left: var(--home-indent);
  }
  .ratings {
    column-gap: 14px;
  }
  .rating {
    gap: 6px;
  }
  .home-trends {
    grid-template-columns: minmax(0, 1fr);
  }
}
@media (max-width: 610px) {
  .monitor-item h3 {
    font-size: 16px;
  }
  .monitor-item + .monitor-item::before {
    border-width: 1px;
  }
  .rating {
    font-size: 0.7em;
    gap: 4px;
  }
}
</style>
