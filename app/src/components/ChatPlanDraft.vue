<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Calendar, Check, RefreshCw, Sparkles, X } from 'lucide-vue-next'

type GoalKind = '日常活动' | '饮食习惯' | '作息规律' | '健康记录'
type AbilityKind = 'unsure' | 'comfortable' | 'limited'
type PreferenceKind = 'morning' | 'evening' | 'flexible'

type FactSource = {
  id: string
  name: string
  subject?: string
  source_kind?: string
  clinical_review?: string
}

type DraftTask = {
  id: string
  title: string
  kind: string
  start: string
  end: string
  note: string
  basis: string
  limits?: string
  completion?: string
  input_mode: string
  target_amount?: number | null
  target_unit?: string | null
  weekdays: number | null
  reminder_time: string | null
  once?: boolean
  allocated_minutes?: number
  structured_fact_ids?: string[]
  selected: boolean
}

type DraftResponse = {
  id: number
  state: 'draft' | 'confirmed'
  model: string | null
  goal: GoalKind
  tasks: Omit<DraftTask, 'selected'>[]
  timing_constraints?: {
    daily_minutes?: number | null
    weekly_days?: number
    relative_windows?: string[]
    shift_based?: boolean
    avoid_load?: boolean
    needs_confirmation?: string[]
  }
  structured_fact_sources?: FactSource[]
  plan_ids?: number[]
}

const props = defineProps<{
  memberId: number
  memberName: string
  promptText: string
  sourceMessageId?: number
  localOnly?: boolean
  modelDestination?: string
  replyMode: 'ai' | 'local'
  initialDraft?: DraftResponse | null
  superseded?: boolean
  request: (path: string, init?: RequestInit) => Promise<any>
}>()

const emit = defineEmits<{
  openWizard: []
  openPlans: []
  confirmed: []
  dismiss: []
}>()

const WEEKDAYS = [
  { bit: 1, label: '一' },
  { bit: 2, label: '二' },
  { bit: 4, label: '三' },
  { bit: 8, label: '四' },
  { bit: 16, label: '五' },
  { bit: 32, label: '六' },
  { bit: 64, label: '日' },
]

function inferGoal(text: string): GoalKind {
  if (/作息|睡眠|睡觉|早睡|入睡|熬夜|午休|轮班/.test(text) && !/饮食|吃饭|运动|锻炼|散步|跑步/.test(text)) return '作息规律'
  if (/饮食|吃饭|早餐|午餐|晚餐|清淡|少油|少盐|蔬菜|减脂餐|控糖餐|喝水|饮水/.test(text)) return '饮食习惯'
  if (/记录|核对|复查|清单|监测|测量|打卡/.test(text) && !/运动|锻炼|散步|走路|跑步|饮食|睡眠/.test(text)) return '健康记录'
  return '日常活动'
}

function inferPreference(text: string): PreferenceKind {
  if (/轮班|倒班|夜班|班次不固定|不固定|灵活/.test(text)) return 'flexible'
  if (/早[上晨饭餐]|清晨|上午|起床/.test(text)) return 'morning'
  if (/晚[上饭餐]|下班|睡前|傍晚|夜间/.test(text)) return 'evening'
  return 'flexible'
}

function inferCycleDays(text: string): 7 | 14 | 28 {
  if (/28\s*天|四周|4\s*周|一个月|1\s*个月/.test(text)) return 28
  if (/14\s*天|两周|2\s*周|半个月/.test(text)) return 14
  return 7
}

function inferRestricted(text: string): { ability: AbilityKind; restricted: boolean } {
  if (/旧伤|膝盖|膝部|腰疼|腰痛|关节|痛|不适|受限|医生要求|不宜|避免负重|不能剧烈|刚手术|恢复期/.test(text)) {
    return { ability: 'limited', restricted: true }
  }
  return { ability: 'comfortable', restricted: false }
}

function newRequestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(12))
  return 'chatplan_' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
}

