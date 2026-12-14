<template>
  <!-- 问题内容 -->
  <div
    class="question-turn"
    :class="{ 'question-turn--reader': type === 'ai-chat' || type === 'share' }"
  >
    <div class="question-content item-content lighter">
      <div v-if="!isReQuestion" class="content p-12-16 border-r-8" :class="getClassName">
        <div class="text break-all pre-wrap">
          <div class="mb-8" v-if="document_list.length">
            <el-space wrap class="w-full media-file-width">
              <template v-for="(item, index) in document_list" :key="index">
                <el-card shadow="never" style="--el-card-padding: 8px" class="download-file cursor">
                  <div class="download-button flex align-center" @click="downloadFile(item)">
                    <el-icon class="mr-4">
                      <Download />
                    </el-icon>
                    {{ $t('aiChat.download') }}
                  </div>
                  <div class="show flex align-center">
                    <img :src="getImgUrl(item && item?.name)" alt="" width="24" />
                    <div class="ml-4 ellipsis-1" :title="item && item?.name">
                      {{ item && item?.name }}
                    </div>
                  </div>
                </el-card>
              </template>
            </el-space>
          </div>
          <div class="mb-8" v-if="image_list.length">
            <el-space wrap>
              <template v-for="(item, index) in image_list" :key="index">
                <div class="file cursor border-r-6" v-if="item.url">
                  <el-image
                    :src="item.url"
                    :zoom-rate="1.2"
                    :max-scale="7"
                    :min-scale="0.2"
                    :preview-src-list="getAttrsArray(image_list, 'url')"
                    :initial-index="index"
                    alt=""
                    fit="cover"
                    style="width: 170px; height: 170px; display: block"
                    class="border-r-6"
                  />
                </div>
              </template>
            </el-space>
          </div>
          <div class="mb-8" v-if="audio_list.length">
            <el-space wrap>
              <template v-for="(item, index) in audio_list" :key="index">
                <div class="file cursor border-r-6" v-if="item.url">
                  <audio
                    :src="item.url"
                    controls
                    style="width: 350px; height: 43px"
                    class="border-r-6"
                  />
                </div>
              </template>
            </el-space>
          </div>
          <div class="mb-8" v-if="video_list.length">
            <el-space wrap>
              <template v-for="(item, index) in video_list" :key="index">
                <div class="file cursor border-r-6" v-if="item.url">
                  <video
                    :src="item.url"
                    style="width: 170px; display: block"
                    class="border-r-6"
                    controls
                    autoplay
                  />
                </div>
              </template>
            </el-space>
          </div>
          <div class="mb-8" v-if="other_list.length">
            <el-space wrap class="w-full media-file-width">
              <template v-for="(item, index) in other_list" :key="index">
                <el-card shadow="never" style="--el-card-padding: 8px" class="download-file cursor">
                  <div class="download-button flex align-center" @click="downloadFile(item)">
                    <el-icon class="mr-4">
                      <Download />
                    </el-icon>
                    {{ $t('aiChat.download') }}
                  </div>
                  <div class="show flex align-center">
                    <img :src="getImgUrl(item && item?.name)" alt="" width="24" />
                    <div class="ml-4 ellipsis-1" :title="item && item?.name">
                      {{ item && item?.name }}
                    </div>
                  </div>
                </el-card>
              </template>
            </el-space>
          </div>
          <span> {{ chatRecord.problem_text }}</span>
        </div>
      </div>
      <div class="question-content__operate" v-else>
        <div class="operate-textarea">
          <el-input
            ref="quickInputRef"
            v-model="editText"
            :autosize="{ minRows: 1, maxRows: 10 }"
            type="textarea"
            :placeholder="$t('aiChat.inputPlaceholder.default')"
            :maxlength="100000"
            @keydown.enter="sendReQuestionMessage"
            @keydown.esc="!$event.isComposing && cancelReQuestion()"
            :aria-label="$t('common.edit')"
            class="chat-operate-textarea"
          />

          <div class="operate text-right">
            <el-button link :aria-label="$t('common.cancel')" @click="cancelReQuestion">
              <el-icon class="color-secondary"><Close /> </el-icon>
            </el-button>

            <el-divider direction="vertical" />
            <el-button
              text
              class="sent-button"
              :aria-label="$t('aiChat.operation.send')"
              :disabled="
                sending ||
                !isLast ||
                !editText.trim() ||
                editText.trim() === chatRecord.problem_text.trim()
              "
              @click="sendReQuestionMessage()"
            >
              <img
                v-show="!editText.trim() || editText.trim() === chatRecord.problem_text.trim()"
                src="@/assets/chat/icon_send.svg"
                alt=""
              />
              <SendIcon
                v-show="editText.trim() && editText.trim() !== chatRecord.problem_text.trim()"
              />
            </el-button>
          </div>
        </div>
      </div>
      <div class="avatar ml-8" v-if="showAvatar">
        <el-image
          v-if="application.user_avatar"
          :src="application.user_avatar"
          alt=""
          fit="cover"
          style="width: 28px; height: 28px; display: block"
        />
        <el-avatar v-else :size="28">
          <img src="@/assets/user-icon.svg" style="width: 50%" alt="" />
        </el-avatar>
      </div>
    </div>
    <div class="question-edit-button text-right mt-4" v-if="!selection && props.type === 'ai-chat'">
      <div v-if="!isReQuestion">
        <el-tooltip effect="dark" :content="$t('common.edit')" placement="top" v-if="props.isLast">
          <el-button text :aria-label="$t('common.edit')" @click.stop="handleEdit(chatRecord)">
            <AppIcon class="color-secondary" iconName="app-edit"></AppIcon>
          </el-button>
        </el-tooltip>
        <el-tooltip effect="dark" :content="$t('common.copy')" placement="top">
          <el-button
            text
            :aria-label="$t('common.copy')"
            @click.stop="copyClick(chatRecord?.problem_text)"
          >
            <AppIcon class="color-secondary" iconName="app-copy"></AppIcon>
          </el-button>
        </el-tooltip>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { type chatType } from '@/api/type/application'
