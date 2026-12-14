<template>
  <AdminShell :system="isShared" />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import AdminShell from './AdminShell.vue'

const route = useRoute()
const isShared = computed(
  () =>
    route.path !== '/home' &&
    (route.params.folderId === 'shared' ||
      route.query.from === 'systemShare' ||
      route.query.from === 'systemManage' ||
      route.path.includes('resource-management')),
)
</script>
