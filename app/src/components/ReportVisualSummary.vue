<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, Calendar, CheckCircle2, ChevronDown, ChevronRight, FileText, TrendingUp } from 'lucide-vue-next'

export type ReportVisualHistory = {
  code?: string
  short?: string
  name?: string
  prev_date: string
  prev_value: string
  curr_date: string
  curr_value?: string
  unit?: string
  delta: string
  percent?: string
  direction: 'up' | 'down' | 'flat'
  tone?: 'danger' | 'ok' | 'warn' | 'muted'
  curr_abnormal?: boolean
  condition_limitation?: boolean
  method_limitation?: boolean
}

export type ReportVisualSourceReading = {
  report_id?: number | null
  date?: string | null
  value: string
  unit: string
  reference?: string
  finding?: string
  abnormal?: boolean
}

export type ReportVisualAbnormal = {
  code: string
  name: string
  short: string
  value: string
  unit: string
  status: string
  direction: 'high' | 'low'
  reference: string
  explanation?: string
  equivalent?: string
  priority?: 'primary' | 'secondary'
  history?: ReportVisualHistory | null
  report_id?: number | null
  source_readings?: ReportVisualSourceReading[]
  multi_date?: boolean
  date_unconfirmed?: boolean
  distinct_values?: boolean
  targets: { tier: string; target: string }[]
}

export type ReportVisualGroupItem = {
  code: string
  name: string
  value: string
  unit: string
  reference: string
  badge: string
  tone: 'danger' | 'warn' | 'ok' | 'muted'
  report_id?: number | null
  source_readings?: ReportVisualSourceReading[]
  multi_date?: boolean
}

export type ReportVisualGroup = {
  name: string
  all_normal: boolean
  abnormal_count?: number
  warn_count?: number
  summary_status?: string
  count: number
  items: ReportVisualGroupItem[]
}

export type LongTermTrendItem = {
  code: string
  short: string
  name: string
  unit: string
  from_date: string
  from_value: string
  to_date: string
  to_value: string
  delta: string
  percent?: string
  direction: 'up' | 'down' | 'flat'
  tone: 'danger' | 'ok' | 'warn' | 'muted'
  latest_status: string
  latest_abnormal: boolean
  reference?: string
  condition_limitation?: boolean
  method_limitation?: boolean
}

export type LongTermContextTag = {
  kind: 'medication' | 'risk' | 'followup'
  label: string
  meta: string
}

export type ReportVisual = {
  version: string
  mode?: 'report' | 'longterm'
  title?: string
  report_id?: number | null
  source_report_count?: number
  source_report_ids?: number[]
  has_unconfirmed_date?: boolean
  date?: string | null
  date_span?: string
  latest_date?: string
  dates?: string[]
  clinical_note?: string
  subject_verified: boolean
  all_normal?: boolean
  total_count?: number
  abnormal_count?: number
  abnormal?: ReportVisualAbnormal[]
  history_changes?: ReportVisualHistory[]
  groups?: ReportVisualGroup[]
  trends?: LongTermTrendItem[]
  context_tags?: LongTermContextTag[]
  has_condition_limitation?: boolean
}

const props = withDefaults(defineProps<{
  visual: ReportVisual
  part?: 'top' | 'groups' | 'all'
}>(), {
  part: 'all',
})

const isLongTerm = computed(() => props.visual.mode === 'longterm')
const showTop = computed(() => props.part === 'top' || props.part === 'all')
const showGroups = computed(() => !isLongTerm.value && (props.part === 'groups' || props.part === 'all'))

