<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { session } from './session'
import ServerStrip from './components/ServerStrip.vue'

const route = useRoute()
const router = useRouter()
const waiting = ref(0)
const isAdmin = computed(() => session.user?.role === 'admin')
let timer

// number of requests waiting for this user's decision
async function countWaiting() {
  if (!session.user) return
  try {
    waiting.value = (await api.get('/access-requests?box=inbox&status=PENDING')).length
  } catch { /* the page itself already shows errors */ }
}

async function logout() {
  await api.post('/auth/logout').catch(() => {})
  session.user = null
}

// if the user logs out or the cookie expires, go to the login page
watch(() => session.user, (user) => {
  if (!user && session.loaded && !route.meta.public) router.push('/login')
  if (user) countWaiting()
})
watch(() => route.path, countWaiting)
onMounted(() => { timer = setInterval(countWaiting, 15000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <header class="top">
    <div class="bar">
      <RouterLink to="/" class="brand">
        <img src="/favicon.svg" alt="" width="28" height="28" /> VSwitchGate
      </RouterLink>
      <nav v-if="session.user" aria-label="Main">
        <RouterLink to="/">Ports</RouterLink>
        <RouterLink to="/requests">Requests</RouterLink>
        <RouterLink to="/approvals">Approvals<span v-if="waiting" class="count">{{ waiting }}</span></RouterLink>
        <RouterLink to="/keys">My keys</RouterLink>
        <RouterLink to="/traffic">Traffic</RouterLink>
        <RouterLink v-if="isAdmin" to="/users">Users</RouterLink>
      </nav>
      <div v-if="session.user" class="me">
        <span>{{ session.user.name }} <small>({{ session.user.role }})</small></span>
        <RouterLink to="/profile">Profile</RouterLink>
        <RouterLink to="/password">Change password</RouterLink>
        <button class="link" @click="logout">Log out</button>
      </div>
    </div>
  </header>
  <main class="page"><RouterView /></main>
  <ServerStrip />
</template>

<style scoped>
.top { background: var(--chassis); color: #fff; }
.bar { max-width: 1120px; margin: 0 auto; padding: 0 24px; display: flex; flex-wrap: wrap; align-items: center; column-gap: 28px; min-height: 60px; }
.brand { display: flex; gap: 10px; align-items: center; font: 600 1.3rem var(--head); color: #fff; text-decoration: none; padding: 12px 0; }
nav { display: flex; flex-wrap: wrap; }
nav a { color: #d5e1e7; text-decoration: none; padding: 18px 11px 15px; border-bottom: 3px solid transparent; }
nav a:hover { color: #fff; }
nav a.router-link-exact-active { color: #fff; border-bottom-color: #e8b90c; }
.count { background: #e8b90c; color: #231c00; border-radius: 10px; font-size: .8rem; font-weight: 700; padding: 1px 7px; margin-left: 6px; }
.me { margin-left: auto; display: flex; flex-wrap: wrap; gap: 4px 16px; align-items: center; font-size: .95rem; }
.me a, .link { color: #d5e1e7; background: none; border: 0; padding: 4px 0; font: inherit; text-decoration: underline; cursor: pointer; }
.link:hover { background: none; color: #fff; }
@media (max-width: 900px) { .me { margin-left: 0; padding-bottom: 12px; } nav { width: 100%; order: 3; } nav a { padding: 8px 14px 8px 0; } }
</style>
