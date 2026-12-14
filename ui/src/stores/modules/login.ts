import { defineStore } from 'pinia'
import { type Ref } from 'vue'
import LoginApi from '@/api/user/login'
import { exchangeOidcResponse, type OidcResponse } from '@/api/user/oidc'
import type { LoginRequest } from '@/api/type/login'
import useUserStore from './user'

const useLoginStore = defineStore('login', {
  state: () => ({
    token: '',
  }),
  actions: {
    getToken(): string | null {
      if (this.token) {
        return this.token
      }
      return localStorage.getItem('token')
    },

    async asyncLogin(data: any, loading?: Ref<boolean>) {
      return LoginApi.login(data).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile(loading)
      })
    },
    async completeOidc(response: OidcResponse) {
      const token = await exchangeOidcResponse(response)
      const user = useUserStore()
      user.$reset()
      try {
        this.token = token
        localStorage.setItem('token', token)
        await user.profile()
      } catch (error) {
        this.$reset()
        user.$reset()
        localStorage.removeItem('token')
        localStorage.removeItem('userInfo')
        throw error
      }
    },
    async asyncLdapLogin(data: LoginRequest, loading?: Ref<boolean>) {
      return LoginApi.ldapLogin(data).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile(loading)
      })
    },
    async dingCallback(code: string) {
      return LoginApi.getDingCallback(code).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile()
      })
    },
    async dingOauth2Callback(code: string) {
      return LoginApi.getDingOauth2Callback(code).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile()
      })
    },
    async wecomCallback(code: string) {
      return LoginApi.getWecomCallback(code).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile()
      })
    },
    async larkCallback(code: string) {
      return LoginApi.getLarkCallback(code).then((ok) => {
        this.token = ok?.data?.token
        localStorage.setItem('token', ok?.data?.token)
        const user = useUserStore()
        return user.profile()
      })
    },

    clearLocalSession() {
      this.$reset()
      useUserStore().$reset()
      localStorage.removeItem('userInfo')
      localStorage.removeItem('token')
    },
    async logout() {
      await LoginApi.logout()
      this.clearLocalSession()
      return true
    },
    async getAuthType() {
      return LoginApi.getAuthType().then((ok) => {
        return ok.data
      })
    },
    async getQrType() {
      return LoginApi.getQrType().then((ok) => {
        return ok.data
      })
    },
    async getQrSource() {
      return LoginApi.getQrSource().then((ok) => {
        return ok.data
      })
    },
    async samlLogin() {
      return LoginApi.samlLogin().then((ok) => {
      })
    }
  },
})

export default useLoginStore
