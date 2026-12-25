<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { loadSession } from '../session'
import ErrorBox from '../components/ErrorBox.vue'

const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const error = ref(null)
const busy = ref(false)

async function login() {
  busy.value = true
  error.value = null
  try {
    await api.post('/auth/login', { email: email.value, password: password.value })  // the server sets the cookie
    await loadSession()                                                             // then ask who we are
    const next = String(route.query.next || '/')
    router.push(next.startsWith('/') && !next.startsWith('//') ? next : '/')
  } catch (e) { error.value = e }
  busy.value = false
}
</script>

<template>
  <div class="form-page">
    <div class="page-head"><div><h1>Log in</h1><p>See the switch ports and ask to use them.</p></div></div>
    <form class="sheet pad" @submit.prevent="login">
      <p v-if="route.query.registered" class="message success">Account created. You can log in now.</p>
      <ErrorBox :error="error" />
      <div class="field"><label for="email">Email</label><input id="email" v-model="email" type="email" autocomplete="username" required /></div>
      <div class="field"><label for="password">Password</label><input id="password" v-model="password" type="password" autocomplete="current-password" required /></div>
      <div class="row"><button :disabled="busy">Log in</button><RouterLink to="/register">Create an account</RouterLink></div>
    </form>
  </div>
</template>
