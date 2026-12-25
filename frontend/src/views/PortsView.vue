<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'
import { TYPE_NAMES, portVlans } from '../helpers'
import SwitchPort from '../components/SwitchPort.vue'
import VlanTag from '../components/VlanTag.vue'
import ErrorBox from '../components/ErrorBox.vue'

const ports = ref([])
const vlans = ref([])
const users = ref([])
const selectedId = ref(null)
const error = ref(null)
const loaded = ref(false)
let timer

const isAdmin = computed(() => session.user?.role === 'admin')
const port = computed(() => ports.value.find((p) => p.id === selectedId.value) || ports.value[0])
const canManage = computed(() => port.value && (isAdmin.value || port.value.i_own_it))
const connected = computed(() => ports.value.filter((p) => p.connected).length)
const vlanName = (id) => vlans.value.find((v) => v.vlan_id === id)?.name

async function loadPorts() {
  try {
    ports.value = await api.get('/ports')
    loaded.value = true
  } catch (e) { error.value = e }
}

async function save(changes) {
  error.value = null
  try { await api.patch(`/ports/${port.value.id}`, changes) } catch (e) { error.value = e }
  await loadPorts()
}

onMounted(async () => {
  await loadPorts()
  try {
    vlans.value = await api.get('/vlans')
    if (isAdmin.value) users.value = await api.get('/admin/users')
  } catch (e) { error.value = e }
  timer = setInterval(loadPorts, 4000)   // keep the switch picture live
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="page-head">
    <div>
      <h1>Switch ports</h1>
      <p v-if="loaded">{{ connected }} of {{ ports.length }} ports have a host connected. Pick a port to see its details.</p>
    </div>
  </div>
  <ErrorBox :error="error" />

  <section v-if="ports.length" class="chassis" aria-label="Switch">
    <div class="ports">
      <SwitchPort v-for="p in ports" :key="p.id" :port="p" :selected="p.id === port.id" @click="selectedId = p.id" />
    </div>
    <div class="legend"><span v-for="v in vlans" :key="v.vlan_id"><VlanTag :id="v.vlan_id" :name="v.name" /></span></div>
  </section>
  <div v-else-if="loaded" class="sheet empty"><p>There are no ports yet. Run the seed script on the backend to create them.</p></div>

  <section v-if="port" class="sheet detail">
    <div class="pad">
      <h2>Port {{ port.port_number }}, {{ port.name }}</h2>
      <dl>
        <dt>Owner</dt><dd>{{ port.i_own_it ? 'You' : port.owner?.name || 'Nobody' }}</dd>
        <dt>Type</dt><dd>{{ port.mode === 'TRUNK' ? 'Trunk, many VLANs with tags' : 'Access, one VLAN without tags' }}</dd>
        <dt>VLANs</dt><dd><VlanTag v-for="v in portVlans(port)" :id="v" :key="v" :name="vlanName(v)" /></dd>
        <dt>Gateway</dt><dd class="num">{{ port.gateway_enabled ? port.gateways.map((g) => g.gateway_ip).join(', ') : 'Turned off' }}</dd>
        <dt>Connected</dt>
        <dd class="num" v-if="port.connected">{{ port.connected.user }} from {{ port.connected.client_addr }} ({{ port.connected.locality.toLowerCase() }}), MAC {{ port.connected.mac }}</dd>
        <dd v-else>No host right now</dd>
      </dl>
    </div>
    <div class="pad side">
      <template v-if="port.my_grants.length">
        <h3>Your access</h3>
        <p>{{ port.my_grants.map((g) => TYPE_NAMES[g]).join(', ') }}</p>
      </template>
      <p v-else-if="!canManage">You need permission from the owner to use this port.</p>
      <RouterLink class="button" :to="`/requests/new?port=${port.id}`">Request access</RouterLink>

      <div v-if="canManage" class="manage">
        <h3>Manage this port</h3>
        <label class="choice"><input type="checkbox" :checked="port.gateway_enabled" @change="save({ gateway_enabled: $event.target.checked })" /> Gateway is on</label>
        <label class="choice"><input type="checkbox" :checked="port.shutdown" @change="save({ shutdown: $event.target.checked })" /> Shut down (disconnects the host)</label>
        <div v-if="isAdmin" class="field">
          <label for="owner">Owner</label>
          <select id="owner" :value="port.owner?.id ?? ''" @change="save({ owner_id: Number($event.target.value) })">
            <option v-for="u in users" :key="u.id" :value="u.id">{{ u.name }}</option>
          </select>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.chassis { background: var(--chassis); border-radius: 6px; padding: 20px 22px 16px; border-bottom: 6px solid var(--chassis-dark); }
.ports { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 10px; }
.legend { color: #d5e1e7; font-size: .92rem; margin-top: 16px; padding-top: 12px; border-top: 1px solid #3f5b6a; display: flex; flex-wrap: wrap; gap: 4px 12px; }
.detail { margin-top: 24px; display: grid; grid-template-columns: 3fr 2fr; }
.side { border-left: 1px solid var(--line); }
.side p { margin: 4px 0 16px; }
.manage { margin-top: 24px; }
.manage h3 { margin-bottom: 6px; }
.manage .field { margin: 10px 0 0; }
dl { display: grid; grid-template-columns: 110px 1fr; gap: 10px 12px; margin: 18px 0 0; }
dt { color: var(--soft); }
dd { margin: 0; white-space: normal; overflow-wrap: anywhere; }
@media (max-width: 760px) {
  .chassis { padding: 14px 10px 12px; }
  .ports { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
  .detail { grid-template-columns: 1fr; }
  .side { border-left: 0; border-top: 1px solid var(--line); }
}
</style>
