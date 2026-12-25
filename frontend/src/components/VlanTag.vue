<script setup>
import { vlanColour } from '../helpers'
defineProps({ id: Number, name: String })
</script>

<template>
  <span class="tag num"><i :style="{ background: vlanColour(id) }"></i>{{ name ? `${id} ${name}` : id }}</span>
</template>

<style scoped>
.tag { display: inline-flex; align-items: center; gap: 6px; margin-right: 12px; }
i { width: 18px; height: 7px; border-radius: 4px; }
</style>
