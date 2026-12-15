<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Calendar, Check, ChevronRight, X } from 'lucide-vue-next'

type ChangeDiff = { field: string; label: string; before: string; after: string }

export type PlanChangeDraft = {
  plan_id: number
  base_revision: number
  plan_title: string
  plan_kind: string
  current_status: string
  action: 'edit' | 'pause' | 'resume' | 'end'
  action_type: 'edit' | 'lifecycle'
  lifecycle_action?: 'pause' | 'resume' | 'end'
  payload?: Record<string, any>
  changes: ChangeDiff[]
  warnings?: string[]
  state?: 'pending' | 'applied' | 'stale'
}

const props = defineProps<{
  memberId: number
  memberName: string
  changeDraft: PlanChangeDraft
  superseded?: boolean
  request: (path: string, init?: RequestInit) => Promise<any>
}>()

const emit = defineEmits<{
  applied: []
  openPlans: []
  dismiss: []
}>()

const ACTION_LABELS: Record<string, string> = {
  edit: '修改正式计划',
  pause: '暂停正式计划',
  resume: '恢复正式计划',
  end: '终止正式计划',
}

const applying = ref(false)
const error = ref('')
const localState = ref<'pending' | 'applied' | 'stale' | 'cancelled'>(props.changeDraft.state || 'pending')

watch(() => props.changeDraft.state, next => {
  if (next && localState.value !== 'cancelled') localState.value = next
})

const canApply = computed(() =>
  !props.superseded
  && localState.value === 'pending'
  && props.changeDraft.changes.length > 0
  && !applying.value,
)

async function confirmChange() {
  if (!canApply.value) return
  applying.value = true
  error.value = ''
  try {
    if (props.changeDraft.action_type === 'lifecycle') {
      await props.request(`/members/${props.memberId}/plans/${props.changeDraft.plan_id}/lifecycle`, {
        method: 'POST',
        body: JSON.stringify({
          action: props.changeDraft.lifecycle_action,
          revision: props.changeDraft.base_revision,
        }),
      })
    } else {
      await props.request(`/members/${props.memberId}/plans/${props.changeDraft.plan_id}`, {
        method: 'PUT',
        body: JSON.stringify(props.changeDraft.payload),
      })
    }
    localState.value = 'applied'
    emit('applied')
  } catch (e) {
    error.value = (e as Error).message || '应用计划变更失败，请刷新后重试。'
  } finally {
    applying.value = false
  }
}
</script>

<template>
  <section class="chat-plan-draft chat-plan-change" :class="{ 'is-confirmed': localState === 'applied' }" aria-label="正式计划变更草稿">
    <header class="chat-plan-draft-head">
      <div class="chat-plan-draft-title">
        <span class="chat-plan-head-icon" :class="{ done: localState === 'applied' }">
          <Check v-if="localState === 'applied'" :size="14" />
          <Calendar v-else :size="14" />
        </span>
        <strong>{{ ACTION_LABELS[changeDraft.action] || '调整正式计划' }} · {{ changeDraft.plan_title }}</strong>
        <span class="chat-plan-kind">{{ changeDraft.plan_kind }}</span>
      </div>
      <span v-if="localState === 'applied'" class="chat-plan-status-pill">已更新</span>
    </header>

    <div v-if="superseded && localState === 'pending'" class="chat-plan-rejected">
      <p>此变更草稿已由下方新的调整请求替代。</p>
    </div>

    <div v-else-if="localState === 'applied'" class="chat-plan-confirmed" role="status">
      <div class="chat-plan-confirmed-row">
        <span class="plan-confirmed-badge" aria-hidden="true"><Check :size="15" :stroke-width="2.6" /></span>
        <div class="chat-plan-confirmed-copy">
          <b>已确认并更新原计划</b>
          <p>历史打卡、健康限制与周复盘关联均已完整保留。</p>
        </div>
      </div>
      <div class="chat-plan-actions">
        <button type="button" class="primary wide" @click="emit('openPlans')">前往「计划」查看<ChevronRight :size="16" /></button>
      </div>
    </div>

    <div v-else-if="localState === 'stale'" class="chat-plan-rejected">
      <p>原计划已在其他位置变更或归档，请重新提出调整需求。</p>
    </div>

    <div v-else-if="localState === 'cancelled'" class="chat-plan-rejected">
      <p>已取消本次变更，原计划保持不变。</p>
    </div>

    <template v-else>
      <p class="chat-plan-summary">
        将在原计划上直接更新（保留历史打卡、健康限制、来源与周复盘关联），<strong>确认后才会生效</strong>。
      </p>
      <ul v-if="changeDraft.changes.length" class="chat-plan-diff-list">
        <li v-for="(item, idx) in changeDraft.changes" :key="idx">
          <span class="diff-label">{{ item.label }}：</span>
          <span class="diff-before">{{ item.before }}</span>
          <span class="diff-arrow">→</span>
          <strong class="diff-after">{{ item.after }}</strong>
        </li>
      </ul>
      <ul v-if="changeDraft.warnings?.length" class="chat-plan-warnings">
        <li v-for="(warn, idx) in changeDraft.warnings" :key="idx">{{ warn }}</li>
      </ul>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="chat-plan-actions">
        <button v-if="changeDraft.changes.length" type="button" class="primary" :disabled="!canApply" @click="confirmChange">
          <Check :size="15" />{{ applying ? '正在应用变更…' : '确认应用变更' }}
        </button>
        <button type="button" class="text-link" :disabled="applying" @click="localState = 'cancelled'; emit('dismiss')">
          <X :size="14" />暂不调整
        </button>
      </div>
    </template>
  </section>
</template>