const goal = ref<GoalKind>(inferGoal(props.promptText))
const preference = ref<PreferenceKind>(inferPreference(props.promptText))
const cycleDays = ref<7 | 14 | 28>(inferCycleDays(props.promptText))
const inferred = inferRestricted(props.promptText)
const ability = ref<AbilityKind>(inferred.ability)
const restricted = ref<boolean>(inferred.restricted)

const useContext = ref(true)
const useExisting = ref(true)
const useArchive = ref(true)
const manualAvailable = ref(false)
const reportChoices = ref<{ id: number; name: string; report_date: string | null }[]>([])
const selectedReportIds = ref<number[]>([])

const generating = ref(false)
const confirming = ref(false)
const error = ref('')
const draft = ref<DraftResponse | null>(props.initialDraft ?? null)
const editableTasks = ref<DraftTask[]>(
  (props.initialDraft?.tasks || []).map(item => ({ ...item, selected: true })),
)
const rejected = ref(false)
const confirmedCount = ref(props.initialDraft?.plan_ids?.length || props.initialDraft?.tasks?.length || 0)

const canUseAI = computed(() => !props.localOnly && props.replyMode === 'ai' && !!props.modelDestination)
const selectedTasks = computed(() => editableTasks.value.filter(t => t.selected))

watch(() => props.initialDraft, next => {
  if (!next) return
  draft.value = next
  editableTasks.value = (next.tasks || []).map(item => ({ ...item, selected: true }))
  confirmedCount.value = next.plan_ids?.length || next.tasks?.length || 0
})

async function loadSources() {
  try {
    const res = await props.request(`/members/${props.memberId}/plan-wizard/sources`)
    manualAvailable.value = !!res?.manual_available
    reportChoices.value = Array.isArray(res?.reports) ? res.reports.slice(0, 3) : []
    useArchive.value = manualAvailable.value
  } catch {
    manualAvailable.value = false
    reportChoices.value = []
    useArchive.value = false
  }
}

onMounted(() => { void loadSources() })
watch(() => props.memberId, () => {
  draft.value = null
  editableTasks.value = []
  rejected.value = false
  confirmedCount.value = 0
  error.value = ''
  void loadSources()
})

async function generateDraft(withModel: boolean) {
  if (generating.value || confirming.value) return
  generating.value = true
  error.value = ''
  rejected.value = false
  try {
    const body: Record<string, unknown> = {
      request_key: newRequestKey(),
      goal: goal.value,
      use_archive: useArchive.value && manualAvailable.value,
      use_existing: useExisting.value,
      use_context: useContext.value,
      context_focus: props.promptText.slice(0, 200),
      ...(props.sourceMessageId ? { source_message_id: props.sourceMessageId } : {}),
      report_ids: selectedReportIds.value.slice(0, 3),
      ability: ability.value,
      restricted: restricted.value,
      preference: preference.value,
      cycle_days: cycleDays.value,
      intensity: 'light',
      use_model: withModel && canUseAI.value,
      destination: withModel && canUseAI.value ? (props.modelDestination || '') : '',
    }
    const res: DraftResponse = await props.request(`/members/${props.memberId}/plan-wizard/drafts`, {
      method: 'POST',
      body: JSON.stringify(body),
    })
    draft.value = res
    editableTasks.value = (res.tasks || []).map(item => ({
      ...item,
      selected: true,
    }))
  } catch (e) {
    error.value = (e as Error).message || '生成计划草稿失败，请重试或改用本地生成。'
  } finally {
    generating.value = false
  }
}

function toggleWeekday(task: DraftTask, bit: number) {
  if (task.once) return
  const current = task.weekdays ?? 127
  const next = (current & bit) ? (current ^ bit) : (current | bit)
  task.weekdays = next === 0 ? bit : next
}

function hasWeekday(task: DraftTask, bit: number) {
  if (task.weekdays === null || task.weekdays === undefined) return true
  return (task.weekdays & bit) !== 0
}

