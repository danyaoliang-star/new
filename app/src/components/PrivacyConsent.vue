<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Check, Lock, RotateCcw, ShieldAlert, ShieldCheck } from 'lucide-vue-next'
import {
  AI_CATEGORY_META,
  type AIPrivacyCategoryKey,
  type AIPrivacyMode,
  type AIPrivacyPolicy,
} from '../ai-privacy'

const props = defineProps<{
  memberId: number
  memberName: string
  memberRelation: string
  canRead: boolean
  canWrite: boolean
  request: (path: string, options?: RequestInit) => Promise<any>
}>()

const emit = defineEmits<{ updated: [] }>()

const loading = ref(true)
const saving = ref(false)
const revoking = ref(false)
const error = ref('')
const notice = ref('')
const policy = ref<AIPrivacyPolicy | null>(null)

const mode = ref<AIPrivacyMode>('confirm_each')
const checks = ref<Record<AIPrivacyCategoryKey, boolean>>({
  vision_ocr: false,
  report_analysis: false,
  report_history: false,
  health_context: false,
  long_term_memory: false,
})
const ocrDestination = ref('')
const authorizeExistingMemories = ref(false)

const unconsentedMemoriesCount = computed(() => {
  const stats = policy.value?.memory_stats
  if (!stats) return 0
  return Math.max(0, stats.active_total - stats.model_consented)
})

const hasAnyGrantedOrStanding = computed(() => {
  if (!policy.value) return false
  return policy.value.mode === 'standing'
    || Object.values(policy.value.categories).some(cat => cat.granted)
    || !!policy.value.memory_extraction?.granted
})

function syncFormFromPolicy(next: AIPrivacyPolicy) {
  policy.value = next
  mode.value = next.mode
  for (const meta of AI_CATEGORY_META) {
    checks.value[meta.key] = !!next.categories[meta.key]?.granted
  }
  const opts = next.services.vision_ocr_options || []
  const currentOcr = next.categories.vision_ocr?.destination
  ocrDestination.value = (currentOcr && opts.some(o => o.destination === currentOcr))
    ? currentOcr
    : (opts[0]?.destination || '')
  authorizeExistingMemories.value = unconsentedMemoriesCount.value > 0 && checks.value.long_term_memory
}

async function loadPolicy() {
  if (!props.memberId || !props.canRead) {
    loading.value = false
    policy.value = null
    return
  }
  const currentMember = props.memberId
  loading.value = true
  error.value = ''
  try {
    const res: AIPrivacyPolicy = await props.request(`/members/${currentMember}/ai-privacy`)
    if (currentMember === props.memberId) syncFormFromPolicy(res)
  } catch (e) {
    if (currentMember === props.memberId) error.value = (e as Error).message
  } finally {
    if (currentMember === props.memberId) loading.value = false
  }
}

onMounted(() => { void loadPolicy() })
watch(() => [props.memberId, props.canRead], () => {
  notice.value = ''
  void loadPolicy()
})

function onToggleCategory(key: AIPrivacyCategoryKey, checked: boolean) {
  checks.value[key] = checked
  if (checked && ['report_history', 'health_context', 'long_term_memory'].includes(key)) {
    checks.value.report_analysis = true
  }
  if (!checked && key === 'report_analysis') {
    checks.value.report_history = false
    checks.value.health_context = false
    checks.value.long_term_memory = false
  }
  if (checked && key === 'long_term_memory' && unconsentedMemoriesCount.value > 0) {
    authorizeExistingMemories.value = true
  }
}

function selectMode(next: AIPrivacyMode) {
  mode.value = next
  notice.value = ''
  error.value = ''
}

function categoryDisabled(key: AIPrivacyCategoryKey): boolean {
  if (!policy.value || saving.value || revoking.value || mode.value === 'local_only') return true
  if (key === 'vision_ocr') {
    return !props.canWrite || !policy.value.services.vision_ocr_options.length
  }
  return !policy.value.services.model_configured
}

