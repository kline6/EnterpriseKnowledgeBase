<template>
  <main class="flex-center h-full" role="status">{{ $t('views.login.oidc.completing') }}</main>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { takeOidcResponse } from '@/router'
import useStore from '@/stores'

const router = useRouter()
const { login, user } = useStore()
const { locale } = useI18n({ useScope: 'global' })

onMounted(async () => {
  const response = takeOidcResponse()
  try {
    if (!response) throw new Error('Missing sign-in response')
    await login.completeOidc(response)
    locale.value = user.getLanguage()
  } catch {
    await router.replace({
      name: 'login',
      query: {
        login_mode: 'manual',
        oidc_error: response && 'error' in response && response.error === 'access_denied'
          ? 'cancelled'
          : 'failed',
      },
    })
    return
  }
  await router.replace({ name: 'home' })
})
</script>