// Fallback 1-sentence plain explanations so legacy v1 saved messages also render cleanly
const FALLBACK_EXPLANATIONS: Record<string, string> = {
  'ldl:high': '与动脉粥样硬化密切相关的胆固醇指标，长期偏高需要重点关注。',
  'lpa:high': '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
  'lpa_mg_l:high': '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
  'lpa_nmol:high': '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
  'apob:high': '反映致动脉粥样硬化脂蛋白颗粒总数，升高提示需要重视血脂整体管理。',
  'tc:high': '反映血液中各类胆固醇的总量，偏高时通常需要结合 LDL-C 等分项一起看。',
  'tg:high': '与日常饮食、体重及代谢状态关系较密切，偏高时建议先核对抽血前是否空腹。',
  'hdl:low': '常被称为保护性胆固醇，偏低时需要结合其他血脂项及运动、饮食习惯综合关注。',
  'fbg:high': '反映空腹状态下的血糖水平，偏高时建议确认是否严格空腹，并结合糖化血红蛋白评估。',
  'glucose:high': '反映采血当时的血糖水平，偏高时需先核对是否空腹，并结合糖化血红蛋白等综合看。',
  'hba1c:high': '反映近 2～3 个月的平均血糖水平，升高提示需要关注近期整体糖代谢状况。',
  'alt:high': '主要反映肝细胞是否受到刺激，常见影响因素包括脂肪肝、饮酒、作息或药物。',
  'ast:high': '存在于肝脏和肌肉组织中，升高时需结合 ALT 等肝功指标及近期运动情况一起看。',
  'dbil:high': '反映结合胆红素排泄情况，轻度升高需结合总胆红素、GGT 及 ALP 综合判断。',
  'tbil:high': '反映胆红素整体代谢水平，轻度偏高可能受空腹、疲劳或胆道因素影响，需结合肝酶看。',
  'glob:low': '反映免疫与蛋白代谢状态，轻度偏低常需结合总蛋白、白蛋白及复查变化一起看。',
  'ag:high': '白蛋白与球蛋白的比值，本身不是独立疾病信号，需结合两者的原值一起看。',
  'ua:high': '反映体内嘌呤代谢水平，长期偏高与痛风及代谢风险相关，需结合有无关节不适关注。',
  'creatinine:high': '反映肾脏排出代谢废物的能力，也受肌肉量和饮食影响，需结合 eGFR 与既往结果看。',
}

// Clinical priority fallback for legacy v1 messages
const LEGACY_PRIORITY: Record<string, number> = {
  ckmb: 8, ldl: 10, sbp: 10, hba1c: 11, egfr: 11, lpa: 12, lpa_mg_l: 12, lpa_nmol: 12,
  dbp: 12, fbg: 13, apob: 14, creatinine: 14, alt: 15, hgb: 15, glucose: 16, ast: 16,
  tc: 18, tbil: 19, tg: 20, dbil: 21, hdl: 22, ggt: 22, ua: 24,
}

const abnormalList = computed(() => {
  const list = props.visual.abnormal || []
  if (props.visual.version === 'gpt-visual-v2') return list
  return [...list].sort((a, b) => (LEGACY_PRIORITY[a.code] ?? 50) - (LEGACY_PRIORITY[b.code] ?? 50))
})

const abnormalCount = computed(() => props.visual.abnormal_count ?? abnormalList.value.length)
const isAllNormal = computed(() => props.visual.all_normal ?? abnormalCount.value === 0)

// Notable historical changes for metrics not already shown on abnormal cards (e.g. improved LDL-C)
const extraHistoryChanges = computed(() => {
  const abnCodes = new Set(abnormalList.value.map(item => (item.code === 'lpa_mg_l' ? 'lpa' : item.code)))
  return (props.visual.history_changes || []).filter(item => !item.code || !abnCodes.has(item.code))
})

// All normal & remainder groups start collapsed by default; abnormal items are NEVER placed inside collapsed groups
const expandedGroups = ref<Record<string, boolean>>({})

