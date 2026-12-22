<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { CalendarDays, ChevronDown, Clock3, X } from 'lucide-vue-next'
import WheelColumn from './WheelColumn.vue'

const CUSTOM_SENTINEL = '__wheel_custom__'

export type WheelOption = string | { label: string; value: string | number | null }

const props = withDefaults(defineProps<{
  mode: 'date' | 'time' | 'options' | 'quantity' | 'duration'
  modelValue?: string | number | null
  amount?: number | null
  unit?: string | null
  fixedUnit?: string
  unitOptions?: string[]
  integerOnly?: boolean
  suggestedAmount?: number | null
  maxHours?: number
  title?: string
  min?: string
  max?: string
  options?: readonly WheelOption[]
  allowCustom?: boolean
  customLabel?: string
  customPlaceholder?: string
  placeholder?: string
  disabled?: boolean
  clearable?: boolean
}>(), {
  modelValue: '',
  amount: null,
  unit: '',
  fixedUnit: '',
  unitOptions: () => ['分钟', '小时', '次', '毫升', '杯', '克', '公斤'],
  integerOnly: false,
  suggestedAmount: null,
  maxHours: 12,
  title: '',
  min: '',
  max: '',
  options: () => [],
  allowCustom: false,
  customLabel: '自己输入…',
  customPlaceholder: '请输入自定义内容…',
  placeholder: '请选择',
  disabled: false,
  clearable: false,
})

const emit = defineEmits<{
  'update:modelValue': [value: any]
  'update:amount': [value: number | null]
  'update:unit': [value: string]
  change: [value: any]
}>()

const dialogRef = ref<HTMLDialogElement>()
const customInputRef = ref<HTMLInputElement>()
const open = ref(false)

// Draft states
const draftYear = ref(2026)
const draftMonth = ref(1)
const draftDay = ref(1)
const draftHour = ref(8)
const draftMinute = ref(0)
const draftOption = ref<string | number>('')
const NULL_SENTINEL = '__wheel_null__'
function encodeOptionVal(v: string | number | null | undefined): string | number {
  return v == null ? NULL_SENTINEL : v
}
function decodeOptionVal(v: string | number): string | number | null {
  return v === NULL_SENTINEL ? null : v
}
const draftCustomText = ref('')
const draftAmount = ref<number>(30)
const draftUnit = ref<string>('分钟')
const draftDurHours = ref<number>(0)
const draftDurMinutes = ref<number>(30)

const pad2 = (n: number) => String(n).padStart(2, '0')

function parseIsoDate(raw?: string | number | null): [number, number, number] | null {
  if (typeof raw !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(raw)) return null
  const [y, m, d] = raw.split('-').map(Number)
  if (!y || !m || !d) return null
  return [y, m, d]
}

function parseTime(raw?: string | number | null): [number, number] | null {
  if (typeof raw !== 'string' || !/^\d{2}:\d{2}/.test(raw)) return null
  const [h, m] = raw.slice(0, 5).split(':').map(Number)
  if (h == null || m == null || Number.isNaN(h) || Number.isNaN(m)) return null
  return [Math.max(0, Math.min(23, h)), Math.max(0, Math.min(59, m))]
}

function daysInMonth(year: number, month: number) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

function todayIso() {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date())
  const get = (t: string) => parts.find(p => p.type === t)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')}`
}

const minDate = computed(() => parseIsoDate(props.min))
const maxDate = computed(() => parseIsoDate(props.max))

const yearOptions = computed(() => {
  const nowY = parseIsoDate(todayIso())?.[0] ?? 2026
  const curY = parseIsoDate(props.modelValue)?.[0] ?? nowY
  const minY = minDate.value ? minDate.value[0] : Math.min(nowY - 3, curY - 1)
  const maxY = maxDate.value ? maxDate.value[0] : Math.max(nowY + 3, curY + 1)
  const start = Math.min(minY, maxY)
  const end = Math.max(minY, maxY)
  const out: number[] = []
  for (let y = start; y <= end; y++) out.push(y)
  return out
})

