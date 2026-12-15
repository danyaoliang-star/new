<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { EChartsType } from 'echarts/core'
import { ChevronDown, ChevronRight, FileText, Info, Plus, Target } from 'lucide-vue-next'
import type { MedicalReport } from './MedicalFolder.vue'
import {
  clinicalDay,
  metricName,
  observationTime,
  type Care,
  type Catalog,
  type Observation,
  type TrendPoint,
  type TrendSeries,
  type Trends,
} from '../health-overview'

const props = defineProps<{
  detailMetric: string
  selectedCode: string
  condition: string
  memberId: number
  catalog: Catalog
  observations: Observation[]
  trends: Trends
  goals: Care['goals']
  reports: MedicalReport[]
  canWrite: boolean
  busy: boolean
  today: string
}>()

const emit = defineEmits<{
  'update:selectedCode': [code: string]
  'update:condition': [condition: string]
  addRecord: [code: string]
  openReport: [reportId: number]
}>()

type TimeRange = '3m' | '6m' | 'all'
const timeRange = ref<TimeRange>('all')
const detailLimit = ref(25)
const chartElement = ref<HTMLDivElement>()
let chart: EChartsType | undefined
let observer: ResizeObserver | undefined

watch([() => props.selectedCode, () => props.memberId], () => {
  detailLimit.value = 25
  timeRange.value = 'all'
})

const themePalette = {
  fbg: {
    color: '#087a67',
    light: '#10b981',
    areaTop: 'rgba(16, 185, 129, 0.22)',
    areaBottom: 'rgba(16, 185, 129, 0.01)',
    tint: '#e6f7f1',
    heroBg: 'linear-gradient(165deg, #ecfbf5 0%, #ffffff 48%)',
  },
  bp: {
    color: '#b84968',
    light: '#e11d48',
    areaTop: 'rgba(184, 73, 104, 0.20)',
    areaBottom: 'rgba(184, 73, 104, 0.01)',
    tint: '#fff0f4',
    heroBg: 'linear-gradient(165deg, #fff2f6 0%, #ffffff 48%)',
  },
  lipid: {
    color: '#5c4cc8',
    light: '#7c3aed',
    areaTop: 'rgba(92, 76, 200, 0.20)',
    areaBottom: 'rgba(92, 76, 200, 0.01)',
    tint: '#f1eeff',
    heroBg: 'linear-gradient(165deg, #f3f0ff 0%, #ffffff 48%)',
  },
  weight: {
    color: '#945021',
    light: '#d97706',
    areaTop: 'rgba(217, 119, 6, 0.18)',
    areaBottom: 'rgba(217, 119, 6, 0.01)',
    tint: '#fff3e8',
    heroBg: 'linear-gradient(165deg, #fff5eb 0%, #ffffff 48%)',
  },
  default: {
    color: '#2563eb',
    light: '#3b82f6',
    areaTop: 'rgba(37, 99, 235, 0.18)',
    areaBottom: 'rgba(37, 99, 235, 0.01)',
    tint: '#eef4ff',
    heroBg: 'linear-gradient(165deg, #eff5ff 0%, #ffffff 48%)',
  },
}

const theme = computed(() => {
  const code = props.selectedCode
  if (code === 'fbg') return themePalette.fbg
  if (props.detailMetric === 'bp' || code === 'sbp' || code === 'dbp') return themePalette.bp
  if (code === 'weight') return themePalette.weight
  if (['ldl', 'hdl', 'tg', 'tc', 'apob'].includes(code) || code.startsWith('lpa')) return themePalette.lipid
  return themePalette.default
})

const metricCodes = computed(() => (props.detailMetric === 'bp' ? ['sbp', 'dbp'] : [props.detailMetric]))

const selectedSeries = computed<TrendSeries[]>(() => props.trends.metrics[props.selectedCode] || [])

function groupCondition(group: TrendSeries) {
  const point = group.points[0] || group.conflicts[0]
  return point?.condition_key || point?.condition || '未注明'
}

const conditions = computed(() => ['全部条件', ...new Set(selectedSeries.value.map(groupCondition))])

const visibleSeries = computed(() =>
  selectedSeries.value.filter(group => props.condition === '全部条件' || !props.condition || groupCondition(group) === props.condition),
)

