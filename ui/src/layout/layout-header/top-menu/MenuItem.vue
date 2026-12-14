<template>
  <button
    type="button"
    class="menu-item-container"
    :class="{ active: isActive }"
    :aria-current="isActive ? 'page' : undefined"
    :title="$t(menu.meta?.title as string)"
    @click="router.push({ name: menu.name })"
  >
    <span class="title-text">{{ $t(menu.meta?.title as string) }}</span>
  </button>
</template>

<script setup lang="ts">
import { useRouter, useRoute, type RouteRecordRaw } from 'vue-router'
import { computed } from 'vue'

const router = useRouter()
const route = useRoute()

const props = defineProps<{
  menu: RouteRecordRaw
}>()

const isActive = computed(() => {
  const { name, path, meta } = route
  return (name == props.menu.name && path == props.menu.path) || meta?.activeMenu == props.menu.path
})
</script>

<style lang="scss" scoped>
.menu-item-container {
  position: relative;
  appearance: none;
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 50px;
  padding: 0 7px 5px;
  border: 0;
  background: transparent;
  color: var(--shell-text);
  font: inherit;
  font-size: clamp(17px, 1.52vw, 23px);
  line-height: 1.35;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;

  &:hover,
  &.active {
    color: var(--shell-accent);
  }
  &.active::after {
    content: '';
    position: absolute;
    inset: auto 0 0;
    height: 4px;
    background: var(--shell-underline);
  }
  @media (max-width: 960px) {
    height: 44px;
    font-size: 16px;
    padding: 0 8px 3px;
    &.active::after {
      height: 3px;
    }
  }
  @media (max-width: 420px) {
    font-size: 15px;
    padding-inline: 6px;
  }
}
</style>