const monthOptions = computed(() => {
  let start = 1
  let end = 12
  if (minDate.value && draftYear.value === minDate.value[0]) start = minDate.value[1]
  if (maxDate.value && draftYear.value === maxDate.value[0]) end = maxDate.value[1]
  if (start > end) { start = 1; end = 12 }
  const out: number[] = []
  for (let m = start; m <= end; m++) out.push(m)
  return out
})

const dayOptions = computed(() => {
  let start = 1
  let end = daysInMonth(draftYear.value, draftMonth.value)
  if (minDate.value && draftYear.value === minDate.value[0] && draftMonth.value === minDate.value[1]) {
    start = Math.max(start, minDate.value[2])
  }
  if (maxDate.value && draftYear.value === maxDate.value[0] && draftMonth.value === maxDate.value[1]) {
    end = Math.min(end, maxDate.value[2])
  }
  if (start > end) { start = 1; end = daysInMonth(draftYear.value, draftMonth.value) }
  const out: number[] = []
  for (let d = start; d <= end; d++) out.push(d)
  return out
})

function clampDateDraft() {
  if (!yearOptions.value.includes(draftYear.value)) {
    draftYear.value = draftYear.value < yearOptions.value[0]!
      ? yearOptions.value[0]!
      : yearOptions.value[yearOptions.value.length - 1]!
  }
  if (!monthOptions.value.includes(draftMonth.value)) {
    draftMonth.value = draftMonth.value < monthOptions.value[0]!
      ? monthOptions.value[0]!
      : monthOptions.value[monthOptions.value.length - 1]!
  }
  if (!dayOptions.value.includes(draftDay.value)) {
    draftDay.value = draftDay.value < dayOptions.value[0]!
      ? dayOptions.value[0]!
      : dayOptions.value[dayOptions.value.length - 1]!
  }
}

watch([draftYear, draftMonth], () => {
  if (open.value && props.mode === 'date') clampDateDraft()
})

const yearItems = computed(() => yearOptions.value.map(y => ({ label: `${y}年`, value: y })))
const monthItems = computed(() => monthOptions.value.map(m => ({ label: `${pad2(m)}月`, value: m })))
const dayItems = computed(() => dayOptions.value.map(d => ({ label: `${pad2(d)}日`, value: d })))

const timeHourItems = Array.from({ length: 24 }, (_, i) => ({ label: `${pad2(i)} 时`, value: i }))
const timeMinuteItems = Array.from({ length: 60 }, (_, i) => ({ label: `${pad2(i)} 分`, value: i }))

const durationHourItems = computed(() => Array.from({ length: props.maxHours + 1 }, (_, i) => ({ label: `${i} 小时`, value: i })))
const durationMinuteItems = Array.from({ length: 60 }, (_, i) => ({ label: `${i} 分钟`, value: i }))

function amountToDuration(amount?: number | null, unit?: string | null): [number, number] | null {
  if (amount == null || Number.isNaN(amount) || amount < 0) return null
  const u = (unit || props.fixedUnit || '').trim()
  const totalMins = u === '小时' ? Math.round(amount * 60) : Math.round(amount)
  const clamped = Math.max(0, Math.min(props.maxHours * 60 + 59, totalMins))
  return [Math.floor(clamped / 60), clamped % 60]
}

function formatDuration(hours: number, minutes: number): string {
  if (hours > 0 && minutes > 0) return `${hours} 小时 ${minutes} 分钟`
  if (hours > 0) return `${hours} 小时`
  return `${minutes} 分钟`
}

