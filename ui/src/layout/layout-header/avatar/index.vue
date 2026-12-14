<template>
  <el-dropdown trigger="click" placement="bottom-end" max-height="calc(100dvh - 88px)">
    <button
      type="button"
      class="account-trigger"
      :aria-label="user.userInfo?.nick_name || user.userInfo?.username || $t('views.login.loginForm.username.label')"
    >
      <AccountAvatar class="account-icon" />
      <span class="account-name ellipsis">{{ user.userInfo?.nick_name || user.userInfo?.username }}</span>
      <el-icon aria-hidden="true"><ArrowDown /></el-icon>
    </button>

    <template #dropdown>
      <el-dropdown-menu class="avatar-dropdown">
        <div class="userInfo flex align-center">
          <div class="mr-12 flex align-center">
            <AccountAvatar class="account-menu-icon" />
          </div>
          <div style="width: 90%">
            <p class="bold mb-4" style="font-size: 14px">
              {{ i18n_name(user.userInfo?.nick_name as string) }}
              <span class="color-secondary lighter">({{ user.userInfo?.username }})</span>
            </p>
            <template v-if="user.userInfo?.role_name && user.userInfo.role_name.length > 0">
              <TagGroup
                size="small"
                :tags="role_list"
                v-if="hasPermission(FeatureConst.ROLE_MANAGEMENT, 'OR')"
              />
            </template>
          </div>
        </div>
        <el-dropdown-item
          class="border-t"
          @click="router.push({ name: 'system' })"
          v-if="
            hasPermission(
              [
                RoleConst.EXTENDS_ADMIN,
                RoleConst.EXTENDS_WORKSPACE_MANAGE,
                RoleConst.ADMIN,
                RoleConst.WORKSPACE_MANAGE,
              ],
              'OR',
            ) ||
            (user.hasLocalCapability('role_management') &&
              hasPermission([PermissionConst.ROLE_READ, PermissionConst.USER_READ], 'OR'))
          "
        >
          <div class="flex-between w-full">
            {{ $t('views.system.title') }}
          </div>
        </el-dropdown-item>
        <el-dropdown-item
          @click="openResetPassword"
          v-if="
            user.userInfo?.source === 'LOCAL' &&
            hasPermission(
              new ComplexPermission(
                [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE, RoleConst.USER],
                [PermissionConst.CHANGE_PASSWORD],
                [],
                'OR',
              ),
              'OR',
            )
          "
        >
          {{ $t('views.login.resetPassword') }}
        </el-dropdown-item>
        <el-dropdown-item
          style="padding: 0"
          @click.stop
          v-if="
            hasPermission(
              new ComplexPermission(
                [RoleConst.ADMIN, RoleConst.WORKSPACE_MANAGE, RoleConst.USER],
                [PermissionConst.SWITCH_LANGUAGE],
                [],
                'OR',
              ),
              'OR',
            )
          "
        >
          <el-dropdown class="w-full" trigger="hover" placement="left-start">
            <div class="flex-between w-full" style="line-height: 22px; padding: 12px 11px">
              <span> {{ $t('layout.language') }}</span>
              <el-icon>
                <ArrowRight />
              </el-icon>
            </div>

            <template #dropdown>
              <el-dropdown-menu class="w-180">
                <el-dropdown-item
                  v-for="(lang, index) in langList"
                  :key="index"
                  :value="lang.value"
                  @click="changeLang(lang.value)"
                  class="flex-between"
                >
                  <span :class="lang.value === user.userInfo?.language ? 'primary' : ''">{{
                    lang.label
                  }}</span>

                  <el-icon
                    :class="lang.value === user.userInfo?.language ? 'primary' : ''"
                    v-if="lang.value === user.userInfo?.language"
                  >
                    <Check />
                  </el-icon>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </el-dropdown-item>
        <slot />
        <el-dropdown-item class="border-t" @click="logout">
          {{ $t('layout.logout') }}
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
  <ResetPassword ref="resetPasswordRef"></ResetPassword>

  <!-- <UserPwdDialog ref="UserPwdDialogRef" /> -->
