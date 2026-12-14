<template>
  <Codemirror :extensions="extensions" />
</template>

<script setup lang="ts">
import { json, jsonParseLinter } from '@codemirror/lang-json'
import { oneDark } from '@codemirror/theme-one-dark'
import { Codemirror } from 'vue-codemirror'
import { linter } from '@codemirror/lint'

const extensions = [json(), linter(jsonParseLinter()), oneDark]
</script>