const rangeCutoff = computed(() => {
  if (timeRange.value === 'all') return null
  const base = observationTime(props.today)
  const days = timeRange.value === '3m' ? 92 : 183
  return base - days * 86400 * 1000
})

const rangedSeries = computed(() => {
  const cutoff = rangeCutoff.value
  if (cutoff === null) return visibleSeries.value
  return visibleSeries.value
    .map(group => ({
      ...group,
      points: group.points.filter(p => observationTime(p.measured_at) >= cutoff),
      conflicts: group.conflicts.filter(p => observationTime(p.measured_at) >= cutoff),
    }))
    .filter(group => group.points.length || group.conflicts.length)
})

const trend = computed<TrendPoint[]>(() =>
  rangedSeries.value.flatMap(group => [...group.points, ...group.conflicts]),
)

const allConditionTrend = computed<TrendPoint[]>(() =>
  visibleSeries.value.flatMap(group => [...group.points, ...group.conflicts]),
)

const trendUnit = computed(
  () => allConditionTrend.value[0]?.unit || props.catalog[props.selectedCode]?.unit || '',
)

const detailRecords = computed(() =>
  props.observations.filter(row => row.code === props.selectedCode),
)

const conditionFilteredRecords = computed(() => {
  if (!props.condition || props.condition === '全部条件') return detailRecords.value
  return detailRecords.value.filter(row => (row.condition || '未注明') === props.condition)
})

const detailGoals = computed(() =>
  props.goals.filter(goal => goal.code === props.selectedCode && goal.state === 'active'),
)

const latestRecord = computed(() => conditionFilteredRecords.value[0] || detailRecords.value[0] || null)

function formatRangeCompact(low: number | null, high: number | null) {
  if (low !== null && high !== null) return `${low}~${high}`
  if (low !== null) return `≥ ${low}`
  if (high !== null) return `≤ ${high}`
  return ''
}

function formatRangeLabel(low: number | null, high: number | null) {
  return [low !== null ? '≥ ' + low : '', high !== null ? '≤ ' + high : ''].filter(Boolean).join(' · ')
}

function matchingGoalFor(row?: Observation | null) {
  if (!detailGoals.value.length) return null
  if (row?.condition) {
    const exact = detailGoals.value.find(g => g.condition === row.condition)
    if (exact) return exact
  }
  return detailGoals.value[0] || null
}

function recordStatus(row?: Observation | null) {
  if (!row) return { label: '暂无记录', tone: 'neutral' as const }
  if (row.ref_low !== null || row.ref_high !== null) {
    if (row.ref_high !== null && row.value > row.ref_high) return { label: '高于参考范围', tone: 'warn' as const }
    if (row.ref_low !== null && row.value < row.ref_low) return { label: '低于参考范围', tone: 'warn' as const }
    return { label: '参考范围内', tone: 'good' as const }
  }
  const goal = matchingGoalFor(row)
  if (goal && (goal.low !== null || goal.high !== null)) {
    if (goal.high !== null && row.value > goal.high) return { label: '高于医生目标', tone: 'warn' as const }
    if (goal.low !== null && row.value < goal.low) return { label: '低于医生目标', tone: 'warn' as const }
    return { label: '符合医生目标', tone: 'good' as const }
  }
  return { label: '已记录', tone: 'neutral' as const }
}

const latestStatus = computed(() => recordStatus(latestRecord.value))

const activeChange = computed(() => {
  if (visibleSeries.value.length !== 1) return null
  return visibleSeries.value[0]?.change || null
})

const hasConflicts = computed(() => visibleSeries.value.some(group => group.conflicts.length > 0))

const nonComparableNotice = computed(() => {
  if (activeChange.value) return ''
  if (hasConflicts.value) return '同一测量时间存在冲突记录，已用散点标出，待核对后才能比较。'
  if (visibleSeries.value.length > 1) return '测量条件、来源或方法不同，已分组展示。选择测量条件查看同口径记录。'
  if (allConditionTrend.value.length > 0) return '需要至少两条测量条件明确、口径一致的记录才能比较变化。'
  return ''
})

const stats = computed(() => {
  const source = trend.value.length ? trend.value : allConditionTrend.value
  const values = source.map(p => p.value)
  if (!values.length) {
    const recValues = conditionFilteredRecords.value.map(r => r.value)
    if (!recValues.length) return null
    const min = Math.min(...recValues)
    const max = Math.max(...recValues)
    const avg = recValues.reduce((a, b) => a + b, 0) / recValues.length
    return { avg, min, max, count: recValues.length }
  }
  const min = Math.min(...values)
  const max = Math.max(...values)
  const avg = values.reduce((a, b) => a + b, 0) / values.length
  return { avg, min, max, count: values.length }
})

