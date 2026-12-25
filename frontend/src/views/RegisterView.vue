<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import ErrorBox from '../components/ErrorBox.vue'

const router = useRouter()
const form = reactive({ name: '', email: '', phone: '', password: '' })
const error = ref(null)
const busy = ref(false)

async function register() {
  busy.value = true
  error.value = null
  try {
    await api.post('/auth/register', { ...form, phone: form.phone || null })
    router.push('/login?registered=1')
  } catch (e) { error.value = e }
  busy.value = false
}
</script>

<template>
  <div class="form-page">
    <div class="page-head"><h1>Create an account</h1></div>
    <form class="sheet pad" @submit.prevent="register">
      <ErrorBox :error="error" />
      <div class="field"><label for="name">Name</label><input id="name" v-model="form.name" type="text" autocomplete="name" required /></div>
      <div class="field"><label for="email">Email</label><input id="email" v-model="form.email" type="email" autocomplete="username" required /></div>
      <div class="field">
        <label for="phone">Phone (optional)</label><input id="phone" v-model="form.phone" type="tel" autocomplete="tel" />
        <p class="hint">Saved encrypted in the database.</p>
      </div>
      <div class="field">
        <label for="password">Password</label><input id="password" v-model="form.password" type="password" autocomplete="new-password" required />
        <p class="hint">At least 8 characters, with a letter and a number.</p>
      </div>
      <div class="row"><button :disabled="busy">Create account</button><RouterLink to="/login">I already have one</RouterLink></div>
    </form>
  </div>
</template>
