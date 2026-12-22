<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { BarChart3, CalendarCheck, CalendarDays, Check, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, MoreHorizontal, Pause, Pencil, Play, Plus, Sparkles, Clock3 } from 'lucide-vue-next'
import { frequencyLabel, planKinds, planModeLabels, plannedOn, type Plan, type PlanMode, type PlanLog } from '../health-overview'
import type { MedicalReport } from './MedicalFolder.vue'
import { addDaysIso, buildReportActionPack, type AbnormalSignal } from '../plan-recommendations'
import PlanSheet from './PlanSheet.vue'
import PlanWeekly from './PlanWeekly.vue'
import PlanWizard from './PlanWizard.vue'
import PlanScheduleFields from './PlanScheduleFields.vue'
import LifestyleAdvice from './LifestyleAdvice.vue'
import WheelPickerField from './WheelPickerField.vue'

const props = defineProps<{
  memberId: number; memberName?: string; today: string; plans: Plan[]; reports?: MedicalReport[]
  canRead: boolean; canWrite: boolean; canSupervise: boolean
  request: (path: string, options?: RequestInit) => Promise<any>; refresh: () => Promise<void>; refreshKey: number
  initialWeek?: string
  initialReportId?: number | null
  chatSeed?: { text: string; localOnly: boolean; messageId: number }
  reviewCardId?: number
}>()
const emit = defineEmits<{ reports: []; report: [id: number]; openFollowups: [] }>()
const tabs = ['今日', '日历', '我的计划'] as const
const tab = ref<typeof tabs[number]>('今日')
const panel = ref<'templates' | 'create' | 'edit' | 'weekly' | 'reports' | 'wizard' | 'report-pack' | null>(props.initialReportId || props.chatSeed ? 'wizard' : props.initialWeek ? 'weekly' : null)
const chooseSheetOpen = ref(false)
const allDoneToday = computed(() => tasks.value.length > 0 && recorded.value.length === tasks.value.length)
const todayProgressPercent = computed(() => tasks.value.length ? Math.round((recorded.value.length / tasks.value.length) * 100) : 0)
function openChooseSheet() {
  error.value = ''
  notice.value = ''
  chooseSheetOpen.value = true
}
function pickCreatePath(target: 'report-pack' | 'wizard' | 'templates' | 'create') {
  chooseSheetOpen.value = false
  void showPanel(target)
}
const canManage = computed(() => props.canWrite && props.canSupervise)
const mode = ref<'week' | 'month'>('week')
const selected = ref(props.today)
const day = computed(() => tab.value === '今日' ? props.today : selected.value)
const base = computed(() => '/members/' + props.memberId + '/plans')
const tasks = computed(() => props.plans.filter(plan => plannedOn(plan, day.value)))
const logFor = (plan: Plan, date = day.value) => date <= props.today ? plan.logs.find(log => log.day === date) : undefined
const recorded = computed(() => tasks.value.filter(plan => Boolean(logFor(plan))))
const taskGroups = computed(() => [
  { name: day.value > props.today ? '待执行' : '待记录', items: tasks.value.filter(plan => !logFor(plan)) },
  { name: '已记录', items: recorded.value },
].filter(group => group.items.length))
const modeFor = (plan: Plan) => plan.input_mode || 'completion'
const numberMode = (mode: PlanMode | '') => mode === 'number' || mode === 'count'
function resultLabel(log?: PlanLog) {
  if (log?.goal_met === true) return '已达标'
  if (log?.goal_met === false) return '未达标'
  return log?.state === '完成' ? '已记录' : log?.state || '已记录'
}
const rate = (value?: number | null) => value == null ? '暂无数据' : value + '%'
const clock = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const timeNow = ref(clock.format(new Date()))
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => { timer = setInterval(() => { timeNow.value = clock.format(new Date()) }, 30000) })
onUnmounted(() => clearInterval(timer))
type StarterTemplate = {
  key: string
  category: '运动' | '饮食' | '作息' | '监测'
  title: string
  kind: '饮食' | '运动' | '血压记录' | '作息'
  input_mode: PlanMode
  target_amount: number | null
  target_unit: string | null
  summary: string
  note: string
  tag: string
}
const templates: StarterTemplate[] = [
  {
    key: 'walk-20',
    category: '运动',
    title: '晚饭后散步 20 分钟',
    kind: '运动',
    input_mode: 'number',
    target_amount: 20,
    target_unit: '分钟',
    summary: '饭后半小时轻松慢走，助消化也更稳血糖',
    note: '晚饭后半小时轻松散步，不追求速度，感觉舒适即可。',
    tag: '最受欢迎',
  },
  {
    key: 'veg-daily',
    category: '饮食',
    title: '每天吃够一份深色蔬菜',
    kind: '饮食',
    input_mode: 'yes_no',
    target_amount: null,
    target_unit: null,
    summary: '午晚两餐至少搭配一份绿叶菜或深色蔬菜',
    note: '午晚两餐尽量搭配绿叶菜、西兰花或番茄等深色蔬菜，少油快炒。',
    tag: '轻松入门',
  },
  {
    key: 'water-1500',
    category: '饮食',
    title: '每日饮水 1500 毫升',
    kind: '饮食',
    input_mode: 'number',
    target_amount: 1500,
    target_unit: '毫升',
    summary: '少量多次喝温水，少喝含糖饮料',
    note: '用白开水或淡茶替代含糖饮料，少量多次饮用。',
    tag: '日常基础',
  },
  {
    key: 'sleep-23',
    category: '作息',
    title: '23 点前放下手机准备入睡',
    kind: '作息',
    input_mode: 'yes_no',
    target_amount: null,
    target_unit: null,
    summary: '减少睡前刷屏，帮助建立稳定作息节律',
    note: '23 点前调暗灯光、减少看手机，逐步养成规律入睡习惯。',
    tag: '作息改善',
  },
  {
    key: 'sleep-duration',
    category: '作息',
    title: '记录每日睡眠时长',
    kind: '作息',
    input_mode: 'number',
    target_amount: 7,
    target_unit: '小时',
    summary: '随手记下昨晚睡了多久，观察精力变化',
    note: '记录昨晚大致睡眠时长，长期观察睡眠与白天状态的关系。',
    tag: '护肝养神',
  },
  {
    key: 'stretch-10',
    category: '运动',
    title: '久坐后拉伸放松 10 分钟',
    kind: '运动',
    input_mode: 'number',
    target_amount: 10,
    target_unit: '分钟',
    summary: '居家就能做的低冲击肩颈与下肢放松',
    note: '工作或看电视间隙起身做 10 分钟轻柔拉伸，缓解肩颈与下肢僵硬。',
    tag: '零门槛',
  },
  {
    key: 'meal-log',
    category: '饮食',
    title: '简单记录一餐搭配',
    kind: '饮食',
    input_mode: 'record',
    target_amount: null,
    target_unit: null,
    summary: '记一下主食、蔬菜和蛋白质，慢慢吃得更均衡',
    note: '每天选一餐简单记录主食、蔬菜和蛋白质来源。',
    tag: '饮食觉察',
  },
  {
    key: 'bp-check',
    category: '监测',
    title: '早晚静息测量血压',
    kind: '血压记录',
    input_mode: 'blood_pressure',
    target_amount: null,
    target_unit: null,
    summary: '静坐 5 分钟后测量，复诊时方便给医生参考',
    note: '静坐休息 5 分钟后使用上臂式血压计测量，记录收缩压与舒张压。',
    tag: '居家监测',
  },
]
const templateCategories = ['全部', '运动', '饮食', '作息', '监测'] as const
const templateCategory = ref<typeof templateCategories[number]>('全部')
const templateDays = ref<7 | 14 | 28>(7)
const applyingTemplateKey = ref('')
const appliedTemplateKeys = ref<Record<string, boolean>>({})
const lastAppliedTemplate = ref<string>('')
const filteredTemplates = computed(() =>
  templateCategory.value === '全部'
    ? templates
    : templates.filter(t => t.category === templateCategory.value),
)
function templateAlreadyInPlans(template: StarterTemplate) {
  return props.plans.some(p => p.title === template.title && ['active', 'upcoming'].includes(p.status || 'active'))
}
const groups = [
  { key: 'active', title: '进行中', states: ['active'] },
  { key: 'upcoming', title: '待开始', states: ['upcoming'] },
  { key: 'paused', title: '已暂停', states: ['paused'] },
  { key: 'ended', title: '已结束', states: ['ended'] },
  { key: 'archived', title: '已归档', states: ['archived'] },
]
const myPlanFilter = ref<string>('all')
const inputModeOptions = computed(() => [
  ...(editing.value && !editing.value.input_mode ? [{ label: '沿用原打卡方式', value: null as string | null }] : []),
  ...Object.entries(planModeLabels).map(([mode, name]) => ({ label: name, value: mode })),
])
function planStatusTone(status?: string) {
  const s = status || 'active'
  if (s === 'active') return 'is-active'
  if (s === 'upcoming') return 'is-upcoming'
  if (s === 'paused') return 'is-paused'
  return 'is-ended'
}
function planStatusLabel(status?: string) {
  const s = status || 'active'
  return groups.find(g => g.states.includes(s))?.title || '进行中'
}
function planProgressPercent(plan: Plan) {
  const total = plan.statistics?.scheduled ?? 0
  if (!total) return 0
  return Math.min(100, Math.round(((plan.statistics?.recorded ?? 0) / total) * 100))
}
const visibleMyPlanGroups = computed(() =>
  groups.filter(g => {
    if (myPlanFilter.value !== 'all' && g.key !== myPlanFilter.value) return false
    return props.plans.some(p => g.states.includes(p.status || 'active'))
  }),
)
const nonEmptyGroupTabs = computed(() =>
  groups
    .map(g => ({ key: g.key, title: g.title, count: props.plans.filter(p => g.states.includes(p.status || 'active')).length }))
    .filter(g => g.count > 0),
)
const label = (state?: string) => state === '完成' ? '已完成' : state || '未填写'
const statusOptions = ['完成', '部分完成', '未完成', '跳过']
const busy = ref(false)
const error = ref('')
const notice = ref('')
const recovery = ref<(() => void) | null>(null)
const region = ref<HTMLElement>()
const openLog = ref<number | null>(null)
watch(openLog, () => { error.value = ''; recovery.value = null })
const sheetMode = ref<'quick' | 'detail'>('detail')
const logDate = ref(props.today)
const activeTask = computed(() => props.plans.find(plan => plan.id === openLog.value))
const menuPlan = ref<Plan>()
const undo = ref<{ path: string; submitted_at: string; quick_key: string }>()
let undoTimer: ReturnType<typeof setTimeout>
onUnmounted(() => clearTimeout(undoTimer))
let createKey = ''
function newRequestKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('')
}
const logForm = ref({ systolic: null as number | null, diastolic: null as number | null, state: '完成', amount: null as number | null, unit: '', note: '', answer: null as boolean | null })
const notePresets = computed(() => {
  const plan = activeTask.value
  const state = logForm.value.state
  if (state === '部分完成' || state === '未完成' || state === '跳过') {
    return [
      '今天太忙/加班',
      '身体略感疲惫',
      '外出就餐/应酬',
      '天气原因不便出门',
      '身体不适暂缓',
      '时间不够只做了一半',
      '忘记了，明天补上',
      '出差/旅行中',
    ]
  }
  const kind = plan?.kind || ''
  if (kind === '运动') {
    return ['饭后散步/快走完成', '状态很好，轻松完成', '微微出汗，体感舒适', '室内拉伸/居家锻炼', '比平时多走了些']
  }
  if (kind === '饮食') {
    return ['清淡少油少盐', '多蔬菜，少精制主食', '未喝含糖饮料', '七分饱，未吃夜宵', '家里做饭，搭配均衡']
  }
  if (kind === '作息') {
    return ['23点前已入睡', '睡眠质量不错', '午休补觉 20 分钟', '睡前减少看手机']
  }
  if (['血压记录', '空腹血糖记录', '血脂记录', '体重记录'].includes(kind)) {
    return ['晨起静息/空腹测量', '服药前测量', '睡前静息测量', '身体无明显不适']
  }
  return ['按计划顺利完成', '感觉状态不错', '已按医生建议执行', '今天稍微调整了时间']
})
function isDurationPlan(kind?: string, unit?: string | null, inputMode?: PlanMode | null) {
  if (inputMode === 'count') return false
  if (unit && ['分钟', '小时'].includes(unit)) return true
  if (!unit && (kind === '运动' || kind === '作息')) return true
  return false
}
function unitOptionsForKind(kind?: string) {
  if (kind === '饮食') return ['毫升', '杯', '份', '克']
  if (kind === '体重记录') return ['公斤']
  if (kind === '用药') return ['次']
  return ['次', '毫升', '杯']
}
const history = ref<PlanLog[] | null>(null)
const emptyPlan = () => ({
  title: '', kind: '运动', start: props.today, end: add(props.today, 6), note: '',
  input_mode: 'number' as PlanMode | null, target_amount: null as number | null,
  target_unit: '分钟', weekdays: null as number | null, reminder_time: null as string | null,
})
const planForm = ref<ReturnType<typeof emptyPlan>>()
const editing = ref<Plan>()
const detail = ref<number>()
const healthBasis = ref<{ planId: number; goal: string; basis: string; report_ids?: number[]; evidence_stale?: boolean; adjustment?: { previous: { start: string; end: string; revision: number }, confirmed_at: string }; evidence: { id: number; name: string; date: string; value: number; unit: string }[] }>()
function showHealthBasis(plan: Plan) {
  void run(async () => {
    const basis = await props.request(base.value + '/' + plan.id + '/health-basis')
    healthBasis.value = { planId: plan.id, ...basis }
  })
}
const asDate = (value: string) => new Date(value + 'T12:00:00Z')
const iso = (date: Date) => date.toISOString().slice(0, 10)
function add(value: string, count: number) {
  const date = asDate(value)
  date.setUTCDate(date.getUTCDate() + count)
  return iso(date)
}
const monday = (value: string) => add(value, -((asDate(value).getUTCDay() + 6) % 7))
type Summary = { total: number; recorded: number; goal_met: number; goal_assessed: number; goal_rate: number | null; record_rate: number | null }
const summary = ref<{daily: (Summary & {day: string})[]; execution: Summary; streak: number}>()
let requestVersion = 0
const summaryError = ref('')
async function loadSummary() {
  const version = ++requestVersion
  const date = day.value
  summary.value = undefined
  summaryError.value = ''
  if (!props.canSupervise) return
  try {
    const data = await props.request('/members/' + props.memberId + '/plan-calendar?day=' + date)
    if (version === requestVersion) summary.value = data
  } catch (cause) {
    if (version === requestVersion) summaryError.value = (cause as Error).message
  }
}
watch([day, () => props.plans, () => props.canSupervise], loadSummary, {immediate: true})
onUnmounted(() => { requestVersion++ })
const todayStats = computed(() => summary.value?.daily.find(entry => entry.day === props.today))
const selectedWeek = computed(() => summary.value?.execution)
const streak = computed(() => summary.value?.streak)