function formatStatNumber(val: number) {
  if (['sbp', 'dbp'].includes(props.selectedCode)) return String(Math.round(val))
  return Number(val.toFixed(2)).toString()
}

function formatHeroTime(iso: string) {
  const clean = iso.replace('T', ' ').slice(0, 16)
  const currentYear = props.today.slice(0, 4)
  return clean.startsWith(currentYear + '-') ? clean.slice(5) : clean
}

function formatRowTime(iso: string) {
  return iso.replace('T', ' ').slice(0, 16)
}

function sourceLabel(row: Observation) {
  if (row.source_kind && row.source_kind !== 'manual' && row.source_kind !== '人工记录') return row.source_kind
  return '手动记录'
}

const activeReferenceBand = computed(() => {
  const goal = detailGoals.value.find(g => !props.condition || props.condition === '全部条件' || g.condition === props.condition) || detailGoals.value[0]
  if (goal && (goal.low !== null || goal.high !== null)) {
    return { low: goal.low, high: goal.high, label: `医生目标 ${formatRangeCompact(goal.low, goal.high)}` }
  }
  const withRef = conditionFilteredRecords.value.find(r => r.ref_low !== null || r.ref_high !== null)
  if (withRef) {
    return { low: withRef.ref_low, high: withRef.ref_high, label: `参考范围 ${formatRangeCompact(withRef.ref_low, withRef.ref_high)}` }
  }
  return null
})

function computeYAxisBounds(values: number[], band: { low: number | null; high: number | null } | null) {
  const code = props.selectedCode
  const isBP = code === 'sbp' || code === 'dbp'
  const minSpanMap: Record<string, number> = {
    fbg: 2.4,
    sbp: 30,
    dbp: 20,
    ldl: 1.6,
    hdl: 0.8,
    tg: 1.2,
    tc: 2.0,
    weight: 4.0,
  }
  let low = Math.min(...values)
  let high = Math.max(...values)

  if (band) {
    if (band.low !== null) low = Math.min(low, band.low)
    if (band.high !== null) high = Math.max(high, band.high)
  }

  const rawSpan = high - low
  const minSpan = minSpanMap[code] ?? Math.max(1, (Math.abs(high) || 1) * 0.25)
  const targetSpan = Math.max(rawSpan * 1.35, minSpan)
  const center = (low + high) / 2
  let yMin = center - targetSpan / 2
  let yMax = center + targetSpan / 2

  const step = isBP ? 10 : targetSpan <= 1.2 ? 0.5 : targetSpan <= 4 ? 1 : targetSpan <= 10 ? 2 : Math.ceil(targetSpan / 4)
  yMin = Math.max(0, Math.floor(yMin / step) * step)
  yMax = Math.ceil(yMax / step) * step
  if (yMax <= yMin) yMax = yMin + step * 3

  return { yMin, yMax, step, decimals: isBP ? 0 : step < 1 ? 1 : 1 }
}

const seriesWithChangeCount = computed(() => visibleSeries.value.filter(group => group.change).length)

const chartSpanInfo = computed(() => {
  const times = trend.value.map(p => observationTime(p.measured_at)).sort((a, b) => a - b)
  if (!times.length) return null
  const minT = times[0]
  const maxT = times[times.length - 1]
  const spanDays = (maxT - minT) / 86400000
  const startDay = clinicalDay(new Date(minT))
  const endDay = clinicalDay(new Date(maxT))
  const sixMonthsCutoff = observationTime(props.today) - 183 * 86400 * 1000
  const recentCount = times.filter(t => t >= sixMonthsCutoff).length
  const hasWideGap = timeRange.value === 'all' && times.length >= 3 && spanDays > 220 && recentCount >= 2 && recentCount < times.length
  return {
    startDay,
    endDay,
    label: startDay === endDay ? startDay : `${startDay} 至 ${endDay}`,
    hasWideGap,
  }
})

function formatClockTime(time: number) {
  return new Date(time).toLocaleTimeString('sv-SE', {
    timeZone: 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
  })
}