const UNIT_PRESETS: Record<string, number[]> = {
  '分钟': [5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 60, 75, 90, 120],
  '小时': [0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 7.5, 8, 8.5, 9, 10, 12],
  '次': Array.from({ length: 30 }, (_, i) => i + 1),
  '步': [1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000, 12000, 15000, 20000],
  '公里': [0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10],
  '毫升': [100, 200, 250, 300, 400, 500, 750, 1000, 1200, 1500, 1800, 2000, 2500, 3000],
  '杯': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12],
  '份': [1, 2, 3, 4, 5, 6],
  '克': [50, 100, 150, 200, 250, 300, 350, 400, 500],
  '公斤': Array.from({ length: 81 }, (_, i) => 35 + i),
}

const effectiveUnitOptions = computed(() => {
  const list = [...props.unitOptions]
  const cur = (props.unit || '').trim()
  if (cur && !list.includes(cur)) list.unshift(cur)
  return list
})

const activeQuantityUnit = computed(() => props.fixedUnit || draftUnit.value || effectiveUnitOptions.value[0] || '')

const quantityValueOptions = computed(() => {
  const u = activeQuantityUnit.value
  const base = props.integerOnly
    ? Array.from({ length: 30 }, (_, i) => i + 1)
    : (UNIT_PRESETS[u] || [1, 2, 3, 5, 10, 15, 20, 30, 45, 60])
  const set = new Set<number>(base)
  if (props.suggestedAmount != null && props.suggestedAmount > 0) set.add(props.suggestedAmount)
  if (props.amount != null && props.amount >= 0) set.add(props.amount)
  if (draftAmount.value >= 0) set.add(draftAmount.value)
  return Array.from(set).filter(v => !props.integerOnly || Number.isInteger(v)).sort((a, b) => a - b)
})

const quantityValueItems = computed(() => quantityValueOptions.value.map(v => ({ label: String(v), value: v })))
const quantityUnitItems = computed(() => effectiveUnitOptions.value.map(u => ({ label: u, value: u })))

watch(draftUnit, nextUnit => {
  if (!open.value || props.mode !== 'quantity') return
  const presets = UNIT_PRESETS[nextUnit]
  if (presets && !presets.includes(draftAmount.value)) {
    draftAmount.value = presets[Math.min(2, presets.length - 1)]!
  }
})

const normalizedOptions = computed(() =>
  props.options.map(opt =>
    typeof opt === 'string'
      ? { label: opt, value: opt as string | number, raw: opt as string | number | null }
      : { label: opt.label, value: encodeOptionVal(opt.value), raw: opt.value },
  ),
)

const optionItems = computed(() => {
  const items = normalizedOptions.value.map(o => ({ label: o.label, value: o.value }))
  if (props.allowCustom) {
    items.push({ label: props.customLabel, value: CUSTOM_SENTINEL })
  }
  return items
})

const isCustomActive = computed(() => props.mode === 'options' && props.allowCustom && draftOption.value === CUSTOM_SENTINEL)

watch(isCustomActive, active => {
  if (active && open.value) {
    void nextTick(() => customInputRef.value?.focus())
  }
})

const displayText = computed(() => {
  if (props.mode === 'date') {
    const parsed = parseIsoDate(props.modelValue)
    if (!parsed) return props.placeholder
    return `${parsed[0]}年${pad2(parsed[1])}月${pad2(parsed[2])}日`
  }
  if (props.mode === 'duration') {
    const dur = amountToDuration(props.amount, props.unit)
    if (!dur) return props.placeholder || '点击选择时长'
    return formatDuration(dur[0], dur[1])
  }
  if (props.mode === 'quantity') {
    if (props.amount == null || Number.isNaN(props.amount)) return props.placeholder || '点击选择'
    const u = props.fixedUnit || props.unit || ''
    return u ? `${props.amount} ${u}` : String(props.amount)
  }
  if (props.mode === 'options') {
    const encoded = encodeOptionVal(props.modelValue)
    const matched = normalizedOptions.value.find(o => o.value === encoded)
    if (matched) return matched.label
    if (typeof props.modelValue === 'string' && props.modelValue.trim()) return props.modelValue.trim()
    if (typeof props.modelValue === 'number') return String(props.modelValue)
    return props.placeholder || '请选择'
  }
  const parsed = parseTime(props.modelValue)
  if (!parsed) return props.placeholder || '未设置'
  return `${pad2(parsed[0])}:${pad2(parsed[1])}`
})