type UpcomingFollowup = {
  id: number
  title: string
  due_date: string
  state: string
  conditions?: string
  note?: string
  source_report_id?: number | null
}
const followups = ref<UpcomingFollowup[]>([])
let careVersion = 0
async function loadFollowups() {
  const version = ++careVersion
  if (!props.canRead) {
    followups.value = []
    return
  }
  try {
    const data = await props.request('/members/' + props.memberId + '/care')
    if (version !== careVersion) return
    const rows = Array.isArray(data?.followups) ? (data.followups as UpcomingFollowup[]) : []
    followups.value = rows
      .filter(f => f && ['pending', 'postponed', 'proposed'].includes(f.state) && !!f.due_date)
      .sort((a, b) => a.due_date.localeCompare(b.due_date))
  } catch {
    if (version === careVersion) followups.value = []
  }
}
watch([() => props.memberId, () => props.refreshKey, () => props.canRead], loadFollowups, { immediate: true })
onUnmounted(() => { careVersion++ })

const nearestFollowup = computed(() => followups.value[0] || null)
function countdownBadge(dueDate: string): { text: string; tone: 'danger' | 'warn' | 'info' } {
  const diff = Math.round((asDate(dueDate).getTime() - asDate(props.today).getTime()) / 86400000)
  if (diff < 0) return { text: `已逾期 ${Math.abs(diff)} 天`, tone: 'danger' }
  if (diff === 0) return { text: '今天复查', tone: 'warn' }
  if (diff <= 7) return { text: `还有 ${diff} 天`, tone: 'warn' }
  return { text: `还有 ${diff} 天`, tone: 'info' }
}

const hasActivePlans = computed(() => props.plans.some(p => (p.status || 'active') === 'active'))
const reportActionPack = computed(() => {
  const doneReports = (props.reports || [])
    .filter(r => r && r.ocr_status === 'done')
    .slice()
    .sort((a, b) => (b.report_date || b.created_at || '').localeCompare(a.report_date || a.created_at || ''))
    .slice(0, 6)
  if (!doneReports.length) return null
  const signals: AbnormalSignal[] = []
  for (const r of doneReports) {
    const abn = Array.isArray(r.abnormal_indicators) && r.abnormal_indicators.length
      ? r.abnormal_indicators
      : (r.indicators || []).filter(i => i.flag && !['正常', '阴性', '参考范围内', 'normal'].includes(i.flag))
    for (const item of abn) {
      signals.push({ name: item.name, value: item.value, unit: item.unit, flag: item.flag })
    }
  }
  return buildReportActionPack(signals, doneReports[0]?.id ?? null)
})
const packExcluded = ref<Record<string, boolean>>({})
const packBusy = ref(false)
const packError = ref('')
watch(() => props.memberId, () => {
  packExcluded.value = {}
  packError.value = ''
  appliedTemplateKeys.value = {}
  lastAppliedTemplate.value = ''
})
function isPackChecked(key: string) {
  return !packExcluded.value[key]
}
function togglePackItem(key: string) {
  packExcluded.value = { ...packExcluded.value, [key]: !packExcluded.value[key] }
}
const packSelectedCount = computed(() => {
  const pack = reportActionPack.value
  if (!pack) return 0
  let count = pack.habits.filter(h => isPackChecked(h.key)).length
  if (pack.followup && isPackChecked('__followup__')) count += 1
  return count
})
async function enableReportPack() {
  const pack = reportActionPack.value
  if (!pack || packBusy.value || !canManage.value) return
  const habits = pack.habits.filter(h => isPackChecked(h.key))
  const wantFollowup = Boolean(pack.followup && isPackChecked('__followup__'))
  if (!habits.length && !wantFollowup) return
  packBusy.value = true
  packError.value = ''
  error.value = ''
  notice.value = ''
  try {
    let createdPlans = 0
    for (const habit of habits) {
      await props.request(base.value, {
        method: 'POST',
        body: JSON.stringify({
          title: habit.title,
          kind: habit.kind,
          start: props.today,
          end: addDaysIso(props.today, Math.max(1, habit.days - 1)),
          note: habit.note,
          input_mode: habit.input_mode,
          target_amount: habit.target_amount,
          target_unit: habit.target_unit,
          weekdays: null,
          reminder_time: null,
          request_key: newRequestKey(),
        }),
      })
      createdPlans += 1
    }
    let createdFollowup = false
    if (wantFollowup && pack.followup) {
      try {
        await props.request('/members/' + props.memberId + '/care/followups', {
          method: 'POST',
          body: JSON.stringify({
            title: pack.followup.title,
            due_date: addDaysIso(props.today, pack.followup.daysAfter),
            note: pack.followup.note,
            state: 'pending',
            source_report_id: pack.followup.sourceReportId ?? null,
            conditions: pack.followup.conditions,
          }),
        })
        createdFollowup = true
      } catch {
        // Ignore duplicate follow-up error if the same recheck is already scheduled
      }
    }
    panel.value = null
    const who = props.memberName ? `「${props.memberName}」` : '当前成员'
    notice.value = `已为${who}启用 ${createdPlans} 项改善计划${createdFollowup ? '与 1 项复查提醒' : ''}`
    await Promise.all([props.refresh(), loadFollowups()])
  } catch (cause) {
    packError.value = (cause as Error).message
  } finally {
    packBusy.value = false
  }
}