async function renderChart() {
  await nextTick()
  const element = chartElement.value
  if (!element || !trend.value.length) {
    observer?.disconnect()
    chart?.dispose()
    chart = undefined
    return
  }
  if (chart?.getDom() !== element) {
    const { init } = await import('../health-chart')
    if (chartElement.value !== element) return
    if (chart?.getDom() !== element) {
      chart?.dispose()
      chart = init(element)
    }
  }
  if (!chart) return
  observer?.disconnect()
  observer = new ResizeObserver(() => chart?.resize())
  observer.observe(element)

  const plotted = rangedSeries.value
    .flatMap((group, idx) => [
      { points: group.points, type: group.change && group.points.length >= 2 ? ('line' as const) : ('scatter' as const), conflict: false, seriesIdx: idx },
      { points: group.conflicts, type: 'scatter' as const, conflict: true, seriesIdx: idx },
    ])
    .filter(group => group.points.length)

  const allValues = plotted.flatMap(g => g.points.map(p => p.value))
  const allTimes = plotted.flatMap(g => g.points.map(p => observationTime(p.measured_at))).sort((a, b) => a - b)
  const minT = allTimes[0]
  const maxT = allTimes[allTimes.length - 1]
  const spanMs = maxT - minT
  const spanDays = spanMs / 86400000
  const spansYears = clinicalDay(new Date(minT)).slice(0, 4) !== clinicalDay(new Date(maxT)).slice(0, 4)
  const xPad = spanMs > 0 ? Math.max(spanMs * 0.055, 86400000 * 0.5) : 86400000
  const xMin = minT - xPad
  const xMax = maxT + xPad

  let minGap = Infinity
  for (let i = 1; i < allTimes.length; i++) {
    const gap = allTimes[i] - allTimes[i - 1]
    if (gap > 0 && gap < minGap) minGap = gap
  }
  const densePoints = spanMs > 0 && minGap / spanMs < 0.085

  const band = activeReferenceBand.value
  const { yMin, yMax, step, decimals } = computeYAxisBounds(allValues, band)
  const paletteColors = [theme.value.color, '#2563eb', '#7c3aed', '#d97706']

  const markAreaData =
    band && band.low !== null && band.high !== null
      ? [[{ yAxis: band.low, name: band.label }, { yAxis: band.high }]]
      : []

  const markLineData: Record<string, unknown>[] = []
  if (band && (band.low === null || band.high === null)) {
    const bound = band.high !== null ? band.high : band.low!
    markLineData.push({
      yAxis: bound,
      label: { formatter: band.label, position: 'insideEndTop', color: '#047857', fontSize: 11 },
    })
  }

  chart.setOption(
    {
      animationDuration: 360,
      grid: { left: 38, right: 16, top: 20, bottom: 28 },
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'line',
          lineStyle: { color: '#cbd5e1', width: 1, type: 'dashed' },
        },
        backgroundColor: '#ffffff',
        borderColor: '#e2e8f0',
        borderWidth: 1,
        padding: [8, 12],
        textStyle: { color: '#141824', fontSize: 12 },
        extraCssText: 'border-radius: 12px; box-shadow: 0 6px 20px rgba(15, 23, 42, 0.12);',
        formatter: (params: unknown) => {
          const items = Array.isArray(params) ? params : [params]
          const lines: string[] = []
          items.forEach(item => {
            const { seriesIndex, dataIndex } = item as { seriesIndex: number; dataIndex: number }
            const group = plotted[seriesIndex]
            const row = group?.points[dataIndex]
            if (!row) return
            const timeStr = row.measured_at.slice(0, 16).replace('T', ' ')
            const dotColor = group.conflict ? '#d97706' : paletteColors[group.seriesIdx % paletteColors.length]
            lines.push(
              `<div style="font-size:11px;color:#64748b;margin-bottom:2px">${timeStr}</div>` +
              `<div style="display:flex;align-items:center;gap:6px;font-weight:700;font-size:14px;color:#141824">` +
              `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${dotColor}"></span>` +
              `<span>${row.value} <span style="font-weight:500;font-size:11px;color:#64748b">${row.unit}</span></span>` +
              `</div>` +
              `<div style="font-size:11px;color:#64748b;margin-top:2px">${[row.condition || '条件未注明', row.source_kind && row.source_kind !== 'manual' && row.source_kind !== '人工记录' ? row.source_kind : '手动记录', group.conflict ? '同一时点存在冲突' : ''].filter(Boolean).join(' · ')}</div>`,
            )
          })
          return lines.join('<div style="height:6px"></div>')
        },
      },
      xAxis: {
        type: 'time',
        min: xMin,
        max: xMax,
        splitNumber: 4,
        axisLine: { lineStyle: { color: '#e5e9f2' } },
        axisTick: { show: false },
        axisLabel: {
          color: '#7b8496',
          fontSize: 11,
          margin: 10,
          hideOverlap: true,
          alignMinLabel: 'left',
          alignMaxLabel: 'right',
          formatter: (time: number) => {
            const day = clinicalDay(new Date(time))
            if (spanDays <= 1.5) return formatClockTime(time)
            if (spansYears) return `${day.slice(2, 4)}/${day.slice(5, 7)}`
            return day.slice(5).replace('-', '/')
          },
        },
      },
      yAxis: {
        type: 'value',
        min: yMin,
        max: yMax,
        interval: step,
        splitLine: { lineStyle: { color: '#edf1f7', type: 'dashed' } },
        axisLabel: {
          color: '#7b8496',
          fontSize: 11,
          formatter: (val: number) => (decimals > 0 ? val.toFixed(decimals) : String(Math.round(val))),
        },
      },
      series: plotted.map((group, index) => {
        const lineColor = group.conflict ? '#d97706' : paletteColors[group.seriesIdx % paletteColors.length]
        const isPrimaryLine = group.type === 'line' && !group.conflict && index === 0
        const normalDot = densePoints ? 5.5 : 7
        const latestDot = densePoints ? 8.5 : 9.5
        return {
          type: group.type,
          smooth: group.type === 'line' ? 0.28 : false,
          showSymbol: true,
          symbol: 'circle',
          symbolSize: (_val: unknown, params: { dataIndex: number }) =>
            isPrimaryLine && params.dataIndex === group.points.length - 1 ? latestDot : normalDot,
          data: group.points.map(row => [observationTime(row.measured_at), row.value]),
          itemStyle: {
            color: lineColor,
            borderColor: '#ffffff',
            borderWidth: densePoints ? 1.5 : 2,
          },
          lineStyle: group.type === 'line' ? { width: 2.5, color: lineColor } : undefined,
          areaStyle: isPrimaryLine
            ? {
                color: {
                  type: 'linear',
                  x: 0,
                  y: 0,
                  x2: 0,
                  y2: 1,
                  colorStops: [
                    { offset: 0, color: theme.value.areaTop },
                    { offset: 1, color: theme.value.areaBottom },
                  ],
                },
              }
            : undefined,
          markArea:
            index === 0 && markAreaData.length
              ? {
                  silent: true,
                  itemStyle: { color: 'rgba(16, 185, 129, 0.08)' },
                  label: {
                    show: true,
                    position: 'insideBottomRight',
                    color: '#047857',
                    fontSize: 11,
                    distance: 6,
                  },
                  data: markAreaData,
                }
              : undefined,
          markLine:
            index === 0 && markLineData.length
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: '#10b981', type: 'dashed', width: 1.2 },
                  data: markLineData,
                }
              : undefined,
        }
      }),
    },
    true,
  )
}

