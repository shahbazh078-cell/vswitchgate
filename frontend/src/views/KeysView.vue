<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api'
import { TYPE_NAMES, when } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'
import VlanTag from '../components/VlanTag.vue'

const grants = ref([])
const keys = reactive({})      // only filled after the user presses "Show key"
const serverIp = ref('SERVER_IP')
const loaded = ref(false)
const error = ref(null)

async function load() {
  try { grants.value = await api.get('/permissions'); loaded.value = true } catch (e) { error.value = e }
}
async function show(id) {
  error.value = null
  try { keys[id] = (await api.get(`/permissions/${id}/key`)).port_key } catch (e) { error.value = e }
}
async function rotate(id) {
  if (!confirm('Make a new key? The old key stops working and the connected host is disconnected.')) return
  error.value = null
  try { await api.post(`/permissions/${id}/rotate-key`); await show(id) } catch (e) { error.value = e }
}
async function giveUp(id) {
  if (!confirm('Give up this access? You will have to ask again to get it back.')) return
  error.value = null
  try { await api.delete(`/permissions/${id}`); delete keys[id] } catch (e) { error.value = e }
  await load()
}
onMounted(async () => {
  await load()
  try { serverIp.value = (await api.get('/health')).ip } catch { /* the user can type the IP */ }
})
</script>

<template>
  <div class="page-head"><div><h1>My keys</h1><p>A port key lets client.py plug into one switch port. Only you can see it, not even the admin.</p></div></div>
  <ErrorBox :error="error" />
  <template v-if="loaded">
    <article v-for="g in grants" :key="g.id" class="sheet pad grant">
      <div>
        <h2>Port {{ g.port.port_number }}, {{ g.port.name }}</h2>
        <p class="hint">{{ TYPE_NAMES[g.permission_type] }}, since {{ when(g.created_at) }}</p>
        <p><VlanTag v-for="v in g.vlans" :id="v" :key="v" /></p>
      </div>
      <div class="row">
        <button v-if="g.has_key && !keys[g.id]" @click="show(g.id)">Show key</button>
        <button v-if="keys[g.id]" class="plain" @click="delete keys[g.id]">Hide key</button>
        <button v-if="g.has_key" class="plain" @click="rotate(g.id)">New key</button>
        <button class="danger" @click="giveUp(g.id)">Give up access</button>
      </div>
      <div v-if="keys[g.id]" class="key">
        <p class="hint">Click the line to select it, then run it in the sockets folder.</p>
        <code>python client.py {{ serverIp }} --attach {{ keys[g.id] }}</code>
      </div>
      <p v-else-if="!g.has_key" class="key hint">No key needed. It works from any port you are plugged into.</p>
    </article>
    <div v-if="!grants.length" class="sheet empty"><p>You have no access yet. Ask for a port first.</p><RouterLink class="button" to="/requests/new">Request access</RouterLink></div>
  </template>
</template>

<style scoped>
.grant { display: flex; flex-wrap: wrap; gap: 16px; justify-content: space-between; align-items: start; margin-bottom: 14px; }
.key { width: 100%; }
code { display: block; margin-top: 8px; padding: 12px 14px; background: var(--chassis-dark); color: #fff; border-radius: 4px; user-select: all; overflow-wrap: anywhere; font: .95rem/1.5 'Cascadia Mono', Menlo, Consolas, monospace; }
</style>