function categoryServiceLabel(key: AIPrivacyCategoryKey): string {
  if (!policy.value) return ''
  if (key === 'vision_ocr') {
    if (!props.canWrite) return '当前账号无此成员档案维护权限，不可开启云端识别'
    const opts = policy.value.services.vision_ocr_options
    if (!opts.length) return '当前未配置云端图像识别服务'
    const found = opts.find(o => o.destination === ocrDestination.value) || opts[0]!
    return `接收服务：${found.label}（${found.destination}）`
  }
  if (!policy.value.services.model_configured) return '当前未配置 AI 解读服务'
  const base = `接收服务：${policy.value.services.model_name ? policy.value.services.model_name + ' · ' : ''}${policy.value.services.model_destination}`
  if (key === 'long_term_memory' && policy.value.memory_extraction?.owner && policy.value.memory_extraction.configured && policy.value.memory_extraction.self_profile) {
    return `${base}；对话记忆提取服务：${policy.value.memory_extraction.destination}`
  }
  return base
}

async function saveSettings() {
  if (!policy.value || saving.value || revoking.value) return
  if (mode.value === 'standing' && !Object.values(checks.value).some(Boolean)) {
    error.value = '选择「持续分类授权」时，请至少勾选一项允许使用的资料类别；如不希望预先授权，可选择「每次发送前确认」或「仅在本地处理」。'
    return
  }
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    const res: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy`, {
      method: 'PUT',
      body: JSON.stringify({
        mode: mode.value,
        revision: policy.value.revision,
        categories: mode.value === 'local_only'
          ? { vision_ocr: false, report_analysis: false, report_history: false, health_context: false, long_term_memory: false }
          : checks.value,
        model_destination: policy.value.services.model_destination,
        ocr_destination: ocrDestination.value,
        authorize_existing_memories: checks.value.long_term_memory && authorizeExistingMemories.value,
      }),
    })
    syncFormFromPolicy(res)
    notice.value = mode.value === 'standing'
      ? `已保存「${props.memberName}」的分类 AI 授权，在已授权范围内上传报告与问答将直接执行。`
      : mode.value === 'local_only'
        ? `已将「${props.memberName}」设为仅在本地处理。`
        : `已保存为每次发送前逐次确认。`
    emit('updated')
  } catch (e) {
    error.value = (e as Error).message
    await loadPolicy()
  } finally {
    saving.value = false
  }
}

async function revokeAll() {
  if (!policy.value || saving.value || revoking.value) return
  revoking.value = true
  error.value = ''
  notice.value = ''
  try {
    const res: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy/revoke`, {
      method: 'POST',
      body: JSON.stringify({ clear_memory_destinations: true }),
    })
    syncFormFromPolicy(res)
    notice.value = `已撤回「${props.memberName}」的全部持续 AI 授权，后续发送前将重新请求确认。`
    emit('updated')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    revoking.value = false
  }
}
</script>