async function confirmDraft() {
  if (!draft.value || confirming.value || !selectedTasks.value.length) return
  confirming.value = true
  error.value = ''
  try {
    const items = selectedTasks.value.map(task => ({
      id: task.id,
      title: task.title.trim(),
      note: task.note.trim(),
      start: task.start,
      end: task.end,
      weekdays: task.once ? null : task.weekdays,
      reminder_time: task.reminder_time || null,
      ...(task.target_amount ? { target_amount: task.target_amount } : {}),
    }))
    const res: DraftResponse = await props.request(
      `/members/${props.memberId}/plan-wizard/drafts/${draft.value.id}/confirm`,
      {
        method: 'POST',
        body: JSON.stringify({ items }),
      },
    )
    draft.value = res
    confirmedCount.value = res.plan_ids?.length || items.length
    emit('confirmed')
  } catch (e) {
    error.value = (e as Error).message || '确认创建计划失败，请核对日期和内容后重试。'
  } finally {
    confirming.value = false
  }
}

function rejectDraft() {
  rejected.value = true
  draft.value = null
  editableTasks.value = []
  error.value = ''
}
</script>

<template>
  <section class="chat-plan-draft" aria-label="对话内健康计划草稿">
    <header class="chat-plan-draft-head">
      <div class="chat-plan-draft-title">
        <Calendar :size="16" />
        <strong>个体化健康计划草稿 · {{ memberName }}</strong>
      </div>
      <button type="button" class="text-link" @click="emit('openWizard')">打开完整计划向导</button>
    </header>

    <div v-if="superseded && draft?.state !== 'confirmed'" class="chat-plan-rejected">
      <p>此草稿已由下方更新后的计划草稿替代。</p>
    </div>

    <div v-else-if="draft?.state === 'confirmed'" class="chat-plan-confirmed" role="status">
      <p><Check :size="15" /> 已确认并创建 <strong>{{ confirmedCount }}</strong> 项健康计划，已接入每日打卡、日历与周复盘。</p>
      <div class="chat-plan-actions">
        <button type="button" class="primary" @click="emit('openPlans')">前往「计划」打卡</button>
      </div>
    </div>

    <div v-else-if="rejected" class="chat-plan-rejected">
      <p>已取消本次草稿，未写入健康计划。</p>
      <div class="chat-plan-actions">
        <button type="button" class="secondary" @click="rejected = false">重新整理草稿</button>
        <button type="button" class="text-link" @click="emit('dismiss')">收起</button>
      </div>
    </div>

    <template v-else-if="!draft">
      <p class="chat-plan-summary">
        已从你的需求自动识别目标与约束，生成草稿后可逐项修改、拒绝或确认；<strong>未经确认不会生效</strong>。
      </p>
      <div class="chat-plan-quick-fields">
        <label>目标类别
          <select v-model="goal" :disabled="generating">
            <option value="日常活动">日常活动</option>
            <option value="饮食习惯">饮食习惯</option>
            <option value="作息规律">作息规律</option>
            <option value="健康记录">健康记录</option>
          </select>
        </label>
        <label>周期
          <select v-model.number="cycleDays" :disabled="generating">
            <option :value="7">7 天</option>
            <option :value="14">14 天</option>
            <option :value="28">28 天</option>
          </select>
        </label>
        <label>偏好时段
          <select v-model="preference" :disabled="generating">
            <option value="flexible">灵活/随班次</option>
            <option value="morning">早上</option>
            <option value="evening">晚上</option>
          </select>
        </label>
      </div>
      <div class="chat-plan-auth-checks">
        <label><input v-model="useContext" type="checkbox" :disabled="generating"> 结合已授权健康档案与长期记忆（执行限制、作息、偏好等）</label>
        <label><input v-model="useExisting" type="checkbox" :disabled="generating"> 避开近期已有计划，避免重复</label>
        <label v-if="manualAvailable"><input v-model="useArchive" type="checkbox" :disabled="generating"> 参考已确认的历史健康指标</label>
        <label v-if="goal === '日常活动'"><input v-model="restricted" type="checkbox" :disabled="generating"> 存在活动受限或医生要求避免负重（仅生成温和/记录类任务）</label>
      </div>
      <details v-if="canUseAI" class="auth-details">
        <summary>查看授权详情</summary>
        <p style="overflow-wrap:anywhere">接收服务：{{ modelDestination }}；仅发送你勾选的去标识化健康资料用于从低风险候选中生成计划草稿。</p>
      </details>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="chat-plan-actions">
        <button v-if="canUseAI" type="button" class="primary" :disabled="generating" @click="generateDraft(true)">
          <Sparkles :size="15" />{{ generating ? '正在生成个体化草稿…' : 'AI 生成计划草稿' }}
        </button>
        <button type="button" :class="canUseAI ? 'secondary' : 'primary'" :disabled="generating" @click="generateDraft(false)">
          {{ generating && !canUseAI ? '正在整理本地草稿…' : '仅本地生成草稿' }}
        </button>
        <button type="button" class="text-link" :disabled="generating" @click="emit('dismiss')">暂不需要</button>
      </div>
    </template>

    <template v-else>
      <div class="chat-plan-meta">
        <span>{{ draft.model ? `AI 草稿（${draft.model}）` : '本地规则草稿' }} · 目标：{{ draft.goal }} · 待确认</span>
      </div>
      <div v-if="draft.structured_fact_sources?.length" class="chat-plan-facts">
        <strong>已结合的档案与执行限制：</strong>
        <span v-for="fact in draft.structured_fact_sources" :key="fact.id" class="chat-plan-fact-chip">
          {{ fact.name }}
        </span>
      </div>
      <ul v-if="draft.timing_constraints?.needs_confirmation?.length" class="chat-plan-warnings">
        <li v-for="(warn, idx) in draft.timing_constraints.needs_confirmation" :key="idx">{{ warn }}</li>
      </ul>

      <div class="chat-plan-task-list">
        <article v-for="task in editableTasks" :key="task.id" class="chat-plan-task" :class="{ unchecked: !task.selected }">
          <div class="chat-plan-task-top">
            <label class="chat-plan-task-check">
              <input v-model="task.selected" type="checkbox" :disabled="confirming">
              <span class="chat-plan-kind">{{ task.kind }}</span>
            </label>
            <input v-model="task.title" class="chat-plan-title-input" maxlength="100" :disabled="!task.selected || confirming" aria-label="计划名称">
          </div>
          <div class="chat-plan-dates">
            <label>开始 <input v-model="task.start" type="date" :disabled="!task.selected || confirming"></label>
            <label>结束 <input v-model="task.end" type="date" :disabled="!task.selected || confirming"></label>
            <label v-if="!task.once">提醒 <input v-model="task.reminder_time" type="time" :disabled="!task.selected || confirming"></label>
          </div>
          <div v-if="!task.once" class="chat-plan-weekdays" role="group" aria-label="每周执行日">
            <span>执行日：</span>
            <button v-for="day in WEEKDAYS" :key="day.bit" type="button" class="weekday-pill"
              :class="{ active: hasWeekday(task, day.bit) }" :disabled="!task.selected || confirming"
              @click="toggleWeekday(task, day.bit)">周{{ day.label }}</button>
          </div>
          <label class="chat-plan-note-label">执行说明
            <textarea v-model="task.note" rows="2" maxlength="500" :disabled="!task.selected || confirming"></textarea>
          </label>
          <p class="chat-plan-basis">{{ task.basis }} {{ task.limits || '' }}</p>
        </article>
      </div>

      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="chat-plan-actions">
        <button type="button" class="primary" :disabled="confirming || !selectedTasks.length" @click="confirmDraft">
          <Check :size="15" />{{ confirming ? '正在保存计划…' : `确认并创建计划（${selectedTasks.length}）` }}
        </button>
        <button type="button" class="secondary" :disabled="confirming" @click="draft = null; error = ''">
          <RefreshCw :size="14" />修改条件重新生成
        </button>
        <button type="button" class="text-link" :disabled="confirming" @click="rejectDraft">
          <X :size="14" />暂不创建
        </button>
      </div>
    </template>
  </section>
</template>
