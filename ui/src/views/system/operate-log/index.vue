<template>
  <div class="operate-log p-16-24">
    <h2 class="mb-16">{{ $t('views.operateLog.title') }}</h2>
    <el-card style="--el-card-padding: 0" class="main-calc-height">
      <div class="p-24">
        <div class="flex-between">
          <div>
            <el-select v-model="history_day" class="mr-12 w-180" @change="changeDayHandle">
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
              @change="reload"
            />
          </div>

          <div style="display: flex">
            <div class="flex-between complex-search">
              <el-select
                v-model="filter_type"
                class="complex-search__left"
                @change="reload"
                style="width: 120px"
              >
                <el-option
                  v-for="item in filterOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-select
                v-if="filter_type === 'status'"
                v-model="filter_status"
                @change="reload"
                style="width: 220px"
                clearable
              >
                <el-option
                  v-for="item in statusOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-input
                v-else
                v-model="searchValue"
                @change="reload"
                :placeholder="$t('common.search')"
                prefix-icon="Search"
                style="width: 220px"
                clearable
              />
            </div>
            <el-button
              @click="exportLog"
              style="margin-left: 10px"
              v-hasPermission="
                new ComplexPermission(
                  [RoleConst.ADMIN],
                  [PermissionConst.OPERATION_LOG_EXPORT],
                  FeatureConst.OPERATION_LOG,
                  'OR',
                )
              "
              >{{ $t('common.export') }}
            </el-button>
            <el-button
              @click="dialogVisible = true"
              v-hasPermission="
                new ComplexPermission(
                  [RoleConst.ADMIN],
                  [PermissionConst.OPERATION_LOG_CLEAR_POLICY],
                  FeatureConst.OPERATION_LOG,
                  'OR',
                )
              "
            >
              {{ $t('views.chatLog.buttons.clearStrategy') }}
            </el-button>
          </div>
        </div>

        <app-table
          class="mt-16 w-full"
          :data="tableData"
          :pagination-config="paginationConfig"
          @sizeChange="reload"
          @changePage="getList"
          v-loading="loading"
          show-overflow-tooltip
        >
          <el-table-column prop="menu" :label="$t('views.operateLog.table.menu')" width="160">
            <template #default="{ row }">{{ row.menu_label || row.menu }}</template>
            <template #header>
              <div>
                <span>{{ $t('views.operateLog.table.menu') }}</span>
                <el-popover
                  :width="200"
                  trigger="click"
                  :visible="popoverVisible"
                  :persistent="false"
                >
                  <template #reference>
                    <el-button
                      style="margin-top: -2px"
                      :type="operateTypeArr && operateTypeArr.length > 0 ? 'primary' : ''"
                      link
                      @click="popoverVisible = !popoverVisible"
                    >
                      <el-icon>
                        <Filter />
                      </el-icon>
                    </el-button>
                  </template>
                  <div class="filter">
                    <div class="form-item mb-16">
                      <div @click.stop>
                        <el-scrollbar height="300" style="margin: 0 0 0 10px">
                          <el-checkbox-group
                            v-model="operateTypeArr"
                            style="display: flex; flex-direction: column"
                          >
                            <el-checkbox
                              v-for="item in operateOptions"
                              :key="item.value"
                              :label="item.label"
                              :value="item.value"
                            />
                          </el-checkbox-group>
                        </el-scrollbar>
                      </div>
                    </div>
                  </div>
                  <div class="text-right">
                    <el-button size="small" @click="filterChange('clear')"
                      >{{ $t('common.clear') }}
                    </el-button>
                    <el-button type="primary" @click="filterChange" size="small"
                      >{{ $t('common.confirm') }}
                    </el-button>
                  </div>
                </el-popover>
              </div>
            </template>
          </el-table-column>
          <el-table-column
            prop="operate"
            :label="$t('views.operateLog.table.detail')"
            :tooltip-formatter="
              ({ row }: any) =>
                row.operate + (row.operation_object?.name ? `【${row.operation_object.name}】` : '')
            "
          >
            <template #default="{ row }">
              {{
                row.operate + (row.operation_object?.name ? `【${row.operation_object.name}】` : '')
              }}
            </template>
          </el-table-column>
          <el-table-column
            width="140"
            prop="user.username"
            :label="$t('views.operateLog.table.user')"
          />
          <el-table-column
            v-if="user.isEE()"
            width="200"
            prop="workspace_name"
            :label="$t('views.workspace.title')"
          >
            <template #header>
              <div>
                <span>{{ $t('views.workspace.title') }}</span>
                <el-popover
                  :width="200"
                  trigger="click"
                  :visible="workspaceVisible"
                  :persistent="false"
                >
                  <template #reference>
                    <el-button
                      style="margin-top: -2px"
                      :type="workspaceArr && workspaceArr.length > 0 ? 'primary' : ''"
                      link
                      @click="workspaceVisible = !workspaceVisible"
                    >
                      <el-icon>
                        <Filter />
                      </el-icon>
                    </el-button>
                  </template>
                  <div class="filter">
                    <div class="form-item mb-16">
                      <div @click.stop>
                        <el-scrollbar height="300" style="margin: 0 0 0 10px">
                          <el-checkbox-group
                            v-model="workspaceArr"
                            style="display: flex; flex-direction: column"
                          >
                            <el-checkbox
                              v-for="item in workspaceOptions"
                              :key="item.value"
                              :label="item.label"
                              :value="item.value"
                            />
                          </el-checkbox-group>
                        </el-scrollbar>
                      </div>
                    </div>
                  </div>
                  <div class="text-right">
                    <el-button size="small" @click="filterWorkspaceChange('clear')"
                      >{{ $t('common.clear') }}
                    </el-button>
                    <el-button type="primary" @click="filterWorkspaceChange" size="small"
                      >{{ $t('common.confirm') }}
                    </el-button>
                  </div>
                </el-popover>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="status" :label="$t('common.status.label')" width="100">
            <template #default="{ row }">
              <span v-if="row.status >= 200 && row.status < 300">{{ $t('common.status.success') }}</span>
              <span v-else style="color: red">{{ $t('common.status.fail') }}</span>
            </template>
          </el-table-column>
          <el-table-column
            prop="ip_address"
            :label="$t('views.operateLog.table.ip_address')"
            width="160"
          ></el-table-column>
          <el-table-column :label="$t('views.operateLog.table.operateTime')" width="180">
            <template #default="{ row }">
              {{ datetimeFormat(row.create_time) }}
            </template>
          </el-table-column>
          <el-table-column :label="$t('common.operation')" width="70" align="left" fixed="right">
            <template #default="{ row }">
              <!-- <span class="mr-4"> -->
              <el-tooltip effect="dark" :content="$t('views.operateLog.table.opt')" placement="top">
                <el-button type="primary" text @click.stop="showDetails(row)">
                  <AppIcon iconName="app-operate-log"></AppIcon>
                </el-button>
              </el-tooltip>
              <!-- </span> -->
            </template>
          </el-table-column>
        </app-table>
      </div>
      <DetailDialog ref="DetailDialogRef" />
    </el-card>
    <el-dialog
      :title="$t('views.chatLog.buttons.clearStrategy')"
      v-model="dialogVisible"
      width="25%"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
    >
      <span>{{ $t('common.delete') }}</span>
      <el-input-number
        v-model="days"
        controls-position="right"
        :min="1"
        :max="100000"
        :value-on-clear="0"
        step-strictly
        style="width: 110px; margin-left: 8px; margin-right: 8px"
      ></el-input-number>
      <span>{{ $t('views.chatLog.daysText') }}</span>
      <template #footer>
        <div class="dialog-footer" style="margin-top: 16px">
          <el-button @click="dialogVisible = false">{{ $t('common.cancel') }}</el-button>
          <el-button type="primary" @click="saveCleanTime">
            {{ $t('common.save') }}
          </el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted, reactive } from 'vue'
