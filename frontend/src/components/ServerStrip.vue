<script setup>
// Shows which machine answered and which IPs it saw. Useful to see Nginx working in between.
import { onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'

const health = ref(null)
const who = ref(null)
const down = ref(false)
let timer

async function check() {
  try {
    ;[health.value, who.value] = await Promise.all([api.get('/health'), api.get('/whoami')])
    down.value = false
  } catch { down.value = true }
}
onMounted(() => { check(); timer = setInterval(check, 15000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <footer>
    <div class="strip num">
      <template v-if="down"><span class="bad">Backend is not answering</span></template>
      <template v-else-if="health && who">
        <span>Backend <b>{{ health.hostname }}</b> ({{ health.ip }})</span>
        <span>Database <b :class="{ bad: !health.database }">{{ health.database ? 'connected' : 'not reachable' }}</b></span>
        <span>Your IP <b>{{ who.real_client_ip }}</b></span>
        <span v-if="who.via_proxy">Through Nginx at <b>{{ who.client_ip }}</b></span>
      </template>
    </div>
  </footer>
</template>

<style scoped>
footer { background: var(--chassis-dark); color: #c4d2d9; font-size: .92rem; }
.strip { max-width: 1120px; min-height: 46px; margin: 0 auto; padding: 12px 24px; display: flex; flex-wrap: wrap; gap: 4px 32px; }
b { color: #fff; font-weight: 600; }
.bad, b.bad { color: #ffb0a4; }
</style>
