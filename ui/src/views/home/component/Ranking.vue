<template>
  <section class="home-ranking">
    <div class="home-section-header">
      <h2 class="home-section-title">{{ $t('home.rank') }} TOP5</h2>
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
      </div>
    </div>

    <el-row class="ranking-columns" :gutter="0" v-loading="loading">
      <el-col :xs="24" :sm="24" :md="24" :lg="8" :xl="8">
        <div class="ranking-column">
          <div class="flex-between">
            <h4>
              Tokens
              {{ $t('home.usage') }}
              · Top
              {{ $t('views.application.title') }}
            </h4>
            <el-button link class="flex align-center lighter" @click="openDrawer('tokens_agent')">
              <span class="mr-4"> {{ $t('common.detail') }}</span>
              <el-icon>
                <ArrowRight />
              </el-icon>
            </el-button>
          </div>
          <el-empty v-if="!tokensRankding || tokensRankding.length === 0" />

          <template v-else v-for="(item, index) in tokensRankding" :key="index">
            <div class="flex-between mt-24">
              <div class="flex align-center">
                <span class="rank" :class="'rank-' + (index + 1)"> {{ index + 1 }}</span>
                <div class="ml-12">
                  <p>{{ item?.name }}</p>
                  <p class="color-secondary font-small lighter">
                    {{ $t('home.chats') }} {{ numberFormat(item?.chat_record_count || 0) }}
                    {{ $t('views.system.time') }} <el-divider direction="vertical" />{{
                      $t('home.average‌')
                    }}
                    {{
                      numberFormat(
                        Number((item?.total_tokens / item?.chat_record_count || 0).toFixed(1)),
                      )
                    }}
                    tokens
                  </p>
                </div>
              </div>
              <div class="text-right" style="width: 100px">
                <el-progress
                  :percentage="
                    TokenTotal
                      ? Number((((item?.total_tokens || 0) / TokenTotal) * 100).toFixed(1))
                      : 0
                  "
                  :show-text="false"
                />
                <p class="color-secondary mt-4">{{ numberFormat(item?.total_tokens || 0) }}</p>
              </div>
            </div>
          </template>
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="24" :lg="8" :xl="8">
        <div class="ranking-column">
          <div class="flex-between">
            <h4>
              {{ $t('home.chatCount') }}
              · Top
              {{ $t('views.application.title') }}
            </h4>
            <el-button
              link
              class="flex align-center lighter"
              @click="openDrawer('questions_agent')"
            >
              <span class="mr-4"> {{ $t('common.detail') }}</span>
              <el-icon>
                <ArrowRight />
              </el-icon>
            </el-button>
          </div>
          <el-empty v-if="!questionRanking || questionRanking.length === 0" />
          <template v-for="(item, index) in questionRanking" :key="index">
            <div class="flex-between mt-24">
              <div class="flex align-center">
                <span class="rank" :class="'rank-' + (index + 1)"> {{ index + 1 }}</span>
                <div class="ml-12">
                  <p>{{ item?.name }}</p>
                  <p class="color-secondary font-small lighter">
                    {{ $t('home.activeUsers') }}
                    {{ numberFormat(item?.chat_user_count || 0) }}
                    <el-divider direction="vertical" />{{ $t('home.average‌') }}
                    {{
                      numberFormat(
                        Number((item?.chat_record_count / item?.chat_user_count || 0).toFixed(1)),
                      )
                    }}
                    {{ $t('home.wheel') }}/{{ $t('home.person') }}
                  </p>
                </div>
              </div>
              <div class="text-right" style="width: 100px">
                <el-progress
                  :percentage="
                    ChatRecordTotal
                      ? Number(
                          (((item?.chat_record_count || 0) / ChatRecordTotal) * 100).toFixed(1),
                        )
                      : 0
                  "
                  :show-text="false"
                />
                <p class="color-secondary mt-4">
                  {{ numberFormat(item?.chat_record_count || 0) }}
                </p>
              </div>
            </div>
          </template>
        </div>
      </el-col>
      <el-col :xs="24" :sm="24" :md="24" :lg="8" :xl="8">
        <div class="ranking-column">
          <div class="flex-between">
            <h4>
              Tokens
              {{ $t('home.usage') }}
              · Top
              {{ $t('views.chatLog.table.user') }}
            </h4>
            <el-button
              link
              class="flex align-center lighter"
              @click="openDrawer('user_tokens_agent')"
            >
              <span class="mr-4"> {{ $t('common.detail') }}</span>
              <el-icon>
                <ArrowRight />
              </el-icon>
            </el-button>
          </div>
          <el-empty v-if="!userTokensRanking || userTokensRanking.length === 0" />
          <template v-for="(item, index) in userTokensRanking" :key="index">
            <div class="flex-between mt-24">
              <div class="flex align-center">
                <span class="rank" :class="'rank-' + (index + 1)"> {{ index + 1 }}</span>
                <div class="ml-12">
                  <p>{{ item?.asker?.username }}</p>
                  <p class="color-secondary font-small lighter">
                    {{ $t('home.chats') }}
                    {{ numberFormat(item?.chat_record_count || 0) }}
                    {{ $t('views.system.time') }}
                    <!-- <el-divider direction="vertical" />
                      {{ '-' }} -->
                  </p>
                </div>
              </div>
              <div class="text-right" style="width: 100px">
                <el-progress
                  :percentage="
                    TokenTotal
                      ? Number((((item?.total_tokens || 0) / TokenTotal) * 100).toFixed(1))
                      : 0
                  "
                  :show-text="false"
                />
                <p class="color-secondary mt-4">
                  {{ numberFormat(item?.total_tokens || 0) }}
                </p>
              </div>
            </div>
          </template>
        </div>
      </el-col>
    </el-row>

    <RankingDrawer ref="RankingDrawerRef" />
  </section>