import operateLog from '@/api/system/operate-log'
import DetailDialog from './component/DetailDialog.vue'
import { t } from '@/locales'
import { beforeDay, datetimeFormat } from '@/utils/time'
import useStore from '@/stores'
import WorkspaceApi from '@/api/system/workspace.ts'
import { FeatureConst, PermissionConst, RoleConst } from '@/utils/permission/data.ts'
import { ComplexPermission } from '@/utils/permission/type.ts'
import { MsgSuccess } from '@/utils/message.ts'

const { user } = useStore()
const popoverVisible = ref(false)
const operateTypeArr = ref<any[]>([])
const workspaceVisible = ref(false)
const workspaceArr = ref<any[]>([])
const DetailDialogRef = ref()
const loading = ref(false)
const paginationConfig = reactive({
  current_page: 1,
  page_size: 20,
  total: 0,
})
const searchValue = ref('')
const tableData = ref<any[]>([])
const history_day = ref<number | string>(7)
const filter_type = ref<string>('user')
const filter_status = ref<string>('')
const daterangeValue = ref<[string, string] | null>(null)
const dialogVisible = ref(false)
const days = ref<number>(180)
const dayOptions = [
  {
    value: 7,
    label: t('home.pastDayOptions.past7Days'), // 使用 t 方法来国际化显示文本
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
const filterOptions = [
  {
    value: 'user',
    label: t('views.operateLog.table.user'),
  },
  {
    value: 'status',
    label: t('common.status.label'),
  },
  {
    value: 'ip_address',
    label: t('views.operateLog.table.ip_address'),
  },
]
const statusOptions = [
  {
    value: '200',
    label: t('common.status.success'),
  },
  {
    value: '500',
    label: t('common.status.fail'),
  },
]
const operateOptions = ref<any[]>([])

const workspaceOptions = ref<any[]>([])

function filterChange(val: string) {
  if (val === 'clear') {
    operateTypeArr.value = []
  }
  reload()
  popoverVisible.value = false
}

function filterWorkspaceChange(val: string) {
  if (val === 'clear') {
    workspaceArr.value = []
  }
  reload()
  workspaceVisible.value = false
}

function changeDayHandle(val: number | string) {
  if (val !== 'other') daterangeValue.value = null
  reload()
}

function showDetails(row: any) {
  DetailDialogRef.value.open(row)
}

function reload() {
  paginationConfig.current_page = 1
  return getList()
}

function getRequestParams() {
  const custom = history_day.value === 'other'
  const obj: any = {
    start_time: custom ? daterangeValue.value?.[0] || '' : beforeDay(history_day.value),
    end_time: custom ? daterangeValue.value?.[1] || '' : '',
  }
  if (searchValue.value && filter_type.value !== 'status') {
    obj[filter_type.value] = searchValue.value
  }
  if (filter_type.value === 'status' && filter_status.value) {
    obj['status'] = filter_status.value
  }
  if (operateTypeArr.value.length > 0) {
    obj['menu'] = JSON.stringify(operateTypeArr.value)
  }
  if (workspaceArr.value.length > 0) {
    obj['workspace_ids'] = JSON.stringify(workspaceArr.value)
  }
  return obj
}

let latestRequest = 0
async function getList() {
  const request = ++latestRequest
  loading.value = true
  try {
    const res = await operateLog.getOperateLog(paginationConfig, getRequestParams())
    if (request !== latestRequest) return
    tableData.value = res.data.records
    paginationConfig.total = res.data.total
  } catch (error) {
    console.error(error)
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function getMenuList() {
  return operateLog.getMenuList().then((res) => {
    const arr: any[] = res.data
    arr
      .filter((item, index, self) => index === self.findIndex((i) => i['menu'] === item['menu']))
      .forEach((ele) => {
        operateOptions.value.push({ label: ele.menu_label, value: ele.menu })
      })
  })
}

const exportLog = () => {
  operateLog.exportOperateLog(getRequestParams(), loading)
}

async function getWorkspaceList() {
  if (user.isEE()) {
    const res = await WorkspaceApi.getSystemWorkspaceList(loading)
    workspaceOptions.value = res.data.map((item: any) => ({
      label: item.name,
      value: item.id,
    }))
  }
}

function saveCleanTime() {
  const obj = {
    clean_time: days.value,
  }
  operateLog
    .saveCleanTime(obj, loading)
    .then(() => {
      MsgSuccess(t('common.saveSuccess'))
      dialogVisible.value = false
      getCleanTime()
    })
    .catch(() => {
      dialogVisible.value = false
    })
}

function getCleanTime() {
  operateLog.getCleanTime().then((res) => {
    days.value = res.data
  })
}

onMounted(() => {
  getMenuList()
  getCleanTime()
  getWorkspaceList()
  getList()
})
</script>
<style lang="scss" scoped></style>