</template>
<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import useStore from '@/stores'
import { useRouter } from 'vue-router'
import { t } from '@/locales'
import ResetPassword from './ResetPassword.vue'
import AccountAvatar from './AccountAvatar.vue'
// import UserPwdDialog from '@/views/user-manage/component/UserPwdDialog.vue'
import { ComplexPermission } from '@/utils/permission/type'
import { langList } from '@/locales/index'
import { hasPermission } from '@/utils/permission'
import { PermissionConst, RoleConst, FeatureConst } from '@/utils/permission/data'
import { i18n_name } from '@/utils/common'

const { user, login } = useStore()
const router = useRouter()

const resetPasswordRef = ref<InstanceType<typeof ResetPassword>>()

// const { changeLocale } = useLocale()
const changeLang = (lang: string) => {
  user.postUserLanguage(lang)
  // changeLocale(lang)
}
const openResetPassword = () => {
  resetPasswordRef.value?.open()
}
const m: any = {
  系统管理员: 'layout.about.inner_admin',
  工作空间管理员: 'layout.about.inner_wsm',
  普通用户: 'layout.about.inner_user',
}
const role_list = computed(() => {
  if (!user.userInfo) {
    return []
  }
  return user.userInfo?.role_name?.map((name) => {
    const inner = m[name]
    if (inner) {
      return t(inner)
    }
    return name
  })
})
const logout = () => {
  const source = user.userInfo?.source
  login.logout().then(() => {
    if (source && ['CAS', 'OIDC', 'OAuth2'].includes(source)) {
      router.push({ name: 'login', query: { login_mode: 'manual' } })
    } else {
      router.push({ name: 'login' })
    }
  })
}

onMounted(() => {
  if (user.userInfo?.is_edit_password) {
    resetPasswordRef.value?.open()
  }
})
</script>
<style lang="scss" scoped>
.account-trigger {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: clamp(10px, 1.14vw, 18px);
  min-height: 44px;
  border: none;
  padding: 0;
  background: transparent;
  cursor: pointer;
  color: var(--shell-text);
  font: inherit;
  border-radius: 4px;

  .account-icon {
    width: 36px;
    height: 36px;
    color: #0b0b0b;
  }
  .account-name {
    max-width: 8em;
    font-size: clamp(16px, 1.39vw, 21px);
    line-height: 1.4;
    font-weight: 600;
    letter-spacing: 0.035em;
  }
  .el-icon {
    font-size: 18px;
    color: inherit;
  }
  &:hover,
  &[aria-expanded='true'] {
    color: var(--shell-accent);
  }
  @media (max-width: 1200px) {
    gap: 8px;
    .account-name {
      max-width: 6em;
    }
  }
  @media (max-width: 960px) {
    width: 44px;
    justify-content: center;
    .account-icon {
      width: 32px;
      height: 32px;
    }
    .account-name,
    .el-icon {
      display: none;
    }
  }
}

.avatar-dropdown {
  min-width: 210px;
  max-width: min(400px, calc(100vw - 32px));
  overflow-wrap: anywhere;

  .userInfo {
    padding: 12px 11px;
  }

  .account-menu-icon {
    width: 32px;
    height: 32px;
    flex: none;
  }

  .account-license a {
    display: block;
    padding: 7px 12px;
    color: var(--kline-admin-muted, #5f5c59);
    font-size: 12px;
    text-decoration: underline;
    text-underline-offset: 2px;

    &:focus-visible {
      outline: 2px solid #ba1711;
      outline-offset: -2px;
    }
  }

  :deep(.el-dropdown-menu__item) {
    min-height: 40px;
    padding: 10px 12px;
    box-sizing: border-box;

    &:hover,
    &:focus {
      background: #f7f6f5;
      color: #a71a14;
    }
    &:focus-visible {
      outline: 2px solid #ba1711;
      outline-offset: -2px;
    }
  }
}
</style>
