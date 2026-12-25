// VLAN colours, like coloured network cables
const COLOURS = { 10: '#e8b90c', 20: '#2f7fd0', 30: '#8b7bb5', 99: '#cc4b3c' }
const EXTRA = ['#2f9e78', '#d9772b', '#5a7d8c', '#b0567f']

export function vlanColour(id) {
  return COLOURS[id] || EXTRA[id % EXTRA.length]
}

export function portVlans(port) {
  return port.mode === 'TRUNK' ? port.allowed_vlans : [port.access_vlan_id]
}

export function when(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export const TYPE_NAMES = { ACCESS: 'Plug into port', TRUNK: 'Use trunk', GATEWAY: 'Use gateway' }
export const STATUS_NAMES = { PENDING: 'Waiting', APPROVED: 'Approved', REJECTED: 'Rejected', CANCELLED: 'Cancelled' }