<template>
  <section class="ai-privacy-page" aria-label="隐私与AI授权">
    <section v-if="!canRead" class="my-card">
      <p class="muted">当前账号未获得「{{ memberName }}」的健康资料查看权限，无法设置 AI 资料授权。</p>
    </section>
    <p v-else-if="loading" class="empty" role="status">正在读取授权状态…</p>
    <template v-else-if="policy">
      <section class="my-card privacy-hero-card">
        <div class="privacy-hero-head">
          <span class="privacy-hero-icon"><ShieldCheck :size="22" /></span>
          <div>
            <h2>{{ memberName }}（{{ memberRelation }}）的 AI 授权</h2>
            <p>每位家庭成员独立授权、默认关闭；在已授权类别与接收服务内，上传报告与健康问答可直接执行，随时可撤回。</p>
          </div>
        </div>
      </section>

      <p v-if="notice" class="message success" role="status">{{ notice }}</p>
      <p v-if="error" class="message error" role="alert">{{ error }}</p>

      <section class="my-card privacy-section">
        <h3>1. 选择资料处理方式</h3>
        <div class="privacy-mode-list" role="radiogroup" aria-label="AI资料处理方式">
          <label class="privacy-mode-option" :class="{ selected: mode === 'standing' }" @click="selectMode('standing')">
            <input type="radio" name="ai-privacy-mode" value="standing" :checked="mode === 'standing'">
            <div>
              <strong>按已选分类持续授权（推荐）</strong>
              <small>在下方主动开启的类别与服务内，跨对话及新增同类报告免重复弹窗直发；超出类别、切换成员或服务变更时重新确认。</small>
            </div>
          </label>
          <label class="privacy-mode-option" :class="{ selected: mode === 'confirm_each' }" @click="selectMode('confirm_each')">
            <input type="radio" name="ai-privacy-mode" value="confirm_each" :checked="mode === 'confirm_each'">
            <div>
              <strong>每次发送前确认</strong>
              <small>每次向云端 AI 发送问题或报告前，先展示本次实际外发明细与校验摘要供你确认。</small>
            </div>
          </label>
          <label class="privacy-mode-option" :class="{ selected: mode === 'local_only' }" @click="selectMode('local_only')">
            <input type="radio" name="ai-privacy-mode" value="local_only" :checked="mode === 'local_only'">
            <div>
              <strong><Lock :size="13" /> 仅在本地处理</strong>
              <small>不向任何云端模型或云端图像识别服务外发资料，仅使用本机档案与规则整理。</small>
            </div>
          </label>
        </div>
      </section>

      <section class="my-card privacy-section" :class="{ 'is-dimmed': mode !== 'standing' }">
        <div class="privacy-section-head">
          <h3>2. 分类授权范围</h3>
          <small v-if="mode !== 'standing'">{{ mode === 'local_only' ? '本地模式下全部关闭' : '在「持续分类授权」模式下生效' }}</small>
        </div>

        <div class="privacy-category-list">
          <article v-for="item in AI_CATEGORY_META" :key="item.key" class="privacy-category-item" :class="{ active: mode === 'standing' && checks[item.key] }">
            <div class="privacy-category-top">
              <div class="privacy-category-title">
                <strong>{{ item.title }}</strong>
                <span v-if="policy.categories[item.key]?.active" class="privacy-badge on">生效中</span>
                <span v-else-if="policy.categories[item.key]?.destination_changed" class="privacy-badge warn">服务已变更</span>
              </div>
              <label class="privacy-switch">
                <input
                  type="checkbox"
                  :checked="mode !== 'local_only' && checks[item.key]"
                  :disabled="categoryDisabled(item.key)"
                  :aria-label="item.title"
                  @change="onToggleCategory(item.key, ($event.target as HTMLInputElement).checked)"
                >
                <span class="privacy-slider"></span>
              </label>
            </div>
            <p class="privacy-purpose">{{ item.purpose }}</p>
            <small class="privacy-service">{{ categoryServiceLabel(item.key) }}</small>

            <label v-if="item.key === 'vision_ocr' && policy.services.vision_ocr_options.length > 1 && checks.vision_ocr && mode !== 'local_only'" class="privacy-subselect">
              识别服务选择
              <select v-model="ocrDestination" :disabled="saving || revoking">
                <option v-for="opt in policy.services.vision_ocr_options" :key="opt.destination" :value="opt.destination">
                  {{ opt.label }}（{{ opt.destination }}）
                </option>
              </select>
            </label>

            <label v-if="item.key === 'long_term_memory' && checks.long_term_memory && mode === 'standing' && canWrite && unconsentedMemoriesCount > 0" class="privacy-subcheck">
              <input v-model="authorizeExistingMemories" type="checkbox" :disabled="saving || revoking">
              <span>同时将已保存的 {{ unconsentedMemoriesCount }} 条本地健康记忆纳入当前 AI 服务授权</span>
            </label>
          </article>
        </div>
      </section>

      <div class="privacy-footer-actions">
        <button type="button" class="primary wide" :disabled="saving || revoking" @click="saveSettings">
          <Check :size="16" />{{ saving ? '正在保存…' : '保存授权设置' }}
        </button>
        <button v-if="hasAnyGrantedOrStanding" type="button" class="secondary wide privacy-revoke-btn" :disabled="saving || revoking" @click="revokeAll">
          <RotateCcw :size="15" />{{ revoking ? '正在撤回…' : `一键撤回${memberName}的全部 AI 授权` }}
        </button>
      </div>

      <p class="privacy-footnote">
        <ShieldAlert :size="13" />
        说明：无论开启何种授权，服务端每次出站前均重新校验成员隔离、实际出站条目与接收服务一致性，并自动剔除姓名与出生日期等直接标识。
      </p>
    </template>
  </section>
</template>