watch([() => props.selectedCode, () => props.condition, timeRange, trend, activeReferenceBand], renderChart, { flush: 'post' })
onMounted(renderChart)
onUnmounted(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div
    class="metric-detail"
    :style="{
      '--md-accent': theme.color,
      '--md-accent-light': theme.light,
      '--md-tint': theme.tint,
      '--md-hero-bg': theme.heroBg,
    }"
  >
    <!-- Blood pressure segmented toggle (only when metric has multiple sub-codes like sbp/dbp) -->
    <div v-if="metricCodes.length > 1" class="md-bp-segment" role="tablist" aria-label="选择血压指标">
      <button
        v-for="code in metricCodes"
        :key="code"
        type="button"
        role="tab"
        :aria-selected="selectedCode === code"
        :class="{ active: selectedCode === code }"
        @click="emit('update:selectedCode', code)"
      >
        {{ metricName(code, catalog) }}
      </button>
    </div>

    <!-- 1. Hero KPI Summary Card -->
    <section class="health-panel md-hero-card">
      <template v-if="latestRecord">
        <div class="md-hero-meta">
          <span class="md-hero-time">最新测量 · {{ formatHeroTime(latestRecord.measured_at) }}</span>
          <span v-if="latestRecord.condition" class="md-condition-badge">{{ latestRecord.condition }}</span>
        </div>

        <div class="md-hero-value-row">
          <div class="md-hero-number">
            <strong>{{ latestRecord.value }}</strong>
            <span class="md-hero-unit">{{ trendUnit || catalog[latestRecord.code]?.unit }}</span>
          </div>
          <span class="md-status-pill" :class="'is-' + latestStatus.tone">
            <i class="md-dot" aria-hidden="true"></i>
            {{ latestStatus.label }}
          </span>
        </div>

        <!-- Delta pill when comparable change exists -->
        <div v-if="activeChange" class="md-delta-row">
          <span
            class="md-delta-pill"
            :class="activeChange.delta < 0 ? 'is-down' : activeChange.delta > 0 ? 'is-up' : 'is-flat'"
          >
            {{ activeChange.delta < 0 ? '↓' : activeChange.delta > 0 ? '↑' : '→' }}
            {{ Math.abs(activeChange.delta).toFixed(2) }}
            <template v-if="activeChange.percent_change !== null">
              ({{ activeChange.percent_change > 0 ? '+' : '' }}{{ activeChange.percent_change.toFixed(2) }}%)
            </template>
          </span>
          <span class="md-delta-context">
            较 {{ activeChange.from.measured_at.slice(0, 10) }}
            <span class="md-delta-pair">（{{ activeChange.from.value }} → {{ activeChange.to.value }} {{ activeChange.unit }}）</span>
          </span>
        </div>
        <p v-else-if="nonComparableNotice" class="md-inline-notice">
          {{ nonComparableNotice }}
        </p>

        <!-- 3-column mini stats -->
        <div v-if="stats" class="md-stats-grid">
          <div class="md-stat-cell">
            <strong>{{ formatStatNumber(stats.avg) }}</strong>
            <span>区间均值</span>
          </div>
          <div class="md-stat-cell">
            <strong>
              {{ stats.min === stats.max ? formatStatNumber(stats.min) : `${formatStatNumber(stats.min)}~${formatStatNumber(stats.max)}` }}
            </strong>
            <span>最低~最高</span>
          </div>
          <div class="md-stat-cell">
            <strong>{{ stats.count }} 次</strong>
            <span>累计记录</span>
          </div>
        </div>
      </template>

      <div v-else class="md-hero-empty">
        <strong>暂无测量记录</strong>
        <p>记录一次{{ metricName(selectedCode, catalog) }}，即可开始追踪健康变化趋势。</p>
      </div>

      <button
        v-if="canWrite"
        type="button"
        class="primary md-add-cta"
        :disabled="busy"
        @click="emit('addRecord', selectedCode)"
      >
        <Plus :size="18" />
        <span>新增记录</span>
      </button>
    </section>

    <!-- 2. Trend Chart Card -->
    <section class="health-panel md-chart-card">
      <div class="md-chart-header">
        <h2>趋势变化</h2>
        <div class="md-range-tabs" role="group" aria-label="时间范围">
          <button type="button" :class="{ active: timeRange === '3m' }" @click="timeRange = '3m'">近3月</button>
          <button type="button" :class="{ active: timeRange === '6m' }" @click="timeRange = '6m'">近半年</button>
          <button type="button" :class="{ active: timeRange === 'all' }" @click="timeRange = 'all'">全部</button>
        </div>
      </div>

      <!-- Condition filter only appears when multiple distinct conditions exist -->
      <div v-if="conditions.length > 2" class="md-filter-bar">
        <span class="md-filter-label">测量条件</span>
        <div class="md-select-wrap">
          <select
            :value="condition"
            aria-label="选择测量条件"
            @change="emit('update:condition', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="choice in conditions" :key="choice" :value="choice">{{ choice }}</option>
          </select>
          <ChevronDown :size="14" class="md-select-caret" aria-hidden="true" />
        </div>
      </div>

      <div v-if="trend.length" class="md-chart-subbar">
        <span class="md-chart-unit">{{ trendUnit }}</span>
        <span v-if="chartSpanInfo" class="md-chart-span">{{ chartSpanInfo.label }}</span>
      </div>
      <div
        v-if="trend.length"
        ref="chartElement"
        class="chart md-chart-canvas"
        role="img"
        :aria-label="metricName(selectedCode, catalog) + '历史测量'"
        :data-series-with-change="seriesWithChangeCount"
      ></div>
      <div v-else class="md-chart-empty">
        <p>{{ allConditionTrend.length ? '所选时间范围内暂无测量记录。' : '暂无可展示的趋势记录。' }}</p>
        <button v-if="allConditionTrend.length && timeRange !== 'all'" type="button" class="health-link" @click="timeRange = 'all'">
          查看全部记录
        </button>
      </div>
      <div v-if="chartSpanInfo?.hasWideGap" class="md-span-tip">
        <span>含较早历史记录，近期趋势偏集中</span>
        <button type="button" @click="timeRange = '6m'">聚焦近半年 →</button>
      </div>
      <p v-if="activeChange && hasConflicts" class="md-conflict-note">同一时点的冲突记录已用橙点单独标出并排除在变化计算外。</p>
    </section>

    <!-- 3. Doctor Goals Card (when present) -->
    <section v-if="detailGoals.length" class="health-panel md-goal-card">
      <div class="md-goal-header">
        <span class="md-goal-icon"><Target :size="17" /></span>
        <h2>医生控制目标</h2>
      </div>
      <ul class="md-goal-list">
        <li v-for="goal in detailGoals" :key="goal.id">
          <div class="md-goal-range">
            <strong>{{ formatRangeLabel(goal.low, goal.high) }}</strong>
            <span>{{ catalog[selectedCode]?.unit }}</span>
          </div>
          <small>{{ goal.condition }} · {{ goal.source }} · {{ goal.goal_date }}</small>
        </li>
      </ul>
    </section>

    <!-- 4. History Records Section -->
    <section class="md-history-section">
      <div class="md-history-heading">
        <h2>历史记录</h2>
        <span>共 {{ detailRecords.length }} 条</span>
      </div>

      <div v-if="detailRecords.length" class="health-panel md-history-card">
        <ul class="md-history-list">
          <li v-for="row in detailRecords.slice(0, detailLimit)" :key="row.id" class="md-history-row">
            <div class="md-row-top">
              <div class="md-row-val">
                <i class="md-dot" :class="'is-' + recordStatus(row).tone" aria-hidden="true"></i>
                <strong>{{ row.value }}</strong>
                <span class="md-row-unit">{{ catalog[row.code]?.unit }}</span>
                <span v-if="recordStatus(row).tone === 'warn'" class="md-row-alert">{{ recordStatus(row).label }}</span>
              </div>
              <time class="md-row-time">{{ formatRowTime(row.measured_at) }}</time>
            </div>

            <div class="md-row-tags">
              <span v-if="row.condition" class="md-tag">{{ row.condition }}</span>
              <button
                v-if="row.report_id && reports.some(report => report.id === row.report_id)"
                type="button"
                class="md-tag is-link"
                @click="emit('openReport', row.report_id)"
              >
                <FileText :size="12" />
                <span>体检报告 #{{ row.report_id }}</span>
                <ChevronRight :size="12" />
              </button>
              <a
                v-else-if="row.report_id"
                class="md-tag is-link"
                :href="'/api/v1/members/' + memberId + '/reports/' + row.report_id + '/file'"
                target="_blank"
                rel="noopener"
              >
                <FileText :size="12" />
                <span>来源报告 #{{ row.report_id }}</span>
              </a>
              <span v-else class="md-tag">{{ sourceLabel(row) }}</span>
              <span v-if="formatRangeCompact(row.ref_low, row.ref_high)" class="md-tag is-ref">
                参考 {{ formatRangeCompact(row.ref_low, row.ref_high) }}
              </span>
            </div>

            <p v-if="row.note" class="md-row-note">备注：{{ row.note }}</p>
          </li>
        </ul>

        <button
          v-if="detailRecords.length > detailLimit"
          type="button"
          class="md-more-btn"
          @click="detailLimit += 25"
        >
          显示更多记录（剩余 {{ detailRecords.length - detailLimit }} 条）
        </button>
      </div>
      <div v-else class="health-panel md-history-empty">
        还没有这个指标的历史记录。
      </div>
    </section>

    <!-- 5. Subtle Medical Disclaimer -->
    <p class="md-disclaimer">
      <Info :size="13" aria-hidden="true" />
      <span>数值变化仅供参考，不直接代表疾病进展或用药效果</span>
    </p>
  </div>
</template>
