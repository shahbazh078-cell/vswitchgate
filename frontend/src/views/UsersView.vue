<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'
import { session } from '../session'
import { when } from '../helpers'
import ErrorBox from '../components/ErrorBox.vue'

const users = ref([])
const error = ref(null)

async function load() {
  try { users.value = await api.get('/admin/users') } catch (e) { error.value = e }
}
async function setRole(user) {
  const role = user.role === 'admin' ? 'user' : 'admin'
  if (!confirm(`Make ${user.name} ${role === 'admin' ? 'an admin' : 'a normal user'}? They will have to log in again.`)) return
  error.value = null
  try { await api.patch(`/admin/users/${user.id}/role`, { role }) } catch (e) { error.value = e }
  await load()
}
onMounted(load)
</script>

<template>
  <div class="page-head"><div><h1>Users</h1><p>Only admins can open this page. Phone numbers are encrypted in the database.</p></div></div>
  <ErrorBox :error="error" />
  <div class="sheet table-wrap">
    <table>
      <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Role</th><th>Joined</th><th></th></tr></thead>
      <tbody>
        <tr v-for="u in users" :key="u.id">
          <td>{{ u.name }}</td><td>{{ u.email }}</td><td class="num">{{ u.phone || 'Not given' }}</td><td>{{ u.role }}</td><td class="num">{{ when(u.created_at) }}</td>
          <td><button v-if="u.id !== session.user?.id" class="plain small" @click="setRole(u)">{{ u.role === 'admin' ? 'Make normal user' : 'Make admin' }}</button></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