const orderedGroups = computed(() => {
  const groups = props.visual.groups || []
  const cleaned: ReportVisualGroup[] = []
  for (const g of groups) {
    // For legacy v1 messages that mixed abnormal rows into groups, filter out abnormal items
    // so abnormal indicators are never duplicated or hidden in "其他检查结果"
    const hasDanger = g.items.some(it => it.tone === 'danger')
    if (hasDanger) {
      const remaining = g.items.filter(it => it.tone !== 'danger')
      if (!remaining.length) continue
      const warnCount = remaining.filter(it => it.tone === 'warn').length
      cleaned.push({
        name: g.name.endsWith('其余项') ? g.name : `${g.name}其余项`,
        all_normal: true,
        abnormal_count: 0,
        warn_count: warnCount,
        summary_status: warnCount ? `均在范围内 · ${warnCount} 项接近边界` : (remaining.length === 1 ? '参考范围内' : '整体正常'),
        count: remaining.length,
        items: remaining,
      })
    } else {
      cleaned.push(g)
    }
  }
  return cleaned.sort((a, b) => (a.name.endsWith('其余项') === b.name.endsWith('其余项') ? 0 : a.name.endsWith('其余项') ? 1 : -1))
})

function toggleGroup(name: string) {
  expandedGroups.value[name] = !expandedGroups.value[name]
}

function metricHeading(short: string, name: string) {
  if (short && !name.toLowerCase().includes(short.toLowerCase())) {
    return `${short}｜${name}`
  }
  return name
}

function cardExplanation(item: ReportVisualAbnormal) {
  if (item.explanation) return item.explanation
  const key = `${item.code}:${item.direction}`
  if (FALLBACK_EXPLANATIONS[key]) return FALLBACK_EXPLANATIONS[key]
  return item.direction === 'high'
    ? '高于本次实验室参考范围，建议结合同组其他指标及个人健康背景综合评估。'
    : '低于本次实验室参考范围，单次偏离需结合同组指标与复查情况综合判断。'
}

function groupStatusLabel(group: ReportVisualGroup) {
  if (group.summary_status) return group.summary_status
  const warnCount = group.warn_count ?? group.items.filter(it => it.tone === 'warn').length
  if (warnCount) return `均在范围内 · ${warnCount} 项接近边界`
  return group.count === 1 ? '参考范围内' : '整体正常'
}

function contextKindLabel(kind: LongTermContextTag['kind']) {
  if (kind === 'medication') return '用药计划'
  if (kind === 'followup') return '复查安排'
  return '风险/病史'
}
</script>