const hasValue = computed(() => {
  if (props.mode === 'date') return !!parseIsoDate(props.modelValue)
  if (props.mode === 'duration' || props.mode === 'quantity') return props.amount != null && !Number.isNaN(props.amount)
  if (props.mode === 'options') {
    const encoded = encodeOptionVal(props.modelValue)
    if (normalizedOptions.value.some(o => o.value === encoded)) return true
    return typeof props.modelValue === 'string' ? !!props.modelValue.trim() : props.modelValue != null
  }
  return !!parseTime(props.modelValue)
})

const canJumpToday = computed(() => {
  if (props.mode !== 'date') return false
  const t = todayIso()
  if (props.min && t < props.min) return false
  if (props.max && t > props.max) return false
  return true
})

async function openPicker() {
  if (props.disabled) return
  if (props.mode === 'date') {
    const base = parseIsoDate(props.modelValue) || parseIsoDate(props.min) || parseIsoDate(todayIso()) || [2026, 1, 1]
    draftYear.value = base[0]
    draftMonth.value = base[1]
    draftDay.value = base[2]
    clampDateDraft()
  } else if (props.mode === 'options') {
    const encoded = encodeOptionVal(props.modelValue)
    const matched = normalizedOptions.value.find(o => o.value === encoded)
    if (matched) {
      draftOption.value = matched.value
      draftCustomText.value = ''
    } else if (typeof props.modelValue === 'string' && props.modelValue.trim() && props.allowCustom) {
      draftOption.value = CUSTOM_SENTINEL
      draftCustomText.value = props.modelValue.trim()
    } else {
      draftOption.value = normalizedOptions.value[0]?.value ?? (props.allowCustom ? CUSTOM_SENTINEL : '')
      draftCustomText.value = ''
    }
  } else if (props.mode === 'duration') {
    const existing = amountToDuration(props.amount, props.unit)
    const suggested = props.suggestedAmount != null ? amountToDuration(props.suggestedAmount, props.fixedUnit || props.unit || '分钟') : null
    const base = existing || suggested || (props.fixedUnit === '小时' ? [7, 30] : [0, 30])
    draftDurHours.value = base[0]
    draftDurMinutes.value = base[1]
  } else if (props.mode === 'quantity') {
    draftUnit.value = props.fixedUnit || (props.unit || '').trim() || effectiveUnitOptions.value[0] || '次'
    const fallbackVals = UNIT_PRESETS[draftUnit.value] || [1]
    draftAmount.value = props.amount != null && !Number.isNaN(props.amount)
      ? props.amount
      : (props.suggestedAmount != null && props.suggestedAmount > 0 ? props.suggestedAmount : fallbackVals[Math.min(2, fallbackVals.length - 1)]!)
  } else {
    const base = parseTime(props.modelValue) || [8, 0]
    draftHour.value = base[0]
    draftMinute.value = base[1]
  }
  open.value = true
  await nextTick()
  dialogRef.value?.showModal()
  if (isCustomActive.value) {
    await nextTick()
    customInputRef.value?.focus()
  }
}

function closePicker() {
  dialogRef.value?.close()
  open.value = false
}

function jumpToToday() {
  const parsed = parseIsoDate(todayIso())
  if (!parsed) return
  draftYear.value = parsed[0]
  draftMonth.value = parsed[1]
  draftDay.value = parsed[2]
  clampDateDraft()
}

