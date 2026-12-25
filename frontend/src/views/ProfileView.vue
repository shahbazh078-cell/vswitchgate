<script setup>
import { ref } from 'vue'
import { api } from '../api'
import { session } from '../session'
import ErrorBox from '../components/ErrorBox.vue'

const name = ref(session.user?.name || '')
const phone = ref(session.user?.phone || '')
const error = ref(null)
const done = ref(false)
const busy = ref(false)

async function save() {
  error.value = null
  done.value = false
  busy.value = true
  try {
    // the backend sends the updated user back, so the name in the top bar changes too
    session.user = await api.patch('/auth/me', { name: name.value, phone: phone.value || null })
    phone.value = session.user.phone || ''
    done.value = true
  } catch (e) { error.value = e }
  busy.value = false
}
</script>

<template>
  <div class="form-page">
    <div class="page-head"><h1>Edit profile</h1></div>
    <form class="sheet pad" @submit.prevent="save">
      <p v-if="done" class="message success" role="status">Profile saved.</p>
      <ErrorBox :error="error" />
      <div class="field"><label for="name">Name</label><input id="name" v-model="name" type="text" autocomplete="name" required /></div>
      <div class="field"><span class="label">Email</span>{{ session.user?.email }}</div>
      <div class="field">
        <label for="phone">Phone</label><input id="phone" v-model="phone" type="tel" autocomplete="tel" />
        <p class="hint">10 to 15 digits. Saved encrypted in the database. Leave it empty to remove it.</p>
      </div>
      <div class="row"><button :disabled="busy">Save profile</button><RouterLink to="/password">Change password</RouterLink></div>
    </form>
  </div>
</template>