<template>
  <!-- Mode 3: Long-term Health & Trend Analysis -->
  <div v-if="isLongTerm && showTop" class="rv-root rv-longterm" role="region" aria-label="长期健康趋势概览">
    <section class="rv-conclusion-card is-longterm">
      <div class="rv-overview-bar">
        <span class="rv-overview-title">
          <TrendingUp :size="14" aria-hidden="true" />
          {{ visual.title || '长期健康与趋势分析' }}
        </span>
        <span v-if="visual.date_span" class="rv-date-chip">
          <Calendar :size="12" aria-hidden="true" />
          {{ visual.date_span }}
        </span>
        <span v-if="visual.latest_date" class="rv-pill is-info">最新 {{ visual.latest_date }}</span>
      </div>
      <div v-if="$slots.lead" class="rv-lead-slot">
        <slot name="lead" />
      </div>
    </section>

    <section v-if="visual.trends?.length" class="rv-section">
      <div class="rv-section-head">
        <h4 class="rv-section-title">关键指标历史变化（{{ visual.trends.length }} 项）</h4>
        <span class="rv-section-sub">按检测日期区分旧数据与最新结果</span>
      </div>
      <div class="rv-trend-grid">
        <article v-for="t in visual.trends" :key="t.code + ':' + t.from_date + ':' + t.to_date" class="rv-trend-card">
          <header class="rv-hero-head">
            <span class="rv-hero-name">{{ metricHeading(t.short, t.name) }}</span>
            <span class="rv-pill" :class="t.latest_abnormal ? 'is-danger' : 'is-ok'">{{ t.latest_status }}</span>
          </header>

          <div class="rv-trend-flow">
            <div class="rv-trend-point is-old">
              <span class="rv-trend-date">{{ t.from_date }}</span>
              <strong class="rv-trend-val">{{ t.from_value }}</strong>
            </div>
            <ArrowRight :size="15" class="rv-trend-arrow" aria-hidden="true" />
            <div class="rv-trend-point is-new">
              <span class="rv-trend-date">{{ t.to_date }}</span>
              <strong class="rv-trend-val" :class="t.latest_abnormal ? 'is-danger' : ''">
                {{ t.to_value }}<small v-if="t.unit"> {{ t.unit }}</small>
              </strong>
            </div>
          </div>

          <div class="rv-trend-foot">
            <span class="rv-delta-pill" :class="'is-' + t.tone">
              {{ t.direction === 'up' ? '↑' : t.direction === 'down' ? '↓' : '→' }}
              {{ t.delta }}<template v-if="t.unit"> {{ t.unit }}</template>
              <template v-if="t.percent">（{{ t.percent }}）</template>
            </span>
            <span v-if="t.reference" class="rv-trend-ref">参考 {{ t.reference }}</span>
          </div>
          <p v-if="t.condition_limitation || t.method_limitation" class="rv-trend-caveat">
            两次检测条件或方法未完全注明，变化仅供参考，以复查为准
          </p>
        </article>
      </div>
    </section>

    <section v-if="visual.context_tags?.length" class="rv-context-strip" aria-label="关联的个人健康背景">
      <div class="rv-context-title">本次关联的已授权背景</div>
      <div class="rv-context-chips">
        <span v-for="(tag, idx) in visual.context_tags" :key="tag.kind + ':' + idx" class="rv-context-chip" :class="'is-' + tag.kind">
          <b class="rv-context-kind">{{ contextKindLabel(tag.kind) }}</b>
          <span class="rv-context-label">{{ tag.label }}</span>
          <small v-if="tag.meta">{{ tag.meta }}</small>
        </span>
      </div>
    </section>
  </div>

  <!-- Mode 1: Single Report Interpretation (Section 1: 报告总结 + 重点异常指标) -->
  <div v-else-if="!isLongTerm && showTop" class="rv-root" role="region" aria-label="报告总结与重点指标">
    <!-- Section 1: 报告总结 -->
    <section class="rv-conclusion-card" :class="{ 'is-all-normal': isAllNormal }">
      <div class="rv-overview-bar">
        <span class="rv-overview-title">报告总结</span>
        <div class="rv-overview-badges">
          <span v-if="visual.date" class="rv-date-chip">
            <Calendar :size="12" aria-hidden="true" />
            {{ visual.date }}
          </span>
          <span v-if="(visual.source_report_count || 0) > 1" class="rv-date-chip">
            汇总 {{ visual.source_report_count }} 张报告
          </span>
          <span v-if="abnormalCount > 0" class="rv-pill is-danger">{{ abnormalCount }} 项重点关注</span>
          <span v-else class="rv-pill is-ok">未见明显异常</span>
          <span v-if="visual.history_changes?.length" class="rv-pill is-info">已结合历史对比</span>
        </div>
      </div>

      <div v-if="$slots.lead" class="rv-lead-slot">
        <slot name="lead" />
      </div>

      <div v-if="isAllNormal" class="rv-normal-reassure">
        <CheckCircle2 :size="15" aria-hidden="true" />
        <span>本次已识别的 {{ visual.total_count || '' }} 项指标均在实验室参考范围内，下面可直接按需展开明细。</span>
      </div>
    </section>

    <div v-if="visual.clinical_note" class="rv-clinical-banner">
      <FileText :size="14" class="rv-clinical-icon" aria-hidden="true" />
      <div>
        <span class="rv-clinical-tag">原报告医生记录</span>
        <span class="rv-clinical-text">{{ visual.clinical_note }}</span>
        <small class="rv-clinical-sub">（原报告页眉记录，与下方 AI 数值解读区分）</small>
      </div>
    </div>

    <!-- Part 2: Key Abnormal Metric Cards -->
    <section v-if="abnormalList.length" class="rv-section">
      <div class="rv-section-head">
        <h4 class="rv-section-title">重点异常指标（{{ abnormalList.length }} 项）</h4>
        <span v-if="abnormalList.length > 2" class="rv-section-sub">已按关注优先级排序</span>
      </div>

      <div class="rv-abnormal-grid">
        <article
          v-for="(item, idx) in abnormalList"
          :key="item.code + ':' + idx"
          class="rv-hero-card"
          :class="{ 'is-secondary': item.priority === 'secondary' }"
        >
          <header class="rv-hero-head">
            <span class="rv-hero-name">{{ metricHeading(item.short, item.name) }}</span>
            <span class="rv-pill" :class="item.direction === 'high' ? 'is-danger' : 'is-low'">{{ item.status }}</span>
          </header>

          <div class="rv-hero-value-row">
            <strong class="rv-hero-value" :class="item.direction === 'high' ? 'is-danger' : 'is-low'">{{ item.value }}</strong>
            <span v-if="item.unit" class="rv-hero-unit">{{ item.unit }}</span>
          </div>

          <div class="rv-hero-meta">
            <span v-if="item.reference">参考范围：{{ item.reference }}</span>
            <span v-if="item.equivalent" class="rv-hero-eq">{{ item.equivalent }}</span>
          </div>

          <div v-if="item.history" class="rv-hero-history">
            <span class="rv-delta-pill" :class="'is-' + (item.history.tone || 'muted')">
              较 {{ item.history.prev_date }}（{{ item.history.prev_value }}）
              {{ item.history.direction === 'up' ? '↑' : item.history.direction === 'down' ? '↓' : '→' }}
              {{ item.history.delta }}<template v-if="item.unit"> {{ item.unit }}</template>
              <template v-if="item.history.percent">（{{ item.history.percent }}）</template>
            </span>
          </div>

          <p class="rv-hero-explain">{{ cardExplanation(item) }}</p>

          <details
            v-if="item.source_readings && item.source_readings.length > 1"
            class="rv-sources-details"
            :open="!!item.multi_date || !!item.distinct_values"
          >
            <summary>原始数值溯源（{{ item.source_readings.length }} 条记录）</summary>
            <ul class="rv-sources-list">
              <li v-for="(sr, sIdx) in item.source_readings" :key="(sr.report_id ?? 'r') + ':' + (sr.date ?? 'd') + ':' + sIdx">
                <span class="rv-source-rid">{{ sr.report_id != null ? `报告 #${sr.report_id}` : '当前报告' }}</span>
                <span class="rv-source-date">{{ sr.date || '日期待确认' }}</span>
                <strong class="rv-source-val">{{ sr.value }}<template v-if="sr.unit"> {{ sr.unit }}</template></strong>
              </li>
            </ul>
            <p v-if="item.date_unconfirmed" class="rv-sources-note">存在未确认日期，仅保留全部原始数值，不推断变化趋势。</p>
          </details>
          <div
            v-else-if="item.source_readings?.length === 1 && (visual.source_report_count || 0) > 1 && item.source_readings[0]?.report_id != null"
            class="rv-single-source"
          >
            来源：报告 #{{ item.source_readings[0].report_id }}<template v-if="item.source_readings[0].date"> · {{ item.source_readings[0].date }}</template>
          </div>

          <div v-if="item.targets?.length" class="rv-targets">
            <div class="rv-targets-label">原报告标注的临床分级目标参考：</div>
            <table class="rv-mini-table">
              <thead>
                <tr>
                  <th>风险等级</th>
                  <th class="rv-right">{{ item.short || item.name }} 目标</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in item.targets" :key="row.tier">
                  <td>{{ row.tier }}</td>
                  <td class="rv-right">{{ row.target }}</td>
                </tr>
              </tbody>
            </table>
            <div class="rv-targets-note">仅反映原报告印制的分层目标参考表，不等同于常规实验室参考范围；个人目标需由医生结合整体风险分层确定</div>
          </div>
        </article>
      </div>
    </section>

    <!-- Verified Historical Changes Strip for Other Notable Shifts (e.g. improved metrics) -->
    <section v-if="extraHistoryChanges.length" class="rv-history-strip" aria-label="与历史报告对比变化">
      <div class="rv-history-strip-head">
        <span>与历史报告对比（明确日期区分）</span>
      </div>
      <div class="rv-history-strip-list">
        <div v-for="ch in extraHistoryChanges" :key="ch.code + ':' + ch.prev_date" class="rv-history-item">
          <span class="rv-history-name">{{ ch.short || ch.name }}</span>
          <span class="rv-history-vals">
            <small>{{ ch.prev_date }}</small> {{ ch.prev_value }}
            <ArrowRight :size="12" aria-hidden="true" />
            <small>{{ ch.curr_date }}</small> <b>{{ ch.curr_value }}</b><small v-if="ch.unit"> {{ ch.unit }}</small>
          </span>
          <span class="rv-delta-pill" :class="'is-' + (ch.tone || 'muted')">
            {{ ch.delta }}<template v-if="ch.percent">（{{ ch.percent }}）</template>
          </span>
        </div>
      </div>
    </section>
  </div>

  <!-- Mode 1: Part 4 — Other / Grouped Check Results (All Collapsed by Default) -->
  <section v-if="showGroups && orderedGroups.length" class="rv-groups-section" role="region" aria-label="其他检查结果分组汇总">
    <div class="rv-section-head">
      <h4 class="rv-section-title">其他检查结果</h4>
      <span class="rv-section-sub">点击分组展开详细指标</span>
    </div>
    <div class="rv-groups-card">
      <div v-for="group in orderedGroups" :key="group.name" class="rv-group-row">
        <button
          type="button"
          class="rv-group-head"
          :aria-expanded="!!expandedGroups[group.name]"
          @click="toggleGroup(group.name)"
        >
          <div class="rv-group-title-wrap">
            <span class="rv-group-name">{{ group.name }}</span>
            <span class="rv-group-count">{{ group.count }} 项</span>
          </div>
          <div class="rv-group-right">
            <span class="rv-pill" :class="(group.warn_count || 0) > 0 ? 'is-warn' : 'is-ok-soft'">
              {{ groupStatusLabel(group) }}
            </span>
            <component :is="expandedGroups[group.name] ? ChevronDown : ChevronRight" :size="15" class="rv-caret" aria-hidden="true" />
          </div>
        </button>

        <div v-if="expandedGroups[group.name]" class="rv-table-wrap">
          <table class="rv-table">
            <thead>
              <tr>
                <th>检查项目</th>
                <th class="rv-right">结果</th>
                <th class="rv-right">参考 / 状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in group.items" :key="row.code + ':' + row.name + ':' + (row.unit || '')">
                <td class="rv-col-name">
                  <div>{{ row.name }}</div>
                  <div v-if="(visual.source_report_count || 0) > 1 && row.source_readings?.length" class="rv-row-sources">
                    <template v-if="row.multi_date">
                      <span v-for="(sr, sIdx) in row.source_readings" :key="sIdx" class="rv-row-source-chip">
                        {{ sr.date || '日期待确认' }} · {{ sr.value }}{{ sr.unit ? ` ${sr.unit}` : '' }}（#{{ sr.report_id }}）
                      </span>
                    </template>
                    <template v-else>
                      来源：{{ row.source_readings.map(sr => sr.report_id != null ? `报告 #${sr.report_id}` : '当前报告').join('、') }}
                    </template>
                  </div>
                </td>
                <td class="rv-right rv-col-val">
                  <span>{{ row.value }}</span><small v-if="row.unit">&nbsp;{{ row.unit }}</small>
                </td>
                <td class="rv-right rv-col-status">
                  <span class="rv-pill" :class="'is-' + row.tone">{{ row.badge }}</span>
                  <small v-if="row.reference && row.reference !== '—'" class="rv-col-ref">{{ row.reference }}</small>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </section>
</template>
