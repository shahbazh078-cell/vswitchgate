<script setup>
defineProps({ error: Object })
</script>

<template>
  <div v-if="error" class="message error" role="alert">
    <template v-if="error.details?.length">
      Please fix this first:
      <ul><li v-for="d in error.details" :key="d.field + d.message"><b v-if="d.field">{{ d.field }}: </b>{{ d.message.replace('Value error, ', '') }}</li></ul>
    </template>
    <template v-else>{{ error.message }}</template>
  </div>
</template>
