<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const ITEM_HEIGHT = 40
const VISIBLE_ROWS = 5
const CENTER_OFFSET = Math.floor(VISIBLE_ROWS / 2) * ITEM_HEIGHT // 80px

const props = defineProps<{
  items: { label: string; value: string | number }[]
  modelValue: string | number
  ariaLabel?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: any]
  select: [value: any]
}>()

const indexOfValue = (val: string | number) => {
  const idx = props.items.findIndex(item => item.value === val)
  return idx >= 0 ? idx : 0
}

const currentIndex = ref(indexOfValue(props.modelValue))
const translateY = ref(-currentIndex.value * ITEM_HEIGHT)
const transitionMs = ref(0)
const dragging = ref(false)

let activePointerId: number | null = null
let startY = 0
let startTranslate = 0
let movedDistance = 0
let lastY = 0
let lastTime = 0
let velocity = 0
let wheelAccum = 0
let wheelTimer: ReturnType<typeof setTimeout> | undefined

const minTranslate = computed(() => -Math.max(0, props.items.length - 1) * ITEM_HEIGHT)

function clampIndex(idx: number) {
  return Math.max(0, Math.min(Math.max(0, props.items.length - 1), idx))
}

function snapTo(idx: number, duration = 260, shouldEmit = true) {
  const clamped = clampIndex(idx)
  currentIndex.value = clamped
  transitionMs.value = duration
  translateY.value = -clamped * ITEM_HEIGHT
  if (shouldEmit && props.items[clamped]) {
    const val = props.items[clamped]!.value
    if (val !== props.modelValue) {
      emit('update:modelValue', val)
    }
    emit('select', val)
  }
}

watch(
  () => [props.modelValue, props.items.length] as const,
  () => {
    if (dragging.value) return
    const nextIdx = indexOfValue(props.modelValue)
    if (nextIdx !== currentIndex.value || translateY.value !== -nextIdx * ITEM_HEIGHT) {
      currentIndex.value = nextIdx
      transitionMs.value = 180
      translateY.value = -nextIdx * ITEM_HEIGHT
    }
  },
)

function onPointerDown(e: PointerEvent) {
  if (e.button !== 0 && e.pointerType === 'mouse') return
  activePointerId = e.pointerId
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  dragging.value = true
  transitionMs.value = 0
  startY = e.clientY
  startTranslate = translateY.value
  movedDistance = 0
  lastY = e.clientY
  lastTime = performance.now()
  velocity = 0
}

function onPointerMove(e: PointerEvent) {
  if (!dragging.value || e.pointerId !== activePointerId) return
  const dy = e.clientY - startY
  movedDistance = Math.max(movedDistance, Math.abs(dy))
  let next = startTranslate + dy
  // Gentle rubber-band past edges
  if (next > 0) {
    next = next * 0.32
  } else if (next < minTranslate.value) {
    next = minTranslate.value + (next - minTranslate.value) * 0.32
  }
  translateY.value = next

  const now = performance.now()
  const dt = now - lastTime
  if (dt > 0) {
    const instV = (e.clientY - lastY) / dt
    velocity = velocity * 0.4 + instV * 0.6
  }
  lastY = e.clientY
  lastTime = now

  // Update visual highlighted index live while dragging
  const liveIdx = clampIndex(Math.round(-next / ITEM_HEIGHT))
  if (liveIdx !== currentIndex.value) {
    currentIndex.value = liveIdx
  }
}

function finishDrag(e: PointerEvent) {
  if (!dragging.value || e.pointerId !== activePointerId) return
  dragging.value = false
  activePointerId = null
  if (movedDistance < 6) {
    // Let click handler handle tap selection
    snapTo(currentIndex.value, 160, false)
    return
  }
  // Momentum glide
  const momentum = Math.abs(velocity) > 0.15 ? velocity * 190 : 0
  const projected = translateY.value + momentum
  const targetIdx = clampIndex(Math.round(-projected / ITEM_HEIGHT))
  const dist = Math.abs(-targetIdx * ITEM_HEIGHT - translateY.value)
  const duration = Math.min(420, Math.max(180, Math.round(180 + dist * 0.6)))
  snapTo(targetIdx, duration, true)
}

function onWheel(e: WheelEvent) {
  e.preventDefault()
  // Normalize discrete mouse wheel notches vs smooth trackpad deltas
  const delta = e.deltaMode === 1 ? e.deltaY * 32 : e.deltaY
  wheelAccum += delta
  clearTimeout(wheelTimer)
  const threshold = 36
  if (Math.abs(wheelAccum) >= threshold) {
    const steps = Math.trunc(wheelAccum / threshold)
    wheelAccum -= steps * threshold
    const clampedSteps = Math.max(-3, Math.min(3, steps))
    snapTo(currentIndex.value + clampedSteps, 180, true)
  }
  wheelTimer = setTimeout(() => { wheelAccum = 0 }, 120)
}

function onClickItem(idx: number) {
  if (movedDistance >= 6) return
  snapTo(idx, 220, true)
}

function itemClass(idx: number) {
  const dist = Math.abs(idx - currentIndex.value)
  if (dist === 0) return 'is-active'
  if (dist === 1) return 'is-near'
  return 'is-far'
}
</script>

<template>
  <div
    class="wc-viewport"
    role="listbox"
    :aria-label="ariaLabel"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="finishDrag"
    @pointercancel="finishDrag"
    @wheel="onWheel"
  >
    <div
      class="wc-track"
      :style="{
        transform: `translate3d(0, ${CENTER_OFFSET + translateY}px, 0)`,
        transition: transitionMs ? `transform ${transitionMs}ms cubic-bezier(0.22, 1, 0.36, 1)` : 'none',
      }"
    >
      <div
        v-for="(item, idx) in items"
        :key="String(item.value) + '-' + idx"
        role="option"
        :aria-selected="idx === currentIndex"
        class="wc-item"
        :class="itemClass(idx)"
        @click="onClickItem(idx)"
      >
        {{ item.label }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.wc-viewport {
  position: relative;
  z-index: 1;
  height: 200px;
  overflow: hidden;
  touch-action: none;
  cursor: grab;
  user-select: none;
  -webkit-user-select: none;
}
.wc-viewport:active {
  cursor: grabbing;
}
.wc-track {
  will-change: transform;
}
.wc-item {
  height: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 6px;
  font-size: 15px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: color 0.14s ease, opacity 0.14s ease, transform 0.14s ease;
}
.wc-item.is-active {
  color: var(--accent, #2563eb);
  font-size: 17px;
  font-weight: 700;
  opacity: 1;
  transform: scale(1);
}
.wc-item.is-near {
  color: #4e5969;
  opacity: 0.68;
  transform: scale(0.95);
}
.wc-item.is-far {
  color: #8b95a7;
  opacity: 0.35;
  transform: scale(0.9);
}
</style>
