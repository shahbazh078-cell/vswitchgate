<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { portVlans } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'
import VlanTag from '../components/VlanTag.vue'

const route = useRoute()
const router = useRouter()
const ports = ref([])
const form = reactive({ port_id: '', request_type: '', requested_vlans: [], reason: '' })
const error = ref(null)
const busy = ref(false)

const port = computed(() => ports.value.find((p) => p.id === form.port_id))
const vlans = computed(() => (port.value ? portVlans(port.value) : []))
const connectType = computed(() => port.value?.mode)   // ACCESS or TRUNK, depends on the port
const needsVlans = computed(() => form.request_type === 'TRUNK' || form.request_type === 'GATEWAY')

// another port has other VLANs, so start again
watch(() => form.port_id, () => { form.request_type = connectType.value; form.requested_vlans = [] })

onMounted(async () => {
  try {
    ports.value = await api.get('/ports')
    const wanted = Number(route.query.port)
    if (ports.value.some((p) => p.id === wanted)) form.port_id = wanted
  } catch (e) { error.value = e }
})

async function send() {
  error.value = null
  if (needsVlans.value && !form.requested_vlans.length) {
    error.value = { message: 'Pick at least one VLAN.' }
    return
  }
  busy.value = true
  try {
    const saved = await api.post('/access-requests', { ...form, requested_vlans: needsVlans.value ? form.requested_vlans : [] })
    router.push(`/requests?sent=${saved.status}`)
  } catch (e) { error.value = e }
  busy.value = false
}
</script>

<template>
  <div class="form-wide">
    <div class="page-head"><div><h1>Request access</h1><p>The port owner or the admin decides. You get a port key when it is approved.</p></div></div>
    <form class="sheet pad" @submit.prevent="send">
      <ErrorBox :error="error" />
      <div class="field">
        <label for="port">Port</label>
        <select id="port" v-model="form.port_id" required>
          <option value="" disabled>Choose a port</option>
          <option v-for="p in ports" :key="p.id" :value="p.id">Port {{ p.port_number }}, {{ p.name }} (owner: {{ p.owner?.name || 'nobody' }})</option>
        </select>
      </div>
      <fieldset v-if="port" class="field">
        <legend class="label">What do you want to do?</legend>
        <label class="choice">
          <input v-model="form.request_type" type="radio" name="type" :value="connectType" />
          <span>{{ connectType === 'TRUNK' ? 'Plug a host into this trunk port' : 'Plug a host into this port' }}</span>
        </label>
        <label class="choice">
          <input v-model="form.request_type" type="radio" name="type" value="GATEWAY" :disabled="!port.gateway_enabled" />
          <span>Send traffic from another VLAN through its gateway<template v-if="!port.gateway_enabled"> (gateway is off)</template></span>
        </label>
      </fieldset>
      <fieldset v-if="port && needsVlans" class="field">
        <legend class="label">VLANs</legend>
        <label v-for="v in vlans" :key="v" class="choice"><input v-model="form.requested_vlans" type="checkbox" :value="v" /><VlanTag :id="v" /></label>
      </fieldset>
      <div class="field">
        <label for="reason">Reason</label>
        <textarea id="reason" v-model="form.reason" rows="3" minlength="5" maxlength="500" required></textarea>
        <p class="hint">The owner reads this before deciding.</p>
      </div>
      <button :disabled="busy">Send request</button>
    </form>
  </div>
</template>

<style scoped>
.form-wide { max-width: 620px; margin: 0 auto; }
fieldset { border: 0; padding: 0; margin-inline: 0; }
legend { font-weight: 600; padding: 0; }
</style>
