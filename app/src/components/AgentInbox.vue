<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

type Subscription = { followups: boolean; reviews: boolean; report_changes: boolean; lead_days: number; quiet_from: string | null; quiet_until: string | null }
type Preference = { state: 'pending' | 'accepted' | 'rejected'; kind: string; reminder_time: string; revision: number }
type Card = { id: number; kind: 'weekly' | 'followup' | 'report'; version: string; event_id: number; skill_version?: string
  followup_id?: number; title?: string; date?: string; week?: string; end?: string; report_id?: number; source_note?: string; conditions?: string
  totals?: { done: number; total: number; blank: number }; preference?: Preference }
type Inbox = { subscription: Subscription; cards: Card[]; enabled?: boolean; permissions: { read: boolean; write: boolean; supervise: boolean } }
const props = defineProps<{ memberId: number; canRead: boolean; canSupervise: boolean; canPrepare: boolean
  request: (path: string, options?: RequestInit) => Promise<any> }>()
const emit = defineEmits<{ prepare: [id: number]; followups: []; week: [date: string, cardId: number]; report: [id: number] }>()
const inbox = ref<Inbox>()
const settings = ref<Subscription>()
const editor = ref<{ card: Card; kind: string; time: string }>()
const error = ref('')
const busy = ref(false)
const base = computed(() => `/members/${props.memberId}/health-inbox`)
let generation = 0
let poll: ReturnType<typeof setInterval>

async function load() {
  if (busy.value || !props.memberId || (!props.canRead && !props.canSupervise)) return
  const current = ++generation
  try {
    const data: Inbox = await props.request(base.value)
    if (generation === current && data.subscription) inbox.value = data
  } catch (cause) {
    if (generation === current) {
      inbox.value = undefined
      settings.value = undefined
      editor.value = undefined
      error.value = (cause as Error).message
    }
  }
}

async function write(path: string, method: string, body: object) {
  if (busy.value) return
  const current = ++generation
  busy.value = true
  error.value = ''
  try {
    const data = await props.request(base.value + path, { method, body: JSON.stringify(body) })
    if (generation !== current) return
    if (data.subscription) inbox.value = data
    settings.value = undefined
    editor.value = undefined
  } catch (cause) {
    if (generation === current) error.value = (cause as Error).message
  } finally {
    busy.value = false
    void load()
  }
}

function saveSettings() {
  if (!settings.value || !inbox.value) return
  const perms = inbox.value.permissions
  void write('/subscription', 'PUT', { ...settings.value, followups: perms.read && settings.value.followups,
    report_changes: perms.read && settings.value.report_changes, reviews: perms.supervise && settings.value.reviews,
    quiet_from: settings.value.quiet_from || null, quiet_until: settings.value.quiet_until || null })
}
function editPreference(card: Card) {
  editor.value = { card, kind: card.preference?.kind || '运动', time: card.preference?.reminder_time || '' }
}
function savePreference() {
  if (!editor.value) return
  const { card, kind, time } = editor.value
  void write(`/cards/${card.id}/preference`, 'PUT', { kind, reminder_time: time, card_version: card.version,
    revision: card.preference?.revision || 0 })
}
function decide(card: Card, action: 'accept' | 'reject') {
  if (card.preference) void write(`/cards/${card.id}/preference`, 'POST', { action, revision: card.preference.revision })
}
watch(() => [props.memberId, props.canRead, props.canSupervise], () => {
  generation++
  inbox.value = undefined
  editor.value = undefined
  settings.value = undefined
  error.value = ''
  void load()
}, { immediate: true })
onMounted(() => { poll = setInterval(load, 20000); window.addEventListener('focus', load) })
onUnmounted(() => { generation++; clearInterval(poll); window.removeEventListener('focus', load) })
</script>

