<template>
  <el-dialog
    v-model="resetPasswordDialog"
    :title="$t('views.login.resetPassword')"
    destroy-on-close
    append-to-body
    align-center
    :close-on-click-modal="false"
    :show-close="!loading"
    width="min(460px, calc(100vw - 32px))"
    :close-on-press-escape="false"
  >
    <el-form
      class="reset-password-form"
      ref="resetPasswordFormRef1"
      :model="resetPasswordForm"
      :rules="rules1"
      label-position="top"
    >
      <p v-if="!props.emitConfirm" class="mb-16 lighter">{{ $t('views.login.passwordPolicy') }}</p>
      <el-form-item prop="password" :label="$t('views.login.loginForm.new_password.label')">
        <el-input
          type="password"
          class="input-item"
          v-model="resetPasswordForm.password"
          autocomplete="new-password"
          :placeholder="$t('views.login.loginForm.new_password.placeholder')"
          show-password
        >
        </el-input>
      </el-form-item>
      <el-form-item prop="re_password" :label="$t('views.login.loginForm.re_password.label')">
        <el-input
          type="password"
          class="input-item"
          v-model="resetPasswordForm.re_password"
          autocomplete="new-password"
          :placeholder="$t('views.login.loginForm.re_password.placeholder')"
          show-password
        >
        </el-input>
      </el-form-item>
    </el-form>
    <template #footer>
      <div class="dialog-footer">
        <el-button :disabled="loading" @click="resetPasswordDialog = false">{{ $t('common.cancel') }}</el-button>
        <el-button type="primary" :loading="loading" @click="resetPassword">
          {{ $t('common.save') }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import type {ResetCurrentUserPasswordRequest} from '@/api/type/user'
import type {FormInstance, FormRules} from 'element-plus'
import UserApi from '@/api/user/user'
import useStore from '@/stores'
import {useRouter} from 'vue-router'
import {t} from '@/locales'
import { MsgError, MsgSuccess } from '@/utils/message'
import JSEncrypt from "jsencrypt";

const props = defineProps<{
  emitConfirm?: boolean // 在父级调接口
}>()

const emit = defineEmits<{
  (e: 'confirm', value: ResetCurrentUserPasswordRequest): void
}>()

const router = useRouter()
const {login, user} = useStore()
const resetPasswordDialog = ref<boolean>(false)

const resetPasswordForm = ref<ResetCurrentUserPasswordRequest>({
  code: '',
  password: '',
  re_password: '',
})

const resetPasswordFormRef1 = ref<FormInstance>()
const resetPasswordFormRef2 = ref<FormInstance>()

const loading = ref<boolean>(false)
const isDisabled = ref<boolean>(false)
const time = ref<number>(60)

const rules1 = ref<FormRules<ResetCurrentUserPasswordRequest>>({
  password: [
    {
      required: true,
      message: t('views.login.enterPassword'),
      trigger: 'blur',
    },
    {
      min: 6,
      max: 20,
      message: t('views.login.loginForm.password.lengthMessage'),
      trigger: 'blur',
    },
  ],
  re_password: [
    {
      required: true,
      message: t('views.login.loginForm.re_password.requiredMessage'),
      trigger: 'blur',
    },
    {
      min: 6,
      max: 20,
      message: t('views.login.loginForm.password.lengthMessage'),
      trigger: 'blur',
    },
    {
      validator: (rule, value, callback) => {
        if (resetPasswordForm.value.password != resetPasswordForm.value.re_password) {
          callback(new Error(t('views.login.loginForm.re_password.validatorMessage')))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
})

const handleTimeChange = () => {
  if (time.value <= 0) {
    isDisabled.value = false
    time.value = 60
  } else {
    setTimeout(() => {
      time.value--
      handleTimeChange()
    }, 1000)
  }
}

const open = () => {
  resetPasswordForm.value = {
    //code: '',
    password: '',
    re_password: '',
  }
  resetPasswordDialog.value = true
  resetPasswordFormRef1.value?.resetFields()
  resetPasswordFormRef2.value?.resetFields()
}
const resetPassword = async () => {
  const form = resetPasswordFormRef1.value
  if (!form || loading.value) return
  loading.value = true
  try {
    if (!(await form.validate().catch(() => false))) return
    if (props.emitConfirm) {
      emit('confirm', resetPasswordForm.value)
      return
    }
    const JSEncryptCtor = (JSEncrypt as any)?.default ?? JSEncrypt
    const js = new JSEncryptCtor()
    js.setPublicKey(user.rsaKey)
    const encryptedData = js.encrypt(JSON.stringify(resetPasswordForm.value))
    if (!encryptedData) {
      MsgError(t('common.notFound.NoService'))
      return
    }
    const result = await UserApi.resetCurrentPassword({ encryptedData })
    if (result.data !== true) {
      MsgError(t('common.notFound.NoService'))
      return
    }
    // The server already ended this session. A second logout would return 401.
    login.clearLocalSession()
    close()
    MsgSuccess(t('views.userManage.tip.updatePwdSuccess'))
    await router.replace({ name: 'login' })
  } catch (error: any) {
    // Validation and permission errors already have messages from the API interceptor.
    if ((!error?.response && typeof error?.code !== 'number') || error?.response?.status >= 500) {
      MsgError(t('common.notFound.NoService'))
    }
  } finally {
    loading.value = false
  }
}
const close = () => {
  resetPasswordDialog.value = false
}

defineExpose({open, close})
</script>
<style lang="scss" scope></style>
