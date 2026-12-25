<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { STATUS_NAMES, TYPE_NAMES, when } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'
import VlanTag from '../components/VlanTag.vue'

const requests = ref([])
const loaded = ref(false)
const error = ref(null)
const busy = ref(false)

async function load() {
  try { requests.value = await api.get('/access-requests?box=inbox'); loaded.value = true } catch (e) { error.value = e }
}
async function decide(id, action) {
  busy.value = true
  error.value = null
  try { await api.post(`/access-requests/${id}/${action}`) } catch (e) { error.value = e }
  await load()
  busy.value = false
}
onMounted(load)
</script>

<template>
  <div class="page-head"><div><h1>Approvals</h1><p>Requests for the ports you manage. Approving one creates the port key.</p></div></div>
  <ErrorBox :error="error" />
  <div v-if="loaded" class="sheet table-wrap">
    <table v-if="requests.length">
      <thead><tr><th>From</th><th>Port</th><th>Access</th><th>VLANs</th><th>Reason</th><th>Sent</th><th>Decision</th></tr></thead>
      <tbody>
        <tr v-for="r in requests" :key="r.id">
          <td>{{ r.requester.name }}<div class="hint">{{ r.requester.email }}</div></td>
          <td>{{ r.port.port_number }}, {{ r.port.name }}</td>
          <td>{{ TYPE_NAMES[r.request_type] }}</td>
          <td><VlanTag v-for="v in r.requested_vlans" :id="v" :key="v" /><template v-if="!r.requested_vlans.length">Port's own</template></td>
          <td>{{ r.reason }}</td>
          <td class="num">{{ when(r.created_at) }}</td>
          <td>
            <div v-if="r.status === 'PENDING'" class="row decide">
              <button class="small" :disabled="busy" @click="decide(r.id, 'approve')">Approve</button>
              <button class="small danger" :disabled="busy" @click="decide(r.id, 'reject')">Reject</button>
            </div>
            <span v-else class="status" :class="r.status">{{ STATUS_NAMES[r.status] }}</span>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-else class="empty"><p>Nobody has asked for your ports yet.</p></div>
  </div>
</template>

<style scoped>.decide { flex-wrap: nowrap; }</style>