function quickCompleteTask(plan: Plan) {
  if (busy.value) return
  if (logFor(plan)) {
    changeLog(plan)
    return
  }
  if (!canManage.value || day.value > props.today) {
    changeLog(plan)
    return
  }
  const m = modeFor(plan)
  if (m === 'blood_pressure' || (numberMode(m) && plan.target_amount == null)) {
    changeLog(plan, false)
    return
  }
  const path = base.value + '/' + plan.id + '/logs/' + day.value
  const supportsQuickUndo = !plan.input_mode || plan.input_mode === 'completion' || plan.input_mode === 'yes_no'
  const quickKey = supportsQuickUndo ? newRequestKey() : undefined
  const payload: Record<string, unknown> = { state: '完成', revision: 0 }
  if (quickKey) payload.quick_key = quickKey
  if (m === 'yes_no') payload.answer = true
  else if (numberMode(m) && plan.target_amount != null) {
    payload.amount = plan.target_amount
    payload.unit = plan.target_unit || ''
  } else if (m === 'record') {
    payload.note = '已完成今日打卡'
  }
  void mutate(path, 'PUT', payload, result => {
    openLog.value = null
    if (quickKey && result?.revision === 1) {
      undo.value = { path, submitted_at: result.submitted_at, quick_key: quickKey }
      clearTimeout(undoTimer)
      undoTimer = setTimeout(() => { undo.value = undefined }, 15000)
    } else {
      notice.value = numberMode(m) && plan.target_amount != null
        ? `已完成「${plan.title}」（按目标 ${plan.target_amount}${plan.target_unit || ''} 记录）`
        : `已完成「${plan.title}」`
    }
  })
}
const calendar = computed(() => {
  if (mode.value === 'week') return Array.from({ length: 7 }, (_, index) => add(monday(selected.value), index))
  const first = selected.value.slice(0, 7) + '-01'
  const month = asDate(first)
  month.setUTCMonth(month.getUTCMonth() + 1)
  const end = add(monday(iso(month)), iso(month) === monday(iso(month)) ? -1 : 6)
  const start = monday(first)
  const count = Math.round((asDate(end).getTime() - asDate(start).getTime()) / 86400000) + 1
  return Array.from({ length: count }, (_, index) => add(start, index))
})
const formatted = (value: string) => new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'short', timeZone: 'UTC' }).format(asDate(value))
function dayMark(date: string) {
  const rows = props.plans.filter(plan => plannedOn(plan, date))
  if (!rows.length) return { class: '', label: '无安排' }
  if (date > props.today) return { class: 'scheduled', label: '有安排' }
  const logs = rows.map(plan => logFor(plan, date))
  if (logs.every(Boolean)) return { class: 'done', label: '全部已记录' }
  if (logs.some(Boolean)) return { class: 'recorded', label: '有执行记录' }
  return { class: 'pending', label: '待记录' }
}
function shift(direction: number) {
  if (mode.value === 'week') selected.value = add(selected.value, direction * 7)
  else {
    const date = asDate(selected.value.slice(0, 7) + '-01')
    date.setUTCMonth(date.getUTCMonth() + direction)
    selected.value = iso(date)
  }
}
watch([day, tab], () => { openLog.value = null; history.value = null; error.value = ''; recovery.value = null })
function showTab(value: typeof tabs[number]) {
  tab.value = value
  panel.value = null
  error.value = ''
  notice.value = ''
}
async function showPanel(value: typeof panel.value, plan?: Plan) {
  error.value = ''; recovery.value = null; notice.value = ''; editing.value = plan
  if (value === 'edit' && plan) planForm.value = {
    title: plan.title, kind: plan.kind, start: plan.start, end: plan.end, note: plan.note,
    input_mode: plan.input_mode ?? null, target_amount: plan.target_amount ?? null, target_unit: plan.target_unit || '',
    weekdays: plan.weekdays ?? null, reminder_time: plan.reminder_time ?? null,
  }
  if (value === 'create') {
    planForm.value = emptyPlan()
    createKey = newRequestKey()
  }
  timeNow.value = clock.format(new Date())
  panel.value = value
  await nextTick()
  region.value?.scrollIntoView({ block: 'start' })
}
async function run(work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true; error.value = ''; recovery.value = null; notice.value = ''
  try { await work() }
  catch (cause) {
    error.value = (cause as Error).message
    recovery.value = (cause as { status?: number }).status === 409
      ? () => void run(async () => { await props.refresh(); openLog.value = null; history.value = null; menuPlan.value = undefined; panel.value = null })
      : () => void run(work)
  } finally { busy.value = false }
}
async function mutate(path: string, method: string, body: unknown, onSaved: (result: any) => void) {
  await run(async () => {
    const result = await props.request(path, { method, body: JSON.stringify(body) })
    onSaved(result)
    try { await props.refresh() }
    catch (cause) {
      error.value = (cause as Error).message
      recovery.value = () => void run(props.refresh)
    }
  })
}
async function customizeTemplate(template: StarterTemplate) {
  await showPanel('create')
  planForm.value = {
    ...emptyPlan(),
    title: template.title,
    kind: template.kind,
    input_mode: template.input_mode,
    target_amount: template.target_amount,
    target_unit: template.target_unit || '',
    note: template.note,
    start: props.today,
    end: addDaysIso(props.today, templateDays.value - 1),
  }
}
async function applyTemplateOneClick(template: StarterTemplate) {
  if (!canManage.value || busy.value || applyingTemplateKey.value) return
  applyingTemplateKey.value = template.key
  error.value = ''
  notice.value = ''
  try {
    await props.request(base.value, {
      method: 'POST',
      body: JSON.stringify({
        title: template.title,
        kind: template.kind,
        start: props.today,
        end: addDaysIso(props.today, templateDays.value - 1),
        note: template.note,
        input_mode: template.input_mode,
        target_amount: template.target_amount,
        target_unit: template.target_unit,
        weekdays: null,
        reminder_time: null,
        request_key: newRequestKey(),
      }),
    })
    appliedTemplateKeys.value = { ...appliedTemplateKeys.value, [template.key]: true }
    lastAppliedTemplate.value = template.title
    await props.refresh()
  } catch (cause) {
    error.value = (cause as Error).message
  } finally {
    applyingTemplateKey.value = ''
  }
}
function loadLog(plan: Plan) {
  const log = logFor(plan, logDate.value)
  logForm.value = { state: modeFor(plan) === 'completion' ? log?.state || '完成' : log?.state === '跳过' ? '跳过' : '完成',
    systolic: log?.systolic ?? null, diastolic: log?.diastolic ?? null,
    amount: log?.amount ?? null, unit: log?.unit || '', note: log?.note || '', answer: log?.answer ?? null }
  history.value = null
}
function changeLog(plan: Plan, quick = false) {
  logDate.value = day.value
  sheetMode.value = quick && ['completion', 'yes_no'].includes(modeFor(plan)) ? 'quick' : 'detail'
  openLog.value = plan.id
  loadLog(plan)
}
function saveLog(plan: Plan, quickState?: string, answer?: boolean) {
  const path = base.value + '/' + plan.id + '/logs/' + logDate.value
  const quickKey = quickState ? newRequestKey() : undefined
  const payload = quickState ? { state: quickState, answer, quick_key: quickKey } : {
    ...logForm.value, amount: logForm.value.state === '完成' && typeof logForm.value.amount === 'number' ? logForm.value.amount : null,
    systolic: logForm.value.state === '完成' ? Number(logForm.value.systolic) || null : null,
    diastolic: logForm.value.state === '完成' ? Number(logForm.value.diastolic) || null : null,
    answer: logForm.value.state === '完成' ? logForm.value.answer : null,
  }
  void mutate(path, 'PUT', { ...payload, revision: logFor(plan, logDate.value)?.revision ?? 0 }, result => {
    openLog.value = null
    if (quickKey && result.revision === 1) {
      undo.value = { path, submitted_at: result.submitted_at, quick_key: quickKey }
      clearTimeout(undoTimer)
      undoTimer = setTimeout(() => { undo.value = undefined }, 15000)
    } else notice.value = '记录已保存'
  })
}
function undoQuick() {
  const receipt = undo.value
  if (receipt) void mutate(receipt.path + '/undo', 'POST', { submitted_at: receipt.submitted_at, quick_key: receipt.quick_key }, () => {
    undo.value = undefined
    notice.value = '已撤销记录'
  })
}
function nextScheduled(plan: Plan) {
  if (plan.status === 'paused' || plan.status === 'archived' || plan.status === 'ended') return '暂无排期'
  for (let date = plan.start > props.today ? plan.start : props.today; date <= plan.end; date = add(date, 1)) {
    if (plannedOn(plan, date) && !logFor(plan, date)) return (date === props.today ? '今天' : `${Number(date.slice(5, 7))}/${Number(date.slice(8, 10))}`) + (plan.reminder_time ? ' ' + plan.reminder_time : '')
  }
  return '本周期已完成'
}
function showHistory(plan: Plan) {
  const path = base.value + '/' + plan.id + '/logs/' + logDate.value + '/history'
  void run(async () => {
    history.value = await props.request(path)
    openLog.value = plan.id
  })
}
function defaultRecordingMode() {
  const form = planForm.value
  if (!form || editing.value) return
  const defaults: Record<string, [PlanMode, string]> = {
    '运动': ['number', '分钟'], '饮食': ['record', ''], '血压记录': ['blood_pressure', ''], '作息': ['number', '小时'],
  }
  const [mode, unit] = defaults[form.kind] || ['completion', '']
  Object.assign(form, { input_mode: mode, target_unit: unit, target_amount: null })
}
function savePlan() {
  const plan = editing.value
  const form = planForm.value
  if (!form) return
  const measured = numberMode(form.input_mode || '')
  void mutate(base.value + (plan ? '/' + plan.id : ''), plan ? 'PUT' : 'POST', {
    ...form, reminder_time: form.reminder_time || null,
    target_amount: measured && typeof form.target_amount === 'number' ? form.target_amount : null,
    target_unit: measured ? form.target_unit || null : null, ...(plan ? { revision: plan.revision } : { request_key: createKey }),
  }, () => { panel.value = null; notice.value = '计划已保存' })
}
function lifecycle(plan: Plan, action: string) {
  void mutate(base.value + '/' + plan.id + '/lifecycle', 'POST', { action, revision: plan.revision },
    () => { menuPlan.value = undefined; notice.value = '计划状态已更新' })
}
const displayTime = (value?: string | null) => value
  ? new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short' }).format(new Date(value))
  : '旧记录，时间未知'
</script>