<template>
  <details v-if="(inbox || error) && (canRead || canSupervise)" class="agent-inbox" :class="{ 'is-empty': !inbox?.cards.length && !error }">
    <summary><span>健康任务</span><span v-if="inbox?.cards.length" class="inbox-badge">{{ inbox.cards.length }} 条待处理</span><small v-else-if="!error" class="inbox-quiet">暂无待办</small></summary>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <template v-if="inbox">
      <button v-if="inbox.enabled !== false" type="button" class="secondary" :disabled="busy" @click="settings = { ...inbox.subscription }">提醒设置</button>
      <p v-else class="muted">新提醒投递已暂停，已有任务仍可查看。</p>
      <form v-if="settings && inbox.enabled !== false" class="agent-inbox-form" @submit.prevent="saveSettings">
        <label v-if="inbox.permissions.read"><input v-model="settings.followups" type="checkbox">复查提醒</label>
        <label v-if="inbox.permissions.supervise"><input v-model="settings.reviews" type="checkbox">每周执行回顾</label>
        <label v-if="inbox.permissions.read"><input v-model="settings.report_changes" type="checkbox">报告修订提醒</label>
        <label v-if="settings.followups">复查提前天数<input v-model.number="settings.lead_days" type="number" min="0" max="7" required></label>
        <label>静默开始（北京时间）<input v-model="settings.quiet_from" type="time"></label>
        <label>静默结束（北京时间）<input v-model="settings.quiet_until" type="time"></label>
        <div class="agent-inbox-actions">
          <button type="submit" class="primary" :disabled="busy">保存提醒设置</button>
          <button type="button" class="secondary" @click="settings = undefined">取消</button>
        </div>
      </form>
      <p v-if="!inbox.cards.length" class="muted">暂无待处理任务。</p>
      <article v-for="card in inbox.cards" :key="card.id" class="agent-inbox-card">
        <template v-if="card.kind === 'weekly'">
          <h3>一周执行回顾</h3>
          <p>{{ card.week }} 至 {{ card.end }} · 完成 {{ card.totals?.done }}/{{ card.totals?.total }} 次，未填 {{ card.totals?.blank }} 次</p>
          <button type="button" class="secondary" @click="card.week && emit('week', card.week, card.id)">查看周报与下周草稿</button>
          <template v-if="inbox.permissions.read && inbox.permissions.write">
            <button v-if="!card.preference" type="button" class="secondary" @click="editPreference(card)">记录提醒偏好</button>
            <div v-else-if="card.preference.state === 'pending'" class="agent-inbox-form">
              <p>待确认偏好 · {{ card.preference.kind }} {{ card.preference.reminder_time }} 提醒</p>
              <div class="agent-inbox-actions">
                <button type="button" class="primary" :disabled="busy" @click="decide(card, 'accept')">记入健康记忆</button>
                <button type="button" class="secondary" :disabled="busy" @click="editPreference(card)">修改偏好</button>
                <button type="button" class="secondary" :disabled="busy" @click="decide(card, 'reject')">不保存</button>
              </div>
            </div>
            <p v-else>{{ card.preference.state === 'accepted' ? '已保存偏好，可用于下周草稿。' : '已跳过这条偏好。' }}</p>
          </template>
          <form v-if="editor?.card.id === card.id" class="agent-inbox-form" @submit.prevent="savePreference">
            <label>计划类型<select v-model="editor.kind"><option>运动</option><option>作息</option><option>饮食</option></select></label>
            <label>偏好的提醒时间<input v-model="editor.time" type="time" required></label>
            <div class="agent-inbox-actions">
              <button type="submit" class="primary" :disabled="busy">保存待确认偏好</button>
              <button type="button" class="secondary" @click="editor = undefined">取消</button>
            </div>
          </form>
        </template>
        <template v-else-if="card.kind === 'followup'">
          <h3>{{ card.title }}</h3><p>登记的复查日期 {{ card.date }}</p>
          <p v-if="card.source_note" class="muted">日期依据 {{ card.source_note }}</p>
          <p v-if="card.conditions" class="muted">适用条件 {{ card.conditions }}</p>
          <button type="button" class="secondary" @click="emit('followups')">查看复查安排</button>
          <button v-if="canPrepare" type="button" class="secondary" @click="card.followup_id && emit('prepare', card.followup_id)">准备这次复查</button>
        </template>
        <template v-else>
          <h3>报告已修订</h3><p>可核对最新报告及相关解读。</p>
          <button type="button" class="secondary" @click="card.report_id && emit('report', card.report_id)">查看报告</button>
        </template>
        <div class="agent-inbox-actions">
          <button type="button" class="text-link" :disabled="busy" @click="write('/cards/' + card.id, 'POST', { action: 'snooze', version: card.version })">明天再提醒</button>
          <button type="button" class="text-link" :disabled="busy" @click="write('/cards/' + card.id, 'POST', { action: 'dismiss', version: card.version })">关闭这条提醒</button>
        </div>
      </article>
    </template>
  </details>
</template>

<style scoped>
.agent-inbox { margin: 6px auto 0; width: calc(100% - 24px); max-width: 740px; padding: 6px 12px; border: 1px solid var(--border-subtle, #e3e8f0); border-radius: 12px; background: var(--bg-canvas, #f6f8fb); overflow: auto; max-height: 40vh; font-size: 13px; }
.agent-inbox.is-empty { background: transparent; border-color: transparent; padding: 2px 6px; }
.agent-inbox > summary { cursor: pointer; font-weight: 500; display: flex; align-items: center; gap: 6px; color: var(--text-secondary, #4e5969); font-size: 12px; list-style: none; }
.agent-inbox > summary::-webkit-details-marker { display: none; }
.inbox-badge { padding: 1px 7px; border-radius: 999px; background: var(--accent-soft, #eef4ff); color: var(--accent, #2563eb); font-size: 11px; font-weight: 600; }
.inbox-quiet { color: var(--text-muted, #7b8496); font-size: 11px; }
.agent-inbox > button { margin: 8px 0; }
.agent-inbox-card { padding: 10px 0; border-top: 1px solid var(--border-subtle, #e3e8f0); }
.agent-inbox-card h3, .agent-inbox-card p { margin-bottom: 6px; }
.agent-inbox-card > button { margin: 0 6px 6px 0; }
.agent-inbox-form { display: grid; gap: 8px; margin: 8px 0; }
.agent-inbox-form label { flex-direction: row; align-items: center; flex-wrap: wrap; }
.agent-inbox-actions { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 6px; }
</style>
