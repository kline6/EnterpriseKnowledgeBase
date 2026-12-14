<template>
  <nav
    ref="navigation"
    class="top-menu-container"
    :aria-label="$t('views.workspace.title')"
    @keydown="moveFocus"
  >
    <MenuItem
      :menu="menu"
      v-hasPermission="menu.meta?.permission"
      v-for="menu in topMenuList"
      :key="menu.path"
    />
  </nav>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getChildRouteListByPathAndName } from '@/router/index'
import { hasPermission } from '@/utils/permission/index'
import MenuItem from './MenuItem.vue'

const topMenuList = computed(() => {
  const menu = getChildRouteListByPathAndName('/', 'root').filter(
    (item) =>
      item.meta?.menu &&
      (item.meta.permission ? hasPermission(item.meta.permission as any, 'OR') : true),
  )
  menu.sort(
    (a, b) =>
      (a.meta ? (a.meta.order ? (a.meta.order as number) : 1) : 1) -
      (b.meta ? (b.meta.order ? (b.meta.order as number) : 1) : 1),
  )
  return menu
})

// A horizontal strip can overflow on small screens or with translated labels.
// Reveal the selected item without stealing focus or scrolling the page.
const navigation = ref<HTMLElement>()
const route = useRoute()
let resize: ResizeObserver | undefined

function revealSelected() {
  const root = navigation.value
  const current = root?.querySelector<HTMLElement>('[aria-current="page"]')
  if (!root || !current) return
  const node = current.getBoundingClientRect()
  const bounds = root.getBoundingClientRect()
  if (node.left < bounds.left) root.scrollLeft += node.left - bounds.left
  else if (node.right > bounds.right) root.scrollLeft += node.right - bounds.right
}

function moveFocus(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey) return
  if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)) return
  const root = event.currentTarget as HTMLElement
  const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'))
    .filter((node) => node.getClientRects().length)
  const current = buttons.indexOf(event.target as HTMLButtonElement)
  if (current < 0) return
  event.preventDefault()
  const next =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? buttons.length - 1
        : (current + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length
  buttons[next].focus()
}

watch(() => route.fullPath, revealSelected, { flush: 'post' })
onMounted(() => {
  revealSelected()
  if (navigation.value && typeof ResizeObserver !== 'undefined') {
    resize = new ResizeObserver(revealSelected)
    resize.observe(navigation.value)
  }
})
onBeforeUnmount(() => resize?.disconnect())
</script>
<style lang="scss" scoped>
.top-menu-container {
  display: flex;
  align-items: center;
  gap: clamp(18px, 3.05vw, 52px);
  align-self: stretch;
  min-width: 0;
  overflow-x: auto;
  overscroll-behavior-inline: contain;
  scrollbar-width: thin;
  scrollbar-color: var(--shell-border) transparent;
  @media (max-width: 1200px) {
    gap: 14px;
  }
  @media (max-width: 960px) {
    gap: clamp(5px, 2vw, 18px);
    border-top: 1px solid var(--shell-border);
    box-sizing: border-box;
  }
}
</style>