</template>
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import RankingDrawer from './RankingDrawer.vue'
import homeApi from '@/api/home-page/home'
import { nowDate, beforeDay } from '@/utils/time'
import { numberFormat } from '@/utils/common'
import { t } from '@/locales'
const loading = ref(true)
const tokensRankding = ref<any[]>([])
const questionRanking = ref<any[]>()
const userTokensRanking = ref<any[]>()
const paginationConfig = reactive({
  current_page: 1,
  page_size: 5,
  total: 0,
})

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

const ChatRecordTotal = ref<any>(0)
const TokenTotal = ref<any>(0)

function getDetail() {
  homeApi.getChatRecordAggregation(daterange.value, loading).then((res: any) => {
    ChatRecordTotal.value = res.data
  })
  homeApi.getTokensAggregation(daterange.value, loading).then((res: any) => {
    TokenTotal.value = res.data
  })
  homeApi.getTokensRanking(paginationConfig, daterange.value, loading).then((res: any) => {
    tokensRankding.value = res.data?.records
  })
  homeApi.getQuestionsRanking(paginationConfig, daterange.value, loading).then((res: any) => {
    questionRanking.value = res.data?.records
  })
  homeApi.getUserTokensRanking(paginationConfig, daterange.value, loading).then((res: any) => {
    userTokensRanking.value = res.data?.records
  })
}

const RankingDrawerRef = ref()
const openDrawer = (name: string) => {
  RankingDrawerRef.value.open(name, history_day.value, daterangeValue.value, daterange.value)
}
onMounted(() => {
  changeDayHandle(history_day.value)
})
</script>
<style lang="scss" scoped>
.ranking-columns {
  margin-top: 28px;
  row-gap: 24px;
}
.ranking-column {
  padding-inline: clamp(14px, 2vw, 32px);
  min-width: 0;
  overflow-wrap: anywhere;
  h4 {
    color: var(--home-ink);
  }
  .flex-between > .flex {
    min-width: 0;
  }
}
@media (min-width: 1200px) {
  .el-col + .el-col {
    border-inline-start: 1px solid var(--home-line);
  }
}
@media (max-width: 680px) {
  .ranking-column {
    padding: 0;
  }
}
</style>