function confirmSelection() {
  if (props.mode === 'duration') {
    const totalMinutes = draftDurHours.value * 60 + draftDurMinutes.value
    if (totalMinutes === 0 && props.clearable) {
      clearSelection()
      return
    }
    let finalAmt: number
    let finalUnit: string
    if (props.fixedUnit === '小时') {
      finalAmt = Math.round((totalMinutes / 60) * 100) / 100
      finalUnit = '小时'
    } else if (props.fixedUnit === '分钟') {
      finalAmt = totalMinutes
      finalUnit = '分钟'
    } else if (draftDurHours.value > 0 && draftDurMinutes.value === 0) {
      finalAmt = draftDurHours.value
      finalUnit = '小时'
    } else {
      finalAmt = totalMinutes
      finalUnit = '分钟'
    }
    emit('update:amount', finalAmt)
    if (!props.fixedUnit) emit('update:unit', finalUnit)
    emit('change', { amount: finalAmt, unit: finalUnit })
    closePicker()
    return
  }
  if (props.mode === 'quantity') {
    const finalAmt = props.integerOnly ? Math.round(draftAmount.value) : draftAmount.value
    const finalUnit = props.fixedUnit || draftUnit.value
    emit('update:amount', finalAmt)
    if (!props.fixedUnit) emit('update:unit', finalUnit)
    emit('change', { amount: finalAmt, unit: finalUnit })
    closePicker()
    return
  }
  let nextValue: string | number | null
  if (props.mode === 'date') {
    clampDateDraft()
    nextValue = `${draftYear.value}-${pad2(draftMonth.value)}-${pad2(draftDay.value)}`
  } else if (props.mode === 'options') {
    nextValue = isCustomActive.value ? draftCustomText.value.trim() : decodeOptionVal(draftOption.value)
  } else {
    nextValue = `${pad2(draftHour.value)}:${pad2(draftMinute.value)}`
  }
  const changed = nextValue !== (props.modelValue ?? '')
  emit('update:modelValue', nextValue)
  if (changed || props.mode === 'options') emit('change', nextValue)
  closePicker()
}

function clearSelection() {
  if (props.mode === 'duration' || props.mode === 'quantity') {
    emit('update:amount', null)
    if (!props.fixedUnit) emit('update:unit', '')
    emit('change', { amount: null, unit: '' })
    closePicker()
    return
  }
  const nextVal = props.mode === 'time' ? null : ''
  emit('update:modelValue', nextVal)
  emit('change', nextVal)
  closePicker()
}

watch(() => props.disabled, isDisabled => {
  if (isDisabled && open.value) closePicker()
})
</script>

