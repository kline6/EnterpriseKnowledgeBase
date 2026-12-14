<!-- Mounted only by tests/chat-preview.mjs. No real identities or account APIs. -->
<template>
  <main v-if="login" class="demo-account-page">
    <section class="demo-account-card" aria-labelledby="demo-login-title">
      <div class="demo-brand"><LogoIcon width="32px" height="32px" /> Kline</div>
      <h1 id="demo-login-title">登录示例账号</h1>
      <p role="status" v-if="account.notice">{{ account.notice }}</p>
      <form class="demo-account-form" autocomplete="off" @submit.prevent="loginDemo">
        <label for="demo-username">示例用户名</label>
        <el-input id="demo-username" :model-value="account.username" readonly />
        <label for="demo-login-password">示例密码</label>
        <el-input
          id="demo-login-password"
          v-model="current"
          type="password"
          show-password
          placeholder="仅输入演示用密码"
          autocomplete="off"
          @input="error = ''"
        />
        <p>{{ account.hint }}</p>
        <small>仅供离线体验，请勿输入真实密码。刷新页面后恢复初始示例账号。</small>
        <p role="alert" v-if="error">{{ error }}</p>
        <el-button type="primary" native-type="submit" class="demo-login-submit">登录</el-button>
      </form>
    </section>
  </main>
  <el-dialog
    v-else
    v-model="visible"
    title="修改示例密码"
    width="min(420px, calc(100vw - 32px))"
    class="demo-password-dialog"
    align-center
    append-to-body
    destroy-on-close
    @closed="clear"
  >
    <form class="demo-account-form" autocomplete="off" @submit.prevent="changeDemo">
      <small>仅当前页面有效，刷新后恢复初始示例账号。请勿输入真实密码。</small>
      <label for="demo-current">当前示例密码</label>
      <el-input
        id="demo-current"
        v-model="current"
        type="password"
        show-password
        autocomplete="off"
        @input="error = ''"
      />
      <p>{{ account.hint }}</p>
      <label for="demo-new">新示例密码</label>
      <el-input
        id="demo-new"
        v-model="next"
        type="password"
        show-password
        placeholder="6 至 20 个字符"
        autocomplete="off"
        @input="error = ''"
      />
      <label for="demo-confirmation">确认新示例密码</label>
      <el-input
        id="demo-confirmation"
        v-model="confirmation"
        type="password"
        show-password
        autocomplete="off"
        @input="error = ''"
      />
      <p role="alert" v-if="error">{{ error }}</p>
      <div class="demo-form-actions">
        <el-button class="demo-cancel" @click="visible = false">取消</el-button>
        <el-button type="primary" native-type="submit" class="demo-password-submit"
          >保存并重新登录</el-button
        >
      </div>
    </form>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { account } from 'mocks'

// PC/embed open the dialog via a ref; the mobile drawer controls v-model:show.
defineOptions({ inheritAttrs: false })
defineProps({ login: Boolean })
const visible = defineModel('show', { type: Boolean, default: false })
const current = ref('')
const next = ref('')
const confirmation = ref('')
const error = ref('')
function clear() {
  current.value = ''
  next.value = ''
  confirmation.value = ''
  error.value = ''
}
watch(visible, clear)
function open() {
  visible.value = true
}
function loginDemo() {
  if (!account.login(account.username, current.value)) {
    error.value = '示例密码不正确，请重试。'
    return
  }
  clear()
}
function changeDemo() {
  error.value = account.change(current.value, next.value, confirmation.value)
  if (!error.value) {
    visible.value = false
    clear()
  }
}
defineExpose({ open })
</script>

<style lang="scss" scoped>
.demo-account-page {
  display: grid;
  min-height: 100vh;
  min-height: 100dvh;
  box-sizing: border-box;
  padding: 16px;
  place-items: center;
  background: #f5f7fa;
  color: #0f172a;
}
.demo-account-card {
  box-sizing: border-box;
  width: min(100%, 400px);
  padding: clamp(20px, 5vw, 32px);
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  background: #fff;
  h1 {
    font-size: 22px;
    margin: 24px 0 12px;
  }
}
.demo-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 18px;
  font-weight: 600;
}
.demo-account-form {
  display: grid;
  gap: 10px;
  label {
    margin-top: 6px;
    font-weight: 500;
  }
  :deep(.el-input__inner) {
    min-height: 40px;
    font-size: 16px;
  }
  .el-button {
    min-height: 40px;
  }
  .demo-login-submit {
    margin-top: 8px;
  }
  small,
  p {
    font-size: 13px;
    line-height: 1.6;
    color: #475569;
    margin: 0;
  }
  [role='alert'] {
    color: #b42318;
  }
}
.demo-form-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
}
</style>
