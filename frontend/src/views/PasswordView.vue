<script setup>
import { ref } from 'vue'
import { api } from '../api'
import ErrorBox from '../components/ErrorBox.vue'

const current = ref('')
const next = ref('')
const repeat = ref('')
const error = ref(null)
const done = ref(false)
const busy = ref(false)

async function change() {
  error.value = null
  done.value = false
  if (next.value !== repeat.value) {
    error.value = { message: 'The two new passwords are not the same.' }
    return
  }
  busy.value = true
  try {
    await api.put('/auth/password', { current_password: current.value, new_password: next.value })
    done.value = true
    current.value = next.value = repeat.value = ''
  } catch (e) { error.value = e }
  busy.value = false
}
</script>

<template>
  <div class="form-page">
    <div class="page-head"><h1>Change password</h1></div>
    <form class="sheet pad" @submit.prevent="change">
      <p v-if="done" class="message success" role="status">Password changed. Your other devices were logged out.</p>
      <ErrorBox :error="error" />
      <div class="field"><label for="current">Current password</label><input id="current" v-model="current" type="password" autocomplete="current-password" required /></div>
      <div class="field">
        <label for="next">New password</label><input id="next" v-model="next" type="password" autocomplete="new-password" required />
        <p class="hint">At least 8 characters, with a letter and a number.</p>
      </div>
      <div class="field"><label for="repeat">New password again</label><input id="repeat" v-model="repeat" type="password" autocomplete="new-password" required /></div>
      <button :disabled="busy">Change password</button>
    </form>
  </div>
</template>