<template>
  <div class="wheel-field-wrap">
    <button
      type="button"
      class="wheel-field-trigger"
      :class="{ 'is-placeholder': !hasValue }"
      :disabled="disabled"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click="openPicker"
    >
      <span class="wheel-field-value">{{ displayText }}</span>
      <CalendarDays v-if="mode === 'date'" :size="16" class="wheel-field-icon" aria-hidden="true" />
      <Clock3 v-else-if="mode === 'time' || mode === 'duration'" :size="16" class="wheel-field-icon" aria-hidden="true" />
      <ChevronDown v-else :size="16" class="wheel-field-icon" aria-hidden="true" />
    </button>
    <button
      v-if="clearable && hasValue && !disabled"
      type="button"
      class="wheel-field-clear"
      aria-label="清除内容"
      @click.stop="clearSelection"
    >
      <X :size="14" aria-hidden="true" />
    </button>

    <Teleport to="body">
      <dialog
        v-if="open"
        ref="dialogRef"
        class="wheel-dialog"
        :aria-label="title || (mode === 'date' ? '选择日期' : mode === 'options' ? '选择常用项' : '选择时间')"
        @cancel.prevent="closePicker"
        @click="event => { if (event.target === dialogRef) closePicker() }"
      >
        <div class="wheel-sheet" @click.stop>
          <div class="wheel-sheet-bar">
            <button type="button" class="wheel-bar-btn is-muted" @click="closePicker">取消</button>
            <div class="wheel-bar-title">
              <strong>{{ title || (mode === 'date' ? '选择日期' : mode === 'options' ? '选择常用项' : '选择时间') }}</strong>
            </div>
            <div class="wheel-bar-right">
              <button v-if="canJumpToday" type="button" class="wheel-bar-chip" @click="jumpToToday">今天</button>
              <button v-else-if="clearable && hasValue" type="button" class="wheel-bar-chip" @click="clearSelection">清除</button>
              <button type="button" class="wheel-bar-btn is-primary" @click="confirmSelection">确定</button>
            </div>
          </div>

          <div
            class="wheel-stage"
            :class="{
              'is-time': mode === 'time',
              'is-options': mode === 'options',
              'is-quantity': (mode === 'quantity' && !fixedUnit) || mode === 'duration',
              'is-quantity-fixed': mode === 'quantity' && !!fixedUnit,
            }"
          >
            <div class="wheel-highlight" aria-hidden="true" />

            <template v-if="mode === 'duration'">
              <WheelColumn v-model="draftDurHours" :items="durationHourItems" aria-label="小时" />
              <WheelColumn v-model="draftDurMinutes" :items="durationMinuteItems" aria-label="分钟" />
            </template>

            <template v-else-if="mode === 'quantity'">
              <WheelColumn v-model="draftAmount" :items="quantityValueItems" aria-label="数值" />
              <div v-if="fixedUnit" class="wheel-fixed-unit" aria-hidden="true">{{ fixedUnit }}</div>
              <WheelColumn v-else v-model="draftUnit" :items="quantityUnitItems" aria-label="单位" />
            </template>

            <template v-else-if="mode === 'options'">
              <WheelColumn v-model="draftOption" :items="optionItems" :aria-label="title || '选项列表'" />
            </template>

            <template v-else-if="mode === 'date'">
              <WheelColumn v-model="draftYear" :items="yearItems" aria-label="年份" />
              <WheelColumn v-model="draftMonth" :items="monthItems" aria-label="月份" />
              <WheelColumn v-model="draftDay" :items="dayItems" aria-label="日期" />
            </template>

            <template v-else>
              <WheelColumn v-model="draftHour" :items="timeHourItems" aria-label="小时" />
              <div class="wheel-colon" aria-hidden="true">:</div>
              <WheelColumn v-model="draftMinute" :items="timeMinuteItems" aria-label="分钟" />
            </template>

            <div class="wheel-fade wheel-fade-top" aria-hidden="true" />
            <div class="wheel-fade wheel-fade-bottom" aria-hidden="true" />
          </div>

          <div v-if="isCustomActive" class="wheel-custom-input-wrap">
            <input
              ref="customInputRef"
              v-model="draftCustomText"
              type="text"
              maxlength="500"
              class="wheel-custom-input"
              :placeholder="customPlaceholder"
              @keydown.enter.prevent="confirmSelection"
            >
          </div>
        </div>
      </dialog>
    </Teleport>
  </div>
</template>