<template>
  <section class="plan-center" aria-label="生活计划">
    <p v-if="!canSupervise" class="card plan-empty">当前成员需要授予计划监督权限。</p>
    <template v-else>
      <nav class="plan-tabs" aria-label="计划页面">
        <button v-for="item in tabs" :key="item" :aria-current="tab === item && !panel ? 'page' : undefined"
          :disabled="busy" @click="showTab(item)">{{ item }}</button>
      </nav>
      <p v-if="summaryError" class="message error" role="alert">统计加载失败 <button class="text-link" @click="loadSummary">重新加载</button></p>
      <div v-if="undo" class="undo-toast" role="status">记录已保存 <button class="text-link" :disabled="busy" @click="undoQuick">撤销</button></div>
      <p v-if="notice" class="message success" role="status">{{ notice }}</p>
      <div v-if="error" class="message error" role="alert">{{ error }}
        <button v-if="recovery" class="text-link" @click="recovery()">重试</button>
      </div>
      <div v-if="panel" ref="region" class="plan-stack">
        <button class="text-link plan-back" :disabled="busy" @click="showPanel(null)">‹ 返回{{ tab }}</button>
        <PlanWeekly v-if="panel === 'weekly'" :member-id="memberId" :can-write="canManage" :can-read="canRead"
          :can-supervise="canSupervise" :request="request" :refresh-key="refreshKey" :initial-week="initialWeek"
          :review-card-id="reviewCardId" @changed="run(refresh)" @jump-day="d => { selected = d; tab = '日历'; panel = null }" />
        <PlanWizard v-else-if="panel === 'wizard'" :member-id="memberId" :today="today"
          :initial-report-id="initialReportId" :chat-seed="chatSeed" :request="request" @changed="run(refresh)" />
        <LifestyleAdvice v-else-if="panel === 'reports'" :member-id="memberId" :can-read="canRead"
          :can-write="canManage" :can-supervise="canSupervise" :request="request" @changed="run(refresh)" @reports="emit('reports')" />
        <section v-else-if="panel === 'report-pack' && reportActionPack" class="card plan-smart-pack">
          <div class="plan-smart-head">
            <span class="plan-smart-badge"><Sparkles :size="13" aria-hidden="true" /> 来自最近报告</span>
            <h2>为{{ memberName ? `「${memberName}」` : '当前成员' }}定制改善计划</h2>
            <p class="plan-smart-sub">针对近期异常指标生成日常管理与医生复查提醒（不含药物剂量调整）</p>
          </div>
          <div v-if="reportActionPack.abnormalSummary.length" class="plan-smart-chips">
            <span v-for="item in reportActionPack.abnormalSummary" :key="item" class="plan-smart-chip">{{ item }}</span>
          </div>
          <ul class="plan-smart-list">
            <li v-for="habit in reportActionPack.habits" :key="habit.key">
              <label>
                <input type="checkbox" :checked="isPackChecked(habit.key)" :disabled="packBusy" @change="togglePackItem(habit.key)">
                <span class="plan-smart-item-body">
                  <b>{{ habit.title }}</b>
                  <small>{{ habit.reasonTag }} · 持续 {{ habit.days }} 天</small>
                </span>
              </label>
            </li>
            <li v-if="reportActionPack.followup" class="is-followup">
              <label>
                <input type="checkbox" :checked="isPackChecked('__followup__')" :disabled="packBusy" @change="togglePackItem('__followup__')">
                <span class="plan-smart-item-body">
                  <b>复查提醒：{{ reportActionPack.followup.title }}</b>
                  <small>{{ reportActionPack.followup.daysAfter }} 天后（{{ addDaysIso(today, reportActionPack.followup.daysAfter) }}） · {{ reportActionPack.followup.conditions }}</small>
                </span>
              </label>
            </li>
          </ul>
          <p v-if="packError" class="message error" role="alert">{{ packError }}</p>
          <button class="primary" :disabled="packBusy || !packSelectedCount" @click="enableReportPack">
            {{ packBusy ? '正在启用…' : `一键启用（共 ${packSelectedCount} 项）` }}
          </button>
        </section>
        <section v-else-if="panel === 'templates'" class="tpl-root" aria-label="试试做一个小计划">
          <div class="card tpl-hero">
            <span class="tpl-hero-badge"><Sparkles :size="13" aria-hidden="true" /> 轻松开始</span>
            <h2>试试做一个小计划</h2>
            <p class="tpl-hero-sub">从一件容易坚持的小事开始，点「一键引用」立即加入今日计划，随时可调整或暂停。</p>
            <div class="tpl-cycle-row">
              <span>先尝试：</span>
              <div class="tpl-cycle-pills" role="radiogroup" aria-label="尝试周期">
                <button v-for="d in ([7, 14, 28] as const)" :key="d" type="button" :aria-checked="templateDays === d" role="radio"
                  :class="{ active: templateDays === d }" @click="templateDays = d">
                  {{ d === 7 ? '试用 7 天' : d === 14 ? '坚持 14 天' : '养成 28 天' }}
                </button>
              </div>
            </div>
          </div>

          <div v-if="lastAppliedTemplate" class="tpl-applied-banner" role="status">
            <span>✓ 已引用「{{ lastAppliedTemplate }}」（{{ templateDays }} 天）</span>
            <button type="button" class="text-link" @click="showTab('今日')">去今日打卡 →</button>
          </div>

          <div class="tpl-cat-tabs" role="tablist" aria-label="模板分类">
            <button
              v-for="cat in templateCategories"
              :key="cat"
              type="button"
              role="tab"
              :aria-selected="templateCategory === cat"
              :class="{ active: templateCategory === cat }"
              @click="templateCategory = cat"
            >{{ cat }}</button>
          </div>

          <div class="tpl-list">
            <article v-for="template in filteredTemplates" :key="template.key" class="card tpl-card">
              <div class="tpl-card-top">
                <div class="tpl-card-badges">
                  <span class="tpl-kind-chip">{{ template.category }}</span>
                  <span class="tpl-tag-chip">{{ template.tag }}</span>
                  <span v-if="templateAlreadyInPlans(template) && !appliedTemplateKeys[template.key]" class="tpl-inuse-chip">已在计划中</span>
                </div>
                <span class="tpl-cycle-hint">每日 · {{ template.target_amount != null ? `${template.target_amount} ${template.target_unit || ''}` : planModeLabels[template.input_mode] }}</span>
              </div>
              <strong class="tpl-card-title">{{ template.title }}</strong>
              <p class="tpl-card-desc">{{ template.summary }}</p>
              <div class="tpl-card-actions">
                <button
                  v-if="appliedTemplateKeys[template.key]"
                  type="button"
                  class="tpl-apply-btn is-done"
                  @click="showTab('今日')"
                >
                  <Check :size="14" aria-hidden="true" /> 已加入今日 · 去打卡
                </button>
                <button
                  v-else
                  type="button"
                  class="tpl-apply-btn"
                  :disabled="busy || !!applyingTemplateKey"
                  @click="applyTemplateOneClick(template)"
                >
                  <Plus :size="14" aria-hidden="true" />
                  {{ applyingTemplateKey === template.key ? '正在引用…' : `一键引用（${templateDays} 天）` }}
                </button>
                <button
                  type="button"
                  class="tpl-custom-btn"
                  :disabled="busy || !!applyingTemplateKey"
                  @click="customizeTemplate(template)"
                >
                  先改再加
                </button>
              </div>
            </article>
          </div>
        </section>
        <form v-else-if="planForm && (panel === 'create' || panel === 'edit')" class="card plan-stack" @submit.prevent="savePlan">
          <h2>{{ panel === 'edit' ? '调整计划' : '手动创建计划' }}</h2>
          <label>计划名称<input v-model.trim="planForm.title" required maxlength="100"></label>
          <label>类型<WheelPickerField v-model="planForm.kind" mode="options" :options="planKinds" title="选择计划类型" :disabled="busy" @change="defaultRecordingMode" /></label>
          <div class="plan-fields">
            <label>开始日期<WheelPickerField v-model="planForm.start" mode="date" title="选择开始日期" :disabled="busy"
              @change="planForm && planForm.end < planForm.start && (planForm.end = planForm.start)" /></label>
            <label>结束日期<WheelPickerField v-model="planForm.end" mode="date" title="选择结束日期" :min="planForm.start" :disabled="busy" /></label>
          </div>
          <label>打卡方式<WheelPickerField v-model="planForm.input_mode" mode="options" :options="inputModeOptions" title="选择打卡方式" :disabled="!!editing?.logs.length" /></label>
          <label v-if="numberMode(planForm.input_mode || '')">
            {{ isDurationPlan(planForm.kind, planForm.target_unit, planForm.input_mode) ? '达标时长（选填）' : '达标下限与单位（选填）' }}
            <WheelPickerField
              v-model:amount="planForm.target_amount"
              v-model:unit="planForm.target_unit"
              :mode="isDurationPlan(planForm.kind, planForm.target_unit, planForm.input_mode) ? 'duration' : 'quantity'"
              :max-hours="planForm.kind === '作息' ? 16 : 6"
              :integer-only="planForm.input_mode === 'count'"
              :fixed-unit="planForm.input_mode === 'count' ? '次' : ''"
              :unit-options="unitOptionsForKind(planForm.kind)"
              :title="isDurationPlan(planForm.kind, planForm.target_unit, planForm.input_mode) ? '选择达标时长' : '选择达标下限与单位'"
              :placeholder="isDurationPlan(planForm.kind, planForm.target_unit, planForm.input_mode) ? '选填，如 30 分钟 / 1 小时' : '点击滚轮选择'"
              clearable
              :disabled="!!editing?.logs.length"
            />
          </label>
          <PlanScheduleFields v-model:weekdays="planForm.weekdays" v-model:reminder="planForm.reminder_time"
            :disabled="busy" :lock-weekdays="!!editing && (editing.start < today || !!editing.logs.length)" />
          <label>执行说明<textarea v-model="planForm.note" maxlength="500" rows="3" /></label>
          <button class="primary" :disabled="busy">{{ busy ? '正在保存…' : '保存计划' }}</button>
        </form>
      </div>
      <template v-else-if="tab !== '我的计划'">
        <section v-if="tab === '今日' && nearestFollowup" class="card plan-followup-banner" aria-label="下次复查倒计时">
          <div class="plan-followup-top">
            <span class="plan-followup-pill" :class="'is-' + countdownBadge(nearestFollowup.due_date).tone">
              <CalendarCheck :size="13" aria-hidden="true" />
              {{ countdownBadge(nearestFollowup.due_date).text }}
            </span>
            <button type="button" class="text-link plan-followup-link" @click="emit('openFollowups')">
              {{ followups.length > 1 ? `全部 ${followups.length} 项复查 →` : '管理复查 →' }}
            </button>
          </div>
          <strong class="plan-followup-title">{{ nearestFollowup.title }}</strong>
          <small class="plan-followup-meta">
            预约日期 {{ nearestFollowup.due_date }}{{ nearestFollowup.conditions ? ' · ' + nearestFollowup.conditions : '' }}
          </small>
        </section>
        <section v-if="tab === '今日'" class="card plan-hero" :class="{ 'is-all-done': allDoneToday }">
          <div class="plan-hero-top">
            <small class="muted">{{ formatted(today) }}</small>
            <button type="button" class="hero-weekly-link" :disabled="busy" @click="showPanel('weekly')">
              <BarChart3 :size="13" aria-hidden="true" />
              每周回顾
              <ChevronRight :size="13" aria-hidden="true" />
            </button>
          </div>
          <div class="plan-heading">
            <div>
              <h2>今日健康任务</h2>
              <p v-if="allDoneToday" class="hero-done-copy"><CheckCircle2 :size="14" aria-hidden="true" /> 今日任务已全部完成，继续保持</p>
              <p v-else>已记录 {{ recorded.length }}/{{ tasks.length }} 项</p>
            </div>
            <div class="hero-rate" :class="{ 'is-done': allDoneToday }">
              <strong>{{ tasks.length ? todayProgressPercent + '%' : rate(todayStats?.record_rate) }}</strong>
              <small>{{ allDoneToday ? '今日满勤' : '记录完成率' }}</small>
            </div>
          </div>
          <div v-if="tasks.length" class="hero-progress-track" role="progressbar" :aria-valuenow="recorded.length" :aria-valuemax="tasks.length" aria-label="今日记录进度">
            <div class="hero-progress-fill" :class="{ 'is-done': allDoneToday }" :style="{ width: todayProgressPercent + '%' }" />
          </div>
          <div class="plan-heading goal-meta">
            <span>{{ allDoneToday ? `已完成全部 ${tasks.length} 项` : `待记录 ${tasks.length - recorded.length} 项` }}</span>
            <span>连续记录 {{ streak == null ? '—' : streak + ' 天' }}</span>
          </div>
        </section>
        <section v-else class="card plan-stack">
          <header class="plan-heading">
            <h2><CalendarDays :size="18" /> {{ selected.slice(0, 7).replace('-', ' 年 ') }} 月</h2>
            <div class="plan-actions">
              <button class="secondary" :aria-pressed="mode === 'week'" @click="mode = 'week'">周</button>
              <button class="secondary" :aria-pressed="mode === 'month'" @click="mode = 'month'">月</button>
            </div>
          </header>
          <div class="plan-heading">
            <button class="icon-btn" :disabled="busy" aria-label="上一周期" @click="shift(-1)"><ChevronLeft :size="20" /></button>
            <button class="text-link" :disabled="busy" @click="selected = today">回到今天</button>
            <button class="icon-btn" :disabled="busy" aria-label="下一周期" @click="shift(1)"><ChevronRight :size="20" /></button>
          </div>
          <div class="plan-calendar">
            <span v-for="weekday in '一二三四五六日'" :key="weekday" class="calendar-weekday">{{ weekday }}</span>
            <button v-for="date in calendar" :key="date" :disabled="busy" :aria-pressed="date === selected"
              :aria-label="date + ' ' + dayMark(date).label" :class="[dayMark(date).class, { outside: mode === 'month' && date.slice(0, 7) !== selected.slice(0, 7) }]"
              @click="selected = date">{{ Number(date.slice(8)) }}<span /></button>
          </div>
          <div class="calendar-legend" aria-label="日历图例"><span class="done">全部记录</span><span class="recorded">部分记录</span><span class="pending">待记录</span><span class="scheduled">未来安排</span></div>
          <div class="plan-summary">
            <span><b>{{ rate(selectedWeek?.record_rate) }}</b>本周记录率</span>
            <span><b>{{ rate(selectedWeek?.goal_rate) }}</b>本周达标率</span>
            <span><b>{{ streak == null ? '—' : streak + ' 天' }}</b>连续记录</span>
            <button type="button" class="hero-weekly-link" :disabled="busy" @click="showPanel('weekly')">每周回顾 <ChevronRight :size="13" /></button>
          </div>
        </section>
        <section class="plan-stack">
          <header class="plan-heading"><h2>{{ tab === '今日' ? '今日任务' : formatted(day) + '任务' }}</h2><small class="muted">共 {{ tasks.length }} 项</small></header>
          <section v-if="!tasks.length && tab === '今日' && canManage && reportActionPack && !hasActivePlans" class="card plan-smart-pack" aria-label="根据最近报告定制的改善计划">
            <div class="plan-smart-head">
              <span class="plan-smart-badge"><Sparkles :size="13" aria-hidden="true" /> 根据最近报告定制</span>
              <h3>为{{ memberName ? `「${memberName}」` : '当前成员' }}推荐的每日改善计划</h3>
              <p class="plan-smart-sub">从近期报告异常中提炼，一键启用后即可每天轻点打卡（不含药物剂量调整）</p>
            </div>
            <div v-if="reportActionPack.abnormalSummary.length" class="plan-smart-chips">
              <span v-for="item in reportActionPack.abnormalSummary" :key="item" class="plan-smart-chip">{{ item }}</span>
            </div>
            <ul class="plan-smart-list">
              <li v-for="habit in reportActionPack.habits" :key="habit.key">
                <label>
                  <input type="checkbox" :checked="isPackChecked(habit.key)" :disabled="packBusy" @change="togglePackItem(habit.key)">
                  <span class="plan-smart-item-body">
                    <b>{{ habit.title }}</b>
                    <small>{{ habit.reasonTag }} · 持续 {{ habit.days }} 天</small>
                  </span>
                </label>
              </li>
              <li v-if="reportActionPack.followup" class="is-followup">
                <label>
                  <input type="checkbox" :checked="isPackChecked('__followup__')" :disabled="packBusy" @change="togglePackItem('__followup__')">
                  <span class="plan-smart-item-body">
                    <b>复查提醒：{{ reportActionPack.followup.title }}</b>
                    <small>{{ reportActionPack.followup.daysAfter }} 天后（{{ addDaysIso(today, reportActionPack.followup.daysAfter) }}） · {{ reportActionPack.followup.conditions }}</small>
                  </span>
                </label>
              </li>
            </ul>
            <p v-if="packError" class="message error" role="alert">{{ packError }}</p>
            <button type="button" class="primary" :disabled="packBusy || !packSelectedCount" @click="enableReportPack">
              {{ packBusy ? '正在启用…' : `一键启用（共 ${packSelectedCount} 项）` }}
            </button>
          </section>
          <p v-else-if="!tasks.length" class="card plan-empty">这一天没有安排。</p>
          <details v-for="group in taskGroups" :key="day + group.name" class="task-group"
            :open="group.name !== '已记录' || tab === '日历' || allDoneToday">
            <summary>
              <span class="task-group-title">{{ group.name }} <small class="task-group-count">{{ group.items.length }}</small></span>
              <ChevronDown :size="15" class="task-group-chevron" aria-hidden="true" />
            </summary>
            <div class="task-list">
              <article v-for="plan in group.items" :key="plan.id" class="card plan-task compact-task" :class="{ 'is-completed': !!logFor(plan) }">
                <header class="plan-heading task-row-inner">
                  <button v-if="day <= today && (canManage || logFor(plan))" type="button"
                    class="plan-quick-check" :class="{ 'is-done': !!logFor(plan) }"
                    :disabled="busy || (!canManage && !logFor(plan))"
                    :aria-label="logFor(plan) ? `查看 ${plan.title} 记录` : `一键完成 ${plan.title}`"
                    :title="logFor(plan) ? '已完成，点击查看或修改' : '轻点一键完成'"
                    @click="quickCompleteTask(plan)">
                    <Check v-if="logFor(plan)" :size="15" aria-hidden="true" />
                  </button>
                  <div class="task-main">
                    <h3><button class="task-title" type="button" :disabled="busy" :aria-expanded="openLog === plan.id"
                      @click="openLog === plan.id ? openLog = null : changeLog(plan)">{{ plan.title }}</button></h3>
                    <small class="muted">{{ plan.kind }} · {{ frequencyLabel(plan.weekdays) }}{{ plan.reminder_time ? ' · ' + plan.reminder_time : '' }}{{ plan.target_amount != null ? ' · ≥ ' + plan.target_amount + (plan.target_unit || '') : '' }}</small>
                    <span v-if="logFor(plan)" class="task-result">{{ resultLabel(logFor(plan)) }}</span>
                    <small v-else-if="day === today && plan.reminder_time && plan.reminder_time <= timeNow" class="due-hint"><Clock3 :size="12" /> 到提醒时间</small>
                  </div>
                  <button v-if="logFor(plan) || day > today" class="secondary task-action" :disabled="busy" @click="changeLog(plan)">
                    {{ logFor(plan) ? '查看' : '详情' }}
                  </button>
                  <button v-else-if="canManage" class="secondary task-action" :disabled="busy" @click="changeLog(plan, false)">
                    {{ day < today ? '补录' : '填详情' }}
                  </button>
                </header>
              </article>
            </div>
          </details>
          <div v-if="tab === '今日' && canManage" class="today-bottom-actions">
            <button type="button" class="primary today-add-btn" @click="openChooseSheet"><Plus :size="16" /> 制定新计划</button>
            <button type="button" class="secondary today-tpl-btn" @click="showPanel('templates')"><Sparkles :size="15" /> 试试模板</button>
          </div>
        </section>
      </template>
      <template v-else>
        <div v-if="canManage" class="my-plan-toolbar">
          <button type="button" class="primary my-plan-add" @click="openChooseSheet"><Plus :size="16" /> 制定新计划</button>
          <button type="button" class="secondary my-plan-tpl" @click="showPanel('templates')"><Sparkles :size="15" /> 试试模板</button>
        </div>

        <div v-if="nonEmptyGroupTabs.length > 1" class="my-plan-filters" role="tablist" aria-label="按计划状态筛选">
          <button type="button" role="tab" :aria-selected="myPlanFilter === 'all'" :class="{ active: myPlanFilter === 'all' }" @click="myPlanFilter = 'all'">
            全部 <small>{{ plans.length }}</small>
          </button>
          <button
            v-for="tabItem in nonEmptyGroupTabs"
            :key="tabItem.key"
            type="button"
            role="tab"
            :aria-selected="myPlanFilter === tabItem.key"
            :class="{ active: myPlanFilter === tabItem.key }"
            @click="myPlanFilter = tabItem.key"
          >
            {{ tabItem.title }} <small>{{ tabItem.count }}</small>
          </button>
        </div>

        <div v-if="!plans.length" class="card plan-empty my-plan-empty">
          <p>还没有建立生活计划</p>
          <small class="muted">可以从最近体检报告一键生成，或手动创建每日习惯。</small>
        </div>

        <section v-for="group in visibleMyPlanGroups" :key="group.key" class="plan-stack">
          <div class="my-plan-group-head">
            <h3>{{ group.title }}</h3>
            <small class="muted">{{ plans.filter(item => group.states.includes(item.status || 'active')).length }} 项</small>
          </div>
          <article v-for="plan in plans.filter(item => group.states.includes(item.status || 'active'))" :key="plan.id" class="card my-plan-card" :class="{ 'is-dimmed': ['paused', 'ended', 'archived'].includes(plan.status || 'active') }">
            <div class="my-plan-card-head">
              <div class="my-plan-title-area">
                <strong class="my-plan-title">{{ plan.title }}</strong>
                <div class="my-plan-chips">
                  <span class="my-plan-kind-chip">{{ plan.kind }}</span>
                  <span class="my-plan-status-chip" :class="planStatusTone(plan.status)">{{ planStatusLabel(plan.status) }}</span>
                  <span class="my-plan-freq-chip">{{ frequencyLabel(plan.weekdays) }}</span>
                </div>
              </div>
              <span class="my-plan-ratio">{{ plan.statistics?.recorded ?? 0 }}/{{ plan.statistics?.scheduled ?? 0 }}</span>
            </div>

            <div class="my-plan-bar" aria-hidden="true">
              <div class="my-plan-bar-fill" :class="{ 'is-full': planProgressPercent(plan) >= 100 }" :style="{ width: planProgressPercent(plan) + '%' }" />
            </div>

            <div class="my-plan-meta-row">
              <span>下次：<b>{{ nextScheduled(plan) }}</b></span>
              <span v-if="plan.target_amount != null">目标 ≥ {{ plan.target_amount }}{{ plan.target_unit || '' }}</span>
              <span v-if="plan.statistics?.goal_assessed">达标 {{ rate(plan.statistics.goal_rate) }}</span>
            </div>

            <p v-if="plan.note && detail !== plan.id" class="plan-note-brief">{{ plan.note }}</p>

            <div class="my-plan-footer">
              <button type="button" class="my-plan-detail-toggle" :aria-expanded="detail === plan.id" @click="detail = detail === plan.id ? undefined : plan.id">
                <span>{{ detail === plan.id ? '收起详情' : '详情与周期' }}</span>
                <ChevronDown :size="14" class="my-plan-chevron" :class="{ 'is-open': detail === plan.id }" />
              </button>
              <div v-if="canManage && plan.status !== 'archived'" class="my-plan-quick-ops">
                <button v-if="plan.status === 'active' || plan.status === 'upcoming' || !plan.status" type="button" class="my-plan-op-btn" :disabled="busy" @click="lifecycle(plan, 'pause')">
                  <Pause :size="13" aria-hidden="true" />暂停
                </button>
                <button v-else-if="plan.status === 'paused'" type="button" class="my-plan-op-btn is-resume" :disabled="busy" @click="lifecycle(plan, 'resume')">
                  <Play :size="13" aria-hidden="true" />恢复
                </button>
                <button type="button" class="my-plan-op-btn" :disabled="busy" @click="showPanel('edit', plan)">
                  <Pencil :size="13" aria-hidden="true" />调整
                </button>
                <button type="button" class="my-plan-op-more" aria-label="更多操作" :disabled="busy" @click="menuPlan = plan">
                  <MoreHorizontal :size="16" aria-hidden="true" />
                </button>
              </div>
            </div>

            <div v-if="detail === plan.id" class="my-plan-drawer">
              <div class="my-plan-drawer-grid">
                <div><small>计划周期</small><b>{{ plan.start }} 至 {{ plan.end }}</b></div>
                <div v-if="plan.reminder_time"><small>站内提醒</small><b>每日 {{ plan.reminder_time }}</b></div>
                <div v-if="plan.statistics"><small>执行统计</small><b>记录率 {{ rate(plan.statistics.record_rate) }}<template v-if="plan.statistics.goal_assessed"> · 达标 {{ rate(plan.statistics.goal_rate) }}</template></b></div>
                <div v-if="plan.ended_on"><small>有效排期截至</small><b>{{ plan.ended_on }}</b></div>
              </div>
              <p v-if="plan.note" class="my-plan-drawer-note">{{ plan.note }}</p>
              <p v-if="plan.basis" class="muted">制定依据 · {{ plan.basis }}</p>
              <button v-if="canRead && (plan.wizard_draft_id || plan.has_adjustment) && healthBasis?.planId !== plan.id" type="button" class="text-link"
                :disabled="busy" @click="showHealthBasis(plan)">查看生成时使用的健康依据</button>
              <div v-if="canRead && healthBasis?.planId === plan.id" class="plan-stack">
                <p>生成目标 · {{ healthBasis.goal }}</p>
                <p v-if="healthBasis.adjustment">调整前第 {{ healthBasis.adjustment.previous.revision }} 版 · {{ healthBasis.adjustment.previous.start }} 至 {{ healthBasis.adjustment.previous.end }} · 于 {{ displayTime(healthBasis.adjustment.confirmed_at) }} 确认。{{ healthBasis.basis }}</p>
                <p v-if="healthBasis.evidence_stale" class="muted">来源已更新，以下为确认计划时保存的依据。</p>
                <ul v-if="healthBasis.evidence.length" class="plan-history">
                  <li v-for="item in healthBasis.evidence" :key="item.id">{{ item.date }} · {{ item.name }} {{ item.value }} {{ item.unit }}</li>
                </ul>
                <p v-else class="muted">该任务依据所选目标和偏好生成。</p>
                <button v-for="id in healthBasis.report_ids || []" :key="id" type="button" class="text-link" @click="emit('report', id)">查看关联报告 #{{ id }}</button>
              </div>
            </div>
          </article>
        </section>
      </template>
      <PlanSheet v-if="chooseSheetOpen" title="制定新计划" :busy="busy" @close="chooseSheetOpen = false">
        <div class="choose-sheet-list">
          <div v-if="canRead" class="choose-featured-wrap">
            <button
              type="button"
              class="choose-option-card is-featured"
              @click="pickCreatePath(reportActionPack ? 'report-pack' : 'wizard')"
            >
              <span class="choose-icon is-blue"><Sparkles :size="20" aria-hidden="true" /></span>
              <span class="choose-copy">
                <span class="choose-title-row">
                  <strong>{{ reportActionPack ? '根据最近报告一键定制' : 'AI 定制健康计划' }}</strong>
                  <span class="choose-rec-pill">推荐</span>
                </span>
                <small>{{ reportActionPack ? '针对近期异常指标生成日常改善习惯与复查提醒' : '结合个人目标、作息与健康档案智能生成' }}</small>
              </span>
              <ChevronRight :size="18" class="choose-arrow" aria-hidden="true" />
            </button>
            <button v-if="reportActionPack" type="button" class="choose-sub-link" @click="pickCreatePath('wizard')">
              想自定义健康目标？使用 AI 计划向导 →
            </button>
          </div>

          <button type="button" class="choose-option-card" @click="pickCreatePath('templates')">
            <span class="choose-icon is-green"><CalendarCheck :size="20" aria-hidden="true" /></span>
            <span class="choose-copy">
              <strong>试试做一个小计划</strong>
              <small>7 天低门槛起步，精选 8 个常用习惯一键引用</small>
            </span>
            <ChevronRight :size="18" class="choose-arrow" aria-hidden="true" />
          </button>

          <button type="button" class="choose-option-card" @click="pickCreatePath('create')">
            <span class="choose-icon is-slate"><Pencil :size="19" aria-hidden="true" /></span>
            <span class="choose-copy">
              <strong>手动创建计划</strong>
              <small>自由设定名称、滚轮选周期、时长与站内提醒</small>
            </span>
            <ChevronRight :size="18" class="choose-arrow" aria-hidden="true" />
          </button>
        </div>
      </PlanSheet>
      <PlanSheet v-if="menuPlan" :title="menuPlan.title" :busy="busy" @close="menuPlan = undefined">
        <div class="plan-stack">
          <button v-if="menuPlan.status === 'active' || menuPlan.status === 'upcoming'" class="secondary" :disabled="busy" @click="lifecycle(menuPlan, 'pause')">暂停</button>
          <button v-if="menuPlan.status === 'paused'" class="secondary" :disabled="busy" @click="lifecycle(menuPlan, 'resume')">恢复</button>
          <button class="secondary" :disabled="busy" @click="showPanel('edit', menuPlan); menuPlan = undefined">调整</button>
          <button v-if="menuPlan.status !== 'ended'" class="text-link" :disabled="busy" @click="lifecycle(menuPlan, 'end')">结束计划</button>
          <button v-else class="text-link" :disabled="busy" @click="lifecycle(menuPlan, 'archive')">归档</button>
          <p v-if="error" role="alert">{{ error }} <button v-if="recovery" class="text-link" @click="recovery()">重新加载</button></p>
        </div>
      </PlanSheet>
      <PlanSheet v-if="activeTask" :title="activeTask.title" :busy="busy" @close="openLog = null">
        <div class="plan-stack">
          <div v-if="sheetMode === 'quick'" class="plan-stack">
            <p class="muted">{{ formatted(logDate) }} · {{ activeTask.kind }}</p>
            <template v-if="modeFor(activeTask) === 'yes_no'">
              <button v-for="answer in [true,false]" :key="String(answer)" class="secondary" :disabled="busy" @click="saveLog(activeTask!, '完成', answer)">{{ answer ? '是' : '否' }}</button>
            </template>
            <button v-else v-for="state in statusOptions.slice(0,3)" :key="state" class="secondary" :disabled="busy" @click="saveLog(activeTask!, state)">{{ label(state) }}</button>
            <button class="text-link" :disabled="busy" @click="sheetMode = 'detail'">添加详情</button>
          </div>
          <template v-else>
            <p class="muted">{{ activeTask.kind }} · {{ frequencyLabel(activeTask.weekdays) }}{{ activeTask.target_amount ? ' · 目标 ≥ ' + activeTask.target_amount + (activeTask.target_unit || '') : '' }}</p>
            <p v-if="day > today" class="goal-meta">{{ formatted(day) }} 执行</p>
            <p v-if="activeTask.note" class="muted">{{ activeTask.note }}</p>
            <p v-if="activeTask.basis" class="muted">制定依据 · {{ activeTask.basis }}</p>
            <div v-if="!canManage && logFor(activeTask, logDate)" class="plan-stack">
              <b>{{ label(logFor(activeTask, logDate)?.state) }} · {{ logDate }}</b>
              <span v-if="logFor(activeTask, logDate)?.amount != null">{{ logFor(activeTask, logDate)?.amount }} {{ logFor(activeTask, logDate)?.unit }}</span>
              <span v-if="logFor(activeTask, logDate)?.systolic != null">{{ logFor(activeTask, logDate)?.systolic }}/{{ logFor(activeTask, logDate)?.diastolic }} mmHg</span>
              <span v-if="logFor(activeTask, logDate)?.answer != null">{{ logFor(activeTask, logDate)?.answer ? '是' : '否' }}</span>
              <span>{{ logFor(activeTask, logDate)?.note }}</span>
            </div>
            <form v-if="canManage && day <= today" class="plan-stack" @submit.prevent="saveLog(activeTask!)">
              <label>记录日期<WheelPickerField v-model="logDate" mode="date" title="选择记录日期" :disabled="busy" :min="activeTask.start" :max="activeTask.end < today ? activeTask.end : today" @change="loadLog(activeTask!)" /></label>
              <p v-if="!plannedOn(activeTask, logDate)" class="muted">该日期没有安排此任务。</p>
              <p v-else-if="logFor(activeTask, logDate)" class="goal-meta">正在编辑该日已有记录</p>
              <div class="plan-actions" role="group" aria-label="执行状态">
                <button type="button" v-for="state in statusOptions" :key="state" class="secondary" :aria-pressed="logForm.state === state" @click="logForm.state = state">{{ state === '完成' && modeFor(activeTask) !== 'completion' ? '填写记录' : label(state) }}</button>
              </div>
              <template v-if="logForm.state === '完成'">
                <div v-if="modeFor(activeTask) === 'yes_no'" class="plan-actions" role="group" aria-label="实际结果">
                  <button v-for="answer in [true,false]" :key="String(answer)" type="button" class="secondary" :aria-pressed="logForm.answer === answer" @click="logForm.answer = answer">{{ answer ? '是' : '否' }}</button>
                </div>
                <div v-if="modeFor(activeTask) === 'blood_pressure'" class="plan-fields">
                  <label>收缩压（mmHg）<input v-model.number="logForm.systolic" required type="number" min="1" max="999"></label>
                  <label>舒张压（mmHg）<input v-model.number="logForm.diastolic" required type="number" min="1" :max="(logForm.systolic || 1000) - 1"></label>
                </div>
                <label v-if="numberMode(modeFor(activeTask)) || modeFor(activeTask) === 'completion'">
                  {{ isDurationPlan(activeTask.kind, activeTask.target_unit, modeFor(activeTask)) ? '实际时长' : (activeTask.target_unit ? '实际记录（' + activeTask.target_unit + '）' : '实际完成量') }}
                  <WheelPickerField
                    v-model:amount="logForm.amount"
                    v-model:unit="logForm.unit"
                    :mode="isDurationPlan(activeTask.kind, activeTask.target_unit, modeFor(activeTask)) ? 'duration' : 'quantity'"
                    :max-hours="activeTask.kind === '作息' ? 16 : 6"
                    :fixed-unit="numberMode(modeFor(activeTask)) ? (activeTask.target_unit || (modeFor(activeTask) === 'count' ? '次' : '')) : ''"
                    :integer-only="modeFor(activeTask) === 'count'"
                    :suggested-amount="activeTask.target_amount ?? null"
                    :unit-options="modeFor(activeTask) === 'completion' ? unitOptionsForKind(activeTask.kind) : undefined"
                    :title="isDurationPlan(activeTask.kind, activeTask.target_unit, modeFor(activeTask)) ? '选择实际时长' : (activeTask.target_unit ? '选择实际记录（' + activeTask.target_unit + '）' : '选择完成量')"
                    :placeholder="isDurationPlan(activeTask.kind, activeTask.target_unit, modeFor(activeTask)) ? '选填，滑动选择小时与分钟' : (numberMode(modeFor(activeTask)) ? '点击滚轮选择数值' : '选填，滑动选择完成量')"
                    :clearable="modeFor(activeTask) === 'completion'"
                    :disabled="busy"
                  />
                </label>
              </template>
              <div class="note-field-block">
                <span class="note-field-label">{{ modeFor(activeTask) === 'record' && activeTask.kind === '饮食' ? '饮食内容' : modeFor(activeTask) === 'record' ? '记录内容' : '备注或原因' }}</span>
                <WheelPickerField
                  v-model="logForm.note"
                  mode="options"
                  :options="notePresets"
                  allow-custom
                  custom-label="自己输入…"
                  :custom-placeholder="['部分完成', '未完成', '跳过'].includes(logForm.state) ? '请输入具体原因，按确定保存…' : '请输入备注或记录内容，按确定保存…'"
                  :title="['部分完成', '未完成', '跳过'].includes(logForm.state) ? '选择常用原因' : '选择常用备注'"
                  :placeholder="['部分完成', '未完成', '跳过'].includes(logForm.state) ? '点击选择常用原因，或自己输入' : '点击选择常用备注，或自己输入'"
                  clearable
                  :disabled="busy"
                />
              </div>
              <button class="primary" :disabled="busy || !plannedOn(activeTask,logDate) || (modeFor(activeTask) === 'yes_no' && logForm.state === '完成' && logForm.answer == null) || (numberMode(modeFor(activeTask)) && logForm.state === '完成' && logForm.amount == null) || ((['部分完成','未完成'].includes(logForm.state) || (modeFor(activeTask) === 'record' && logForm.state === '完成')) && !logForm.note.trim())">保存记录</button>
            </form>
            <template v-if="logFor(activeTask, logDate)">
              <button class="text-link" :disabled="busy" @click="history ? history = null : showHistory(activeTask!)">{{ history ? '收起修改历史' : '查看修改历史' }}</button>
              <ul v-if="history" class="plan-history"><li v-for="entry in history" :key="entry.revision">
                <b>第 {{ entry.revision }} 版 · {{ label(entry.state) }}</b><span>{{ displayTime(entry.updated_at) }}</span>
                <span v-if="entry.answer != null">{{ entry.answer ? '是' : '否' }}</span>
                <span v-if="entry.amount != null">{{ entry.amount }} {{ entry.unit }}</span>
                <span v-if="entry.systolic != null">{{ entry.systolic }}/{{ entry.diastolic }} mmHg</span><span>{{ entry.note }}</span>
              </li></ul>
            </template>
          </template>
          <p v-if="error" class="message error" role="alert">{{ error }} <button v-if="recovery" class="text-link" @click="recovery()">重试</button></p>
        </div>
      </PlanSheet>
    </template>
  </section>
