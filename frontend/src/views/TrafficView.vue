<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'
import { clock } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'
import VlanTag from '../components/VlanTag.vue'

const NAMES = {
  FORWARDED_L2: 'Sent in same VLAN', ROUTED_L3: 'Routed by gateway', FLOODED: 'Broadcast', DROPPED: 'Blocked',
  GATEWAY_REPLY: 'Gateway ping', ATTACHED: 'Host connected', DETACHED: 'Host left', ATTACH_DENIED: 'Connection refused', KICKED: 'Host removed',
}
const BAD = ['DROPPED', 'ATTACH_DENIED', 'KICKED']
const logs = ref([])
const filter = ref('')
const loaded = ref(false)
const error = ref(null)
let timer

const intro = computed(() => (session.user?.role === 'admin' ? 'Everything the switch did, newest first.' : 'What the switch did with your hosts and your ports, newest first.'))

async function load() {
  try {
    logs.value = await api.get('/logs?limit=100' + (filter.value ? `&action=${filter.value}` : ''))
    error.value = null
    loaded.value = true
  } catch (e) { error.value = e }
}
onMounted(() => { load(); timer = setInterval(load, 3000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="page-head">
    <div><h1>Traffic</h1><p>{{ intro }}</p></div>
    <label>Show <select v-model="filter" class="filter" @change="load"><option value="">everything</option><option v-for="(name, key) in NAMES" :key="key" :value="key">{{ name }}</option></select></label>
  </div>
  <ErrorBox :error="error" />
  <div v-if="loaded" class="sheet table-wrap">
    <table v-if="logs.length">
      <thead><tr><th>Time</th><th>What happened</th><th>From</th><th>To</th><th>VLAN</th><th>Details</th></tr></thead>
      <tbody>
        <tr v-for="l in logs" :key="l.id">
          <td class="num">{{ clock(l.created_at) }}</td>
          <td><b :class="{ bad: BAD.includes(l.action) }">{{ NAMES[l.action] || l.action }}</b></td>
          <td class="num"><template v-if="l.src_port">Port {{ l.src_port }}</template><div class="hint">{{ l.src_ip || l.client_addr }}</div></td>
          <td class="num"><template v-if="l.dst_port">Port {{ l.dst_port }}</template><div class="hint">{{ l.dst_ip }}</div></td>
          <td class="num"><VlanTag v-if="l.src_vlan" :id="l.src_vlan" /><template v-if="l.dst_vlan && l.dst_vlan !== l.src_vlan">to <VlanTag :id="l.dst_vlan" /></template></td>
          <td>{{ l.reason }}</td>
        </tr>
      </tbody>
    </table>
    <div v-else class="empty"><p>{{ filter ? 'Nothing like this has happened yet.' : 'No traffic yet. Start server.py and plug a host in with client.py.' }}</p></div>
  </div>
</template>

<style scoped>
.filter { width: auto; margin-left: 6px; }
.bad { color: var(--bad); }
</style>