<style scoped>
.wheel-field-wrap {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
  min-width: 0;
}
.wheel-field-trigger {
  width: 100%;
  min-width: 0;
  min-height: 40px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
  border: 1px solid #d7dfec;
  border-radius: 10px;
  background: #ffffff;
  color: var(--text-primary, #141824);
  font-size: 14px;
  font-weight: 450;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.wheel-field-trigger:hover:not(:disabled) {
  border-color: #b4c2d8;
  filter: none;
}
.wheel-field-trigger:focus-visible {
  outline: 2px solid var(--accent, #2563eb);
  outline-offset: 1px;
  border-color: var(--accent, #2563eb);
}
.wheel-field-trigger.is-placeholder .wheel-field-value {
  color: var(--text-muted, #7b8496);
}
.wheel-field-value {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.wheel-field-icon {
  flex: none;
  color: var(--text-muted, #7b8496);
}
.wheel-field-clear {
  position: absolute;
  right: 34px;
  top: 50%;
  transform: translateY(-50%);
  width: 24px;
  height: 24px;
  min-width: 24px;
  min-height: 24px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: #eef2f8;
  color: #647084;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.wheel-dialog {
  position: fixed;
  inset: auto 0 0;
  margin: 0 auto;
  width: min(100%, var(--app-max-w, 440px));
  max-width: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  overflow: visible;
}
.wheel-dialog::backdrop {
  background: rgba(15, 23, 42, 0.42);
  backdrop-filter: blur(2px);
}
.wheel-sheet {
  background: #ffffff;
  border-radius: 22px 22px 0 0;
  padding: 8px 14px max(18px, env(safe-area-inset-bottom));
  box-shadow: 0 -12px 40px rgba(15, 23, 42, 0.16);
}
.wheel-sheet-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 2px 10px;
  border-bottom: 1px solid #eef1f6;
}
.wheel-bar-title {
  flex: 1;
  text-align: center;
  min-width: 0;
}
.wheel-bar-title strong {
  font-size: 15px;
  font-weight: 650;
  color: var(--text-primary, #141824);
}
.wheel-bar-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.wheel-bar-btn {
  min-height: 34px;
  padding: 4px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}
.wheel-bar-btn.is-muted {
  color: var(--text-muted, #7b8496);
}
.wheel-bar-btn.is-primary {
  color: var(--accent, #2563eb);
}
.wheel-bar-chip {
  min-height: 28px;
  padding: 2px 9px;
  border: 1px solid #dbeafe;
  border-radius: 999px;
  background: #eff6ff;
  color: var(--accent, #2563eb);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.wheel-stage {
  position: relative;
  display: grid;
  grid-template-columns: 1.2fr 1fr 1fr;
  align-items: center;
  height: 200px;
  margin-top: 6px;
  user-select: none;
}
.wheel-stage.is-time {
  grid-template-columns: 1fr auto 1fr;
  padding: 0 24px;
}
.wheel-stage.is-options {
  grid-template-columns: 1fr;
  padding: 0 8px;
}
.wheel-stage.is-quantity {
  grid-template-columns: 1fr 1fr;
  padding: 0 20px;
}
.wheel-stage.is-quantity-fixed {
  grid-template-columns: 1fr auto;
  padding: 0 42px;
}
.wheel-highlight {
  position: absolute;
  left: 0;
  right: 0;
  top: 80px;
  height: 40px;
  border-radius: 11px;
  background: #f0f5ff;
  border: 1px solid #dbeafe;
  pointer-events: none;
  z-index: 0;
}
.wheel-colon,
.wheel-fixed-unit {
  position: relative;
  z-index: 1;
  font-size: 17px;
  font-weight: 650;
  color: var(--accent, #2563eb);
  padding: 0 6px;
}
.wheel-fade {
  position: absolute;
  left: 0;
  right: 0;
  height: 62px;
  pointer-events: none;
  z-index: 2;
}
.wheel-fade-top {
  top: 0;
  background: linear-gradient(to bottom, rgba(255, 255, 255, 0.94) 0%, rgba(255, 255, 255, 0.45) 55%, rgba(255, 255, 255, 0) 100%);
}
.wheel-fade-bottom {
  bottom: 0;
  background: linear-gradient(to top, rgba(255, 255, 255, 0.94) 0%, rgba(255, 255, 255, 0.45) 55%, rgba(255, 255, 255, 0) 100%);
}
.wheel-custom-input-wrap {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid #eef1f6;
}
.wheel-custom-input {
  width: 100%;
  min-height: 44px;
  padding: 10px 13px;
  border: 1.5px solid var(--accent, #2563eb);
  border-radius: 11px;
  background: #f8fbff;
  color: var(--text-primary, #141824);
  font-size: 15px;
  outline: none;
}
.wheel-custom-input::placeholder {
  color: var(--text-muted, #7b8496);
}
</style>
