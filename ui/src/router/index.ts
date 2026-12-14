import { hasPermission, set_next_route } from '@/utils/permission/index'
import { findAccessibleRoute, getChildRouteList, getPermissionRoute } from '@/router/common'
import NProgress from 'nprogress'
import {
  createRouter,
  createWebHistory,
  type NavigationGuardNext,
  type RouteLocationNormalized,
  type RouteRecordName,
} from 'vue-router'
import useStore from '@/stores'
import { routes } from '@/router/routes'
import { readOidcResponse } from '@/api/user/oidc'

let pendingOidcResponse = readOidcResponse()
export function takeOidcResponse() {
  const response = pendingOidcResponse
  pendingOidcResponse = null
  return response
}

NProgress.configure({ showSpinner: false, speed: 500, minimum: 0.3 })
const router = createRouter({
  history: createWebHistory(window.Kline?.prefix ? window.Kline?.prefix : import.meta.env.BASE_URL),
  routes: routes,
})

// 路由前置拦截器
router.beforeEach(
  async (to: RouteLocationNormalized, from: RouteLocationNormalized, next: NavigationGuardNext) => {
    NProgress.start()
    if (to.name === '404' || to.name === 'NoService') {
      next()
      return
    }
    const { user, login } = useStore()

    const notAuthRouteNameList = [
      'login',
      'OidcCallback',
      'ForgotPassword',
      'ResetPassword',
      'Chat',
      'UserLogin',
    ]
    if (!notAuthRouteNameList.includes(to.name ? to.name.toString() : '')) {
      if (to.query && to.query.token) {
        localStorage.setItem('token', to.query.token.toString())
      }
      const token = login.getToken()
      if (!token) {
        next({
          path: '/login',
        })
        return
      }
      if (!user.userInfo) {
        try {
          await user.profile()
        } catch (error: any) {
          // The user record may have loaded before profile or theme retrieval failed.
          user.userInfo = null
          if ((error?.response?.status ?? error?.code) === 401) {
            localStorage.removeItem('token')
            localStorage.removeItem('userInfo')
            next({ name: 'login' })
          } else {
            next({ name: 'NoService' })
          }
          return
        }
      }
    }
    set_next_route(to)
    // Resolve menu groups after loading the profile; never assume the first tab is allowed.
    if (to.matched.some((record) => record.name === 'system')) {
      const allowed = to.matched.every(
        (record) => !record.meta.permission || hasPermission(record.meta.permission as any, 'OR'),
      )
      const current = to.matched[to.matched.length - 1]
      if (!allowed) {
        next({ name: 'noPermissionD' })
      } else if (current.children.length) {
        const leaf = findAccessibleRoute(current.children)
        next(
          leaf?.name
            ? { name: leaf.name, query: to.query, hash: to.hash, replace: true }
            : { name: 'noPermissionD' },
        )
      } else {
        next()
      }
      return
    }
    if (to.meta.permission && !hasPermission(to.meta.permission as any, 'OR')) {
      next(getPermissionRoute(routes, to))
      return
    }
    next()
  },
)
router.afterEach(() => {
  NProgress.done()
})
export const getChildRouteListByPathAndName = (path: any, name?: RouteRecordName | any) => {
  return getChildRouteList(routes, path, name)
}

export default router