</template>

<style scoped>
.plan-actions button[aria-pressed=true]{border:1px solid var(--accent, #2563eb);background:var(--accent-soft, #eef4ff);color:var(--accent-hover, #1d4ed8)}
.undo-toast{position:fixed;bottom:calc(76px + env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);z-index:30;background:#fff;border:1px solid var(--border-subtle, #e3e8f0);box-shadow:var(--shadow-md, 0 8px 24px rgba(15,23,42,.12));border-radius:12px;padding:4px 16px;white-space:nowrap}
.plan-center,.plan-stack,.plan-task{display:grid;gap:12px;min-width:0}
.plan-center{--plan-gap:14px;--plan-control:40px;--plan-radius:16px;--plan-muted:var(--text-muted, #7b8496);--plan-title:17px;--plan-body:14px;font-size:var(--plan-body);padding-bottom:16px;overflow-wrap:anywhere}
.plan-center .card{margin:0;border-radius:var(--plan-radius);padding:var(--plan-gap);min-width:0}
.plan-center h2,.plan-center h3,.plan-center p{margin:0}
.plan-center h2{font-size:var(--plan-title);font-weight:600}
.plan-center h3{font-size:15px;font-weight:600}
.plan-center label{display:grid;gap:5px;min-width:0}
.plan-center input,.plan-center select,.plan-center textarea{width:100%;min-width:0}
.plan-center .muted{color:var(--plan-muted)}
.plan-center button,.plan-center input:not([type=checkbox]):not([type=radio]),.plan-center select{min-height:var(--plan-control)}
.plan-tabs,.plan-heading,.plan-actions{display:flex;align-items:center;gap:8px;min-width:0}
.plan-tabs{border-radius:12px;padding:3px;background:var(--bg-subtle, #f1f4f9)}
.plan-tabs button{flex:1;justify-content:center;border:0;background:transparent;color:var(--text-secondary, #4e5969)}
.plan-tabs button[aria-current]{color:var(--accent, #2563eb);background:#fff;border-radius:9px;font-weight:600}
.plan-heading{justify-content:space-between}
.plan-heading>div{min-width:0}
.plan-actions{flex-wrap:wrap}
.plan-hero{display:grid;gap:10px;background:linear-gradient(155deg,#ffffff 52%,#f1f6ff 100%);border:1px solid #e3ecfb;transition:background .25s ease,border-color .25s ease}
.plan-hero.is-all-done{background:linear-gradient(150deg,#ffffff 44%,#ecfdf5 100%);border-color:#a7f3d0}
.plan-hero-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.plan-center .hero-weekly-link{display:inline-flex;align-items:center;gap:4px;min-height:26px;padding:2px 9px;border-radius:999px;border:1px solid #dbe6fb;background:rgba(255,255,255,.88);color:var(--accent, #2563eb);font-size:12px;font-weight:600;white-space:nowrap}
.plan-center .hero-weekly-link:hover:not(:disabled){background:#eff6ff;border-color:#93c5fd;filter:none}
.plan-hero p{margin-top:3px;color:var(--text-secondary, #4e5969);font-size:13px}
.hero-done-copy{display:inline-flex;align-items:center;gap:5px;color:#047857 !important;font-weight:600}
.hero-progress-track{width:100%;height:7px;border-radius:999px;background:#e6ecf5;overflow:hidden}
.hero-progress-fill{height:100%;border-radius:999px;background:var(--accent, #2563eb);transition:width .35s ease,background-color .25s ease}
.hero-progress-fill.is-done{background:#10b981}
.hero-rate{display:grid;text-align:right;color:var(--accent, #2563eb)}
.hero-rate.is-done{color:#059669}
.hero-rate strong{font-size:26px;line-height:1.1;font-weight:750;font-variant-numeric:tabular-nums}
.hero-rate small{font-size:11px;color:var(--text-muted, #7b8496)}
.plan-summary{display:flex;align-items:center;gap:8px;justify-content:space-between;flex-wrap:wrap;border-top:1px solid var(--border-subtle, #e3e8f0);padding-top:10px}
.plan-summary span{display:grid;gap:2px;font-size:11px;color:var(--text-muted, #7b8496)}
.plan-summary b{color:var(--text-primary, #141824);font-size:14px}
.goal-meta,.task-result,.due-hint{font-size:12px;color:var(--text-secondary, #4e5969)}
.plan-note-brief{font-size:13px;color:var(--text-secondary, #4e5969);line-height:1.5;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.due-hint{display:inline-flex;align-items:center;gap:3px;color:var(--tone-warn-fg, #b45309)}
.task-group summary{list-style:none;display:flex;align-items:center;justify-content:space-between;cursor:pointer;min-height:32px;padding:2px 2px 6px;font-size:13px;font-weight:600;color:var(--text-secondary, #4e5969)}
.task-group summary::-webkit-details-marker{display:none}
.task-group-title{display:inline-flex;align-items:center;gap:6px}
.task-group-count{display:inline-flex;align-items:center;justify-content:center;min-width:19px;height:19px;padding:0 6px;border-radius:999px;background:#eef2f8;color:var(--text-secondary, #4e5969);font-size:11px;font-weight:650}
.task-group-chevron{color:var(--text-muted, #7b8496);transition:transform .18s ease}
.task-group[open] .task-group-chevron{transform:rotate(180deg)}
.today-bottom-actions{display:flex;align-items:center;gap:8px;padding-top:4px}
.today-add-btn{flex:1}
.today-tpl-btn{flex:none;padding:0 14px}
.task-list{display:grid;gap:8px}
.plan-center .compact-task{padding:10px 12px;gap:6px}
.task-main{display:flex;align-items:baseline;flex-wrap:wrap;gap:3px 8px}
.task-main h3{width:100%;font-size:14px}
.plan-center .task-title{display:block;min-height:0;color:inherit;border:0;background:none;padding:0;text-align:left;font-weight:inherit;overflow-wrap:anywhere}
.task-action{flex:none;padding:6px 12px;white-space:nowrap;font-size:12px;min-width:54px}
.plan-calendar{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:4px;text-align:center}
.plan-calendar button{position:relative;min-width:0;min-height:42px;padding:2px;justify-content:center;border:0;background:var(--bg-subtle, #f1f4f9);border-radius:10px;color:var(--text-primary, #141824);font-weight:500}
.plan-calendar button[aria-pressed=true]{background:var(--accent, #2563eb);color:#fff}
.plan-calendar button.outside{opacity:.48}
.calendar-weekday,.plan-empty{color:var(--text-muted, #7b8496)}
.plan-calendar button span{position:absolute;bottom:4px;width:5px;height:5px;border-radius:50%}
.calendar-legend{display:flex;flex-wrap:wrap;gap:4px 12px;color:var(--plan-muted);font-size:11px}.calendar-legend span::before{content:'';display:inline-block;width:6px;height:6px;border-radius:50%;margin-right:4px}
.plan-calendar .done span,.calendar-legend .done::before{background:#10b981}
.plan-calendar .recorded span,.calendar-legend .recorded::before{background:#3b82f6}
.plan-calendar .pending span,.calendar-legend .pending::before{background:#f59e0b}
.plan-calendar .scheduled span,.calendar-legend .scheduled::before{background:#94a3b8}
.plan-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.plan-back{justify-self:start}
.plan-detail-button{display:grid;gap:3px;justify-items:start;justify-content:start;justify-self:start;width:100%;text-align:left;background:transparent;border:0;padding:0;color:inherit}
.plan-detail-button span,.plan-history span{display:block;color:var(--text-muted, #7b8496);font-size:12px}
.plan-history{display:grid;gap:8px;margin:0;padding-left:20px}
.plan-task form{padding:10px 0}
.plan-center h2 svg{vertical-align:text-bottom}

/* Follow-up countdown banner */
.plan-followup-banner{display:grid;gap:6px;background:linear-gradient(145deg,#ffffff 50%,#f0f7ff 100%);border:1px solid #dbeafe}
.plan-followup-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.plan-followup-pill{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;font-size:12px;font-weight:600}
.plan-followup-pill.is-info{background:#eff6ff;color:#1d4ed8}
.plan-followup-pill.is-warn{background:#fef3c7;color:#92400e}
.plan-followup-pill.is-danger{background:#fee2e2;color:#b91c1c}
.plan-center .plan-followup-link{min-height:0;padding:2px 4px;font-size:12.5px}
.plan-followup-title{font-size:15px;font-weight:650;color:var(--text-primary, #141824);line-height:1.4}
.plan-followup-meta{font-size:12px;color:var(--text-secondary, #4e5969);line-height:1.45}

/* Report-driven smart empty-state / action pack */
.plan-smart-pack{display:grid;gap:12px;background:#ffffff;border:1px solid #dbeafe}
.plan-smart-head{display:grid;gap:4px}
.plan-smart-badge{display:inline-flex;align-items:center;gap:4px;justify-self:start;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:600;background:#eff6ff;color:#1d4ed8}
.plan-smart-sub{font-size:12.5px;color:var(--text-muted, #7b8496);line-height:1.5}
.plan-smart-chips{display:flex;flex-wrap:wrap;gap:6px}
.plan-smart-chip{font-size:11.5px;padding:3px 8px;border-radius:8px;background:#fef2f2;color:#b91c1c;border:1px solid #fecaca;font-weight:500}
.plan-smart-list{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.plan-smart-list li{padding:9px 11px;border-radius:12px;background:#f8fafc;border:1px solid #e5eaf2}
.plan-smart-list li.is-followup{background:#f0f7ff;border-color:#bfdbfe}
.plan-center .plan-smart-list label{display:flex;align-items:flex-start;gap:10px;cursor:pointer}
.plan-center .plan-smart-list input[type=checkbox]{width:17px;height:17px;min-width:17px;margin-top:2px;flex:0 0 auto;accent-color:var(--accent, #2563eb)}
.plan-smart-item-body{display:grid;gap:2px;min-width:0}
.plan-smart-item-body b{font-size:13.5px;font-weight:600;color:var(--text-primary, #141824);line-height:1.4}
.plan-smart-item-body small{font-size:12px;color:var(--text-secondary, #4e5969);line-height:1.45}

/* One-tap circular check-off button */
.task-row-inner{align-items:center;gap:10px}
.task-row-inner .task-main{flex:1 1 auto}
.plan-center .plan-quick-check{width:28px;height:28px;min-width:28px;min-height:28px;flex:0 0 28px;padding:0;border-radius:50%;border:2px solid #cbd5e1;background:#ffffff;color:#ffffff;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;transition:background-color .15s ease,border-color .15s ease,transform .1s ease}
.plan-center .plan-quick-check:hover:not(:disabled){border-color:var(--accent, #2563eb);background:#eff6ff}
.plan-center .plan-quick-check:active:not(:disabled){transform:scale(0.92)}
.plan-center .plan-quick-check.is-done{border-color:#10b981;background:#10b981;color:#ffffff}
.compact-task.is-completed .task-title{color:var(--text-muted, #7b8496);text-decoration:line-through;text-decoration-color:#cbd5e1}

/* Note / reason inline wheel */
.note-field-block{display:grid;gap:5px;min-width:0}
.note-field-label{font-size:13px;color:var(--text-primary, #141824)}

/* My Plans Redesigned Cards & Controls */
.my-plan-toolbar{display:flex;align-items:center;gap:8px}
.my-plan-add{flex:1}
.my-plan-tpl{flex:none;padding:0 14px}
.my-plan-filters{display:flex;align-items:center;gap:6px;overflow-x:auto;padding:2px 0;scrollbar-width:none}
.my-plan-filters::-webkit-scrollbar{display:none}
.plan-center .my-plan-filters button{flex:0 0 auto;min-height:32px;padding:4px 12px;border-radius:999px;border:1px solid #e2e8f0;background:#ffffff;color:var(--text-secondary, #4e5969);font-size:12.5px;font-weight:550;gap:5px}
.plan-center .my-plan-filters button small{font-size:11px;opacity:.75}
.plan-center .my-plan-filters button.active{border-color:var(--accent, #2563eb);background:var(--accent-soft, #eef4ff);color:var(--accent, #2563eb);font-weight:650}
.my-plan-empty{display:grid;gap:4px;text-align:center;padding:24px 16px}
.my-plan-group-head{display:flex;align-items:baseline;justify-content:space-between;padding:0 2px}
.my-plan-group-head h3{font-size:13.5px;font-weight:650;color:var(--text-secondary, #4e5969)}
.my-plan-card{display:grid;gap:10px;transition:opacity .15s ease}
.my-plan-card.is-dimmed{opacity:.82}
.my-plan-card-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.my-plan-title-area{display:grid;gap:6px;min-width:0}
.my-plan-title{font-size:15px;font-weight:650;color:var(--text-primary, #141824);line-height:1.35;overflow-wrap:anywhere}
.my-plan-chips{display:flex;align-items:center;flex-wrap:wrap;gap:5px}
.my-plan-kind-chip,.my-plan-status-chip,.my-plan-freq-chip{display:inline-flex;align-items:center;padding:2px 7px;border-radius:6px;font-size:11px;font-weight:600;white-space:nowrap}
.my-plan-kind-chip{background:#f1f5f9;color:#475569}
.my-plan-freq-chip{background:#f8fafc;color:#64748b;border:1px solid #e7edf5;font-weight:500}
.my-plan-status-chip.is-active{background:#dcfce7;color:#15803d}
.my-plan-status-chip.is-upcoming{background:#eff6ff;color:#1d4ed8}
.my-plan-status-chip.is-paused{background:#fef3c7;color:#b45309}
.my-plan-status-chip.is-ended{background:#f1f5f9;color:#64748b}
.my-plan-ratio{flex:none;font-size:13px;font-weight:700;color:var(--accent, #2563eb);font-variant-numeric:tabular-nums;padding:2px 8px;border-radius:999px;background:#f0f5ff}
.my-plan-bar{width:100%;height:5px;border-radius:999px;background:#edf1f7;overflow:hidden}
.my-plan-bar-fill{height:100%;border-radius:999px;background:var(--accent, #2563eb);transition:width .25s ease}
.my-plan-bar-fill.is-full{background:#10b981}
.my-plan-meta-row{display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px;font-size:12px;color:var(--text-secondary, #4e5969)}
.my-plan-meta-row b{color:var(--text-primary, #141824);font-weight:600}
.my-plan-footer{display:flex;align-items:center;justify-content:space-between;gap:8px;padding-top:9px;border-top:1px solid #eef1f6}
.plan-center .my-plan-detail-toggle{min-height:30px;padding:3px 6px 3px 0;border:0;background:transparent;color:var(--text-secondary, #4e5969);font-size:12.5px;font-weight:550;gap:4px}
.plan-center .my-plan-detail-toggle:hover{color:var(--accent, #2563eb);filter:none}
.my-plan-chevron{transition:transform .18s ease}
.my-plan-chevron.is-open{transform:rotate(180deg)}
.my-plan-quick-ops{display:inline-flex;align-items:center;gap:6px}
.plan-center .my-plan-op-btn{min-height:30px;padding:4px 10px;border-radius:8px;border:1px solid #e2e8f0;background:#f8fafd;color:var(--text-primary, #141824);font-size:12px;font-weight:550;gap:4px}
.plan-center .my-plan-op-btn:hover:not(:disabled){border-color:#bfdbfe;background:#eff6ff;color:#1d4ed8;filter:none}
.plan-center .my-plan-op-btn.is-resume{border-color:#a7f3d0;background:#ecfdf5;color:#047857}
.plan-center .my-plan-op-more{width:30px;height:30px;min-width:30px;min-height:30px;padding:0;border-radius:8px;border:1px solid #e2e8f0;background:#ffffff;color:var(--text-muted, #7b8496)}
.my-plan-drawer{display:grid;gap:9px;padding:11px 12px;border-radius:12px;background:#f8fafd;border:1px solid #e7edf6;font-size:12.5px}
.my-plan-drawer-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.my-plan-drawer-grid > div{display:grid;gap:2px}
.my-plan-drawer-grid small{font-size:11px;color:var(--text-muted, #7b8496)}
.my-plan-drawer-grid b{font-size:12.5px;color:var(--text-primary, #141824);font-weight:600}
.my-plan-drawer-note{color:var(--text-secondary, #4e5969);line-height:1.55}

/* Starter Template Library ("试试做一个小计划") */
.tpl-root{display:grid;gap:12px;min-width:0}
.tpl-hero{display:grid;gap:8px;background:linear-gradient(150deg,#ffffff 46%,#eef5ff 100%);border:1px solid #dbeafe}
.tpl-hero-badge{display:inline-flex;align-items:center;gap:4px;justify-self:start;padding:2px 9px;border-radius:999px;background:#eff6ff;color:var(--accent, #2563eb);font-size:11.5px;font-weight:600}
.tpl-hero-sub{font-size:12.5px;line-height:1.55;color:var(--text-secondary, #4e5969)}
.tpl-cycle-row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;padding-top:4px;font-size:12px;color:var(--text-muted, #7b8496)}
.tpl-cycle-pills{display:inline-flex;gap:4px;padding:3px;border-radius:10px;background:rgba(241,244,249,.95)}
.plan-center .tpl-cycle-pills button{min-height:28px;padding:3px 10px;border:0;border-radius:7px;background:transparent;color:var(--text-secondary, #4e5969);font-size:12px;font-weight:550}
.plan-center .tpl-cycle-pills button.active{background:#ffffff;color:var(--accent, #2563eb);font-weight:650;box-shadow:0 1px 3px rgba(15,23,42,.08)}
.tpl-applied-banner{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px 10px;padding:10px 13px;border-radius:12px;background:#ecfdf5;border:1px solid #a7f3d0;color:#065f46;font-size:12.5px;font-weight:600}
.plan-center .tpl-applied-banner .text-link{min-height:0;font-size:12.5px;color:#047857}
.tpl-cat-tabs{display:flex;align-items:center;gap:6px;overflow-x:auto;padding:2px 0;scrollbar-width:none}
.tpl-cat-tabs::-webkit-scrollbar{display:none}
.plan-center .tpl-cat-tabs button{flex:0 0 auto;min-height:32px;padding:4px 13px;border-radius:999px;border:1px solid #e2e8f0;background:#ffffff;color:var(--text-secondary, #4e5969);font-size:12.5px;font-weight:550}
.plan-center .tpl-cat-tabs button.active{border-color:var(--accent, #2563eb);background:var(--accent-soft, #eef4ff);color:var(--accent, #2563eb);font-weight:650}
.tpl-list{display:grid;gap:10px}
.tpl-card{display:grid;gap:7px}
.tpl-card-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.tpl-card-badges{display:inline-flex;align-items:center;flex-wrap:wrap;gap:5px}
.tpl-kind-chip,.tpl-tag-chip,.tpl-inuse-chip{display:inline-flex;align-items:center;padding:2px 7px;border-radius:6px;font-size:11px;font-weight:600}
.tpl-kind-chip{background:#eff6ff;color:#1d4ed8}
.tpl-tag-chip{background:#f1f5f9;color:#475569;font-weight:550}
.tpl-inuse-chip{background:#ecfdf5;color:#047857}
.tpl-cycle-hint{font-size:11.5px;color:var(--text-muted, #7b8496);font-variant-numeric:tabular-nums}
.tpl-card-title{font-size:15px;font-weight:650;color:var(--text-primary, #141824);line-height:1.35}
.tpl-card-desc{font-size:12.5px;line-height:1.5;color:var(--text-secondary, #4e5969)}
.tpl-card-actions{display:flex;align-items:center;gap:8px;padding-top:4px}
.plan-center .tpl-apply-btn{flex:1;min-height:36px;padding:6px 12px;border-radius:10px;border:1px solid #bfdbfe;background:#eff6ff;color:var(--accent, #2563eb);font-size:13px;font-weight:650;gap:5px}
.plan-center .tpl-apply-btn:hover:not(:disabled){background:var(--accent, #2563eb);border-color:var(--accent, #2563eb);color:#ffffff;filter:none}
.plan-center .tpl-apply-btn.is-done{border-color:#a7f3d0;background:#ecfdf5;color:#047857}
.plan-center .tpl-custom-btn{flex:none;min-height:36px;padding:6px 12px;border-radius:10px;border:1px solid #e2e8f0;background:#ffffff;color:var(--text-secondary, #4e5969);font-size:12.5px;font-weight:550}
.plan-center .tpl-custom-btn:hover:not(:disabled){border-color:#cbd5e1;background:#f8fafc;color:var(--text-primary, #141824);filter:none}

/* Bottom Sheet 3-Card Plan Creation Chooser */
.choose-sheet-list{display:grid;gap:10px;padding-top:4px}
.choose-featured-wrap{display:grid;gap:6px}
.plan-center .choose-option-card{width:100%;display:flex;align-items:center;gap:12px;padding:13px 14px;border-radius:15px;border:1px solid #e5eaf3;background:#ffffff;text-align:left;color:var(--text-primary, #141824);transition:border-color .15s ease,background-color .15s ease,transform .1s ease}
.plan-center .choose-option-card:hover:not(:disabled){border-color:#bfd4fa;background:#f8fbff;filter:none}
.plan-center .choose-option-card:active:not(:disabled){transform:scale(0.985)}
.plan-center .choose-option-card.is-featured{background:linear-gradient(145deg,#ffffff 35%,#eef5ff 100%);border-color:#c8ddff}
.choose-icon{width:42px;height:42px;border-radius:12px;display:inline-flex;align-items:center;justify-content:center;flex:none}
.choose-icon.is-blue{background:#dbeafe;color:#1d4ed8}
.choose-icon.is-green{background:#dcfce7;color:#15803d}
.choose-icon.is-slate{background:#f1f5f9;color:#475569}
.choose-copy{flex:1;min-width:0;display:grid;gap:3px}
.choose-title-row{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.choose-copy strong{font-size:14.5px;font-weight:650;color:var(--text-primary, #141824);line-height:1.3}
.choose-copy small{font-size:12px;line-height:1.45;color:var(--text-secondary, #4e5969)}
.choose-rec-pill{display:inline-flex;align-items:center;padding:1px 7px;border-radius:999px;background:#2563eb;color:#ffffff;font-size:10.5px;font-weight:650}
.choose-arrow{flex:none;color:var(--text-muted, #7b8496)}
.plan-center .choose-sub-link{justify-self:start;min-height:28px;padding:2px 6px;border:0;background:transparent;color:var(--accent, #2563eb);font-size:12px;font-weight:550}
.plan-center .choose-sub-link:hover{text-decoration:underline;filter:none}
</style>