import { getImgUrl, downloadByURL } from '@/utils/common'
import { useRoute } from 'vue-router'
import { computed, ref, nextTick } from 'vue'
import { getAttrsArray } from '@/utils/array'
import { copyClick } from '@/utils/clipboard'
const route = useRoute()
const {
  query: { mode },
} = route as any
const props = defineProps<{
  application: any
  chatRecord: chatType
  chatManagement: any
  sendMessage: (question: string, other_params_data?: any, chat?: chatType) => Promise<boolean>
  type: 'log' | 'ai-chat' | 'debug-ai-chat' | 'share'
  isLast: boolean
  selection?: boolean
}>()

const sending = ref(false)
const isReQuestion = ref<boolean>(false)
const editText = ref<string>('')
const direction = ref<'horizontal' | 'vertical'>('horizontal')

const showAvatar = computed(() => {
  return props.application.show_user_avatar == undefined ? true : props.application.show_user_avatar
})

const document_list = computed(() => {
  if (props.chatRecord?.upload_meta) {
    return props.chatRecord.upload_meta?.document_list || []
  }
  const startNode = props.chatRecord.execution_details?.find(
    (detail) => detail.type === 'start-node',
  )
  return startNode?.document_list || []
})
const image_list = computed(() => {
  if (props.chatRecord?.upload_meta) {
    return props.chatRecord.upload_meta?.image_list || []
  }
  const startNode = props.chatRecord.execution_details?.find(
    (detail) => detail.type === 'start-node',
  )
  return startNode?.image_list || []
})
const video_list = computed(() => {
  if (props.chatRecord?.upload_meta) {
    return props.chatRecord.upload_meta?.video_list || []
  }
  const startNode = props.chatRecord.execution_details?.find(
    (detail) => detail.type === 'start-node',
  )
  return startNode?.video_list || []
})
const audio_list = computed(() => {
  if (props.chatRecord?.upload_meta) {
    return props.chatRecord.upload_meta?.audio_list || []
  }
  const startNode = props.chatRecord.execution_details?.find(
    (detail) => detail.type === 'start-node',
  )
  return startNode?.audio_list || []
})
const other_list = computed(() => {
  if (props.chatRecord?.upload_meta) {
    return props.chatRecord.upload_meta?.other_list || []
  }
  const startNode = props.chatRecord.execution_details?.find(
    (detail) => detail.type === 'start-node',
  )
  return startNode?.other_list || []
})
const getClassName = computed(() => {
  return document_list.value.length >= 2 || other_list.value.length >= 2
    ? 'media_2'
    : document_list.value.length
      ? `media_${document_list.value.length}`
      : other_list.value.length
        ? `media_${other_list.value.length}`
        : `media_0`
})

