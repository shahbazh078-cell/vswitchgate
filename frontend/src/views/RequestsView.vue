<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { STATUS_NAMES, TYPE_NAMES, when } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'
import VlanTag from '../components/VlanTag.vue'

const route = useRoute()
const requests = ref([])
const loaded = ref(false)
const error = ref(null)

async function load() {
  try { requests.value = await api.get('/access-requests?box=mine'); loaded.value = true } catch (e) { error.value = e }
}
async function cancel(id) {
  error.value = null
  try { await api.delete(`/access-requests/${id}`) } catch (e) { error.value = e }
  await load()
}
onMounted(load)
</script>

<template>
  <div class="page-head">
    <div><h1>My requests</h1><p>Everything you asked for, newest first.</p></div>
    <RouterLink class="button" to="/requests/new">Request access</RouterLink>
  </div>
  <p v-if="route.query.sent === 'APPROVED'" class="message success" role="status">Approved straight away, because you manage this port. Your key is under My keys.</p>
  <p v-else-if="route.query.sent" class="message success" role="status">Request sent. The port owner can see it now.</p>
  <ErrorBox :error="error" />
  <div v-if="loaded" class="sheet table-wrap">
    <table v-if="requests.length">
      <thead><tr><th>No.</th><th>Port</th><th>Access</th><th>VLANs</th><th>Reason</th><th>Sent</th><th>Status</th><th></th></tr></thead>
      <tbody>
        <tr v-for="r in requests" :key="r.id">
          <td class="num">{{ r.id }}</td>
          <td>{{ r.port.port_number }}, {{ r.port.name }}</td>
          <td>{{ TYPE_NAMES[r.request_type] }}</td>
          <td><VlanTag v-for="v in r.requested_vlans" :id="v" :key="v" /><template v-if="!r.requested_vlans.length">Port's own</template></td>
          <td>{{ r.reason }}</td>
          <td class="num">{{ when(r.created_at) }}</td>
          <td><span class="status" :class="r.status">{{ STATUS_NAMES[r.status] }}</span><div v-if="r.decided_by && r.status !== 'CANCELLED'" class="hint">by {{ r.decided_by.name }}</div></td>
          <td><button v-if="r.status === 'PENDING'" class="plain small" @click="cancel(r.id)">Cancel</button></td>
        </tr>
      </tbody>
    </table>
    <div v-else class="empty"><p>You have not asked for any port yet.</p><RouterLink class="button" to="/requests/new">Request access</RouterLink></div>
  </div>
</template>
