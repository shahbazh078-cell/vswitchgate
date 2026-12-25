import { createRouter, createWebHistory } from 'vue-router'
import { session, loadSession } from './session'
import LoginView from './views/LoginView.vue'
import RegisterView from './views/RegisterView.vue'
import PasswordView from './views/PasswordView.vue'
import ProfileView from './views/ProfileView.vue'
import PortsView from './views/PortsView.vue'
import RequestFormView from './views/RequestFormView.vue'
import RequestsView from './views/RequestsView.vue'
import ApprovalsView from './views/ApprovalsView.vue'
import KeysView from './views/KeysView.vue'
import TrafficView from './views/TrafficView.vue'
import UsersView from './views/UsersView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true } },
    { path: '/register', component: RegisterView, meta: { public: true } },
    { path: '/', component: PortsView },
    { path: '/requests', component: RequestsView },
    { path: '/requests/new', component: RequestFormView },
    { path: '/approvals', component: ApprovalsView },
    { path: '/keys', component: KeysView },
    { path: '/traffic', component: TrafficView },
    { path: '/users', component: UsersView, meta: { admin: true } },
    { path: '/password', component: PasswordView },
    { path: '/profile', component: ProfileView },
    { path: '/:anything(.*)*', redirect: '/' },
  ],
})

// This only decides which page to show. The real check is always done by the backend (401 / 403).
router.beforeEach(async (to) => {
  if (!session.loaded) await loadSession()
  if (!to.meta.public && !session.user) return { path: '/login', query: { next: to.fullPath } }
  if (to.meta.public && session.user) return '/'
  if (to.meta.admin && session.user.role !== 'admin') return '/'
})

export default router