function downloadFile(item: any) {
  downloadByURL(item.url, item.name)
}

function handleEdit(chatRecord: any) {
  isReQuestion.value = true
  editText.value = chatRecord.problem_text
  nextTick(() => quickInputRef.value?.focus())
}

const cancelReQuestion = () => {
  isReQuestion.value = false
}

const quickInputRef = ref()
async function sendReQuestionMessage(event?: KeyboardEvent) {
  if (event?.isComposing || event?.keyCode === 229) return
  if (event) {
    if (mode === 'mobile' || /Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent)) return
    if (event.shiftKey && !event.ctrlKey && !event.metaKey && !event.altKey) return
    if (event.ctrlKey || event.altKey || event.metaKey) return insertNewlineAtCursor(event)
    event.preventDefault()
  }
  const record = props.chatRecord
  const draft = editText.value
  if (
    sending.value ||
    !props.isLast ||
    !draft.trim() ||
    draft.trim() === record.problem_text.trim()
  )
    return
  const container =
    record.upload_meta || record.execution_details?.find((detail) => detail.type === 'start-node')
  sending.value = true
  try {
    const accepted = await props.sendMessage(
      draft,
      {
        re_chat: true,
        image_list: container?.image_list || [],
        document_list: container?.document_list || [],
        audio_list: container?.audio_list || [],
        video_list: container?.video_list || [],
        other_list: container?.other_list || [],
        chat_record_id: record.record_id || record.id,
      },
      record,
    )
    // Keep the previous answer and citations until validation accepts the edit.
    if (!accepted) return
    record.problem_text = draft
    reset_answer_text_list(record.answer_text_list)
    record.write_ed = false
    isReQuestion.value = false
  } catch {
    // Validation is reported by the parent. Leave the draft available.
  } finally {
    sending.value = false
  }
}

const insertNewlineAtCursor = (event?: any) => {
  const textarea = quickInputRef.value.$el.querySelector(
    '.el-textarea__inner',
  ) as HTMLTextAreaElement
  const startPos = textarea.selectionStart
  const endPos = textarea.selectionEnd
  // 阻止默认行为（避免额外的换行符）
  event.preventDefault()
  // 在光标处插入换行符
  editText.value = editText.value.slice(0, startPos) + '\n' + editText.value.slice(endPos)
  nextTick(() => {
    textarea.setSelectionRange(startPos + 1, startPos + 1) // 光标定位到换行后位置
  })
}

