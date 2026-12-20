<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { Check, CheckCircle2, Send, UserCheck } from 'lucide-vue-next'

export type FollowupQuestionItem = {
  id: string
  label: string
  type: 'radio' | 'checkbox' | 'text'
  options?: string[]
  placeholder?: string
  system_tag?: string
}

export type FollowupQuestions = {
  title: string
  subject_badge?: string
  subject_note?: string
  detected_systems?: string[]
  is_multi_system?: boolean
  subtitle?: string
  goal?: string
  questions: FollowupQuestionItem[]
}

export type FollowupSupplementPayload = {
  radio: Record<string, string>
  checkbox: Record<string, string[]>
  text: Record<string, string>
}

export type FollowupSubmission = {
  text: string
  supplement: FollowupSupplementPayload
}

const props = defineProps<{
  card: FollowupQuestions
  disabled?: boolean
}>()

const emit = defineEmits<{ submit: [payload: FollowupSubmission] }>()

const radioAnswers = reactive<Record<string, string>>({})
const checkboxAnswers = reactive<Record<string, string[]>>({})
const textAnswers = reactive<Record<string, string>>({})
const submitted = ref(false)

function toggleCheckbox(qid: string, opt: string) {
  if (submitted.value || props.disabled) return
  const current = checkboxAnswers[qid] ? [...checkboxAnswers[qid]!] : []
  const isNone = /以上都没有|完全没有/.test(opt)
  if (current.includes(opt)) {
    checkboxAnswers[qid] = current.filter(item => item !== opt)
  } else if (isNone) {
    checkboxAnswers[qid] = [opt]
  } else {
    checkboxAnswers[qid] = [...current.filter(item => !/以上都没有|完全没有/.test(item)), opt]
  }
}

const hasAnyAnswer = computed(() => {
  for (const q of props.card.questions) {
    if (q.type === 'radio' && radioAnswers[q.id]) return true
    if (q.type === 'checkbox' && (checkboxAnswers[q.id]?.length || 0) > 0) return true
    if (q.type === 'text' && textAnswers[q.id]?.trim()) return true
  }
  return false
})

function handleSubmit() {
  if (!hasAnyAnswer.value || props.disabled || submitted.value) return
  const parts: string[] = []
  const supplement: FollowupSupplementPayload = { radio: {}, checkbox: {}, text: {} }
  for (const q of props.card.questions) {
    const cleanLabel = q.label.replace(/^\d+\.\s*/, '').replace(/[？?（(].*$/, '').trim()
    if (q.type === 'radio' && radioAnswers[q.id]) {
      supplement.radio[q.id] = radioAnswers[q.id]!
      parts.push(`${cleanLabel}：${radioAnswers[q.id]}`)
    } else if (q.type === 'checkbox' && checkboxAnswers[q.id]?.length) {
      supplement.checkbox[q.id] = [...checkboxAnswers[q.id]!]
      parts.push(`${cleanLabel}：${checkboxAnswers[q.id]!.join('、')}`)
    } else if (q.type === 'text' && textAnswers[q.id]?.trim()) {
      const rawNote = textAnswers[q.id]!.trim()
      supplement.text[q.id] = rawNote
      parts.push(`${cleanLabel}：${rawNote}`)
    }
  }
  if (!parts.length) return
  submitted.value = true
  emit('submit', {
    text: `关于本份报告受检者的补充情况：${parts.join('；')}。请结合这份体检报告，进一步帮我分析受检者的风险与下一步建议。`,
    supplement,
  })
}
</script>

<template>
  <section class="fq-card" aria-label="针对当前报告受检者的关键信息补充">
    <header class="fq-head">
      <div class="fq-head-top">
        <h4>{{ card.title }}</h4>
        <span class="fq-subject-badge">
          <UserCheck :size="12" aria-hidden="true" />
          {{ card.subject_badge || '针对当前报告受检者' }}
        </span>
      </div>
      <p class="fq-subject-note">
        {{ card.subject_note || '以下问题仅针对当前这份报告的受检者本人，请按受检者实际情况选择或填写。' }}
      </p>
      <div v-if="card.detected_systems?.length" class="fq-systems-bar" aria-label="本次异常涉及系统">
        <span class="fq-systems-label">{{ card.is_multi_system ? '多系统联动：' : '异常系统：' }}</span>
        <span v-for="sys in card.detected_systems" :key="sys" class="fq-system-chip" :class="{ 'is-multi': card.is_multi_system }">{{ sys }}</span>
      </div>
      <p v-if="card.subtitle" class="fq-sub">{{ card.subtitle }}</p>
    </header>

    <div class="fq-body" :class="{ 'is-done': submitted }">
      <div v-for="q in card.questions" :key="q.id" class="fq-question">
        <div class="fq-label-row">
          <div class="fq-label">{{ q.label }}</div>
          <span v-if="q.system_tag" class="fq-q-tag" :class="{ 'is-cross': q.system_tag.includes('联动') }">{{ q.system_tag }}</span>
        </div>

        <!-- Single-select Radio Control -->
        <div v-if="q.type === 'radio' && q.options" class="fq-radio-list" role="radiogroup" :aria-label="q.label">
          <label
            v-for="opt in q.options"
            :key="opt"
            class="fq-radio-row"
            :class="{ selected: radioAnswers[q.id] === opt }"
          >
            <input
              v-model="radioAnswers[q.id]"
              type="radio"
              :name="'fq-' + q.id"
              :value="opt"
              :disabled="submitted || disabled"
            >
            <span class="fq-radio-dot" aria-hidden="true"></span>
            <span>{{ opt }}</span>
          </label>
        </div>

        <!-- Multi-select Checkbox Control -->
        <div v-else-if="q.type === 'checkbox' && q.options" class="fq-chip-list" role="group" :aria-label="q.label">
          <button
            v-for="opt in q.options"
            :key="opt"
            type="button"
            role="checkbox"
            :aria-checked="(checkboxAnswers[q.id] || []).includes(opt)"
            class="fq-chip"
            :class="{ selected: (checkboxAnswers[q.id] || []).includes(opt) }"
            :disabled="submitted || disabled"
            @click="toggleCheckbox(q.id, opt)"
          >
            <span class="fq-checkbox-box" aria-hidden="true">
              <Check v-if="(checkboxAnswers[q.id] || []).includes(opt)" :size="11" :stroke-width="3" />
            </span>
            <span>{{ opt }}</span>
          </button>
        </div>

        <!-- Text Input Control -->
        <input
          v-else
          v-model="textAnswers[q.id]"
          type="text"
          class="fq-input"
          :placeholder="q.placeholder || '可选填补充说明'"
          :disabled="submitted || disabled"
          maxlength="160"
        >
      </div>

      <div class="fq-actions">
        <button
          v-if="!submitted"
          type="button"
          class="fq-submit"
          :disabled="!hasAnyAnswer || disabled"
          @click="handleSubmit"
        >
          <Send :size="14" aria-hidden="true" />
          提交给小康进一步分析
        </button>
        <div v-else class="fq-submitted-bar">
          <span class="fq-submitted-text"><CheckCircle2 :size="15" aria-hidden="true" /> 已提交受检者补充信息</span>
          <button type="button" class="text-link fq-edit-btn" :disabled="disabled" @click="submitted = false">修改重填</button>
        </div>
      </div>
    </div>

    <p v-if="card.goal" class="fq-goal">{{ card.goal }}</p>
  </section>
</template>
