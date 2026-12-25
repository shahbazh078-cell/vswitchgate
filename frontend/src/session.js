import { reactive } from 'vue'
import { api } from './api'

// The login cookie is HttpOnly, so JavaScript can not read it.
// We ask GET /auth/me who is logged in and keep the answer here.
export const session = reactive({ user: null, loaded: false })

export async function loadSession() {
  try {
    session.user = await api.get('/auth/me')
  } catch {
    session.user = null
  }
  session.loaded = true
}
