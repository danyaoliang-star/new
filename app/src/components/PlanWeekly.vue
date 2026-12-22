<script setup lang="ts">
import { clinicalDay, planKinds, plannedOn, type PlanMode, type TrendPoint } from '../health-overview'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import PlanScheduleFields from './PlanScheduleFields.vue'
import WheelPickerField from './WheelPickerField.vue'
import { Check, ChevronDown, ChevronLeft, ChevronRight, Flame, Sparkles } from 'lucide-vue-next'

type Counts = { total: number; scheduled: number; done: number; missed: number; blank: number; rate: number | null }
type Suggestion = { plan_id: number; text: string; basis?: Counts & { partial: number; skipped: number } }
type DraftItem = { input_mode?: string; target_amount?: number | null; target_unit?: string | null; adjust_existing?: boolean; weekdays: number | null; reminder_time: string | null; suggestion?: Suggestion | null; source_plan_id: number; title: string; kind: string; note: string; start: string; end: string; preference_kind?: string; reminder_preference?: { id: number; revision: number; time: string } | null; adjustment_reason?: string }
type Draft = { id: number; week: string; state: string; revision: number; items: DraftItem[]; stale?: boolean; requires_read?: boolean; confirmed_plan_ids: number[] }
type PlanRow = Counts & { id: number; title: string; kind: string; start: string; end: string; status?: string; ended_on?: string | null; weekdays?: number | null; input_mode?: PlanMode | null; target_amount?: number | null; target_unit?: string | null; logs: { id: number; day: string; state: string; note?: string | null }[] }
type Execution = Counts & { partial: number; skipped: number; progress: number | null; recorded: number; record_rate: number | null; goal_rate: number | null; goal_met: number; goal_assessed: number }
type CareContext = {
  trend: { latest: TrendPoint & { label?: string }; comparison: { from: TrendPoint; delta: number } | null }[]
  goals: { id: number; code: string; condition: string; low: number | null; high: number | null }[]
  followups: { id: number; title: string; state: string; due_date: string; result_date?: string; result_stale?: boolean }[]
  result_reviews?: { id: string; purpose: string; date: string; label: string; value: number; unit: string; direction: 'above' | 'below'; reference_low: number | null; reference_high: number | null; goal_ids: number[]; monitoring_plan_ids: number[]; next_step: string }[]
}
type Weekly = { explicit_missed: number; task_count: number; streak: number; record_rate_change: number | null; execution: Execution; daily: (Execution & { day: string })[]; categories: (Execution & { kind: string })[]; reasons: { plan_id: number; title: string; day: string; state: string; note: string | null }[]; week: string; end: string; through: string | null; source_hash: string; totals: Counts; plans: PlanRow[]; draft: Draft | null; ai: { stale: boolean; model: string; suggestions: Suggestion[]; followup_focus?: { id: string; text: string } } | null; care_context?: CareContext }
const props = defineProps<{ memberId: number; canWrite: boolean; canRead?: boolean; canSupervise: boolean; request: (path: string, options?: RequestInit) => Promise<any>; refreshKey?: number; initialWeek?: string; reviewCardId?: number }>()
const emit = defineEmits<{ changed: []; jumpDay: [day: string] }>()
function iso(day: Date) {
  return [day.getFullYear(), String(day.getMonth() + 1).padStart(2, '0'), String(day.getDate()).padStart(2, '0')].join('-')
}
const now = new Date(clinicalDay() + 'T12:00:00')
now.setDate(now.getDate() - (now.getDay() + 6) % 7)
const currentWeekIso = iso(now)
const week = ref(props.initialWeek || currentWeekIso)
const report = ref<Weekly | null>(null)
const draft = ref<Draft | null>(null)
const loading = ref(false)
const busy = ref(false)
const backfillingKey = ref('')
const error = ref('')
const notice = ref('')
const model = ref<{ configured: boolean; model: string | null; memory_destination: string | null } | null>(null)
const useIndicators = ref(false)
const selectedPlan = ref<number | null>(null)
const selectedDay = ref<string | null>(null)
const planFilter = ref<'all' | 'incomplete' | 'complete'>('all')
const trendCardRef = ref<HTMLElement>()
const todayIso = clinicalDay()
const weekDayShort = ['一', '二', '三', '四', '五', '六', '日']
function weekdayLabel(isoDate: string) {
  const d = new Date(isoDate + 'T12:00:00')
  return weekDayShort[(d.getDay() + 6) % 7] || ''
}
function shortDate(isoDate?: string | null) {
  if (!isoDate) return ''
  return `${Number(isoDate.slice(5, 7))}/${Number(isoDate.slice(8, 10))}`
}
function dayBarPercent(entry: Execution) {
  if (!entry.total) return 0
  return Math.max(14, Math.min(100, Math.round((entry.recorded / entry.total) * 100)))
}
function planPercent(plan: PlanRow) {
  if (!plan.total) return 0
  return Math.min(100, Math.round((plan.done / plan.total) * 100))
}
function stateLabel(state: string) {
  return state === '完成' ? '已完成' : state
}
function stateTone(state: string) {
  if (state === '完成') return 'is-done'
  if (state === '部分完成') return 'is-partial'
  if (state === '跳过') return 'is-skip'
  return 'is-miss'
}
function canQuickBackfill(plan: PlanRow) {
  const m = plan.input_mode || 'completion'
  if (m === 'blood_pressure') return false
  if ((m === 'number' || m === 'count') && plan.target_amount == null) return false
  return true
}
const selectedDayItems = computed(() => {
  const day = selectedDay.value
  if (!day || !report.value) return []
  return report.value.plans
    .filter(plan => plannedOn(plan as any, day))
    .map(plan => ({
      plan,
      log: plan.logs.find(l => l.day === day) || null,
    }))
})
const filteredPlans = computed(() => {
  const rows = report.value?.plans || []
  if (planFilter.value === 'incomplete') return rows.filter(p => p.total > 0 && p.done < p.total)
  if (planFilter.value === 'complete') return rows.filter(p => p.total > 0 && p.done >= p.total)
  return rows
})
function focusFirstBlankDay() {
  if (!report.value) return
  const blankDay = report.value.daily.find(d => d.total > 0 && d.recorded < d.total)
  if (blankDay) {
    selectedDay.value = blankDay.day
    void nextTick(() => trendCardRef.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }))
  }
}
function toggleDay(day: string) {
  selectedDay.value = selectedDay.value === day ? null : day
}
async function quickBackfill(plan: PlanRow, day: string) {
  if (!props.canWrite || busy.value || backfillingKey.value || day > todayIso) return
  if (!canQuickBackfill(plan)) {
    emit('jumpDay', day)
    return
  }
  const key = `${plan.id}:${day}`
  backfillingKey.value = key
  error.value = ''
  notice.value = ''
  const m = plan.input_mode || 'completion'
  const payload: Record<string, unknown> = { state: '完成', revision: 0 }
  if (m === 'yes_no') payload.answer = true
  else if ((m === 'number' || m === 'count') && plan.target_amount != null) {
    payload.amount = plan.target_amount
    payload.unit = plan.target_unit || ''
  } else if (m === 'record') {
    payload.note = '已完成补录'
  }
  try {
    await props.request(`/members/${props.memberId}/plans/${plan.id}/logs/${day}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    })
    notice.value = `已补录 ${shortDate(day)}「${plan.title}」`
    emit('changed')
    await load(true)
  } catch (cause) {
    error.value = (cause as Error).message
  } finally {
    backfillingKey.value = ''
  }
}
const ringCircumference = 2 * Math.PI * 26
const ringOffset = computed(() => {
  const pct = report.value?.execution.record_rate ?? 0
  return ringCircumference * (1 - Math.max(0, Math.min(100, pct)) / 100)
})
let version = 0
let poll: ReturnType<typeof setInterval> | undefined

function shiftWeek(days: number) {
  const day = new Date(week.value + 'T12:00:00')
  day.setDate(day.getDate() + days)
  week.value = iso(day)
}
function assign(result: Weekly) {
  report.value = result
  draft.value = result.draft ? JSON.parse(JSON.stringify(result.draft)) : null
}
async function load(background = false) {
  const requestId = ++version
  if (!background || !props.canSupervise) {
    report.value = null
    draft.value = null
    selectedPlan.value = null
    selectedDay.value = null
    planFilter.value = 'all'
    error.value = ''
    notice.value = ''
    useIndicators.value = false
  }
  if (!props.canSupervise) { loading.value = false; return }
  loading.value = true
  try {
    const [data, service] = await Promise.all([
      props.request(`/members/${props.memberId}/plan-weekly?week=${week.value}`),
      props.request('/assistant/status').catch(() => null),
    ])
    if (requestId !== version) return
    const editingDraft = background && !data.draft?.requires_read && draft.value?.state === 'draft' && data.draft?.state === 'draft' && draft.value.id === data.draft.id
    if (editingDraft) {
      if (report.value?.source_hash !== data.source_hash || draft.value!.revision !== data.draft.revision || data.draft.stale) {
        draft.value!.stale = true
      }
      report.value = data
    } else assign(data)
    model.value = service
    error.value = ''
  } catch (cause) {
    if (requestId === version) {
      report.value = null; draft.value = null; model.value = null
      error.value = (cause as Error).message
    }
  } finally {
    if (requestId === version) loading.value = false
  }
}
async function run(task: (base: string, current: () => boolean) => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  const activeVersion = version
  try { await task(`/members/${props.memberId}/plan-weekly`, () => activeVersion === version) }
  catch (cause) {
    if (activeVersion === version) {
      if ([401, 403, 404].includes((cause as Error & { status?: number }).status || 0)) {
        report.value = null; draft.value = null
      }
      error.value = (cause as Error).message
    }
  }
  finally { busy.value = false }
}
async function organize() {
  await run(async (base, current) => {
    const result = await props.request(base + '/ai', { method: 'POST', body: JSON.stringify({ week: week.value, consent: true, use_indicators: !!props.canRead && useIndicators.value, destination: model.value?.memory_destination, review_card_id: week.value === props.initialWeek ? props.reviewCardId : undefined }) })
    if (current()) {
      const editing = draft.value?.state === 'draft' ? draft.value : null
      assign(result)
      if (editing && result.draft?.id === editing.id && result.draft.state === 'draft') draft.value = editing
      notice.value = '小康已整理执行建议'
    }
  })
}
async function makeDraft() {
  await run(async (base, current) => {
    const result = await props.request(base + '/drafts', { method: 'POST', body: JSON.stringify({ week: week.value, adjust_existing: true, regenerate_revision: draft.value?.revision }) })
    if (current()) draft.value = result
  })
}
async function confirmDraft() {
  const active = draft.value
  if (!active) return
  await run(async (base, current) => {
    const items = active.items.map(item => ({ ...item, target_amount: Number(item.target_amount) || null,
      reminder_time: item.reminder_time || null }))
    const result = await props.request(base + `/drafts/${active.id}/confirm`, {
      method: 'POST', body: JSON.stringify({ revision: active.revision, items }),
    })
    if (current()) {
      draft.value = result
      notice.value = '下周计划已确认生效'
      emit('changed')
    }
  })
}
async function rejectDraft() {
  const active = draft.value
  if (!active) return
  await run(async (base, current) => {
    const result = await props.request(base + `/drafts/${active.id}/reject`, {
      method: 'POST', body: JSON.stringify({ revision: active.revision }),
    })
    if (current()) draft.value = result
  })
}
function rate(value: number | null) {
  return value == null ? '暂无数据' : value + '%'
}
function refresh() { if (!busy.value && !loading.value) void load(true) }
watch(() => [props.memberId, props.canRead, props.canSupervise, week.value], () => load(), { immediate: true })
watch(() => props.refreshKey, refresh)
onMounted(() => {
  window.addEventListener('focus', refresh)
  poll = setInterval(refresh, 30000)
})
onUnmounted(() => {
  version++
  clearInterval(poll)
  window.removeEventListener('focus', refresh)
})
</script>

<template>
  <section v-if="canSupervise" class="weekly-root" aria-label="计划周报">
    <div class="card weekly-top-card">
      <header class="weekly-heading">
        <div>
          <h2>一周执行回顾</h2>
          <p v-if="report" class="muted">
            {{ report.through ? '截至 ' + shortDate(report.through) : '本周尚未开始' }} · 共 {{ report.task_count }} 项计划
          </p>
          <p v-else class="muted">按计划日期与实际打卡整理</p>
        </div>
        <span v-if="report" class="weekly-streak-pill" aria-label="连续记录天数">
          <Flame :size="13" aria-hidden="true" />
          连记 {{ report.streak }} 天
        </span>
      </header>

      <div class="weekly-picker">
        <button type="button" class="weekly-nav-btn" aria-label="上一周" :disabled="busy || loading" @click="shiftWeek(-7)">
          <ChevronLeft :size="18" />
        </button>
        <div class="weekly-range-center">
          <span class="weekly-range-label">{{ shortDate(week) }} – {{ report?.end ? shortDate(report.end) : '周日' }}</span>
          <button v-if="week !== currentWeekIso" type="button" class="weekly-today-pill" :disabled="busy || loading" @click="week = currentWeekIso">回到本周</button>
        </div>
        <button type="button" class="weekly-nav-btn" aria-label="下一周" :disabled="busy || loading" @click="shiftWeek(7)">
          <ChevronRight :size="18" />
        </button>
      </div>
    </div>

    <p v-if="loading" class="card weekly-loading muted" role="status">正在整理本周回顾…</p>
    <p v-if="error" class="message error" role="alert">{{ error }}</p>
    <p v-if="notice" class="message success" role="status">{{ notice }}</p>
    <button v-if="error && !report && !loading" type="button" class="secondary" @click="load()">重新读取</button>

    <template v-if="report">
      <!-- Hero Summary Card -->
      <section class="card weekly-hero" aria-label="本周完成概览">
        <div class="weekly-hero-main">
          <div class="weekly-hero-copy">
            <span class="weekly-hero-eyebrow">本周记录率</span>
            <div class="weekly-hero-value-row">
              <strong>{{ report.execution.record_rate == null ? '—' : report.execution.record_rate + '%' }}</strong>
              <span
                v-if="report.record_rate_change != null"
                class="weekly-delta-chip"
                :class="{ 'is-up': report.record_rate_change > 0, 'is-down': report.record_rate_change < 0 }"
              >
                较上周 {{ report.record_rate_change > 0 ? '+' : '' }}{{ report.record_rate_change }}%
              </span>
              <span v-else-if="report.execution.goal_assessed > 0 && report.execution.goal_rate != null" class="weekly-delta-chip is-up">
                达标率 {{ report.execution.goal_rate }}%
              </span>
            </div>
            <p v-if="report.totals.total" class="weekly-hero-sub">
              到期 {{ report.totals.total }} 次，已记录 {{ report.execution.recorded }} 次
              <template v-if="report.execution.goal_assessed > 0">
                · 达标 {{ report.execution.goal_met }}/{{ report.execution.goal_assessed }}
              </template>
            </p>
            <p v-else class="weekly-hero-sub">
              {{ report.totals.scheduled ? `该周尚未开始，已安排 ${report.totals.scheduled} 次任务` : '该周暂无到期任务' }}
            </p>
          </div>
          <div class="weekly-ring" aria-hidden="true">
            <svg viewBox="0 0 64 64">
              <circle cx="32" cy="32" r="26" class="weekly-ring-track" />
              <circle
                cx="32"
                cy="32"
                r="26"
                class="weekly-ring-fill"
                :class="{ 'is-complete': (report.execution.record_rate ?? 0) >= 100 }"
                :stroke-dasharray="ringCircumference"
                :stroke-dashoffset="ringOffset"
              />
            </svg>
            <span>{{ report.execution.recorded }}/{{ report.totals.total }}</span>
          </div>
        </div>

        <div class="weekly-stat-strip">
          <button type="button" class="weekly-stat-cell is-done" :class="{ 'is-active': planFilter === 'complete' }" @click="planFilter = planFilter === 'complete' ? 'all' : 'complete'">
            <b>{{ report.totals.done }}</b>
            <span>已完成</span>
          </button>
          <button type="button" class="weekly-stat-cell is-blank" :disabled="!report.totals.blank" @click="focusFirstBlankDay">
            <b>{{ report.totals.blank }}</b>
            <span>{{ report.totals.blank ? '待补录 ›' : '待补录' }}</span>
          </button>
          <button type="button" class="weekly-stat-cell" :class="{ 'is-active': planFilter === 'incomplete' }" @click="planFilter = planFilter === 'incomplete' ? 'all' : 'incomplete'">
            <b>{{ report.execution.partial + report.execution.skipped }}</b>
            <span>部分/跳过</span>
          </button>
          <button type="button" class="weekly-stat-cell" :class="{ 'is-miss': report.explicit_missed > 0, 'is-active': planFilter === 'incomplete' && report.explicit_missed > 0 }" @click="planFilter = planFilter === 'incomplete' ? 'all' : 'incomplete'">
            <b>{{ report.explicit_missed }}</b>
            <span>未完成</span>
          </button>
        </div>

        <div v-if="report.totals.total" class="weekly-status-note" :class="report.totals.blank ? 'is-warn' : 'is-ok'">
          <span>
            {{ report.totals.blank ? `本周还有 ${report.totals.blank} 次到期任务待补录。` : '本周所有到期任务都已完成记录。' }}
          </span>
          <button v-if="report.totals.blank && canWrite" type="button" class="weekly-inline-action" @click="focusFirstBlankDay">立即补录 →</button>
        </div>
      </section>

      <!-- 7-Day Visual Bar Chart (Interactive: click any day to inspect & backfill) -->
      <section v-if="report.totals.scheduled" ref="trendCardRef" class="card weekly-trend-card" aria-label="每日打卡趋势">
        <div class="weekly-section-head">
          <h3>每日打卡趋势</h3>
          <small class="muted">点击任意一天查看或补录</small>
        </div>
        <div class="weekly-bars">
          <button
            v-for="entry in report.daily"
            :key="entry.day"
            type="button"
            class="weekly-bar-col"
            :class="{
              'is-today': entry.day === todayIso,
              'is-selected': selectedDay === entry.day,
              'is-future': !entry.total,
              'has-blank': entry.total > 0 && entry.recorded < entry.total,
            }"
            :aria-pressed="selectedDay === entry.day"
            :aria-label="entry.day + ' ' + entry.recorded + '/' + entry.total"
            @click="toggleDay(entry.day)"
          >
            <span class="weekly-bar-ratio">{{ entry.total ? `${entry.recorded}/${entry.total}` : '—' }}</span>
            <div class="weekly-bar-track">
              <div
                v-if="entry.total && entry.recorded > 0"
                class="weekly-bar-fill"
                :class="{ 'is-full': entry.recorded >= entry.total }"
                :style="{ height: dayBarPercent(entry) + '%' }"
              />
            </div>
            <strong class="weekly-bar-wk">{{ weekdayLabel(entry.day) }}</strong>
            <small class="weekly-bar-day">{{ shortDate(entry.day) }}</small>
          </button>
        </div>

        <!-- Inline Day Detail & 1-Tap Backfill Drawer -->
        <div v-if="selectedDay" class="weekly-day-drawer">
          <div class="weekly-day-drawer-head">
            <strong>{{ shortDate(selectedDay) }}（周{{ weekdayLabel(selectedDay) }}）执行明细</strong>
            <button type="button" class="text-link" @click="selectedDay = null">收起</button>
          </div>
          <ul v-if="selectedDayItems.length" class="weekly-day-task-list">
            <li v-for="{ plan, log } in selectedDayItems" :key="plan.id">
              <div class="weekly-day-task-info">
                <b>{{ plan.title }}</b>
                <small>{{ plan.kind }}{{ log?.note ? ' · ' + log.note : '' }}</small>
              </div>
              <span v-if="log" class="weekly-log-badge" :class="stateTone(log.state)">{{ stateLabel(log.state) }}</span>
              <button
                v-else-if="selectedDay <= todayIso && canWrite"
                type="button"
                class="weekly-backfill-btn"
                :disabled="busy || !!backfillingKey"
                @click="quickBackfill(plan, selectedDay!)"
              >
                <Check :size="13" aria-hidden="true" />
                {{ backfillingKey === `${plan.id}:${selectedDay}` ? '补录中…' : (canQuickBackfill(plan) ? '补录完成' : '去填写') }}
              </button>
              <span v-else class="weekly-log-badge is-skip">{{ selectedDay > todayIso ? '待执行' : '未记录' }}</span>
            </li>
          </ul>
          <p v-else class="muted">这一天没有安排计划。</p>
        </div>
      </section>

      <!-- Per-Plan Progress Cards -->
      <section class="weekly-section-stack" aria-label="各项计划完成情况">
        <div class="weekly-section-head">
          <h3>各项计划完成度</h3>
          <div v-if="report.plans.length > 1" class="weekly-filter-pills" role="tablist" aria-label="筛选计划">
            <button type="button" :class="{ active: planFilter === 'all' }" @click="planFilter = 'all'">全部</button>
            <button type="button" :class="{ active: planFilter === 'incomplete' }" @click="planFilter = 'incomplete'">未满勤</button>
            <button type="button" :class="{ active: planFilter === 'complete' }" @click="planFilter = 'complete'">已满勤</button>
          </div>
        </div>
        <p v-if="!report.plans.length" class="card weekly-empty muted">这一周没有安排计划。</p>
        <p v-else-if="!filteredPlans.length" class="card weekly-empty muted">当前筛选条件下暂无计划。</p>
        <article v-for="plan in filteredPlans" :key="plan.id" class="card weekly-plan-card">
          <button
            type="button"
            class="weekly-plan-btn"
            :aria-expanded="selectedPlan === plan.id"
            @click="selectedPlan = selectedPlan === plan.id ? null : plan.id"
          >
            <div class="weekly-plan-top">
              <div class="weekly-plan-title-wrap">
                <b>{{ plan.title }}</b>
                <span class="weekly-kind-chip">{{ plan.kind }}</span>
              </div>
              <span class="weekly-plan-count">
                {{ plan.done }}/{{ plan.total }} 次
                <ChevronDown :size="15" class="weekly-chevron" :class="{ 'is-open': selectedPlan === plan.id }" />
              </span>
            </div>
            <div class="weekly-plan-bar">
              <div
                class="weekly-plan-bar-fill"
                :class="{ 'is-full': plan.total > 0 && plan.done >= plan.total }"
                :style="{ width: planPercent(plan) + '%' }"
              />
            </div>
          </button>

          <div v-if="selectedPlan === plan.id" class="weekly-plan-logs">
            <small class="muted">计划周期 {{ plan.start }} 至 {{ plan.end }}</small>
            <ul v-if="plan.logs.length" class="weekly-log-list">
              <li v-for="log in plan.logs" :key="log.id">
                <span>{{ log.day }}</span>
                <span class="weekly-log-badge" :class="stateTone(log.state)">{{ stateLabel(log.state) }}</span>
              </li>
            </ul>
            <p v-else class="muted">截至统计日期，暂无打卡记录。</p>
          </div>
        </article>
      </section>

      <!-- Result Reviews Alert (if any) -->
      <section v-if="canRead && report.care_context?.result_reviews?.length" class="card weekly-alert-card">
        <h3>需要核对的复查结果</h3>
        <article v-for="result in report.care_context.result_reviews" :key="result.id" class="weekly-alert-item">
          <p><b>{{ result.purpose }} · {{ result.label }}</b> {{ result.date }} · {{ result.value }} {{ result.unit }}，{{ result.direction === 'above' ? '高于参考上限 ' + result.reference_high : '低于参考下限 ' + result.reference_low }}。</p>
          <p v-if="result.goal_ids.length || result.monitoring_plan_ids.length" class="muted">可一并核对已登记的同指标目标和测量计划。</p>
          <p>{{ result.next_step }}</p>
          <p v-if="!report.ai?.stale && report.ai?.followup_focus?.id === result.id && report.ai.followup_focus.text !== result.next_step">小康建议 · {{ report.ai.followup_focus.text }}</p>
        </article>
      </section>

      <!-- Clean Accordion Cards -->
      <details v-if="report.categories.length" class="card weekly-accordion">
        <summary>
          <span>按任务类别查看</span>
          <ChevronDown :size="16" class="weekly-chevron" />
        </summary>
        <ul class="weekly-cat-list">
          <li v-for="row in report.categories" :key="row.kind">
            <span class="weekly-kind-chip">{{ row.kind }}</span>
            <span class="weekly-cat-stat">完成 <b>{{ row.done }}/{{ row.total }}</b> · 未填 {{ row.blank }}<template v-if="row.partial"> · 部分 {{ row.partial }}</template><template v-if="row.skipped"> · 跳过 {{ row.skipped }}</template><template v-if="row.missed"> · 未完成 {{ row.missed }}</template></span>
          </li>
        </ul>
      </details>

      <details v-if="report.reasons.length" class="card weekly-accordion">
        <summary>
          <span>本周备注与原因（{{ report.reasons.length }}）</span>
          <ChevronDown :size="16" class="weekly-chevron" />
        </summary>
        <ul class="weekly-reason-list">
          <li v-for="row in report.reasons" :key="row.plan_id + row.day">
            <div class="weekly-reason-head">
              <b>{{ row.title }}</b>
              <small>{{ shortDate(row.day) }} · {{ stateLabel(row.state) }}</small>
            </div>
            <p>{{ row.note || '未填写备注' }}</p>
          </li>
        </ul>
      </details>

      <details v-if="canRead && report.care_context" class="card weekly-accordion">
        <summary>
          <span>指标趋势、目标与复查进度</span>
          <ChevronDown :size="16" class="weekly-chevron" />
        </summary>
        <div class="weekly-accordion-body">
          <ul v-if="report.care_context.trend.length" class="weekly-info-list">
            <li v-for="row in report.care_context.trend" :key="row.latest.id">
              <b>{{ row.latest.label || row.latest.code }}</b> {{ row.latest.value }} {{ row.latest.unit }}
              <small>{{ row.latest.measured_at.slice(0, 10) }} · {{ row.latest.condition }}<template v-if="row.comparison"> · 对比 {{ row.comparison.from.measured_at.slice(0, 10) }}（{{ row.comparison.from.value }} {{ row.latest.unit }}）</template></small>
            </li>
          </ul>
          <p v-else class="muted">本周暂无新增指标记录。</p>
          <p v-if="report.care_context.goals.length" class="muted">当前健康目标 {{ report.care_context.goals.length }} 项，可在健康总览查看详情。</p>
          <ul v-if="report.care_context.followups.length" class="weekly-info-list">
            <li v-for="row in report.care_context.followups" :key="row.id">
              <b>{{ row.title }}</b>
              <small>{{ row.due_date }} · {{ { proposed: '待确认', pending: '待执行', postponed: '已延期', done: '已完成', cancelled: '已取消' }[row.state] || row.state }}<template v-if="row.result_date"> · 结果 {{ row.result_date }}</template><template v-if="row.result_stale"> · 待核对</template></small>
            </li>
          </ul>
        </div>
      </details>

      <details v-if="report.plans.length && report.totals.total" class="card weekly-accordion">
        <summary>
          <span class="weekly-ai-title"><Sparkles :size="15" aria-hidden="true" /> 小康执行建议</span>
          <ChevronDown :size="16" class="weekly-chevron" />
        </summary>
        <div class="weekly-accordion-body">
          <p v-if="report.ai?.stale" class="muted">执行记录或健康资料已更新，请重新整理建议。</p>
          <div v-if="report.ai && !report.ai.stale" class="weekly-suggestions">
            <p v-for="suggestion in report.ai.suggestions" :key="suggestion.plan_id">
              <b>{{ report.plans.find(plan => plan.id === suggestion.plan_id)?.title }}</b>
              <span>{{ suggestion.text }}</span>
              <small v-if="suggestion.basis">完成 {{ suggestion.basis.done }}/{{ suggestion.basis.total }} · 未填 {{ suggestion.basis.blank }}</small>
            </p>
          </div>
          <template v-if="model?.configured">
            <label v-if="canRead" class="weekly-switch-row">
              <span>同时参考本周指标趋势与复查进度</span>
              <input v-model="useIndicators" type="checkbox" class="weekly-ios-toggle" :disabled="busy">
            </label>
            <button type="button" class="primary weekly-ai-btn" :disabled="busy" @click="organize">
              <Sparkles :size="15" aria-hidden="true" />
              {{ busy ? '小康正在分析…' : (report.ai && !report.ai.stale ? '重新分析本周表现' : '同意并让小康分析本周表现') }}
            </button>
            <small class="muted">点击即同意仅发送本周计划统计与执行备注给小康 AI，自动隐去个人身份信息。</small>
          </template>
          <p v-else class="muted">模型服务尚未配置，可查看上方执行回顾。</p>
        </div>
      </details>

      <!-- Next Week Draft / CTA -->
      <div v-if="canWrite" class="weekly-draft-wrap">
        <section v-if="draft" class="card weekly-draft-card">
          <h3>{{ draft.week }} 起的下周计划</h3>
          <p v-if="draft.requires_read" class="muted">查阅此草稿需要当前成员的健康资料授权。</p>
          <template v-else-if="draft.state === 'confirmed'">
            <p class="weekly-status-note is-ok">已确认 {{ draft.confirmed_plan_ids.length }} 项计划，可在计划列表中打卡。</p>
          </template>
          <template v-else-if="draft.state === 'rejected'">
            <p class="muted">已拒绝草稿。</p>
            <button type="button" class="secondary" :disabled="busy" @click="makeDraft">根据最新回顾重新生成</button>
          </template>
          <form v-else class="weekly-draft-form" @submit.prevent="confirmDraft">
            <p class="muted">可调整下周的频率、时间和目标，确认后生效。</p>
            <p v-if="draft.stale" class="message error">本周记录已更新，请重新生成草稿后再确认。</p>
            <fieldset v-for="(item, index) in draft.items" :key="item.source_plan_id" :disabled="busy">
              <legend>{{ item.title || '调整项' }}</legend>
              <p v-if="item.suggestion" class="muted">小康建议 · {{ item.suggestion.text }}</p>
              <label>计划名称<input v-model="item.title" required maxlength="100"></label>
              <div class="weekly-fields">
                <label>分类<WheelPickerField v-model="item.kind" mode="options" :options="item.adjust_existing ? ['运动', '饮食', '作息'] : planKinds.filter(kind => kind !== '用药')" title="选择计划分类" :disabled="busy" /></label>
                <label>开始日期<WheelPickerField v-model="item.start" mode="date" title="选择开始日期" :min="draft.week" :max="item.end" :disabled="busy" /></label>
                <label>结束日期<WheelPickerField v-model="item.end" mode="date" title="选择结束日期" :min="item.start" :disabled="busy" /></label>
              </div>
              <PlanScheduleFields v-model:weekdays="item.weekdays" v-model:reminder="item.reminder_time" :disabled="busy" />
              <small v-if="canRead && item.reminder_preference && item.kind === item.preference_kind && item.reminder_time === item.reminder_preference.time" class="muted">提醒时间参考了已确认的偏好（{{ item.reminder_preference.time }}）</small>
              <p v-if="item.adjust_existing" class="muted">仅调整下周安排，历史记录与后续排期均保留。</p>
              <label v-if="item.adjust_existing">调整原因<textarea v-model="item.adjustment_reason" class="weekly-adjustment-reason" maxlength="250" rows="2"></textarea></label>
              <label v-if="['number','count'].includes(item.input_mode || '')">
                {{ ['分钟', '小时'].includes(item.target_unit || '') ? '达标时长' : `目标下限（${item.target_unit || '次数'}）` }}
                <WheelPickerField
                  v-model:amount="item.target_amount"
                  :mode="['分钟', '小时'].includes(item.target_unit || '') ? 'duration' : 'quantity'"
                  :fixed-unit="item.target_unit || (item.input_mode === 'count' ? '次' : '')"
                  :integer-only="item.input_mode === 'count'"
                  :title="['分钟', '小时'].includes(item.target_unit || '') ? '选择达标时长' : '选择目标下限'"
                  placeholder="点击滚轮选择"
                  :disabled="busy"
                />
              </label>
              <label>执行说明<textarea v-model="item.note" maxlength="500" rows="2"></textarea></label>
              <button v-if="draft.items.length > 1" type="button" class="text-link" @click="draft.items.splice(index, 1)">移除此项</button>
            </fieldset>
            <div class="weekly-draft-actions">
              <button class="primary" :disabled="busy || draft.stale || !draft.items.length">{{ busy ? '正在处理…' : '确认并启用下周计划' }}</button>
              <div class="weekly-draft-links">
                <button type="button" class="text-link" :disabled="busy" @click="makeDraft">重新生成</button>
                <button type="button" class="text-link" :disabled="busy" @click="rejectDraft">放弃草稿</button>
              </div>
            </div>
          </form>
        </section>
        <button v-else type="button" class="primary weekly-cta" :disabled="busy || !report.plans.length" @click="makeDraft">
          根据本周表现调整下周计划
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.weekly-root {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.weekly-root h2,
.weekly-root h3,
.weekly-root p {
  margin: 0;
}
.weekly-top-card {
  display: grid;
  gap: 12px;
}
.weekly-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}
.weekly-heading h2 {
  font-size: 17px;
  font-weight: 700;
}
.weekly-heading p {
  margin-top: 3px;
  font-size: 12px;
}
.weekly-streak-pill {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  background: #fff7ed;
  border: 1px solid #fed7aa;
  color: #c2410c;
  font-size: 12px;
  font-weight: 600;
}
.weekly-picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px;
  border-radius: 12px;
  background: var(--bg-subtle, #f1f4f9);
}
.weekly-nav-btn {
  width: 34px;
  height: 34px;
  min-width: 34px;
  min-height: 34px;
  padding: 0;
  border: 0;
  border-radius: 9px;
  background: #ffffff;
  color: var(--text-primary, #141824);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}
.weekly-range-center {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.weekly-range-label {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary, #141824);
  font-variant-numeric: tabular-nums;
}
.weekly-today-pill {
  min-height: 24px !important;
  padding: 2px 8px;
  border-radius: 999px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: var(--accent, #2563eb);
  font-size: 11px;
  font-weight: 600;
}
.weekly-loading,
.weekly-empty {
  text-align: center;
  padding: 20px 14px;
}

/* Hero Card */
.weekly-hero {
  display: grid;
  gap: 12px;
  background: linear-gradient(150deg, #ffffff 48%, #eef4ff 100%);
  border: 1px solid #dde8fc;
}
.weekly-hero-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.weekly-hero-copy {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.weekly-hero-eyebrow {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-muted, #7b8496);
}
.weekly-hero-value-row {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
}
.weekly-hero-value-row strong {
  font-size: 30px;
  line-height: 1.1;
  font-weight: 750;
  color: var(--accent, #2563eb);
  font-variant-numeric: tabular-nums;
}
.weekly-delta-chip {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: #f1f5f9;
  color: #475569;
}
.weekly-delta-chip.is-up {
  background: #dcfce7;
  color: #15803d;
}
.weekly-delta-chip.is-down {
  background: #fee2e2;
  color: #b91c1c;
}
.weekly-hero-sub {
  font-size: 12.5px;
  color: var(--text-secondary, #4e5969);
}
.weekly-ring {
  position: relative;
  width: 64px;
  height: 64px;
  flex: none;
  display: grid;
  place-items: center;
}
.weekly-ring svg {
  width: 64px;
  height: 64px;
  transform: rotate(-90deg);
}
.weekly-ring-track {
  fill: none;
  stroke: #e2e8f0;
  stroke-width: 6;
}
.weekly-ring-fill {
  fill: none;
  stroke: var(--accent, #2563eb);
  stroke-width: 6;
  stroke-linecap: round;
  transition: stroke-dashoffset 0.35s ease;
}
.weekly-ring-fill.is-complete {
  stroke: #10b981;
}
.weekly-ring span {
  position: absolute;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-primary, #141824);
  font-variant-numeric: tabular-nums;
}
.weekly-stat-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}
.weekly-stat-cell {
  display: grid;
  gap: 2px;
  justify-items: center;
  text-align: center;
  min-height: 0 !important;
  padding: 8px 4px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.88);
  border: 1px solid #e7edf6;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, transform 0.1s ease;
}
.weekly-stat-cell:active:not(:disabled) {
  transform: scale(0.96);
}
.weekly-stat-cell.is-active {
  border-color: var(--accent, #2563eb);
  background: #eff6ff;
}
.weekly-stat-cell b {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary, #141824);
  font-variant-numeric: tabular-nums;
}
.weekly-stat-cell span {
  font-size: 11px;
  color: var(--text-muted, #7b8496);
}
.weekly-stat-cell.is-done b {
  color: #059669;
}
.weekly-stat-cell.is-blank b {
  color: #d97706;
}
.weekly-stat-cell.is-miss b {
  color: #dc2626;
}
.weekly-status-note {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 11px;
  border-radius: 10px;
  font-size: 12.5px;
  line-height: 1.5;
}
.weekly-inline-action {
  flex: none;
  min-height: 26px !important;
  padding: 2px 8px;
  border: 0;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.85);
  color: #b45309;
  font-size: 11.5px;
  font-weight: 650;
  white-space: nowrap;
}
.weekly-status-note.is-warn {
  background: #fffbeb;
  color: #92400e;
  border: 1px solid #fde68a;
}
.weekly-status-note.is-ok {
  background: #ecfdf5;
  color: #065f46;
  border: 1px solid #a7f3d0;
}

/* 7-Day Vertical Bar Chart */
.weekly-trend-card {
  display: grid;
  gap: 12px;
}
.weekly-section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.weekly-section-head h3 {
  font-size: 14.5px;
  font-weight: 650;
}
.weekly-bars {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  align-items: end;
}
.weekly-bar-col {
  display: grid;
  justify-items: center;
  gap: 4px;
  min-height: 0 !important;
  padding: 6px 2px;
  border: 1.5px solid transparent;
  border-radius: 11px;
  background: transparent;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}
.weekly-bar-col:hover {
  background: #f5f8ff;
  filter: none;
}
.weekly-bar-col.is-today {
  background: #eff6ff;
}
.weekly-bar-col.is-selected {
  border-color: var(--accent, #2563eb);
  background: #eff6ff;
}
.weekly-bar-col.has-blank .weekly-bar-ratio {
  color: #d97706;
  font-weight: 600;
}
.weekly-bar-ratio {
  font-size: 10.5px;
  color: var(--text-muted, #7b8496);
  font-variant-numeric: tabular-nums;
}
.weekly-bar-track {
  width: 12px;
  height: 52px;
  border-radius: 999px;
  background: #edf1f7;
  display: flex;
  align-items: flex-end;
  overflow: hidden;
}
.weekly-bar-fill {
  width: 100%;
  border-radius: 999px;
  background: var(--accent, #2563eb);
  transition: height 0.3s ease;
}
.weekly-bar-fill.is-full {
  background: #10b981;
}
.weekly-bar-wk {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary, #141824);
}
.weekly-bar-col.is-today .weekly-bar-wk {
  color: var(--accent, #2563eb);
}
.weekly-bar-col.is-future .weekly-bar-wk {
  color: var(--text-muted, #7b8496);
  font-weight: 500;
}
.weekly-bar-day {
  font-size: 10px;
  color: var(--text-muted, #7b8496);
  font-variant-numeric: tabular-nums;
}

/* Interactive Day Detail & Backfill Drawer */
.weekly-day-drawer {
  display: grid;
  gap: 9px;
  padding: 11px 12px;
  border-radius: 12px;
  background: #f8fafd;
  border: 1px solid #e2eaf6;
}
.weekly-day-drawer-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.weekly-day-drawer-head strong {
  font-size: 13px;
  font-weight: 650;
  color: var(--text-primary, #141824);
}
.weekly-day-drawer-head .text-link {
  min-height: 0 !important;
  font-size: 12px;
}
.weekly-day-task-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 7px;
}
.weekly-day-task-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid #e8eef7;
}
.weekly-day-task-info {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.weekly-day-task-info b {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary, #141824);
  overflow-wrap: anywhere;
}
.weekly-day-task-info small {
  font-size: 11.5px;
  color: var(--text-muted, #7b8496);
}
.weekly-backfill-btn {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 30px !important;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  color: var(--accent, #2563eb);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.weekly-backfill-btn:hover:not(:disabled) {
  background: var(--accent, #2563eb);
  border-color: var(--accent, #2563eb);
  color: #ffffff;
  filter: none;
}

/* Plan Filter Pills */
.weekly-filter-pills {
  display: inline-flex;
  gap: 4px;
  padding: 2px;
  border-radius: 9px;
  background: var(--bg-subtle, #f1f4f9);
}
.weekly-filter-pills button {
  min-height: 26px !important;
  padding: 2px 9px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-muted, #7b8496);
  font-size: 11.5px;
  font-weight: 550;
}
.weekly-filter-pills button.active {
  background: #ffffff;
  color: var(--accent, #2563eb);
  font-weight: 650;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

/* Sleek iOS Switch inside AI Advice */
.weekly-switch-row {
  display: flex !important;
  flex-direction: row !important;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #f8fafd;
  border: 1px solid #e6ecf5;
  font-size: 12.5px;
  color: var(--text-primary, #141824);
  cursor: pointer;
}
.weekly-ios-toggle {
  appearance: none;
  -webkit-appearance: none;
  position: relative;
  width: 40px !important;
  min-width: 40px !important;
  height: 22px;
  min-height: 22px !important;
  border-radius: 22px;
  border: 0 !important;
  background: #cbd5e1;
  cursor: pointer;
  flex: none;
  margin: 0;
  padding: 0;
  transition: background-color 0.18s ease;
}
.weekly-ios-toggle::after {
  content: '';
  position: absolute;
  top: 2px;
  left: 2px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #ffffff;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.22);
  transition: transform 0.18s ease;
}
.weekly-ios-toggle:checked {
  background: var(--accent, #2563eb);
}
.weekly-ios-toggle:checked::after {
  transform: translateX(18px);
}
.weekly-ai-btn {
  width: 100%;
}

/* Per-Plan Cards */
.weekly-section-stack {
  display: grid;
  gap: 8px;
}
.weekly-plan-card {
  display: grid;
  gap: 0;
  padding: 0 !important;
  overflow: hidden;
}
.weekly-plan-btn {
  width: 100%;
  display: grid;
  gap: 9px;
  padding: 13px 14px;
  border: 0;
  border-radius: 0;
  background: transparent;
  text-align: left;
  color: inherit;
}
.weekly-plan-btn:hover {
  background: #fafcff;
  filter: none;
}
.weekly-plan-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.weekly-plan-title-wrap {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}
.weekly-plan-title-wrap b {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary, #141824);
  overflow-wrap: anywhere;
}
.weekly-kind-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #475569;
  font-size: 11px;
  font-weight: 550;
  white-space: nowrap;
}
.weekly-plan-count {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-secondary, #4e5969);
  font-variant-numeric: tabular-nums;
}
.weekly-plan-bar {
  width: 100%;
  height: 5px;
  border-radius: 999px;
  background: #edf1f7;
  overflow: hidden;
}
.weekly-plan-bar-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--accent, #2563eb);
  transition: width 0.25s ease;
}
.weekly-plan-bar-fill.is-full {
  background: #10b981;
}
.weekly-plan-logs {
  display: grid;
  gap: 8px;
  padding: 10px 14px 13px;
  border-top: 1px solid #eef1f6;
  background: #f8fafd;
}
.weekly-log-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 6px;
}
.weekly-log-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12.5px;
  color: var(--text-secondary, #4e5969);
  font-variant-numeric: tabular-nums;
}
.weekly-log-badge {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}
.weekly-log-badge.is-done {
  background: #dcfce7;
  color: #15803d;
}
.weekly-log-badge.is-partial {
  background: #fef3c7;
  color: #b45309;
}
.weekly-log-badge.is-skip {
  background: #f1f5f9;
  color: #475569;
}
.weekly-log-badge.is-miss {
  background: #fee2e2;
  color: #b91c1c;
}

/* Clean Accordion Cards */
.weekly-accordion {
  padding: 0 !important;
  overflow: hidden;
}
.weekly-accordion > summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 13px 14px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary, #141824);
  cursor: pointer;
}
.weekly-accordion > summary::-webkit-details-marker {
  display: none;
}
.weekly-chevron {
  color: var(--text-muted, #7b8496);
  transition: transform 0.18s ease;
}
.weekly-accordion[open] > summary .weekly-chevron,
.weekly-chevron.is-open {
  transform: rotate(180deg);
}
.weekly-ai-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--accent, #2563eb);
}
.weekly-cat-list,
.weekly-reason-list,
.weekly-info-list {
  list-style: none;
  margin: 0;
  padding: 0 14px 13px;
  display: grid;
  gap: 8px;
  border-top: 1px solid #eef1f6;
}
.weekly-cat-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 8px;
  font-size: 12.5px;
  color: var(--text-secondary, #4e5969);
}
.weekly-cat-stat b {
  color: var(--text-primary, #141824);
}
.weekly-reason-list li,
.weekly-info-list li {
  display: grid;
  gap: 3px;
  padding-top: 8px;
  font-size: 12.5px;
  color: var(--text-secondary, #4e5969);
}
.weekly-reason-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.weekly-reason-head b {
  color: var(--text-primary, #141824);
  font-size: 13px;
}
.weekly-reason-head small,
.weekly-info-list small {
  color: var(--text-muted, #7b8496);
  font-size: 11.5px;
}
.weekly-accordion-body {
  display: grid;
  gap: 10px;
  padding: 12px 14px 14px;
  border-top: 1px solid #eef1f6;
  font-size: 13px;
}
.weekly-accordion-body .weekly-info-list {
  padding: 0;
  border-top: 0;
}
.weekly-alert-card {
  display: grid;
  gap: 10px;
  background: #fffbeb;
  border: 1px solid #fde68a;
}
.weekly-alert-item {
  display: grid;
  gap: 4px;
  font-size: 13px;
}
.weekly-suggestions {
  display: grid;
  gap: 8px;
}
.weekly-suggestions p {
  display: grid;
  gap: 3px;
  padding: 10px 12px;
  background: #f8fafd;
  border: 1px solid #e6ecf5;
  border-radius: 10px;
  font-size: 12.5px;
  line-height: 1.55;
}
.weekly-suggestions small {
  color: var(--text-muted, #7b8496);
  font-size: 11.5px;
}
.weekly-consent {
  display: flex !important;
  flex-direction: row !important;
  align-items: flex-start;
  gap: 8px;
  font-size: 12.5px;
  color: var(--text-secondary, #4e5969);
}
.weekly-consent input {
  width: 16px !important;
  height: 16px;
  margin-top: 2px;
  flex: none;
}

/* Next-week draft & CTA */
.weekly-draft-wrap {
  display: grid;
}
.weekly-cta {
  width: 100%;
}
.weekly-draft-card {
  display: grid;
  gap: 12px;
}
.weekly-draft-form {
  display: grid;
  gap: 12px;
}
.weekly-draft-form fieldset {
  min-width: 0;
  border: 1px solid #dfe6f2;
  border-radius: 12px;
  padding: 12px;
  display: grid;
  gap: 10px;
}
.weekly-draft-form legend {
  font-size: 12px;
  font-weight: 600;
  padding: 0 6px;
  color: var(--text-secondary, #4e5969);
}
.weekly-fields {
  display: grid;
  grid-template-columns: 1fr;
  gap: 10px;
}
.weekly-fields input,
.weekly-fields select {
  width: 100%;
  min-width: 0;
}
.weekly-draft-actions {
  display: grid;
  gap: 8px;
}
.weekly-draft-links {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 18px;
}
</style>
