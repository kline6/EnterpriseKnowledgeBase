<template>
  <div class="login-form-container p-24">
    <div class="login-title">
      <div class="logo text-center">
        <slot name="logo">
          <AdminWordmark />
        </slot>
      </div>
      <div class="sub-title text-center" v-if="subTitle">
        <el-text type="info">{{ subTitle }}</el-text>
      </div>
    </div>
    <el-card class="login-card">
      <slot></slot>
    </el-card>
  </div>
</template>
<script setup lang="ts">
import AdminWordmark from '../layout-header/AdminWordmark.vue'

defineProps({
  title: String,
  subTitle: String,
})
</script>
<style lang="scss" scoped>
.login-form-container {
  max-width: 100%;
  box-sizing: border-box;
  padding: 24px 18px;

  .login-title {
    margin-bottom: 28px;
    .sub-title {
      margin-top: 12px;
      font-size: 16px;
      line-height: 1.6;
      :deep(.el-text) {
        color: var(--kline-admin-muted);
      }
    }
  }
  .login-card {
    padding: clamp(20px, 4vw, 32px) !important;
    border-radius: 10px !important;
    border: 1px solid var(--kline-admin-line, #e5e4e2) !important;
    background: #fff !important;
    box-shadow: 0 8px 28px rgb(25 23 21 / 6%) !important;
    backdrop-filter: none;

    :deep(.el-card__body) {
      padding: 0;
    }
    :deep(h2) {
      display: flex;
      align-items: center;
      gap: 12px;
      font-size: 22px;
      line-height: 1.4;
      color: var(--kline-admin-ink);
      &::before {
        content: '';
        width: 24px;
        height: 4px;
        flex: none;
        background: var(--kline-admin-accent);
      }
    }
    :deep(.el-button--large) {
      min-height: 44px;
    }
    :deep(.el-input__wrapper) {
      min-height: 44px;
      box-sizing: border-box;
    }
    :deep(.el-button--primary:not(.is-link):not(.is-text):not(.is-plain):not(.is-disabled)) {
      background: var(--el-color-primary);
      box-shadow: none;
      &:hover,
      &:focus {
        background: var(--el-color-primary-dark-2);
        filter: none;
        box-shadow: none;
      }
    }
  }

  @media (max-width: 520px) {
    --wordmark-size: 40px;
    --wordmark-title-width: 4.5em;
    padding-inline: 12px;
    .login-title {
      margin-bottom: 16px;
    }
  }
}
</style>