const reset_answer_text_list = (answer_text_list: any) => {
  answer_text_list.splice(0, answer_text_list.length)
  answer_text_list.push([])
}
</script>
<style lang="scss" scoped>
.question-content {
  display: flex;
  justify-content: flex-end;
  padding-left: var(--padding-left);
  width: 100%;
  box-sizing: border-box;

  .content {
    min-width: 0;
    max-width: 100%;
    background: var(--el-color-primary-light-9, #d6e2ff);
    padding-left: 16px;
    padding-right: 16px;
  }

  .download-file {
    height: 43px;

    &:hover {
      color: var(--el-color-primary);
      border: 1px solid var(--el-color-primary);

      .download-button {
        display: block;
        text-align: center;
        line-height: 26px;
      }

      .show {
        display: none;
      }
    }

    .download-button {
      display: none;
    }
  }

  .media-file-width {
    :deep(.el-space__item) {
      width: 49% !important;
    }
  }

  .media_2 {
    flex: 1;
  }

  .media_0 {
    flex: inherit;
  }

  .media_1 {
    width: 50%;
  }
}

.ai-chat--wallpaper .question-turn--reader .question-content > .content {
  background: var(--el-bg-color);
}

.question-turn--reader {
  .question-content > .content {
    width: fit-content;
    max-width: min(85%, 640px);
    border-radius: 14px 14px 4px 14px;
    background-color: var(--el-color-primary-light-9, #eff6ff);
    color: var(--el-text-color-primary);
    padding: 10px 15px;
    line-height: 1.65;

    &.media_1,
    &.media_2 {
      width: min(100%, 560px);
    }
    .text {
      overflow-wrap: anywhere;
      word-break: normal;
    }
    :deep(.el-space),
    .file,
    audio,
    video {
      max-width: 100%;
    }
  }
  .question-content__operate {
    min-width: 0;
    :deep(.operate-textarea) {
      background-color: var(--el-bg-color);
      border: 1px solid var(--el-border-color);
      border-radius: 12px;
      .el-textarea__inner {
        font-size: 16px;
      }
    }
  }
}

.question-edit-button {
  min-height: 32px;
  .el-button {
    padding: 6px;
    margin-left: 4px;
  }
}

@media (hover: hover) and (pointer: fine) {
  .question-turn:not(:hover):not(:focus-within) .question-edit-button {
    opacity: 0;
  }
}

@media (pointer: coarse) {
  .question-edit-button .el-button {
    min-width: 40px;
    min-height: 40px;
  }
}

@container chat-reader (max-width: 600px) {
  .question-turn--reader .question-content > .content {
    max-width: 100%;
    padding: 9px 12px;
  }
}

@media only screen and (max-width: 768px) {
  .question-content {
    .media-file-width {
      :deep(.el-space__item) {
        min-width: 100% !important;
      }
    }

    .media_1 {
      width: 100%;
    }
  }
}

.debug-ai-chat {
  .question-content {
    .media-file-width {
      :deep(.el-space__item) {
        min-width: 100% !important;
      }
    }

    .media_1 {
      width: 100%;
    }
  }
}

.question-content {
  &__operate {
    position: relative;
    width: 100%;
    box-sizing: border-box;
    z-index: 10;

    :deep(.operate-textarea) {
      box-shadow: 0px 6px 24px 0px rgba(var(--el-text-color-primary-rgb), 0.08);
      background-color: #ffffff;
      border-radius: 8px;
      border: 1px solid #ffffff;
      box-sizing: border-box;

      &:has(.el-textarea__inner:focus) {
        border: 1px solid var(--el-color-primary);
      }

      .el-textarea__inner {
        border-radius: 8px !important;
        box-shadow: none;
        resize: none;
        padding: 13px 16px;
        box-sizing: border-box;
        min-height: 47px !important;
        height: 0;
      }

      .operate {
        padding: 6px 10px;

        .sent-button {
          max-height: none;

          .el-icon {
            font-size: 24px;
          }
        }

        .el-loading-spinner {
          margin-top: -15px;

          .circular {
            width: 31px;
            height: 31px;
          }
        }
      }
    }

    .file-image {
      position: relative;
      overflow: inherit;

      .delete-icon {
        position: absolute;
        right: -5px;
        top: -5px;
        z-index: 1;
      }
    }

    .upload-tooltip-width {
      width: 300px;
    }
  }
}
</style>
