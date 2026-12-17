<template>
  <svg class="gold-stream" viewBox="0 0 1600 280" preserveAspectRatio="none" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id="strand-gold" gradientUnits="userSpaceOnUse" x2="1600">
        <stop stop-color="#ffe2a1" />
        <stop offset=".19" stop-color="#aa6523" />
        <stop offset=".38" stop-color="#ffd284" />
        <stop offset=".58" stop-color="#a86529" />
        <stop offset=".8" stop-color="#ffda80" />
        <stop offset="1" stop-color="#c18131" />
      </linearGradient>
      <linearGradient id="strand-glint" gradientUnits="userSpaceOnUse" x2="620">
        <stop stop-color="#ffba4d" stop-opacity="0" />
        <stop offset=".42" stop-color="#ffcb69" stop-opacity=".7" />
        <stop offset=".58" stop-color="#fff8db" />
        <stop offset=".72" stop-color="#ffda7c" stop-opacity=".88" />
        <stop offset="1" stop-color="#ffb735" stop-opacity="0" />
        <animateTransform attributeName="gradientTransform" type="translate" from="-620 0" to="1600 0"
          begin="-1s" dur="6s" repeatCount="indefinite" />
      </linearGradient>
      <g id="filaments" fill="none">
        <path v-for="(line, i) in strands" :key="i" :d="line" :opacity="i % 7 === 0 ? .86 : .36" />
        <path :d="strands[0]" stroke-width="2" />
        <path :d="strands[0]" stroke-width="8" opacity=".08" />
        <path :d="strands[28]" stroke-width="6" opacity=".09" />
        <path :d="strands[0]" stroke-width="22" opacity=".025" />
      </g>
    </defs>
    <!-- Stroke the curves directly so a moving mask cannot expose a one-pixel seam. -->
    <use href="#filaments" stroke="url(#strand-gold)" opacity=".8" />
    <use href="#filaments" stroke="url(#strand-glint)" class="glint" />
  </svg>
</template>

<script setup>
// Generate the curves once, then animate the whole ribbon and its highlight.
const strands = Array.from({ length: 29 }, (_, index) => {
  const t = index / 28
  const bend = Math.sin(t * Math.PI)
  return `M-60 ${24 + 124 * t}
    C210 ${34 + 223 * t} 382 ${312 - 167 * t + 65 * bend} 746 ${164 - 42 * t}
    S1034 ${64 + 216 * t - 49 * bend} 1310 ${142 + 42 * t}
    S1515 ${50 - 100 * t} 1710 ${150 + 55 * t}`
})
</script>

<style scoped>
.gold-stream {
  pointer-events: none;
  position: absolute;
  z-index: -1;
  inset: auto 0 0;
  width: 106%;
  height: min(30vh, 21vw);
  overflow: hidden;
  animation: ripple 6s ease-in-out infinite;
}
@keyframes ripple {
  50% { transform: translate(-5%, 4%); }
}
@media (max-width: 960px) {
  .gold-stream {
    width: 175%;
    height: 18vh;
  }
}
@media (prefers-reduced-motion: reduce) {
  .gold-stream { animation: none; }
  .glint { display: none; }
}
</style>
