<script setup lang="ts">
import { computed } from 'vue'

export type ReportDetails = {
  version: string
  readings: {
    id: string
    name: string
    value: number
    unit: string
    reference: string
    status: string
    report_id?: number | null
    condition?: string
    date?: string
    origin?: string
    original?: { 值: number; 单位: string }
  }[]
  calculations: { code: string; name: string; unit: string; from: string; to: string; delta: number
    percent_change: number | null; condition_limitation: boolean; method_limitation?: boolean }[]
  clinical_comparisons?: {
    id: string; measurement: string; source: string; purpose: string; scope: string; conditions: string
    missing: string[]
    comparison?: { operator: string; boundary: number; unit: string; met: boolean }
  }[]
  clinical_notes?: { report_id?: number | null; note: string }[]
  derived_calculations?: { report_id?: number | null; name: string; value: number; unit: string; formula: string }[]
}

const props = defineProps<{ details: ReportDetails }>()
const emit = defineEmits<{ citation: [id: string] }>()
const names = computed(() => new Map(props.details.readings.map(row => [row.id, row.name])))
const scopeLabels: Record<string, string> = { applicable: '适用条件已核对', conditional: '适用条件待核对', outside_scope: '超出此依据的适用范围' }
const groups = computed(() => {
  const reports = new Map<number | null, ReportDetails['readings']>()
  for (const row of props.details.readings) {
    const id = row.report_id ?? null
    if (!reports.has(id)) reports.set(id, [])
    reports.get(id)!.push(row)
  }
  return Array.from(reports, ([id, readings]) => ({ id, readings }))
})
const value = (input: number) => String(Number(input.toPrecision(7)))
const isAbnormal = (row: ReportDetails['readings'][number]) => /高于|低于|偏高|偏低|异常/.test(row.status || '')
const abnormalCount = computed(() => props.details.readings.filter(isAbnormal).length)
</script>

<template>
  <details class="chat-report-source analysis-readings">
    <summary>全部报告读数与计算（{{ details.readings.length }} 项<template v-if="abnormalCount"> · {{ abnormalCount }} 项异常</template>）</summary>
    <section v-if="details.clinical_notes?.length" class="clinical-header-notes">
      <h4>原报告页眉临床诊断（医生原件记录）</h4>
      <p v-for="item in details.clinical_notes" :key="(item.report_id ?? 'pasted') + ':' + item.note">
        <template v-if="item.report_id">报告 #{{ item.report_id }}：</template>{{ item.note }}
        <small>此为原报告页眉医生记录，不等同于本次 AI 根据检验数值作出的分析。</small>
      </p>
    </section>
    <section v-for="group in groups" :key="group.id ?? 'pasted'">
      <h4 v-if="group.id">报告 #{{ group.id }}<template v-if="group.readings[0]?.date"> · {{ group.readings[0].date }}</template></h4>
      <dl v-for="row in group.readings.filter(isAbnormal)" :key="row.id" class="analysis-reading">
        <dt>{{ row.name }}</dt>
        <dd>
          <b>{{ value(row.value) }} {{ row.unit }}</b>
          <small>{{ row.status }}<template v-if="row.origin"> · {{ row.origin }}</template></small>
          <small v-if="row.reference">参考 {{ row.reference }} {{ row.unit }}</small>
          <small v-if="row.condition">{{ row.condition }}</small>
          <small v-if="row.original">原报告 {{ value(row.original.值) }} {{ row.original.单位 }}</small>
        </dd>
      </dl>
      <details v-if="group.readings.some(row => !isAbnormal(row))" class="normal-readings">
        <summary>参考范围内指标（{{ group.readings.filter(row => !isAbnormal(row)).length }} 项）</summary>
        <dl v-for="row in group.readings.filter(row => !isAbnormal(row))" :key="row.id" class="analysis-reading">
          <dt>{{ row.name }}</dt>
          <dd>
            <b>{{ value(row.value) }} {{ row.unit }}</b>
            <small>{{ row.status }}<template v-if="row.origin"> · {{ row.origin }}</template></small>
            <small v-if="row.reference">参考 {{ row.reference }} {{ row.unit }}</small>
            <small v-if="row.condition">{{ row.condition }}</small>
            <small v-if="row.original">原报告 {{ value(row.original.值) }} {{ row.original.单位 }}</small>
          </dd>
        </dl>
      </details>
    </section>
    <section v-if="details.derived_calculations?.length">
      <h4>后端推导计算指标</h4>
      <dl v-for="item in details.derived_calculations" :key="(item.report_id ?? 'pasted') + ':' + item.name" class="analysis-reading">
        <dt>{{ item.name }}</dt>
        <dd>
          <b>{{ value(item.value) }} {{ item.unit }}</b>
          <small>后端计算值（{{ item.formula }}）· 非原报告直接实测</small>
          <small>原报告未提供参考范围</small>
        </dd>
      </dl>
    </section>
    <section v-if="details.calculations.length">
      <h4>计算出的变化</h4>
      <p v-for="calculation in details.calculations" :key="`${calculation.code}:${calculation.from}:${calculation.to}`">
        {{ calculation.name }} {{ calculation.delta > 0 ? '+' : '' }}{{ value(calculation.delta) }} {{ calculation.unit }}
        <template v-if="calculation.percent_change !== null">（{{ value(calculation.percent_change) }}%）</template>
        <small v-if="calculation.condition_limitation || calculation.method_limitation">检测条件或方法需核对</small>
      </p>
    </section>
    <section v-if="details.clinical_comparisons?.length">
      <h4>临床依据与适用条件</h4>
      <p v-for="item in details.clinical_comparisons" :key="item.id">
        {{ names.get(item.measurement) }} · {{ scopeLabels[item.scope] }}
        <small>{{ item.conditions }}</small>
        <small v-if="item.missing.length">待核对 {{ item.missing.join('、') }}</small>
        <small v-if="item.comparison">{{ item.comparison.met ? '达到' : '未达到' }}该依据的数值条件
          {{ item.comparison.operator }} {{ value(item.comparison.boundary) }} {{ item.comparison.unit }}</small>
        <button class="text-link" type="button" @click="emit('citation', item.source)">查看依据 {{ item.source }}</button>
      </p>
    </section>
  </details>
</template>

<style scoped>
.analysis-readings { margin-top: 0; border: 1px solid var(--border-subtle, #e3e8f0); border-radius: 10px; background: var(--bg-canvas, #f6f8fb); padding: 8px 10px; }
.analysis-readings > summary { font-size: 13px; font-weight: 500; color: var(--text-primary, #141824); cursor: pointer; }
.analysis-readings section { display: grid; gap: .35rem; margin-top: .6rem }
.analysis-readings h4, .analysis-readings p { margin: 0; font-size: 13px }
.analysis-reading { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .4rem; margin: 0; padding: .4rem 0; border-top: 1px solid var(--border-subtle, #e3e8f0); font-size: 13px }
.analysis-reading dd { display: grid; gap: .18rem; margin: 0; text-align: right }
.analysis-reading dt, .analysis-reading dd { overflow-wrap: anywhere }
.analysis-readings small { display: block; color: var(--text-muted, #7b8496); font-size: 12px }
</style>
