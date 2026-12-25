<script setup>
// One port on the switch picture. A coloured plug means a host is connected right now.
import { computed } from 'vue'
import { portVlans, vlanColour } from '../helpers'

const props = defineProps({ port: Object, selected: Boolean })
const vlans = computed(() => portVlans(props.port))
const label = computed(() => {
  const p = props.port
  const state = p.shutdown ? 'shut down' : p.connected ? `${p.connected.user} is connected` : 'free'
  return `Port ${p.port_number}, ${p.name}, ${p.mode.toLowerCase()} port, VLAN ${vlans.value.join(', ')}, ${state}`
})
</script>

<template>
  <button class="port" :class="{ selected, off: port.shutdown }" :aria-pressed="selected" :aria-label="label">
    <span class="number">{{ port.port_number }}</span>
    <svg viewBox="0 0 80 78" aria-hidden="true">
      <circle cx="12" cy="6" r="4" :fill="port.connected ? '#5fe08d' : '#3b5563'" :class="{ blink: port.connected }" />
      <circle cx="68" cy="6" r="4" :fill="port.shutdown ? '#ff7a66' : '#3b5563'" />
      <path d="M6 14h68v44H60v10H20V58H6z" fill="#0c1820" stroke="#6d8794" stroke-width="2" />
      <g v-if="port.connected">
        <rect v-for="(v, i) in vlans" :key="v" :x="14 + (52 / vlans.length) * i" y="20" :width="52 / vlans.length" height="58" :fill="vlanColour(v)" />
        <rect x="32" y="50" width="16" height="28" fill="#000" opacity=".22" />
      </g>
      <g v-else fill="#c9a94a"><rect v-for="n in 8" :key="n" :x="13 + n * 6" y="15" width="2.500" height="13" /></g>
    </svg>
    <span class="vlans"><i v-for="v in vlans" :key="v" :style="{ background: vlanColour(v) }"></i></span>
    <span class="who">{{ port.shutdown ? 'Shut down' : port.connected ? port.connected.user : 'Free' }}</span>
  </button>
</template>

<style scoped>
.port { background: none; border: 2px solid transparent; border-radius: 6px; color: #fff; padding: 8px 6px; display: grid; grid-template-columns: minmax(0, 1fr); justify-items: center; gap: 5px; min-width: 0; }
.port svg, .port .who { min-width: 0; }
.port:hover { background: rgba(255, 255, 255, .07); }
.port.selected { border-color: #fff; background: rgba(255, 255, 255, .1); }
.number { font: 600 1.25rem/1 var(--head); }
svg { width: 100%; max-width: 78px; }
.off svg { opacity: .45; }
.vlans { display: flex; width: 78px; max-width: 100%; height: 6px; gap: 2px; }
.vlans i { flex: 1; border-radius: 2px; }
.who { font-size: .85rem; font-weight: 400; color: #d5e1e7; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.blink { animation: blink 1.600s steps(2) infinite; }
@keyframes blink { 50% { opacity: .35; } }
</style>
