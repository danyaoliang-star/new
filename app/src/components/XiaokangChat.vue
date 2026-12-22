<script setup lang="ts">
import AgentInbox from './AgentInbox.vue'
import ChatPlanChange, { type PlanChangeDraft } from './ChatPlanChange.vue'
import ChatPlanDraft from './ChatPlanDraft.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import HealthFacts from './HealthFacts.vue'
import MarkdownMessage from './MarkdownMessage.vue'
import MemoryExtraction from './MemoryExtraction.vue'
import ReportAnalysisDetails from './ReportAnalysisDetails.vue'
import type { ReportDetails } from './ReportAnalysisDetails.vue'
import ReportVisualSummary, { type ReportVisual } from './ReportVisualSummary.vue'
import FollowupQuestionsCard, { type FollowupQuestions, type FollowupSubmission, type FollowupSupplementPayload } from './FollowupQuestionsCard.vue'
import ReportReview from './ReportReview.vue'
import { ArrowUp, Plus, MessageCircle, FileHeart, FileText, Activity, CalendarCheck, HeartPulse, Menu, ChevronDown, ChevronRight, X, Square, SquarePen, Search, Pencil, Check, Copy, ImagePlus, MoreHorizontal, BookOpen, ShieldCheck, Lock, RotateCcw } from 'lucide-vue-next'
import type { MedicalReport } from './MedicalFolder.vue'
import MemberAvatar from './MemberAvatar.vue'
import { reportTitle } from '../report-labels'
import { isFamilyHistoryStatement } from '../memory-category'
import { chatStreamType, createReplyReveal, readChatReply, type ReportStage } from '../chat-stream'
import { activeStandingCategoryShorts, type AIPrivacyCategoryKey, type AIPrivacyPolicy, type OutboundManifest } from '../ai-privacy'
import { addDaysIso, buildReportActionPack, type ReportActionPack } from '../plan-recommendations'

type Attachment = { report_id: number; name: string; mime: string; url: string }
type KnowledgeSource = { id: string; title: string; summary: string; excerpt?: string; excerpt_kind?: 'original' | 'summary'; publisher: string; url: string; source_url?: string; section: string; chapter_path?: string; audience: string; version: string; document?: string; page?: string; physical_page?: number; printed_page?: string; local_pdf_url?: string | null; published_on?: string; published_year?: number; applicability?: string; rights?: string }
type ReportSource = { id: string; report_id: number; date: string | null }
type AutoAnalysis = 'recognizing' | 'queued' | 'processing' | 'blocked' | 'stopped' | 'failed'
type AnalysisAttempt = {
  id: number; started_at: string; generating_at: string | null; checking_at: string | null
  finished_at: string | null; result: 'done' | 'failed' | 'stopped' | null; reason: string | null
}
type ReportSkill = 'compare-reports' | 'prepare-followup'
type FollowupOption = { id: number; title: string; due_date: string; state: string }
type ComparisonTask = {
  state: 'running' | 'waiting_reports' | 'done' | 'failed' | 'interrupted'
  destination: string; report_ids: number[]; skill_version: string; skill_name?: ReportSkill
  followup_id?: number; followup_stale?: boolean
  trace: { at: string; state: string; steps: { tool: string; ok: boolean }[]; fallback: boolean
    context?: { peak_bytes: number; omitted_turns: number }; ranking?: string }[]
}
type InvestigationTask = {
  state: 'running' | 'waiting_answer' | 'done' | 'failed' | 'interrupted'
  destination: string; question?: string | null
  trace: { at: string; state: string; steps: { tool: string; ok: boolean; count?: number }[]; fallback: boolean }[]
}
type FactSource = { id: string; name: string; subject: string; source_kind: string; clinical_review: string; occurred_on?: string; recorded_at?: string; conversation_id?: number; message_id?: number }
type MeasurementSource = { record_id: number; report_id: number | null; name: string; value: number; unit: string; date: string; condition: string; evidence_type: string }
type Message = { id: number; role: 'user' | 'assistant'; content: string; mode?: string; plan_draft?: any; plan_change_draft?: PlanChangeDraft; report_details?: ReportDetails; report_visual?: ReportVisual; followup_questions?: FollowupQuestions; evidence_origin?: 'pasted_report'; knowledge_mode?: 'hybrid' | 'lexical'; knowledge_notice?: string; incomplete?: string; analysis_status?: 'failed'; failure_message?: string; trace_id?: string; report_id?: number; report_ids?: number[]; report_comparison?: string; created_at?: string | null; attachments?: Attachment[]; knowledge_sources?: KnowledgeSource[]; report_sources?: ReportSource[]; fact_sources?: FactSource[]; required_scope?: string; measurement_sources?: MeasurementSource[]; outbound_manifest?: OutboundManifest; local_only?: boolean; suggest_memory_save?: boolean; uploading?: boolean; upload_receipt?: boolean; auto_analysis?: AutoAnalysis; auto_analysis_note?: string; analysis_attempts?: AnalysisAttempt[]; analysis_upload_message_id?: number; analysis_stale?: boolean; changed_report_ids?: number[]; comparison_task?: ComparisonTask; investigation_task?: InvestigationTask; memory_proposal?: { content: string; too_long: boolean; saved: boolean; state: string | null } }
const comparisonToolNames: Record<string, string> = {
  load_skill: '加载比较技能', read_selected_reports: '查看所选报告',
  compare_measurements: '对照指标', search_guidelines: '检索已审指南', read_knowledge_source: '核对指南原文与表格', unknown: '未知工具',
  read_followup: '核对已选复查安排', read_related_history: '核对相关历史测量',
  read_health_context: '核对已授权档案', ask_clarification: '补充关键条件',
}
const analysisReasons: Record<string, string> = {
  interrupted: '服务重启，解读已中断',
  stopped_by_user: '已停止',
  permission_changed: '资料访问权限已变化',
  evidence_changed: '报告或参考资料已更新',
  model_destination_changed: '解读服务已变更，请重新确认发送范围',
  configuration: '解读服务暂不可用',
  api_timeout: '解读服务响应超时',
  source_check: '未通过依据核对',
  medical_safety: '未通过医学安全核对',
}
function isValidReportVisual(visual?: ReportVisual | null): visual is ReportVisual {
  if (!visual || typeof visual !== 'object') return false
  if (visual.mode === 'longterm') {
    return Array.isArray(visual.trends) && (visual.trends.length > 0 || (Array.isArray(visual.context_tags) && visual.context_tags.length > 0))
  }
  return Array.isArray(visual.abnormal) && Array.isArray(visual.groups) && (visual.abnormal.length > 0 || visual.groups.length > 0)
}

function splitReportSections(content: string): { lead: string; analysis: string; nextSteps: string; trailingNotice: string } {
  const trimmed = (content || '').trim()
  if (!trimmed) return { lead: '', analysis: '', nextSteps: '', trailingNotice: '' }
  // Cleanly separate the backend-appended single-report subject notice so it never duplicates the CTA bar
  let body = trimmed
  let trailingNotice = ''
  const trailingMatch = /\r?\n[ \t]*\r?\n(本次仅解读所提供的报告。[^\n]*)$/.exec(body)
  if (trailingMatch && trailingMatch.index !== undefined) {
    trailingNotice = trailingMatch[1]!.trim()
    body = body.slice(0, trailingMatch.index).trim()
  }
  let lead = ''
  let rest = body
  const match = /\r?\n[ \t]*\r?\n/.exec(body)
  if (!match) {
    if (!/^(?:#{1,6}\s|[-*+•]\s|\d+[.)]\s)/.test(body)) {
      return { lead: body, analysis: '', nextSteps: '', trailingNotice }
    }
  } else {
    const first = body.slice(0, match.index).trim()
    if (first && !/^(?:#{1,6}\s|[-*+•]\s|\d+[.)]\s|\|)/.test(first)) {
      lead = first
      rest = body.slice(match.index + match[0].length).trim()
    }
  }
  // Only split on an exact top-level Markdown heading for next steps; otherwise keep rest intact.
  const nextHeading = /(?:^|\r?\n)(#{2,3}\s+(?:下一步建议|后续建议|行动建议|下一步行动)[^\r\n]*)/.exec(rest)
  if (!nextHeading || nextHeading.index === undefined) {
    return { lead, analysis: rest, nextSteps: '', trailingNotice }
  }
  const headingStart = nextHeading.index + (rest[nextHeading.index] === '\n' ? 1 : rest.slice(nextHeading.index, nextHeading.index + 2) === '\r\n' ? 2 : 0)
  const analysis = rest.slice(0, headingStart).trim()
  const nextSteps = rest.slice(headingStart).trim()
  return { lead, analysis, nextSteps, trailingNotice }
}

function attemptResult(attempt: AnalysisAttempt) {
  if (attempt.result === 'done') return '已完成'
  if (attempt.reason && analysisReasons[attempt.reason]) return analysisReasons[attempt.reason]
  if (attempt.result === 'failed') return '解读未完成'
  if (attempt.result === 'stopped') return '已停止'
  return '进行中'
}
type Chat = { id: number; title: string; created_at: string; updated_at: string }
const props = defineProps<{
  memberId: number
  memberName: string
  memberRelation?: string
  loading: boolean
  canRead: boolean
  canSupervise: boolean
  canWrite: boolean
  canManage: boolean
  reports: MedicalReport[]
  requestedReport: number | null
  sourceTarget?: { conversationId: number; messageId: number }
  request: (path: string, options?: RequestInit) => Promise<any>
  requestResponse: (path: string, options?: RequestInit) => Promise<Response>
}>()
const emit = defineEmits<{
  navigate: [page: string]
  openPrivacy: []
  members: []
  record: []
  uploaded: []
  analyzed: []
  openReport: [id: number]
  openFollowups: []
  openWeeklyReview: [week: string, cardId: number]
  openMemoryExtraction: [messageId: number]
  sourceOpened: []
  openFact: [id?: number]
  startPlan: [text: string, localOnly: boolean, messageId: number]
  planCreated: []
}>()
const messages = ref<Message[]>([])
function reportFailure(message: Message) {
  if (message.role !== 'assistant' || message.mode !== 'archive' || message.upload_receipt) return
  const local = message.content.startsWith('AI 解读未完成')
  if (message.analysis_status !== 'failed' && !local && !message.content.startsWith('以下是基础 OCR 结果，完整医学解读尚未生成。')) return
  const [body, reason] = message.content.split('\n\n医学解读未完成：')
  let details = body?.split('\n\n').slice(1).join('\n\n') || ''
  let comparison = message.report_comparison
  if (details.startsWith('### 一起看这几份报告')) {
    const boundary = details.indexOf('\n\n### 报告 #')
    comparison = boundary === -1 ? details : details.slice(0, boundary)
    details = boundary === -1 ? '' : details.slice(boundary + 2)
  }
  return { comparison, details, reason: message.failure_message || reason, trace: message.trace_id }
}
function messageReportIds(message: Message) {
  return message.report_ids?.length ? message.report_ids : (message.report_id ? [message.report_id] : [])
}
function isReportUpload(message: Message) {
  return message.mode === 'report_upload' || message.mode === 'report_auto_upload'
}
function analysisPending(message: Message) {
  return message.auto_analysis === 'recognizing' || message.auto_analysis === 'queued' || message.auto_analysis === 'processing'
}
function publicationYear(source: KnowledgeSource) {
  return source.published_year || source.published_on?.slice(0, 4) || source.version?.match(/\b(?:19|20)\d{2}\b/)?.[0]
}
function sourceCitationTitle(source: KnowledgeSource) {
  return [source.document || source.title, publicationYear(source), source.section,
    source.printed_page ? `第 ${source.printed_page} 页` : source.physical_page ? `PDF 第 ${source.physical_page} 页` : '']
    .filter(Boolean).join(' · ')
}
function citations(message: Message) {
  const sources: Record<string, { label: string; title: string; target: string }> = {}
  for (const [index, source] of (message.knowledge_sources || []).entries()) {
    sources[source.id] = { label: `文献 ${index + 1}`, title: sourceCitationTitle(source), target: citationTarget(message.id, source.id) }
  }
  for (const source of message.report_sources || []) {
    const label = source.date ? `报告 ${source.date}` : '报告'
    sources[source.id] = { label, title: label, target: citationTarget(message.id, source.id) }
  }
  for (const source of message.fact_sources || []) {
    const label = source.name ? `档案·${source.name}` : '健康档案'
    sources[source.id] = { label, title: `${source.subject} · ${source.name}`, target: citationTarget(message.id, source.id) }
  }
  return sources
}
const factSourceLabels: Record<string, string> = { self_report: '档案成员自述', caregiver_report: '家属或照护者转述',
  reported_clinician_plan: '填报人转述医嘱', report_reference: '关联报告，需按原件核对', ai_candidate: '原对话填报，经用户确认' }
function sourceReportIds(message: Message) {
  return [...new Set([...messageReportIds(message), ...(message.report_sources || []).map(source => source.report_id)])]
}
function reportCitationTarget(message: Message, reportId: number) {
  const source = message.report_sources?.find(source => source.report_id === reportId)
  return source ? citationTarget(message.id, source.id) : undefined
}
function citationTarget(messageId: number, id: string) {
  return `chat-evidence-${messageId}-${id}`
}
function answerModeLabel(message: Message) {
  if (message.evidence_origin === 'pasted_report') {
    return message.mode === 'model' ? 'AI 解读 · 粘贴的报告文字' : '本地整理 · 粘贴的报告文字'
  }
  if (message.mode === 'model') return messageReportIds(message).length ? 'AI 解读 · 基于报告数据' : 'AI 生成'
  if (message.mode === 'memory') return '本地健康记忆'
  if (message.mode === 'knowledge') return '本地知识库'
  if (message.mode === 'out_of_scope') return '服务范围'
  if (message.mode === 'local_privacy') return '本地隐私'
  if (['health_statement', 'health_correction', 'health_uncertainty'].includes(message.mode || '')) return '本次对话'
  if (message.mode === 'plan_create' || message.mode === 'plan_unavailable') return '计划向导'
  if (message.mode === 'plan_lookup') return '已有计划'
  return '依据已保存档案整理'
}
function showCitation(messageId: number, id: string) {
  const target = document.getElementById(citationTarget(messageId, id))
  if (!target) return
  let parent: HTMLElement | null = target
  while (parent) {
    if (parent instanceof HTMLDetailsElement) parent.open = true
    parent = parent.parentElement
  }
  target.classList.remove('evidence-highlight')
  void target.offsetWidth
  target.classList.add('evidence-highlight')
  target.focus({ preventScroll: true })
  target.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}
function extraSourceReportIds(message: Message) {
  if (message.role !== 'assistant' || message.auto_analysis || message.upload_receipt || (message.report_details && !message.analysis_stale)) return []
  return sourceReportIds(message).filter(id => props.reports.some(report => report.id === id))
}
function hasMessageEvidence(message: Message) {
  if (message.role !== 'assistant') return false
  return Boolean(
    message.fact_sources?.length
    || message.measurement_sources?.length
    || message.knowledge_sources?.length
    || message.knowledge_notice
    || extraSourceReportIds(message).length,
  )
}
function batchSubjectCandidates(message: Message) {
  if (message.role !== 'assistant' || message.upload_receipt || analysisPending(message) || message.mode !== 'archive' || !props.canWrite || message.analysis_stale) return []
  const allIds = sourceReportIds(message)
  if (allIds.length < 2) return []
  const batch = allIds
    .map(id => props.reports.find(report => report.id === id))
    .filter((report): report is MedicalReport => !!report && report.ocr_status === 'done')
  if (batch.length < 2) return []
  const hasAnyUnverified = batch.some(report => !isReportSubjectConfirmed(report))
  return hasAnyUnverified ? batch : []
}
function isBatchReportSelected(messageId: number, report: MedicalReport) {
  if (report.subject_status === 'conflict') return false
  return !(batchExcludedIds.value[messageId] || []).includes(report.id)
}
function toggleBatchReport(messageId: number, report: MedicalReport) {
  if (report.subject_status === 'conflict') return
  const current = batchExcludedIds.value[messageId] || []
  const next = current.includes(report.id)
    ? current.filter(id => id !== report.id)
    : [...current, report.id]
  batchExcludedIds.value = { ...batchExcludedIds.value, [messageId]: next }
}
function selectedBatchReports(message: Message) {
  return batchSubjectCandidates(message).filter(report => isBatchReportSelected(message.id, report))
}
function unverifiedAnalyzedReports(message: Message) {
  if (message.role !== 'assistant' || message.upload_receipt || analysisPending(message) || message.mode !== 'model' || !props.canWrite) return []
  const unverified = sourceReportIds(message)
    .map(id => props.reports.find(report => report.id === id))
    .filter((report): report is MedicalReport => !!report && report.ocr_status === 'done' && !isReportSubjectConfirmed(report))
  if (!unverified.length) return []
  // Avoid repeating the identity-verification prompt on every follow-up Q&A turn when a report card message already displays it
  if (!message.report_visual) {
    const coveredByEarlierVisual = messages.value.some(other =>
      other.id !== message.id && other.role === 'assistant' && !!other.report_visual && !other.analysis_stale
      && unverified.every(rep => sourceReportIds(other).includes(rep.id)),
    )
    if (coveredByEarlierVisual) return []
  }
  return unverified
}
function evidenceBadges(message: Message) {
  const badges: string[] = []
  const reportCount = extraSourceReportIds(message).length
  if (reportCount) badges.push(`报告 ${reportCount}`)
  if (message.fact_sources?.length) badges.push(`档案 ${message.fact_sources.length}`)
  if (message.knowledge_sources?.length) badges.push(`文献 ${message.knowledge_sources.length}`)
  if (message.measurement_sources?.length) badges.push(`历史读数 ${message.measurement_sources.length}`)
  if (!badges.length && message.knowledge_notice) badges.push('证据说明')
  return badges
}
const knowledgePagePreview = ref('')
function previewKnowledgePage(messageId: number, sourceId: string) {
  const target = citationTarget(messageId, sourceId)
  knowledgePagePreview.value = knowledgePagePreview.value === target ? '' : target
}
function knowledgePreviewUrl(source: KnowledgeSource) {
  if (!source.local_pdf_url) return
  const url = new URL(source.local_pdf_url, window.location.origin)
  url.hash = ''
  url.searchParams.set('preview', 'true')
  return url.pathname + url.search
}
const copyState = ref<{ messageId: number; status: 'copied' | 'failed' } | null>(null)
let copyStateTimer: ReturnType<typeof setTimeout> | undefined
const sourceReports = ref<Record<number, MedicalReport>>({})
const sourceErrors = ref<Record<number, string>>({})
const sourceLoading = ref<Record<number, boolean>>({})
async function loadReportSource(event: Event, reportId: number) {
  if (!(event.target as HTMLDetailsElement).open || sourceLoading.value[reportId]) return
  const member = props.memberId
  sourceLoading.value[reportId] = true
  sourceErrors.value[reportId] = ''
  try {
    const report = await props.request(`/members/${member}/reports/${reportId}`)
    if (member === props.memberId) sourceReports.value[reportId] = report
  } catch {
    if (member === props.memberId) sourceErrors.value[reportId] = '明细加载失败，请重新展开重试。'
  } finally {
    if (member === props.memberId) sourceLoading.value[reportId] = false
  }
}
watch(() => props.memberId, () => {
  sourceReports.value = {}
  sourceErrors.value = {}
  sourceLoading.value = {}
})
const chats = ref<Chat[]>([])
const activeChat = ref<number | null>(null)
const historyOpen = ref(false)
const historyPanel = ref<HTMLElement>()
const historyTrigger = ref<HTMLButtonElement>()
watch(historyOpen, async open => {
  await nextTick()
  if (open) historyPanel.value?.querySelector<HTMLButtonElement>('header button')?.focus()
  else historyTrigger.value?.focus({ preventScroll: true })
})
const historyLoading = ref(false)
const search = ref('')
const editingChat = ref<number | null>(null)
const editTitle = ref('')
const activeTitle = computed(() => chats.value.find(chat => chat.id === activeChat.value)?.title || '新对话')
const visibleChats = computed(() => chats.value.filter(chat => chat.title.toLowerCase().includes(search.value.trim().toLowerCase())))
const groupedChats = computed(() => {
  const today = dayFormat.format(new Date())
  const yesterday = dayFormat.format(new Date(Date.now() - 86400000))
  const groups: { label: string; chats: Chat[] }[] = []
  for (const chat of visibleChats.value) {
    const day = dayFormat.format(new Date(chat.updated_at))
    const label = day === today ? '今天' : day === yesterday ? '昨天' : day.slice(0, 7).replace('-', ' 年 ') + ' 月'
    let group = groups.find(group => group.label === label)
    if (!group) { group = { label, chats: [] }; groups.push(group) }
    group.chats.push(chat)
  }
  return groups
})
const input = ref('')
const sending = ref(false)
const sendingReport = ref(false)
const sendingWithAI = ref(false)
const draftReply = ref('')
const reportStage = ref<ReportStage>()
const revealingSavedReply = ref(false)
const interruptedSend = ref<{ userId: number; replyId: number; content: string; reportIds: number[]; useAI: boolean
  investigationRequestId?: string; choice?: AnalysisChoice }>()
type ActiveReply = { controller: AbortController; reveal: ReturnType<typeof createReplyReveal>; stopRequested: boolean; timedOut: boolean; timeout?: number }
let activeReply: ActiveReply | undefined

function stopReply() {
  if (!activeReply) return
  if (revealingSavedReply.value) {
    activeReply.reveal.showAll()
    return
  }
  activeReply.stopRequested = true
  activeReply.controller.abort()
  activeReply.reveal.stop()
}
function discardActiveReply() {
  const reply = activeReply
  activeReply = undefined
  clearTimeout(reply?.timeout)
  reply?.controller.abort()
  reply?.reveal.stop()
  sending.value = false
  sendingReport.value = false
  sendingWithAI.value = false
  revealingSavedReply.value = false
  reportStage.value = undefined
  draftReply.value = ''
}
function retryInterruptedSend() {
  const attempt = interruptedSend.value
  if (!attempt) return
  if (attempt.useAI) {
    return requestReportAnalysis(attempt.content, attempt.reportIds, true, {
      includeHistory: attempt.choice?.includeHistory,
      includeHealthContext: attempt.choice?.includeHealthContext,
      includeLongTermMemory: attempt.choice?.includeLongTermMemory,
    })
  }
  return send(attempt.content, attempt.reportIds)
}
const retryReports = ref<number[]>([])
const reportPicker = ref(false)
const reportChoices = ref<number[]>([])
const reportTask = ref<{ messageId: number; question: string; count: number | null } | null>(null)
const pickingForReview = computed(() => !!reportTask.value && mentionsOcrError(reportTask.value.question))
const pickerReports = computed(() => [...props.reports].sort((a, b) => (b.report_date || '').localeCompare(a.report_date || '') || b.id - a.id))
const chosenReports = computed(() => reportChoices.value.map(id => props.reports.find(report => report.id === id)))
const selectionTarget = computed(() => reportTask.value?.count ? Math.min(reportTask.value.count, 6) : null)
const canAnalyzeSelection = computed(() => reportChoices.value.length > 0
  && (!selectionTarget.value || reportChoices.value.length === selectionTarget.value)
  && chosenReports.value.every(report => report?.ocr_status === 'done'))
const selectionWaiting = computed(() => chosenReports.value.some(report => !report || ['queued', 'processing', 'analyzing'].includes(report.ocr_status)))
const selectionFailed = computed(() => chosenReports.value.some(report => report?.ocr_status === 'failed'))
const unavailableChoices = computed(() => reportChoices.value.filter(id => !props.reports.some(report => report.id === id)))
const reportLabel = (report: MedicalReport) => `${report.report_date || '日期待确认'} · ${report.test_name ? reportTitle(report) : report.name}`
function mentionsOcrError(question: string) {
  return /(?:OCR|识别|读数|提取|项目名|数值|数字|单位|小数点|参考范围|参考区间|这一项|那一项|这行|那行).{0,14}(?:错[了的]|错误|出错|有错|有误|不对|不准|错位|串行|串列|对不上|弄反)/i.test(question)
}
function focusedReportIds() {
  let uploadFallback: number[] = []
  for (const message of messages.value.slice(-16).reverse()) {
    const ids = messageReportIds(message)
    if (!ids.length) continue
    if (message.upload_receipt) {
      if (!uploadFallback.length) uploadFallback = ids
      continue
    }
    return ids
  }
  return uploadFallback
}
function requestedCount(question: string) {
  const match = question.match(/(?<![第\d一二两三四五六七八九十])([1-9]\d*|[一二两三四五六七八九十])\s*[份个张]\s*(?:体检|检查|检验|化验)?\s*(?:报告|单|结果)/)
  if (match) return Number(match[1]) || ({ 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 } as Record<string, number>)[match[1]!] || null
  return /对比|比较|这两|这俩/.test(question) ? 2 : null
}
function openReportPicker(message: Message) {
  if (reportTask.value?.messageId !== message.id) {
    const index = messages.value.findIndex(row => row.id === message.id)
    const question = messages.value.slice(0, index).reverse().find(row => row.role === 'user' && row.content.trim())?.content || '帮我解读体检报告'
    reportTask.value = { messageId: message.id, question, count: requestedCount(question) }
    reportChoices.value = []
  }
  reportPicker.value = true
  showTools.value = false
}
function retryReportAnalysis(message: Message, requireModel = false) {
  const index = messages.value.findIndex(row => row.id === message.id)
  const ids = sourceReportIds(message)
  if (index < 0 || !ids.length) return
  const previous = message.analysis_upload_message_id
    ? messages.value.find(row => row.id === message.analysis_upload_message_id && row.role === 'user')
    : messages.value.slice(0, index).reverse().find(row => row.role === 'user')
  const question = previous?.role === 'user' && !previous.content.startsWith('上传报告「')
    ? previous.content : '请解读所选体检报告'
  void requestReportAnalysis(question, ids, requireModel)
}
function closeReportPicker() {
  reportPicker.value = false
}
function resetReportTask() {
  closeReportPicker()
  reportTask.value = null
  reportChoices.value = []
  retryReports.value = []
}
function uploadForReportTask(message?: Message) {
  if (message) openReportPicker(message)
  uploadInput.value?.click()
}
async function submitReportChoice() {
  if (!canAnalyzeSelection.value || !reportTask.value || sending.value || uploading.value || historyLoading.value || props.loading || !props.canRead) return
  const task = reportTask.value
  const ids = [...reportChoices.value]
  closeReportPicker()
  const succeeded = pickingForReview.value || replyMode.value === 'local'
    ? await send(task.question, ids) : await requestReportAnalysis(task.question, ids)
  if (succeeded && reportTask.value === task) resetReportTask()
  else if (reportTask.value === task) reportPicker.value = true
}
const uploading = ref(false)
const uploadInput = ref<HTMLInputElement>()
const pendingFiles = ref<{ file: File; url: string }[]>([])
let pendingUpload: { token: string; text: string } | undefined
const uploadedIds = ref<number[]>([])
const uploadSummary = ref('')
const error = ref('')
const modelStatus = ref('正在读取模型状态')
const initialModelStatusLoading = ref(true)
const consentDialog = ref<HTMLDialogElement>()
const comparisonDialog = ref<HTMLDialogElement>()
const comparisonDraft = ref<{ requestId: string; messageId?: number; question: string; ids: number[]; destination: string
  skill: ReportSkill; followupId: number | null }>()
const followupOptions = ref<FollowupOption[]>([])
const comparisonBusy = ref(false)
const comparisonReports = computed(() => props.reports.filter(report => report.ocr_status === 'done'))
function comparisonRequestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6]! & 15) | 64
  bytes[8] = (bytes[8]! & 63) | 128
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
  return hex.replace(/^(........)(....)(....)(....)(............)$/, '$1-$2-$3-$4-$5')
}
function closeComparison() {
  comparisonDialog.value?.close()
  comparisonDraft.value = undefined
  followupOptions.value = []
}
async function openComparison(message?: Message, question = '', ids: number[] = [], skill: ReportSkill = 'compare-reports', followupId?: number) {
  if (comparisonBusy.value || sending.value || uploading.value || !props.canRead) return
  const current = version
  await refreshModelStatus()
  if (current !== version || !props.canRead) return
  if (!modelDestination.value) {
    error.value = '当前未配置 AI 解读服务。'
    return
  }
  const task = message?.comparison_task
  skill = task?.skill_name || skill
  if (skill === 'prepare-followup') {
    try {
      const care = await props.request(`/members/${props.memberId}/care`) as { followups: FollowupOption[] }
      if (current !== version || !props.canRead) return
      followupOptions.value = care.followups.filter(row => ['pending', 'postponed'].includes(row.state))
    } catch (cause) {
      if (current === version) error.value = (cause as Error).message
      return
    }
  }
  const isResume = !!task && task.state !== 'done' && task.destination === modelDestination.value && (
    skill === 'compare-reports' || task.state === 'interrupted' ||
    (task.state === 'failed' && (!task.followup_id || followupOptions.value.some(row => row.id === task.followup_id))))
  if (!isResume && !agentFeatures.value[skill]) {
    error.value = '此类新任务已暂停，可查看历史任务或使用档案整理。'
    return
  }
  const previousQuestion = message && messages.value.slice(0, messages.value.indexOf(message)).reverse()
    .find(row => row.role === 'user')?.content
  comparisonDraft.value = { requestId: comparisonRequestId(), messageId: isResume ? message?.id : undefined,
    question: question || previousQuestion || input.value.trim() ||
      (skill === 'prepare-followup' ? '根据已登记安排和报告整理复查准备清单' : '比较两份体检报告的指标变化'),
    ids: (task?.report_ids || ids).filter(id => comparisonReports.value.some(report => report.id === id)).slice(0, 2),
    destination: modelDestination.value, skill,
    followupId: followupOptions.value.find(row => row.id === (followupId || task?.followup_id))?.id ?? null }
  await nextTick()
  if (current === version) comparisonDialog.value?.showModal()
}
async function submitComparison() {
  const draft = comparisonDraft.value
  if (!draft || comparisonBusy.value || !props.canRead || !draft.question.trim() ||
      (draft.messageId && draft.skill === 'compare-reports' && draft.ids.length !== 2)) return
  const current = version
  const member = props.memberId
  comparisonBusy.value = true
  error.value = ''
  comparisonDialog.value?.close()
  try {
    const chat = await ensureChat()
    if (current !== version || !props.canRead || member !== props.memberId) return
    const path = `/members/${member}/assistant/report-comparison`
    const selection = { destination: draft.destination, report_ids: draft.ids }
    await props.request(draft.messageId ? `${path}/${draft.messageId}/resume` : path, {
      method: 'POST',
      body: JSON.stringify(draft.messageId ? selection : { ...selection, request_id: draft.requestId,
        question: draft.question.trim(), conversation_id: chat,
        ...(draft.skill === 'prepare-followup' ? { skill: draft.skill, followup_id: draft.followupId } : {}) }),
    })
    if (current === version) {
      closeComparison()
      if (input.value.trim() === draft.question.trim()) input.value = ''
      await loadHistory()
    }
  } catch (cause) {
    if (current === version) {
      const message = (cause as Error).message
      await loadHistory()
      if (member === props.memberId && activeChat.value) error.value = message
    }
  } finally { comparisonBusy.value = false }
}
watch(() => [props.memberId, props.canRead], closeComparison)
const investigationDrafts = ref<Record<number, string>>({})
const continuingInvestigation = ref<number>()
let investigationController: AbortController | undefined

async function continueInvestigation(message: Message, answer?: string) {
  const task = message.investigation_task
  const chat = activeChat.value
  if (!task || !chat || continuingInvestigation.value || sending.value || !props.canRead) return
  const member = props.memberId
  const current = version
  const controller = new AbortController()
  investigationController = controller
  continuingInvestigation.value = message.id
  error.value = ''
  try {
    const response = await props.requestResponse(`/members/${member}/assistant/report-investigation/${message.id}/resume`, {
      method: 'POST', headers: { Accept: chatStreamType }, signal: controller.signal,
      body: JSON.stringify({ conversation_id: chat, destination: task.destination, answer }),
    })
    await readChatReply<Message>(response, () => {}, () => {}, () => {})
    if (version === current && member === props.memberId && chat === activeChat.value) {
      delete investigationDrafts.value[message.id]
      await loadHistory()
    }
  } catch (cause) {
    if (version === current && !controller.signal.aborted) {
      const detail = (cause as Error).message
      await loadHistory()
      if (member === props.memberId && chat === activeChat.value) error.value = detail
    }
  } finally {
    if (investigationController === controller) {
      investigationController = undefined
      continuingInvestigation.value = undefined
    }
  }
}
watch(() => [props.memberId, props.canRead, activeChat.value], () => {
  investigationController?.abort()
  investigationController = undefined
  continuingInvestigation.value = undefined
  investigationDrafts.value = {}
})
const modelDestination = ref('')
const visionOcrOptions = ref<{ destination: string; label: string }[]>([])
const uploadOcrDestination = ref('')
const chatVisionReport = ref<MedicalReport | null>(null)
const chatVisionDestination = ref('')
const chatVisionBusy = ref(false)
const chatVisionError = ref('')
const chatVisionDialog = ref<HTMLDialogElement>()
const reviewingReport = ref<MedicalReport | null>(null)
const selectedUploadOcrLabel = computed(() =>
  visionOcrOptions.value.find(o => o.destination === uploadOcrDestination.value)?.label || visionOcrOptions.value[0]?.label || '云端')
const analyzedReportIds = computed(() => new Set(
  messages.value
    .filter(m => m.role === 'assistant' && m.mode === 'model' && !m.analysis_stale)
    .flatMap(m => sourceReportIds(m)),
))
function isAbnormalFlag(flag?: string) {
  return /高于|低于|偏高|偏低|异常/.test(flag || '')
}
function reportCardState(report: MedicalReport) {
  if (['queued', 'processing', 'analyzing'].includes(report.ocr_status) || ['queued', 'processing'].includes(report.vision_ocr_status || '')) {
    return { label: report.ocr_status === 'queued' ? '正在排队识别' : '正在云端识别', tone: 'pending' }
  }
  if (report.ocr_status === 'done' && analyzedReportIds.value.has(report.id)) {
    return { label: report.status === '已确认入档' ? '已核对 · 已完成解读' : '已完成医学解读', tone: 'done' }
  }
  if (report.status === '已确认入档') return { label: '已核对入档', tone: 'done' }
  if (report.ocr_status === 'done') return { label: '识别完成 · 待核对', tone: 'done' }
  if (report.vision_ocr_status === 'failed') return { label: '识别失败 · 原件已保留', tone: 'failed' }
  return { label: '原件已归档 · 待识别', tone: 'pending' }
}
async function openChatVisionOcr(report: MedicalReport) {
  if (chatVisionBusy.value || !props.canWrite || !visionOcrOptions.value.length) return
  if (aiPrivacy.value?.mode === 'standing' && aiPrivacy.value.categories.vision_ocr?.active) {
    const member = props.memberId
    const standingDest = aiPrivacy.value.categories.vision_ocr.destination
    const standingRev = aiPrivacy.value.revision
    chatVisionBusy.value = true
    error.value = ''
    try {
      await props.request(`/members/${member}/reports/${report.id}/vision-ocr`, {
        method: 'POST',
        body: JSON.stringify({
          confirmed: false,
          destination: standingDest,
          revision: report.revision,
          standing_consent_revision: standingRev,
        }),
      })
      if (member === props.memberId) emit('uploaded')
      return
    } catch (e) {
      const failure = e as Error & { status?: number; code?: string }
      if (member === props.memberId && failure?.status === 409) {
        await loadAIPrivacy()
      } else if (member === props.memberId) {
        error.value = failure.message
        return
      }
    } finally {
      chatVisionBusy.value = false
    }
  }
  chatVisionReport.value = report
  chatVisionDestination.value = visionOcrOptions.value[0]?.destination || ''
  chatVisionError.value = ''
  await nextTick()
  chatVisionDialog.value?.showModal()
}
function closeChatVisionOcr() {
  if (chatVisionBusy.value) return
  chatVisionDialog.value?.close()
  chatVisionReport.value = null
  chatVisionError.value = ''
}
async function confirmChatVisionOcr() {
  const target = chatVisionReport.value
  if (!target || !chatVisionDestination.value || chatVisionBusy.value || !props.canWrite) return
  const member = props.memberId
  chatVisionBusy.value = true
  chatVisionError.value = ''
  try {
    await props.request(`/members/${member}/reports/${target.id}/vision-ocr`, {
      method: 'POST',
      body: JSON.stringify({ confirmed: true, destination: chatVisionDestination.value, revision: target.revision }),
    })
    if (member !== props.memberId) return
    chatVisionDialog.value?.close()
    chatVisionReport.value = null
    emit('uploaded')
  } catch (e) {
    if (member === props.memberId) chatVisionError.value = (e as Error).message
  } finally {
    chatVisionBusy.value = false
  }
}
const confirmedSubjectIds = ref<Record<number, boolean>>({})
const batchExcludedIds = ref<Record<number, number[]>>({})
const batchConfirmBusy = ref(false)
const batchConfirmError = ref('')
const openActionPackId = ref<number | null>(null)
const actionPackExcluded = ref<Record<number, string[]>>({})
const actionPackBusy = ref<Record<number, boolean>>({})
const actionPackSaved = ref<Record<number, { plans: number; followup: boolean }>>({})
const actionPackError = ref<Record<number, string>>({})

function reportActionPackFor(message: Message): ReportActionPack | null {
  if (!props.canWrite || !props.canSupervise || !message.report_visual?.abnormal?.length) return null
  const primaryReportId = message.report_visual.report_id ?? messageReportIds(message)[0] ?? null
  return buildReportActionPack(
    message.report_visual.abnormal.map(item => ({
      code: item.code,
      name: item.name,
      value: item.value,
      unit: item.unit,
      flag: item.status,
    })),
    primaryReportId,
  )
}
function isActionPackItemChecked(messageId: number, key: string) {
  return !(actionPackExcluded.value[messageId] || []).includes(key)
}
function toggleActionPackItem(messageId: number, key: string) {
  const cur = actionPackExcluded.value[messageId] || []
  const next = cur.includes(key) ? cur.filter(k => k !== key) : [...cur, key]
  actionPackExcluded.value = { ...actionPackExcluded.value, [messageId]: next }
}
function actionPackSelectedCount(messageId: number, pack: ReportActionPack) {
  const hCount = pack.habits.filter(h => isActionPackItemChecked(messageId, h.key)).length
  const fCount = pack.followup && isActionPackItemChecked(messageId, '__followup__') ? 1 : 0
  return hCount + fCount
}
function localTodayIso() {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date())
  const get = (t: string) => parts.find(p => p.type === t)?.value || '01'
  return `${get('year')}-${get('month')}-${get('day')}`
}
async function applyReportActionPack(message: Message, pack: ReportActionPack) {
  if (actionPackBusy.value[message.id] || !props.canWrite || !props.canSupervise) return
  const habitsToCreate = pack.habits.filter(h => isActionPackItemChecked(message.id, h.key))
  const createFollowup = Boolean(pack.followup && isActionPackItemChecked(message.id, '__followup__'))
  if (!habitsToCreate.length && !createFollowup) return
  const member = props.memberId
  actionPackBusy.value = { ...actionPackBusy.value, [message.id]: true }
  actionPackError.value = { ...actionPackError.value, [message.id]: '' }
  try {
    const start = localTodayIso()
    let createdPlans = 0
    for (const habit of habitsToCreate) {
      if (member !== props.memberId) return
      const reqKey = Array.from(crypto.getRandomValues(new Uint8Array(12)), n => n.toString(16).padStart(2, '0')).join('')
      await props.request(`/members/${member}/plans`, {
        method: 'POST',
        body: JSON.stringify({
          title: habit.title,
          kind: habit.kind,
          start,
          end: addDaysIso(start, Math.max(habit.days - 1, 0)),
          note: `${habit.reasonTag} · ${habit.note}`,
          input_mode: habit.input_mode,
          target_amount: habit.target_amount,
          target_unit: habit.target_unit,
          weekdays: null,
          reminder_time: null,
          request_key: reqKey,
        }),
      })
      createdPlans++
    }
    let createdFollowup = false
    if (createFollowup && pack.followup && member === props.memberId) {
      await props.request(`/members/${member}/care/followups`, {
        method: 'POST',
        body: JSON.stringify({
          title: pack.followup.title,
          due_date: addDaysIso(start, pack.followup.daysAfter),
          note: pack.followup.note,
          state: 'pending',
          source_report_id: pack.followup.sourceReportId || null,
          conditions: pack.followup.conditions,
        }),
      })
      createdFollowup = true
    }
    actionPackSaved.value = { ...actionPackSaved.value, [message.id]: { plans: createdPlans, followup: createdFollowup } }
    emit('planCreated')
  } catch (e) {
    actionPackError.value = { ...actionPackError.value, [message.id]: (e as Error).message || '加入计划失败，请稍后重试。' }
  } finally {
    actionPackBusy.value = { ...actionPackBusy.value, [message.id]: false }
  }
}
function isReportSubjectConfirmed(report?: MedicalReport) {
  return !!report && (report.subject_status === 'confirmed' || !!confirmedSubjectIds.value[report.id])
}
async function confirmBatchSubjectsAndAnalyze(message: Message) {
  const selected = selectedBatchReports(message)
  if (batchConfirmBusy.value || !selected.length || !props.canWrite || sending.value || uploading.value) return
  const member = props.memberId
  batchConfirmBusy.value = true
  batchConfirmError.value = ''
  try {
    for (const report of selected) {
      if (member !== props.memberId) return
      const review = await props.request(`/members/${member}/reports/${report.id}/review`) as { revision: number; subject_status?: string }
      if (review.subject_status === 'conflict') {
        throw new Error(`报告 #${report.id} 受检者与当前档案存在冲突，已禁止批量确认，请先取消勾选或逐份核对原件。`)
      }
      if (review.subject_status !== 'confirmed') {
        await props.request(`/members/${member}/reports/${report.id}/subject`, {
          method: 'PUT',
          body: JSON.stringify({ revision: review.revision, state: 'confirmed' }),
        })
      }
      confirmedSubjectIds.value = { ...confirmedSubjectIds.value, [report.id]: true }
    }
    emit('uploaded')
  } catch (e) {
    batchConfirmError.value = (e as Error).message || '批量确认受检者失败，请稍后重试。'
    batchConfirmBusy.value = false
    return
  }
  batchConfirmBusy.value = false
  if (member !== props.memberId) return
  const index = messages.value.findIndex(row => row.id === message.id)
  const previous = message.analysis_upload_message_id
    ? messages.value.find(row => row.id === message.analysis_upload_message_id && row.role === 'user')
    : (index >= 0 ? messages.value.slice(0, index).reverse().find(row => row.role === 'user') : undefined)
  const question = previous?.role === 'user' && !previous.content.startsWith('上传报告「')
    ? previous.content : '请解读所选体检报告'
  void requestReportAnalysis(question, selected.map(r => r.id), true)
}
function openInlineReview(report: MedicalReport) {
  reviewingReport.value = report
}
function onInlineReviewSaved() {
  if (reviewingReport.value) confirmedSubjectIds.value = { ...confirmedSubjectIds.value, [reviewingReport.value.id]: true }
  emit('uploaded')
}
function onInlineReviewAnalyze(reportId: number) {
  confirmedSubjectIds.value = { ...confirmedSubjectIds.value, [reportId]: true }
  reviewingReport.value = null
  emit('uploaded')
  void requestReportAnalysis('请解读这份报告的主要发现，并结合异常指标给出后续建议。', [reportId], true)
}
const agentFeatures = ref<Record<ReportSkill, boolean>>({ 'compare-reports': true, 'prepare-followup': true })
const modelLabel = ref('AI')
type ReplyMode = 'ai' | 'local'
function storedReplyMode(): ReplyMode {
  try { return sessionStorage.getItem('jiahe-chat-reply-mode') === 'local' ? 'local' : 'ai' }
  catch { return 'ai' }
}
const replyPreference = ref<ReplyMode>(storedReplyMode())
const aiPrivacy = ref<AIPrivacyPolicy | null>(null)
const privacySaving = ref(false)
const privacyRevoking = ref(false)
const privacyStatusDialog = ref<HTMLDialogElement>()
const uploadConsentDialog = ref<HTMLDialogElement>()
const inspectedManifestMessage = ref<Message | null>(null)
const privacyStatusNotice = ref('')
const privacyStatusError = ref('')

const replyMode = computed<ReplyMode>(() =>
  (!modelDestination.value || aiPrivacy.value?.mode === 'local_only') ? 'local' : replyPreference.value,
)
function chooseReplyMode(mode: ReplyMode) {
  if (mode === 'ai' && aiPrivacy.value?.mode === 'local_only') {
    privacyStatusNotice.value = `当前已为「${props.memberName}」设为仅在本地处理，可在此切换处理方式或前往分类授权设置。`
    void openPrivacyInspector()
    return
  }
  replyPreference.value = mode
  try { sessionStorage.setItem('jiahe-chat-reply-mode', mode) } catch { /* Mode still applies in this chat. */ }
}

const standingCategoryShorts = computed(() => activeStandingCategoryShorts(aiPrivacy.value))
const chatPrivacyLabel = computed(() => {
  if (aiPrivacy.value?.mode === 'local_only' || replyMode.value === 'local') return '仅在本地处理'
  if (aiPrivacy.value?.mode === 'standing' && standingCategoryShorts.value.length) {
    const shorts = standingCategoryShorts.value
    return `已授权：${shorts.length <= 2 ? shorts.join('·') : `${shorts.slice(0, 2).join('·')} 等${shorts.length}类`}`
  }
  return '每次发送前确认'
})
const hasAnyPrivacyGrant = computed(() => {
  if (!aiPrivacy.value) return false
  return aiPrivacy.value.mode === 'standing'
    || Object.values(aiPrivacy.value.categories).some(cat => cat.granted)
    || !!aiPrivacy.value.memory_extraction?.granted
})
const latestOutboundMessage = computed<Message | null>(() => {
  if (inspectedManifestMessage.value?.outbound_manifest) return inspectedManifestMessage.value
  for (const row of [...messages.value].reverse()) {
    if (row.role === 'assistant' && row.outbound_manifest) return row
  }
  return null
})

async function loadAIPrivacy() {
  if (!props.memberId || !props.canRead) {
    aiPrivacy.value = null
    return
  }
  const member = props.memberId
  try {
    const res: AIPrivacyPolicy = await props.request(`/members/${member}/ai-privacy`)
    if (member !== props.memberId) return
    aiPrivacy.value = res
    const boundOcr = res.categories.vision_ocr?.destination
    if (boundOcr && visionOcrOptions.value.some(opt => opt.destination === boundOcr)) {
      uploadOcrDestination.value = boundOcr
    }
  } catch {
    /* Non-fatal fallback to per-send confirmation. */
  }
}

async function openPrivacyInspector(targetMessage?: Message) {
  inspectedManifestMessage.value = targetMessage || null
  if (!privacyStatusNotice.value) privacyStatusError.value = ''
  await loadAIPrivacy()
  await nextTick()
  privacyStatusDialog.value?.showModal()
}
function closePrivacyInspector() {
  privacyStatusDialog.value?.close()
  inspectedManifestMessage.value = null
  privacyStatusNotice.value = ''
  privacyStatusError.value = ''
}
async function quickSwitchPrivacyMode(nextMode: 'confirm_each' | 'local_only') {
  if (!aiPrivacy.value || privacySaving.value || privacyRevoking.value || !props.canRead) return
  privacySaving.value = true
  privacyStatusError.value = ''
  privacyStatusNotice.value = ''
  try {
    const existingCats: Record<AIPrivacyCategoryKey, boolean> = {
      vision_ocr: nextMode === 'local_only' ? false : !!aiPrivacy.value.categories.vision_ocr?.granted,
      report_analysis: nextMode === 'local_only' ? false : !!aiPrivacy.value.categories.report_analysis?.granted,
      report_history: nextMode === 'local_only' ? false : !!aiPrivacy.value.categories.report_history?.granted,
      health_context: nextMode === 'local_only' ? false : !!aiPrivacy.value.categories.health_context?.granted,
      long_term_memory: nextMode === 'local_only' ? false : !!aiPrivacy.value.categories.long_term_memory?.granted,
    }
    const res: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy`, {
      method: 'PUT',
      body: JSON.stringify({
        mode: nextMode,
        revision: aiPrivacy.value.revision,
        categories: existingCats,
        model_destination: modelDestination.value,
        ocr_destination: uploadOcrDestination.value,
      }),
    })
    aiPrivacy.value = res
    if (nextMode === 'confirm_each') {
      replyPreference.value = 'ai'
      try { sessionStorage.setItem('jiahe-chat-reply-mode', 'ai') } catch {}
      privacyStatusNotice.value = '已切换为「每次发送前确认」。'
    } else {
      privacyStatusNotice.value = '已切换为「仅在本地处理」，不向云端发送资料。'
    }
  } catch (e) {
    privacyStatusError.value = (e as Error).message
    await loadAIPrivacy()
  } finally {
    privacySaving.value = false
  }
}
async function revokeStandingPrivacy() {
  if (!aiPrivacy.value || privacySaving.value || privacyRevoking.value || !props.canRead) return
  privacyRevoking.value = true
  privacyStatusError.value = ''
  privacyStatusNotice.value = ''
  try {
    const res: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy/revoke`, {
      method: 'POST',
      body: JSON.stringify({ clear_memory_destinations: true }),
    })
    aiPrivacy.value = res
    privacyStatusNotice.value = `已撤回「${props.memberName}」的全部持续 AI 授权，后续发送前将重新请求确认。`
  } catch (e) {
    privacyStatusError.value = (e as Error).message
  } finally {
    privacyRevoking.value = false
  }
}

const consentReportAnalysis = ref(false)
const consentVisionOcr = ref(false)
const includeHistory = ref(false)
const includeHealthContext = ref(false)
const includeLongTermMemory = ref(false)
type AnalysisChoice = {
  destination?: string
  includeHistory?: boolean
  includeHealthContext?: boolean
  includeLongTermMemory?: boolean
  scopeDigest?: string
  standingConsentRevision?: number
  followupSupplement?: FollowupSupplementPayload
}
type OutboundPreviewFact = { id: string; fact_id?: number; kind: string; name: string; subject: string; source_kind: string; clinical_review: string; occurred_on?: string; recorded_at?: string; summary?: string }
type OutboundPreviewMemory = { id: number; category: string; category_label: string; content: string; updated_at?: string | null }
type OutboundPreviewMeasurement = { record_id: number; report_id: number | null; name: string; value: number; unit: string; date: string; condition: string; evidence_type: string }
type OutboundPreviewReport = { id: number; report_id: number; name: string; report_date: string | null; revision: number }
type OutboundPreviewBackground = { kind: string; label: string; summary: string }
type OutboundPreview = {
  key: string
  destination: string
  scope_digest: string
  reports: OutboundPreviewReport[]
  structured_facts: OutboundPreviewFact[]
  text_memories: OutboundPreviewMemory[]
  historical_measurements: OutboundPreviewMeasurement[]
  other_personal_background: OutboundPreviewBackground[]
  followup_questions: string[]
}
const pendingAnalysis = ref<{ ids: number[]; destination: string; question: string; neededCategory?: AIPrivacyCategoryKey } | null>(null)
const outboundPreview = ref<OutboundPreview | null>(null)
const outboundPreviewLoading = ref(false)
const consentScopeNotice = ref('')
const consentDialogError = ref('')
const chatRememberChoice = ref(true)
const chatConsentDetailsOpen = ref(false)
const uploadRememberChoice = ref(true)
const uploadConsentDetailsOpen = ref(false)

async function confirmChatPrimary() {
  consentReportAnalysis.value = true
  if (chatRememberChoice.value) {
    await confirmStandingAndSend()
  } else {
    await confirmConsentOnce()
  }
}

async function confirmUploadPrimary() {
  uploadConsentOcr.value = true
  if (modelDestination.value) uploadConsentAnalysis.value = true
  if (uploadRememberChoice.value) {
    await confirmUploadStandingAndSend()
  } else {
    await confirmUploadOnceAndSend()
  }
}

function onToggleChatConsentCategory(key: 'report_analysis' | 'report_history' | 'health_context' | 'long_term_memory' | 'vision_ocr', checked: boolean) {
  consentDialogError.value = ''
  if (key === 'vision_ocr') {
    consentVisionOcr.value = checked
    return
  }
  if (key === 'report_analysis') {
    consentReportAnalysis.value = checked
    if (!checked) {
      includeHistory.value = false
      includeHealthContext.value = false
      includeLongTermMemory.value = false
    }
    return
  }
  if (checked) consentReportAnalysis.value = true
  if (key === 'report_history') includeHistory.value = checked
  if (key === 'health_context') includeHealthContext.value = checked
  if (key === 'long_term_memory') includeLongTermMemory.value = checked
}

const consentSummaryItems = computed(() => {
  const preview = outboundPreview.value
  if (!preview) return []
  const parts: string[] = ['本次提问']
  if (preview.followup_questions.length) parts.push(`同会话追问 ${preview.followup_questions.length} 条`)
  if (preview.reports.length) parts.push(`报告 ${preview.reports.length} 份`)
  const factCount = preview.structured_facts.length + preview.other_personal_background.length
  if (factCount) parts.push(`健康档案 ${factCount} 项`)
  if (preview.text_memories.length) parts.push(`长期记忆 ${preview.text_memories.length} 条`)
  if (preview.historical_measurements.length) parts.push(`历史指标 ${preview.historical_measurements.length} 条`)
  return parts
})
let outboundPreviewVersion = 0
let activePreviewTask: Promise<OutboundPreview | null> | null = null
const canIncludeReportBackground = computed(() => {
  const ids = pendingAnalysis.value?.ids || []
  return ids.length > 0 && ids.every(id => {
    const report = props.reports.find(item => item.id === id)
    return isReportSubjectConfirmed(report)
  })
})
const canIncludeHealthContext = computed(() => canIncludeReportBackground.value || !!pendingAnalysis.value
  && !pendingAnalysis.value.ids.length && !looksLikePastedReport(pendingAnalysis.value.question))
function currentOutboundPreviewKey() {
  const pending = pendingAnalysis.value
  if (!pending) return ''
  return JSON.stringify([
    props.memberId,
    activeChat.value,
    pending.destination,
    pending.question,
    pending.ids,
    canIncludeHealthContext.value && includeHistory.value,
    canIncludeHealthContext.value && includeHealthContext.value,
    canIncludeHealthContext.value && includeLongTermMemory.value,
  ])
}
function refreshOutboundPreview(): Promise<OutboundPreview | null> {
  const pending = pendingAnalysis.value
  if (!pending || !props.canRead || !props.memberId) {
    outboundPreview.value = null
    outboundPreviewLoading.value = false
    activePreviewTask = null
    return Promise.resolve(null)
  }
  const key = currentOutboundPreviewKey()
  const currentVer = ++outboundPreviewVersion
  outboundPreviewLoading.value = true
  const task = props.request(`/members/${props.memberId}/health-context/preview`, {
    method: 'POST',
    body: JSON.stringify({
      query: pending.question,
      conversation_id: activeChat.value,
      report_ids: pending.ids,
      include_report_history: canIncludeHealthContext.value && includeHistory.value,
      include_health_context: canIncludeHealthContext.value && includeHealthContext.value,
      include_long_term_memory: canIncludeHealthContext.value && includeLongTermMemory.value,
      model_destination: pending.destination,
      outbound_preview: true,
    }),
  }).then((result: any): OutboundPreview | null => {
    if (currentVer !== outboundPreviewVersion) return outboundPreview.value
    if (!result || typeof result.scope_digest !== 'string') {
      outboundPreview.value = null
      return null
    }
    const next: OutboundPreview = {
      key,
      destination: result.destination || pending.destination,
      scope_digest: result.scope_digest,
      reports: Array.isArray(result.reports) ? result.reports : [],
      structured_facts: Array.isArray(result.structured_facts) ? result.structured_facts : [],
      text_memories: Array.isArray(result.text_memories) ? result.text_memories : [],
      historical_measurements: Array.isArray(result.historical_measurements) ? result.historical_measurements : [],
      other_personal_background: Array.isArray(result.other_personal_background) ? result.other_personal_background : [],
      followup_questions: Array.isArray(result.followup_questions) ? result.followup_questions : [],
    }
    outboundPreview.value = next
    return next
  }).catch((): OutboundPreview | null => {
    if (currentVer === outboundPreviewVersion) outboundPreview.value = null
    return null
  }).finally(() => {
    if (currentVer === outboundPreviewVersion) {
      outboundPreviewLoading.value = false
      activePreviewTask = null
    }
  })
  activePreviewTask = task
  return task
}
watch([pendingAnalysis, includeHistory, includeHealthContext, includeLongTermMemory], ([pending]) => {
  if (!pending) {
    outboundPreviewVersion++
    outboundPreview.value = null
    outboundPreviewLoading.value = false
    activePreviewTask = null
    return
  }
  void refreshOutboundPreview()
})
let resolveAnalysis: ((choice: AnalysisChoice | null) => void) | undefined
const preparingAnalysis = ref(false)
// This only bypasses the consent dialog for a clear local request. The server enforces the restriction.
function hasLocalInstruction(question: string) {
  const direct = /^(?:小康[：:\s]*)?(?:(?:这|本)(?:次|轮|条|次请求|段对话|个会话)|当前(?:会话|对话)|以后|今后|始终)?(?:也|请|务必|一律)*\s*(?:(?:仅|只)(?:在|用)?(?:本地|本机)(?:查询|查看|处理|读取|分析|(?:档案|资料)(?:处理|回答)?)|(?:不要|别|不必|禁止|请勿|不允许)[^“”「」]{0,36}?(?:外发|联网|(?:发送|发|传输|传|提交|上传|提供)(?:给|到|至)?\s*(?:(?:外部|云端|第三方)\s*(?:模型|AI|服务)|模型|AI)))$/i
  return question.split(/[。！？!?；;，,\n]+/).some(part => direct.test(part.trim()))
}
function promptRequestsHistory(question: string) {
  return /(?:之前|以前|历史|历次|过往|上次|前次).{0,10}(?:报告|体检|化验|检查|指标|结果|数值)|(?:指标|血脂|肝功能|血糖|血压|肾功能|胆固醇|转氨酶|尿酸|肌酐).{0,10}(?:变化|趋势)/.test(question)
}
function promptRequestsHealthContext(question: string) {
  return !isFamilyHistoryStatement(question)
    && /(?:结合|综合|根据|考虑).{0,18}(?:我的|档案|病史|家族史|用药|吃药|服药|过敏|慢病|医生目标|复查)|(?:我的|已有)(?:病史|家族史|过敏|长期用药)/.test(question)
}
function promptRequestsLongTermMemory(question: string) {
  return /(?:结合|根据).{0,10}(?:健康记忆|对话记忆|之前记的|之前说过)/.test(question)
}
function finishAnalysis(choice: AnalysisChoice | null) {
  const resolve = resolveAnalysis
  resolveAnalysis = undefined
  pendingAnalysis.value = null
  consentScopeNotice.value = ''
  consentDialogError.value = ''
  consentDialog.value?.close()
  resolve?.(choice)
}
async function confirmConsentOnce() {
  const pending = pendingAnalysis.value
  if (!pending || privacySaving.value) return
  if (!consentReportAnalysis.value) {
    consentDialogError.value = '请先勾选「报告解读与健康问答」以确认允许向 AI 服务发送本次问题；若不希望外发，可点击「仅在本地处理」。'
    return
  }
  const expectedKey = currentOutboundPreviewKey()
  let preview = outboundPreview.value
  if (preview?.key !== expectedKey && activePreviewTask) {
    preview = await activePreviewTask
  }
  if (pendingAnalysis.value !== pending) return
  const hist = canIncludeHealthContext.value && includeHistory.value
  const ctx = canIncludeHealthContext.value && includeHealthContext.value
  const mem = canIncludeHealthContext.value && includeLongTermMemory.value
  finishAnalysis({
    destination: pending.destination,
    includeHistory: hist,
    includeHealthContext: ctx,
    includeLongTermMemory: mem,
    scopeDigest: preview?.key === expectedKey ? preview.scope_digest : undefined,
  })
}
async function confirmStandingAndSend() {
  const pending = pendingAnalysis.value
  if (!pending || privacySaving.value || !props.canRead) return
  if (!consentReportAnalysis.value) {
    consentDialogError.value = '开启持续分类授权前，请至少勾选「报告解读与健康问答」。'
    return
  }
  privacySaving.value = true
  consentDialogError.value = ''
  try {
    const currentPolicy = aiPrivacy.value
    const keepOcr = consentVisionOcr.value && props.canWrite && !!uploadOcrDestination.value
    const keepHist = canIncludeHealthContext.value ? includeHistory.value : !!currentPolicy?.categories.report_history?.granted
    const keepCtx = canIncludeHealthContext.value ? includeHealthContext.value : !!currentPolicy?.categories.health_context?.granted
    const keepMem = canIncludeHealthContext.value ? includeLongTermMemory.value : !!currentPolicy?.categories.long_term_memory?.granted
    const updated: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy`, {
      method: 'PUT',
      body: JSON.stringify({
        mode: 'standing',
        revision: currentPolicy?.revision ?? 0,
        categories: {
          vision_ocr: keepOcr,
          report_analysis: true,
          report_history: keepHist,
          health_context: keepCtx,
          long_term_memory: keepMem,
        },
        model_destination: pending.destination,
        ocr_destination: keepOcr ? uploadOcrDestination.value : '',
        authorize_existing_memories: keepMem,
      }),
    })
    aiPrivacy.value = updated
    if (pendingAnalysis.value !== pending) return
    finishAnalysis({
      destination: pending.destination,
      includeHistory: canIncludeHealthContext.value && updated.categories.report_history.active,
      includeHealthContext: canIncludeHealthContext.value && updated.categories.health_context.active,
      includeLongTermMemory: canIncludeHealthContext.value && updated.categories.long_term_memory.active,
      standingConsentRevision: updated.revision,
    })
  } catch (e) {
    consentDialogError.value = (e as Error).message
    await loadAIPrivacy()
  } finally {
    privacySaving.value = false
  }
}
async function requestReportAnalysis(question: string, ids: number[], requireModel = false,
    preset?: { includeHistory?: boolean; includeHealthContext?: boolean; includeLongTermMemory?: boolean; notice?: string; followupSupplement?: FollowupSupplementPayload }) {
  if (!question.trim() || sending.value || uploading.value || memorySaving.value || historyLoading.value || props.loading
      || preparingAnalysis.value || resolveAnalysis || !props.canRead) return false
  if (hasLocalInstruction(question)) return send(question, ids, { followupSupplement: preset?.followupSupplement })
  const member = props.memberId
  const chat = activeChat.value
  preparingAnalysis.value = true
  await Promise.all([refreshModelStatus(), !aiPrivacy.value ? loadAIPrivacy() : Promise.resolve()])
  preparingAnalysis.value = false
  if (member !== props.memberId || chat !== activeChat.value || !props.canRead || !consentDialog.value) return false
  if (aiPrivacy.value?.mode === 'local_only') {
    return await send(question, ids)
  }
  if (requireModel && !modelDestination.value) {
    error.value = '当前无法确认 AI 服务，请重试或切换到本地档案。'
    return false
  }
  let choice: AnalysisChoice | null = {}
  if (modelDestination.value) {
    const policy = aiPrivacy.value
    const allowContext = ids.length > 0
      ? ids.every(id => isReportSubjectConfirmed(props.reports.find(item => item.id === id)))
      : !looksLikePastedReport(question)
    const needHist = allowContext && promptRequestsHistory(question)
    const needCtx = allowContext && promptRequestsHealthContext(question)
    const needMem = allowContext && promptRequestsLongTermMemory(question)
    let neededCategory: AIPrivacyCategoryKey | undefined

    if (policy?.mode === 'standing' && !preset?.notice) {
      const analysisOk = policy.categories.report_analysis.active
        && policy.categories.report_analysis.destination === modelDestination.value
      const histOk = !needHist || policy.categories.report_history.active
      const ctxOk = !needCtx || policy.categories.health_context.active
      const memOk = !needMem || policy.categories.long_term_memory.active
      if (analysisOk && histOk && ctxOk && memOk) {
        return await send(question, ids, {
          destination: modelDestination.value,
          includeHistory: allowContext && policy.categories.report_history.active,
          includeHealthContext: allowContext && policy.categories.health_context.active,
          includeLongTermMemory: allowContext && policy.categories.long_term_memory.active,
          standingConsentRevision: policy.revision,
          followupSupplement: preset?.followupSupplement,
        })
      }
      if (policy.categories.report_analysis.destination_changed) {
        consentScopeNotice.value = 'AI 接收服务地址已变化，请重新确认分类授权。'
        neededCategory = 'report_analysis'
      } else if (!analysisOk) {
        consentScopeNotice.value = `「${props.memberName}」尚未开启「报告解读与健康问答」授权，请确认发送范围。`
        neededCategory = 'report_analysis'
      } else if (!histOk) {
        consentScopeNotice.value = '本次提问涉及「历史指标趋势」，超出当前已授权类别，请确认是否补充授权或仅本次发送。'
        neededCategory = 'report_history'
      } else if (!ctxOk) {
        consentScopeNotice.value = '本次提问涉及「健康档案背景」，超出当前已授权类别，请确认是否补充授权或仅本次发送。'
        neededCategory = 'health_context'
      } else if (!memOk) {
        consentScopeNotice.value = '本次提问涉及「长期记忆」，超出当前已授权类别，请确认是否补充授权或仅本次发送。'
        neededCategory = 'long_term_memory'
      }
    }

    // Never pre-enable categories on first use: user must actively select them.
    if (!policy?.has_configured) {
      consentReportAnalysis.value = false
      consentVisionOcr.value = false
      includeHistory.value = false
      includeHealthContext.value = false
      includeLongTermMemory.value = false
    } else if (policy.mode === 'confirm_each') {
      consentReportAnalysis.value = true
      consentVisionOcr.value = !!policy.categories.vision_ocr?.granted
      includeHistory.value = !!preset?.includeHistory && !!policy.categories.report_history?.granted
      includeHealthContext.value = !!preset?.includeHealthContext && !!policy.categories.health_context?.granted
      includeLongTermMemory.value = !!preset?.includeLongTermMemory && !!policy.categories.long_term_memory?.granted
    } else {
      consentReportAnalysis.value = !!policy.categories.report_analysis?.granted && !policy.categories.report_analysis?.destination_changed
      consentVisionOcr.value = !!policy.categories.vision_ocr?.granted && !policy.categories.vision_ocr?.destination_changed
      includeHistory.value = !!policy.categories.report_history?.granted
      includeHealthContext.value = !!policy.categories.health_context?.granted
      includeLongTermMemory.value = !!policy.categories.long_term_memory?.granted
    }
    if (preset?.notice) consentScopeNotice.value = preset.notice
    consentDialogError.value = ''
    chatRememberChoice.value = !(policy?.mode === 'confirm_each' && policy.has_configured)
    chatConsentDetailsOpen.value = !!(neededCategory && neededCategory !== 'report_analysis')
    choice = await new Promise<AnalysisChoice | null>(resolve => {
      resolveAnalysis = resolve
      pendingAnalysis.value = { ids: [...ids], destination: modelDestination.value, question, neededCategory }
      void nextTick(() => {
        if (resolveAnalysis === resolve) {
          consentDialog.value?.showModal()
          consentDialog.value?.focus()
        }
      })
    })
  }
  if (!choice || member !== props.memberId || chat !== activeChat.value || !props.canRead) return false
  return await send(question, ids, { ...choice, followupSupplement: preset?.followupSupplement })
}
function submitFollowup(payload: FollowupSubmission, explicitReportIds?: number[]) {
  return submitPrompt(payload.text, explicitReportIds, payload.supplement)
}
function submitPrompt(question = input.value, explicitReportIds?: number[], followupSupplement?: FollowupSupplementPayload) {
  const text = question.trim()
  if (!text || initialModelStatusLoading.value || preparingAnalysis.value) return
  const selected = explicitReportIds?.length
    ? explicitReportIds
    : (text === input.value.trim() ? retryReports.value : [])
  if (hasLocalInstruction(text)) return send(text, selected)
  if (looksLikePastedReport(text)) {
    return replyMode.value === 'local' ? send(text, []) : requestReportAnalysis(text, [], true)
  }
  if (replyMode.value === 'local') return send(text, selected)
  const shortAnalysis = /^(?:请|能不能|可以|麻烦)?(?:帮我|给我|帮忙)?(?:再|继续|接着)?(?:(?:分析|解读|解释|解一下|看一看|看看|看)(?:一下|下)?(?:这份|这张|这个|这次)?(?:吧|吗)?|(?:这份|这张|这个|这次|上面这份)(?:呢|报告呢)|有什么(?:问题|异常)|(?:严重|正常)吗)$/.test(text.replace(/[\s，。！？、；,.!?]+/g, ''))
  const focused = focusedReportIds()
  const multiDateSynthesis = /(?:之前|以前|历史|历次|过往|去年和今年|上次和这次|两次|两份).{0,12}(?:报告|体检|化验|检查|记录)|(?:血脂|肝功能|血糖|血压|肾功能|指标).{0,8}(?:变化|趋势)/.test(text)
  const currentReportRef = /(?:结合|根据|对照|围绕)(?:这|本|刚才|上面|该)(?:份|张|次)?(?:体检|检查|检验|化验)?报告|关于本份报告受检者的补充情况/.test(text)
  const synthesisQuestion = !selected.length && !isFamilyHistoryStatement(text)
    && !(currentReportRef && !multiDateSynthesis)
    && !(focused.length > 0 && !multiDateSynthesis)
    && /(?:之前|以前|历史|历次|过往).{0,10}(?:报告|体检|化验|检查)|(?:结合|综合).{0,20}(?:报告|体检|用药|病史|记录)|(?:血脂|肝功能|血糖|血压|肾功能|指标).{0,8}(?:变化|趋势)/.test(text)
    && /分析|解读|变化|趋势|评估|看看|总结|结合|综合/.test(text)
  const reportQuestion = /报告|化验单|检查单|检验单|体检|化验结果/.test(text) && /分析|解读|看|异常|严重|解一下|意思|比较|对比/.test(text)
  const count = reportQuestion ? requestedCount(text) : null
  const clinicalMemoryQuestion = /风险|影响|原因|一起(?:用|吃)|相互作用|怎么(?:用|吃|治|预防)|是否需要|怎么理解|说明什么/.test(text)
  const memoryTask = /^(?:小康[，,、：:\s]*)?(?:请)?(?:帮我记住|记住|帮我记一下)/.test(text)
    || (!clinicalMemoryQuestion && !text.includes('用药计划') && /记住了什么|记得什么|健康记忆|对话记忆|我的过敏|我对什么过敏|我有哪些过敏|我的用药|我的家族病史/.test(text))
  const uploadHelpPrompt = /(?:怎么|如何|怎样|哪里|在哪|支持|允许).{0,14}(?:上传|添加附件|选文件)|上传.{0,10}(?:格式|大小|上限|限制)|(?:pdf|jpe?g|png).{0,10}(?:能传|支持|上传)/i.test(text)
  const planLookupPrompt = /(?:查看|查一下|看看|列出|今天|现在|目前).{0,10}(?:计划|打卡)/.test(text)
  const outOfScopePrompt = (/\b(?:redis|sql|mysql|javascript|typescript|python|docker|kubernetes|git|vue|react|linux|http)\b|编译器|操作系统|数据库|排序算法|前端框架|股票|汇率|航班|铁路|足球|世界杯|电影|诗词|小说|象棋|围棋|数学题/i.test(text))
    && !/健康|医学|医疗|报告|病史|患病|用药|血压|血糖|血脂|过敏|癌症|心理|疾病|睡眠|饮食|运动|体检/.test(text)
  const planCreatePrompt = !/(?:不用|无需|不要|别|不想|暂不|先不|不必|不需要|已有|现有|已确认|查看|查一下|列出)/.test(text)
    && !text.includes('用药')
    && /(?:运动|锻炼|活动|饮食|吃饭|作息|睡眠|生活|健康|走路|散步|跑步|健身)/.test(text)
    && /(?:制定|制订|拟定|规划|设计|生成|安排|来一份|出一个|给我一个).{0,18}(?:计划|方案|安排|日程|表)/.test(text)
  const activeDraft = hasActiveUnconfirmedPlanDraft()
  const unrelatedToPlan = /体检报告|检验报告|化验单|参考范围|参考区间|低密度脂蛋白|高密度脂蛋白|转氨酶|胆红素|糖化血红蛋白|高脂血症|糖尿病|脑梗|家族病史|用药记录|怎么上传/.test(text)
  const planCancelPrompt = activeDraft && !unrelatedToPlan && /^(?:算了|不用了?|取消|不要|暂不创建|不建了|放弃)(?:这个|当前|这份)?(?:计划|草稿)?[。!！]?$/.test(text)
  const planConfirmHint = activeDraft && !unrelatedToPlan && /^(?:确认|同意|好的|可以|就按这个|就这样)(?:创建|保存|生效)?(?:这个|这份|当前)?(?:计划|草稿)?(?:吧|了)?[。!！]?$/.test(text)
  const planModifyPrompt = activeDraft && !unrelatedToPlan && !planCancelPrompt && !planConfirmHint && /(?:改成|改为|调整|换成|修改|延长|缩短|增加|减少|去掉|取消周|周末不做|工作日做|标题改成|名字改成|名称改成|保持不变|其他.{0,6}不变|(?:每周|一周)\s*(?:\d+|[一二两三四五六七])\s*(?:次|天|回)|(?:每次|单次|每天)\s*(?:\d+|[一二两三四五六七八九十]+)\s*分钟|(?:我想要|我要|给我|换成|不要|不是).{0,16}(?:运动|锻炼|活动|饮食|作息|安排|方案|计划|记录|拉伸|步行|温和|轻松))/.test(text)
  const planClarifyReply = messages.value.at(-1)?.mode === 'plan_clarify'
  const planDisambigReply = messages.value.at(-1)?.mode === 'plan_disambiguate'
  const medicalDecisionGuard = /用药|服药|吃药|停药|减药|加药|换药|处方|剂量|他汀|降压药|降糖药|胰岛素|诊断|确诊|手术|化验单|体检报告|参考范围|低密度脂蛋白|转氨酶|胆红素|高脂血症|糖尿病/.test(text)
  const hasBoundConfirmedPlan = !activeDraft && hasBoundConfirmedPlanInChat()
  const activePlanLifecycle = !planCreatePrompt && !activeDraft && !medicalDecisionGuard && !unrelatedToPlan && (
    (hasBoundConfirmedPlan || /(?:这个|当前|刚才的|我的|已有|生效的|运动|锻炼|饮食|作息|睡眠|生活|健康|记录).{0,6}(?:计划|安排|任务|方案)/.test(text))
    && /(?:暂停|先停|休息几天|恢复|取消暂停|重新开始|终止|结束|停止|不再执行|改成|改为|调整|换成|修改|延长|缩短|增加|减少|取消提醒|不要提醒|(?:每周|一周)\s*(?:\d+|[一二两三四五六七])\s*(?:次|天|回)|(?:每次|单次|每天)\s*(?:\d+|[一二两三四五六七八九十]+)\s*分钟|\d{1,2}\s*[:：点时])/.test(text)
  )
  const isPlanTurn = planCreatePrompt || planModifyPrompt || planCancelPrompt || planConfirmHint || planClarifyReply || planDisambigReply || activePlanLifecycle || planLookupPrompt
  const multiReportMismatch = !!(count && Math.min(count, 6) !== focused.length)
  const pureOtherMetricLookup = /^(?:请|帮我|给我|麻烦)?(?:查|查一下|查看|查询|列出|看看)(?:我|本人)?(?:最近|近期|历史|上次|最新|所有|全部)?(?:的)?(?:血压|体重|心率|体温)(?:记录|趋势|是多少)?[？?。!！]?$/.test(text)
  const clinicalReportFollowup = /报告|体检|受检者|风险|他汀|降脂|用药|服药|吃药|达标|安全|副作用|LDL|Lp\(a\)|ApoB|ALT|AST|CK|分析|解读|建议|结合|下一步/i.test(text)
  const familyMemoryOnly = isFamilyHistoryStatement(text) && !(focused.length > 0 && clinicalReportFollowup)
  const reportFollowup = focused.length > 0 && !synthesisQuestion && !familyMemoryOnly
    && !memoryTask && !uploadHelpPrompt && !isPlanTurn && !outOfScopePrompt && !multiReportMismatch && !pureOtherMetricLookup
  const linked = reportFollowup ? focused : []
  const ids = selected.length ? selected : linked
  const eligible = ids.every(id => props.reports.some(report => report.id === id && report.ocr_status === 'done'))
  if (mentionsOcrError(text)) return send(text, eligible ? ids : [])
  if (!eligible) return send(text, [])
  if (synthesisQuestion && !selected.length) {
    return requestReportAnalysis(text, [], true, { includeHistory: true, includeHealthContext: true })
  }
  if (planCancelPrompt || planConfirmHint || planDisambigReply || activePlanLifecycle) return send(text, [])
  if (planCreatePrompt || planModifyPrompt || planClarifyReply) {
    return requestReportAnalysis(text, [], true, { includeHistory: true, includeHealthContext: true })
  }
  if (memoryTask || (count && Math.min(count, 6) !== ids.length) || ((reportQuestion || shortAnalysis) && !ids.length)) {
    return send(text, [])
  }
  return requestReportAnalysis(text, ids, true, followupSupplement ? { followupSupplement } : undefined)
}

function looksLikePastedReport(text: string) {
  return text.length >= 55 && /报告|检验单|检查单|化验单|体检结果/.test(text)
    && new Set(text.match(/参考(?:区间|范围|值)?|结果|项目|单位/g)).size >= 2
}

function composerKey(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
  event.preventDefault()
  void submitComposer()
}
const showTools = ref(false)
const openMoreMenuId = ref<number | null>(null)
const composerTextarea = ref<HTMLTextAreaElement>()
const isDraggingFiles = ref(false)
function toggleMoreMenu(messageId: number) {
  openMoreMenuId.value = openMoreMenuId.value === messageId ? null : messageId
}
function closePopovers(event?: Event) {
  const hadOpen = openMoreMenuId.value !== null || showTools.value
  openMoreMenuId.value = null
  showTools.value = false
  if (hadOpen && event?.cancelable) event.preventDefault()
}
function handleDocumentClick(event: MouseEvent) {
  const target = event.target as HTMLElement | null
  if (!target?.closest('.chat-more-wrap')) openMoreMenuId.value = null
}
function resizeComposer() {
  const el = composerTextarea.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 140) + 'px'
}
watch(input, () => { void nextTick(resizeComposer) })
function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
function addFiles(rawFiles: File[]) {
  const allowed = rawFiles.filter(file =>
    file.type.startsWith('image/') || file.type === 'application/pdf' || /\.(?:jpe?g|png|pdf)$/i.test(file.name),
  )
  if (!allowed.length || !props.canWrite || sending.value || uploading.value) return
  const task = reportPicker.value ? reportTask.value : null
  const slots = Math.max(0, task ? (selectionTarget.value || 6) - reportChoices.value.length : 6)
  if (pendingFiles.value.length + allowed.length > slots) {
    error.value = `这次最多还能添加 ${Math.max(0, slots - pendingFiles.value.length)} 份报告。`
    return
  }
  if (allowed.some(file => file.size > 10 * 1024 * 1024)) {
    error.value = '每份报告须在 10 MB 以内，请重新选择。'
    return
  }
  pendingFiles.value.push(...allowed.map(file => ({ file, url: URL.createObjectURL(file) })))
  pendingUpload = undefined
  showTools.value = false
  error.value = ''
}
function onComposerDrop(event: DragEvent) {
  isDraggingFiles.value = false
  if (!props.canWrite || !props.canRead) return
  const files = Array.from(event.dataTransfer?.files || [])
  if (files.length) addFiles(files)
}
function onComposerPaste(event: ClipboardEvent) {
  if (!props.canWrite || !props.canRead) return
  const files = Array.from(event.clipboardData?.files || [])
  if (files.length) {
    event.preventDefault()
    addFiles(files)
  }
}
const conversation = ref<HTMLElement>()
let conversationObserver: ResizeObserver | undefined
let followingLatest = true
let lastScrollTop = 0
function trackScroll() {
  const el = conversation.value
  if (!el) return
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 12
  if (el.scrollTop < lastScrollTop && !nearBottom) followingLatest = false
  else if (nearBottom) followingLatest = true
  lastScrollTop = el.scrollTop
}
function fallbackCopy(text: string) {
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.setAttribute('readonly', '')
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  textarea.style.pointerEvents = 'none'
  document.body.append(textarea)
  textarea.select()
  const copied = document.execCommand('copy')
  textarea.remove()
  if (!copied) throw new Error('Clipboard copy failed')
}
async function copyAssistantMessage(message: Message) {
  if (message.role !== 'assistant' || !message.content.trim()) return
  const sources = citations(message)
  const text = message.content.replace(/\[((?:KB|REPORT|FACT)-\d+)\]/g, (_, id: string) =>
    sources[id] ? `〔${sources[id].title}〕` : '')
  try {
    if (navigator.clipboard?.writeText) {
      try { await navigator.clipboard.writeText(text) }
      catch { fallbackCopy(text) }
    } else fallbackCopy(text)
    copyState.value = { messageId: message.id, status: 'copied' }
  } catch {
    copyState.value = { messageId: message.id, status: 'failed' }
  }
  clearTimeout(copyStateTimer)
  copyStateTimer = setTimeout(() => { copyState.value = null }, 2200)
}
const previewDialog = ref<HTMLDialogElement>()
const imagePreview = ref<{ attachment: Attachment; time: string } | null>(null)
const memoryDrafts = ref<Record<number, string>>({})
const memoryCategories = ref<Record<number, string>>({})
const memorySaving = ref(false)
const inlineExtractionMessageId = ref<number>()
const inlineCandidatesRevision = ref(0)
const dismissedMemoryHints = ref<Record<number, boolean>>({})
const inlinePlanDraft = ref<Record<number, { text: string; localOnly: boolean; sourceMessageId?: number }>>({})
const dismissedPlanDrafts = ref<Record<number, boolean>>({})
function openInlinePlanDraft(anchorId: number, text: string, localOnly: boolean, sourceMessageId?: number) {
  dismissedPlanDrafts.value[anchorId] = false
  inlinePlanDraft.value[anchorId] = { text, localOnly, sourceMessageId }
}
function dismissInlinePlanDraft(anchorId: number) {
  dismissedPlanDrafts.value[anchorId] = true
  delete inlinePlanDraft.value[anchorId]
}
function latestPlanDraftMessageId() {
  for (const row of [...messages.value].reverse()) {
    if (row.role === 'assistant' && row.mode === 'plan_cancelled') return null
    if (row.role === 'assistant' && row.plan_draft) return row.id
  }
  return null
}
function hasActiveUnconfirmedPlanDraft() {
  const latestId = latestPlanDraftMessageId()
  if (latestId === null) return false
  const row = messages.value.find(item => item.id === latestId)
  return !!row?.plan_draft && row.plan_draft.state === 'draft' && !dismissedPlanDrafts.value[latestId]
}
function hasBoundConfirmedPlanInChat() {
  for (const row of [...messages.value].reverse()) {
    if (row.role !== 'assistant') continue
    if (row.plan_change_draft) return true
    if (row.plan_draft && row.plan_draft.state === 'confirmed') return true
  }
  return false
}
function isSupersededPlanChange(message: Message) {
  if (!message.plan_change_draft || message.plan_change_draft.state !== 'pending') return false
  for (const row of [...messages.value].reverse()) {
    if (row.role === 'assistant' && row.plan_change_draft) return row.id !== message.id
  }
  return false
}
function isSupersededPlanDraft(message: Message) {
  if (!message.plan_draft || message.plan_draft.state === 'confirmed') return false
  const latestId = latestPlanDraftMessageId()
  return latestId !== null && latestId !== message.id
}
function planDraftContextFor(message: Message) {
  if (message.role === 'assistant' && message.plan_draft && !dismissedPlanDrafts.value[message.id]) {
    const idx = messages.value.findIndex(row => row.id === message.id)
    const userMsg = idx > 0 ? messages.value.slice(0, idx).reverse().find(row => row.role === 'user') : undefined
    return {
      text: userMsg?.content || message.plan_draft.goal || '',
      localOnly: !!userMsg?.local_only,
      sourceMessageId: userMsg?.id,
      initialDraft: message.plan_draft,
    }
  }
  if (inlinePlanDraft.value[message.id]) return { ...inlinePlanDraft.value[message.id]!, initialDraft: null }
  return null
}
function openInlineExtraction(messageId: number) {
  inlineExtractionMessageId.value = messageId
}
function closeInlineExtraction() {
  inlineExtractionMessageId.value = undefined
}
function onInlineExtracted(messageId: number) {
  inlineExtractionMessageId.value = messageId
  inlineCandidatesRevision.value++
}
async function jumpToConversationMessage(conversationId: number, messageId: number) {
  if (!props.canRead) return
  if (activeChat.value !== conversationId) {
    if (!chats.value.some(chat => chat.id === conversationId)) await refreshChats().catch(() => {})
    if (chats.value.some(chat => chat.id === conversationId)) {
      await selectChat(conversationId)
    } else {
      error.value = '这条原对话当前不可查看。'
      return
    }
  }
  if (messages.value.some(row => row.id === messageId)) {
    await scrollToReply(messageId)
  } else {
    error.value = '这条原对话当前不可查看。'
  }
}
function isSavedUserText(message: Message) {
  return props.canRead && props.canWrite && message.role === 'user'
    && message.id > 0 && message.content.trim().length >= 4 && !message.uploading
    && !['out_of_scope', 'health_uncertainty', 'plan_unavailable', 'local_privacy'].includes(message.mode || '')
    && !message.attachments?.length && !message.report_ids?.length && !message.report_id
}
function canExtractMessage(message: Message) {
  return props.canManage && props.memberRelation === '本人' && !message.local_only
    && message.required_scope !== 'supervise' && isSavedUserText(message)
}
function hasFactExtractionIntent(message: Message) {
  if (!canExtractMessage(message)) return false
  if (message.suggest_memory_save) return true
  if (['health_statement', 'health_correction'].includes(message.mode || '')) return true
  const text = message.content
  if (isFamilyHistoryStatement(text)) return true
  return /(?:过敏|不耐受|正在吃|在吃|服用|停药|换药|既往|病史|确诊|患有|手术|旧伤|夜班|轮班|倒班|膝盖|关节|腰痛|不适合|饮食偏好|忌口|记住|记一下)/.test(text)
}
function hasPlanIntent(message: Message) {
  if (!props.canSupervise || message.memory_proposal || !isSavedUserText(message)) return false
  const text = message.content
  if (/(?:不用|无需|不要|别|不想|暂不|先不|不必|不需要).{0,6}(?:计划|方案)/.test(text)) return false
  return /(?:制定|制订|拟定|规划|设计|生成|安排|来一份|出一个|给我一个|帮我排).{0,16}(?:计划|方案|安排|日程|打卡)|(?:运动|锻炼|饮食|作息|睡眠|生活|健康).{0,10}(?:计划|方案|打卡)/.test(text)
}
function memoryCategory(message: Message) {
  const content = memoryDrafts.value[message.id] ?? message.memory_proposal?.content ?? ''
  return memoryCategories.value[message.id] ?? (isFamilyHistoryStatement(content) ? 'family_history' : 'other')
}
async function saveMemory(message: Message) {
  if (!props.canWrite || sending.value || memorySaving.value || !message.memory_proposal) return
  const current = version
  const content = (memoryDrafts.value[message.id] ?? message.memory_proposal.content).trim()
  if (!content) return
  const allowModel = !!(aiPrivacy.value?.mode === 'standing' && aiPrivacy.value.categories.long_term_memory?.active && modelDestination.value)
  memorySaving.value = true; error.value = ''
  try {
    await props.request(`/members/${props.memberId}/memories`, {
      method: 'POST',
      body: JSON.stringify({
        content,
        category: memoryCategory(message),
        source_message_id: message.id,
        confirmed: true,
        ...(allowModel ? { use_in_model: true, model_destination: modelDestination.value } : {}),
      }),
    })
    if (current === version) await loadHistory()
  } catch (e) { if (current === version) error.value = (e as Error).message }
  finally { memorySaving.value = false }
}
const clockFormat = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const fullTimeFormat = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })
const dayFormat = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' })
const displayMessages = computed(() => {
  let previousDay = ''
  const today = dayFormat.format(new Date())
  const yesterday = dayFormat.format(new Date(Date.now() - 86400000))
  return messages.value.map(message => {
    const date = message.created_at ? new Date(message.created_at) : null
    const failure = reportFailure(message)
    const hasVisual = message.role === 'assistant' && !message.analysis_stale && isValidReportVisual(message.report_visual)
    const sections = hasVisual ? splitReportSections(message.content) : null
    if (!date || Number.isNaN(date.getTime())) return { ...message, failure, hasVisual, sections, dayLabel: '', clock: '', fullTime: '' }
    const day = dayFormat.format(date)
    const dayLabel = day !== previousDay ? (day === today ? '今天' : day === yesterday ? '昨天' : day.replaceAll('-', '/')) : ''
    previousDay = day
    return { ...message, failure, hasVisual, sections, dayLabel, clock: clockFormat.format(date), fullTime: fullTimeFormat.format(date) }
  })
})
async function openImage(attachment: Attachment, time: string) {
  imagePreview.value = { attachment, time }
  await nextTick()
  previewDialog.value?.showModal()
}
let version = 0
let memberVersion = 0
function storageKey() { return `xiaokang-active-chat-${props.memberId}` }
function reportTaskStorageKey(chatId: number) { return `xiaokang-report-task-${props.memberId}-${chatId}` }
watch([reportTask, reportChoices, reportPicker], () => {
  if (!activeChat.value || !props.canRead) return
  try {
    const key = reportTaskStorageKey(activeChat.value)
    if (reportTask.value) sessionStorage.setItem(key, JSON.stringify({ task: reportTask.value, choices: reportChoices.value, open: reportPicker.value }))
    else sessionStorage.removeItem(key)
  } catch { /* The active task still works when browser storage is unavailable. */ }
}, { deep: true })
async function refreshChats() {
  const memberId = props.memberId
  const rows = await props.request(`/members/${memberId}/assistant/conversations`)
  if (memberId === props.memberId) chats.value = rows
}
async function initializeChats() {
  const current = ++memberVersion
  ++version
  discardActiveReply()
  interruptedSend.value = undefined
  activeChat.value = null
  messages.value = []
  inlineExtractionMessageId.value = undefined
  memoryDrafts.value = {}; memoryCategories.value = {}
  chats.value = []
  input.value = ''
  clearPendingFiles()
  resetReportTask()
  uploadedIds.value = []
  uploadSummary.value = ''
  historyOpen.value = false
  error.value = ''
  if (!props.memberId || !props.canRead) return
  historyLoading.value = true
  try {
    await refreshChats()
    if (current !== memberVersion) return
    if (props.sourceTarget) {
      const target = props.sourceTarget
      if (chats.value.some(chat => chat.id === target.conversationId)) {
        await selectChat(target.conversationId)
        if (messages.value.some(message => message.id === target.messageId)) {
          await scrollToReply(target.messageId)
        } else error.value = '这条原对话当前不可查看。'
      } else error.value = '这条原对话当前不可查看。'
      if (current === memberVersion) emit('sourceOpened')
      return
    }
    if (localStorage.getItem(storageKey()) === 'new') return
    const saved = Number(localStorage.getItem(storageKey()))
    const chat = chats.value.find(chat => chat.id === saved) || chats.value[0]
    if (chat) await selectChat(chat.id)
  } catch (e) { if (current === memberVersion) error.value = (e as Error).message }
  finally { if (current === memberVersion) historyLoading.value = false }
}
async function selectChat(id: number) {
  let savedTask: string | null = null
  try { savedTask = sessionStorage.getItem(reportTaskStorageKey(id)) } catch { /* Optional session state. */ }
  activeChat.value = id
  inlineExtractionMessageId.value = undefined
  localStorage.setItem(storageKey(), String(id))
  historyOpen.value = false
  editingChat.value = null
  input.value = ''
  clearPendingFiles()
  resetReportTask()
  uploadedIds.value = []
  uploadSummary.value = ''
  showTools.value = false
  await loadHistory()
  if (savedTask && activeChat.value === id && props.canRead) {
    try {
      const saved = JSON.parse(savedTask)
      if (messages.value.some(message => message.id === saved.task?.messageId && message.mode === 'report_selection')) {
        reportTask.value = saved.task
        reportChoices.value = Array.isArray(saved.choices) ? saved.choices.filter((value: unknown) => typeof value === 'number').slice(0, 6) : []
        reportPicker.value = !!saved.open
      }
    } catch { /* An invalid saved draft can be selected again from the message. */ }
  }
}
async function newChat() {
  if (sending.value || uploading.value || historyLoading.value) return
  ++version
  activeChat.value = null
  inlineExtractionMessageId.value = undefined
  localStorage.setItem(storageKey(), 'new')
  messages.value = []
  interruptedSend.value = undefined
  input.value = ''
  clearPendingFiles()
  resetReportTask()
  error.value = ''
  uploadedIds.value = []
  uploadSummary.value = ''
  historyOpen.value = false
  showTools.value = false
  conversation.value?.scrollTo({ top: 0 })
}
async function ensureChat(signal?: AbortSignal) {
  if (activeChat.value) return activeChat.value
  const memberId = props.memberId
  const row: Chat = await props.request(`/members/${memberId}/assistant/conversations`, { method: 'POST', body: JSON.stringify({}), signal })
  if (memberId !== props.memberId) throw new Error('成员已切换，请重新发送')
  chats.value.unshift(row)
  activeChat.value = row.id
  localStorage.setItem(storageKey(), String(row.id))
  return row.id
}
async function renameChat(chat: Chat) {
  const title = editTitle.value.trim()
  if (!title) return
  try {
    const row: Chat = await props.request(`/members/${props.memberId}/assistant/conversations/${chat.id}`, { method: 'PATCH', body: JSON.stringify({ title }) })
    chat.title = row.title
    editingChat.value = null
  } catch (e) { error.value = (e as Error).message }
}
const questions = ['帮我解读体检报告', '最近的健康指标怎么样？', '今天的计划完成了吗？']

function removePendingFile(index: number) {
  const [removed] = pendingFiles.value.splice(index, 1)
  if (removed) URL.revokeObjectURL(removed.url)
  pendingUpload = undefined
}
function clearPendingFiles() {
  for (const { url } of pendingFiles.value) URL.revokeObjectURL(url)
  pendingFiles.value = []
  pendingUpload = undefined
}
function chooseAttachments(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files || [])
  target.value = ''
  addFiles(files)
}

function submitComposer() {
  return pendingFiles.value.length ? sendAttachments() : submitPrompt()
}

const uploadConsentNotice = ref('')
const uploadConsentError = ref('')
const uploadConsentOcr = ref(false)
const uploadConsentAnalysis = ref(false)
const uploadConsentHistory = ref(false)
const uploadConsentHealthContext = ref(false)
const uploadConsentMemory = ref(false)

const pendingUploadHint = computed(() => {
  if (replyMode.value === 'local' || !visionOcrOptions.value.length) {
    return '当前将仅在本地归档报告原件，不外发至云端识别或解读服务。'
  }
  if (aiPrivacy.value?.mode === 'standing' && aiPrivacy.value.categories.vision_ocr?.active) {
    return aiPrivacy.value.categories.report_analysis?.active && modelDestination.value
      ? `已授权云端识别与报告解读，发送后将自动识别并由小康直接分析。`
      : `已授权 ${selectedUploadOcrLabel.value} 云端识别，发送后将自动提取指标候选。`
  }
  return '发送前将向你说明云端识别与解读服务范围，由你确认授权方式。'
})

function onToggleUploadConsent(key: AIPrivacyCategoryKey, checked: boolean) {
  uploadConsentError.value = ''
  if (key === 'vision_ocr') {
    uploadConsentOcr.value = checked
    if (!checked) {
      uploadConsentAnalysis.value = false
      uploadConsentHistory.value = false
      uploadConsentHealthContext.value = false
      uploadConsentMemory.value = false
    }
    return
  }
  if (key === 'report_analysis') {
    uploadConsentAnalysis.value = checked
    if (checked && visionOcrOptions.value.length) uploadConsentOcr.value = true
    if (!checked) {
      uploadConsentHistory.value = false
      uploadConsentHealthContext.value = false
      uploadConsentMemory.value = false
    }
    return
  }
  if (checked) {
    uploadConsentAnalysis.value = true
    if (visionOcrOptions.value.length) uploadConsentOcr.value = true
  }
  if (key === 'report_history') uploadConsentHistory.value = checked
  if (key === 'health_context') uploadConsentHealthContext.value = checked
  if (key === 'long_term_memory') uploadConsentMemory.value = checked
}

function openUploadConsentSheet(notice = '') {
  const policy = aiPrivacy.value
  uploadConsentNotice.value = notice
  uploadConsentError.value = ''
  uploadRememberChoice.value = !(policy?.mode === 'confirm_each' && policy.has_configured)
  uploadConsentDetailsOpen.value = false
  if (!policy?.has_configured) {
    uploadConsentOcr.value = false
    uploadConsentAnalysis.value = false
    uploadConsentHistory.value = false
    uploadConsentHealthContext.value = false
    uploadConsentMemory.value = false
  } else if (policy.mode === 'confirm_each') {
    uploadConsentOcr.value = true
    uploadConsentAnalysis.value = !!modelDestination.value
    uploadConsentHistory.value = !!policy.categories.report_history?.granted
    uploadConsentHealthContext.value = !!policy.categories.health_context?.granted
    uploadConsentMemory.value = !!policy.categories.long_term_memory?.granted
  } else {
    uploadConsentOcr.value = !!policy.categories.vision_ocr?.granted && !policy.categories.vision_ocr?.destination_changed
    uploadConsentAnalysis.value = !!policy.categories.report_analysis?.granted && !policy.categories.report_analysis?.destination_changed
    uploadConsentHistory.value = !!policy.categories.report_history?.granted
    uploadConsentHealthContext.value = !!policy.categories.health_context?.granted
    uploadConsentMemory.value = !!policy.categories.long_term_memory?.granted
  }
  void nextTick(() => {
    uploadConsentDialog.value?.showModal()
    uploadConsentDialog.value?.focus()
  })
}

function closeUploadConsent() {
  if (privacySaving.value || uploading.value) return
  uploadConsentDialog.value?.close()
  uploadConsentNotice.value = ''
  uploadConsentError.value = ''
}

async function confirmUploadStandingAndSend() {
  if (privacySaving.value || uploading.value || !props.canWrite || !props.canRead) return
  if (!uploadConsentOcr.value) {
    uploadConsentError.value = '请至少勾选「报告云端识别」后再开启持续授权；若仅希望保存原件，可点击「仅本地归档原件」。'
    return
  }
  privacySaving.value = true
  uploadConsentError.value = ''
  try {
    const currentPolicy = aiPrivacy.value
    const wantAnalysis = uploadConsentAnalysis.value && !!modelDestination.value
    const updated: AIPrivacyPolicy = await props.request(`/members/${props.memberId}/ai-privacy`, {
      method: 'PUT',
      body: JSON.stringify({
        mode: 'standing',
        revision: currentPolicy?.revision ?? 0,
        categories: {
          vision_ocr: true,
          report_analysis: wantAnalysis,
          report_history: wantAnalysis && uploadConsentHistory.value,
          health_context: wantAnalysis && uploadConsentHealthContext.value,
          long_term_memory: wantAnalysis && uploadConsentMemory.value,
        },
        model_destination: wantAnalysis ? modelDestination.value : '',
        ocr_destination: uploadOcrDestination.value,
        authorize_existing_memories: wantAnalysis && uploadConsentMemory.value,
      }),
    })
    aiPrivacy.value = updated
    uploadConsentDialog.value?.close()
    await executeUpload({
      ocrDest: updated.categories.vision_ocr.destination || uploadOcrDestination.value,
      autoAnalyze: !!(updated.categories.report_analysis.active && modelDestination.value),
      includeHistory: updated.categories.report_history.active,
      includeHealthContext: updated.categories.health_context.active,
      standingRevision: updated.revision,
    })
  } catch (e) {
    uploadConsentError.value = (e as Error).message
    await loadAIPrivacy()
  } finally {
    privacySaving.value = false
  }
}

async function confirmUploadOnceAndSend() {
  if (privacySaving.value || uploading.value || !props.canWrite || !props.canRead) return
  if (!uploadConsentOcr.value) {
    uploadConsentError.value = '请勾选「报告云端识别」以确认本次发送图像进行识别；或点击「仅本地归档原件」。'
    return
  }
  const wantAnalysis = uploadConsentAnalysis.value && !!modelDestination.value
  uploadConsentDialog.value?.close()
  await executeUpload({
    ocrDest: uploadOcrDestination.value,
    autoAnalyze: wantAnalysis,
    includeHistory: wantAnalysis && uploadConsentHistory.value,
    includeHealthContext: wantAnalysis && uploadConsentHealthContext.value,
  })
}

async function confirmUploadLocalOnly() {
  if (privacySaving.value || uploading.value || !props.canWrite || !props.canRead) return
  uploadConsentDialog.value?.close()
  await executeUpload({ ocrDest: '', autoAnalyze: false })
}

async function sendAttachments() {
  if (sending.value || uploading.value || props.loading || historyLoading.value || !props.canWrite || !props.canRead) return
  const files = [...pendingFiles.value]
  if (!files.length) return
  const text = input.value.trim()
  const task = reportPicker.value ? reportTask.value : null
  if (task && reportChoices.value.length + files.length > (selectionTarget.value || 6)) {
    error.value = '待选报告已超过本次所需数量，请减少附件。'
    return
  }
  if (!aiPrivacy.value) await loadAIPrivacy()
  if (replyMode.value === 'local' || hasLocalInstruction(text) || !visionOcrOptions.value.length) {
    await executeUpload({ ocrDest: '', autoAnalyze: false })
    return
  }
  const policy = aiPrivacy.value
  if (policy?.mode === 'standing' && policy.categories.vision_ocr?.active) {
    if (!task && text && modelDestination.value && !policy.categories.report_analysis?.active) {
      openUploadConsentSheet('你随报告发送了分析请求，但当前仅开启了「报告云端识别」，尚未开启「报告解读与健康问答」授权，请确认是否补充授权。')
      return
    }
    const autoAnalyze = !task && !!modelDestination.value && !!policy.categories.report_analysis?.active
    await executeUpload({
      ocrDest: policy.categories.vision_ocr.destination,
      autoAnalyze,
      includeHistory: autoAnalyze && policy.categories.report_history.active,
      includeHealthContext: autoAnalyze && policy.categories.health_context.active,
      standingRevision: policy.revision,
    })
    return
  }
  openUploadConsentSheet()
}

async function executeUpload(opts: {
  ocrDest: string
  autoAnalyze: boolean
  includeHistory?: boolean
  includeHealthContext?: boolean
  standingRevision?: number
}) {
  if (sending.value || uploading.value || !pendingFiles.value.length || !props.canWrite || !props.canRead) return
  const files = [...pendingFiles.value]
  const rawText = input.value.trim()
  const task = reportPicker.value ? reportTask.value : null
  const useAutoAnalysis = !task && opts.autoAnalyze && !!opts.ocrDest && !!modelDestination.value && !hasLocalInstruction(rawText)
  const effectiveContent = useAutoAnalysis && !rawText
    ? '请解读这份报告的主要发现，并结合异常指标给出后续建议。'
    : rawText
  const member = props.memberId
  const current = version
  uploading.value = true
  uploadSummary.value = ''
  showTools.value = false
  error.value = ''
  if (!pendingUpload || pendingUpload.text !== effectiveContent) {
    const token = Array.from(crypto.getRandomValues(new Uint8Array(18)), byte => byte.toString(16).padStart(2, '0')).join('')
    pendingUpload = { token, text: effectiveContent }
  }
  const optimistic: Message = {
    id: -Date.now(), role: 'user', mode: useAutoAnalysis ? 'report_auto_upload' : 'report_upload',
    content: rawText, uploading: true, created_at: new Date().toISOString(),
    attachments: files.map(({ file, url }) => ({ report_id: 0, name: file.name, mime: file.type, url })),
  }
  messages.value.push(optimistic)
  await scrollToBottom()
  try {
    const chatId = await ensureChat()
    if (version !== current || member !== props.memberId) return
    const form = new FormData()
    for (const { file } of files) form.append('file', file)
    form.append('content', effectiveContent)
    form.append('upload_token', pendingUpload.token)
    if (opts.ocrDest && !hasLocalInstruction(rawText)) {
      form.append('ocr_destination', opts.ocrDest)
    }
    if (useAutoAnalysis) {
      form.append('include_report_history', String(!!opts.includeHistory))
      form.append('include_health_context', String(!!opts.includeHealthContext))
    }
    if (opts.standingRevision != null && (opts.ocrDest || useAutoAnalysis) && !hasLocalInstruction(rawText)) {
      form.append('standing_consent_revision', String(opts.standingRevision))
    }
    const analysisParam = task ? '&analysis=deferred' : useAutoAnalysis ? '&analysis=auto' : ''
    const result: { reports: (MedicalReport & { duplicate: boolean })[] } = await props.request(
      `/members/${member}/reports?source=chat&batch=true&conversation_id=${chatId}${analysisParam}`,
      { method: 'POST', body: form },
    )
    if (version !== current) return
    const identifiers = result.reports.map(report => report.id)
    uploadedIds.value = [...new Set(identifiers)]
    if (task && reportTask.value === task) reportChoices.value = [...new Set([...reportChoices.value, ...identifiers])]
    const saved = result.reports.filter(report => !report.duplicate).length
    const reused = result.reports.length - saved
    uploadSummary.value = [saved ? `${saved} 份新报告已归档` : '', reused ? `${reused} 份已存在，已关联原件` : ''].filter(Boolean).join('；')
    // When automatic analysis is triggered cleanly in-chat, the message thread itself shows the report & status;
    // avoid leaving a permanent redundant receipt bar above the composer.
    if (useAutoAnalysis) {
      uploadedIds.value = []
      uploadSummary.value = ''
    }
    input.value = ''
    clearPendingFiles()
    await loadHistory()
    emit('uploaded')
    void refreshChats().catch(() => { /* The upload is already saved. */ })
  } catch (e) {
    const failure = e as Error & { status?: number; code?: string }
    if (version === current) {
      messages.value = messages.value.filter(message => message.id !== optimistic.id)
      if (failure?.status === 409) {
        await loadAIPrivacy()
        openUploadConsentSheet(failure.message || '云端识别或解读授权已变更，请重新确认。')
      } else {
        error.value = failure.message
      }
    }
  } finally {
    uploading.value = false
  }
}

async function loadHistory() {
  const current = ++version
  messages.value = []
  interruptedSend.value = undefined
  error.value = ''
  if (!props.memberId || !props.canRead || !activeChat.value) return
  historyLoading.value = true
  try {
    const rows = await props.request(`/members/${props.memberId}/assistant/messages?conversation_id=${activeChat.value}`)
    if (version === current) {
      messages.value = rows
    }
  } catch (e) {
    if (version === current) error.value = (e as Error).message
  } finally {
    if (version === current) {
      // Render the messages before measuring: while loading, only the placeholder exists.
      historyLoading.value = false
      const latest = messages.value.at(-1)
      if (latest?.role === 'assistant' && reportFailure(latest)) await scrollToReply(latest.id)
      else if (messages.value.length) await scrollToBottom()
      else { await nextTick(); conversation.value?.scrollTo({ top: 0 }) }
    }
  }
}
async function scrollToBottom(force = true) {
  if (force) followingLatest = true
  await nextTick()
  const el = conversation.value
  if (followingLatest && el) {
    el.scrollTo({ top: el.scrollHeight })
    lastScrollTop = el.scrollTop
  }
}
async function scrollToReply(messageId: number) {
  await nextTick()
  const reply = conversation.value?.querySelector(`[data-message-id="${messageId}"]`)
  if (reply) {
    followingLatest = false
    reply.scrollIntoView({ block: 'start' })
  }
}
async function send(text: string, reportIds: number[], choice: AnalysisChoice = {}) {
  const content = text.trim()
  if (!content || sending.value || uploading.value || memorySaving.value || historyLoading.value || props.loading || !props.canRead) return
  if (reportTask.value && content !== reportTask.value.question) closeReportPicker()
  const current = version
  const member = props.memberId
  const reply: ActiveReply = {
    controller: new AbortController(), stopRequested: false, timedOut: false,
    reveal: createReplyReveal(text => {
      if (activeReply !== reply) return
      draftReply.value = text
      void scrollToBottom(false)
    }),
  }
  activeReply = reply
  const isCurrent = () => activeReply === reply && version === current && member === props.memberId && props.canRead
  function watchNetwork() {
    clearTimeout(reply.timeout)
    reply.timeout = window.setTimeout(() => {
      reply.timedOut = true
      reply.controller.abort()
    }, 35000)
  }
  sending.value = true
  sendingReport.value = reportIds.length > 0
  sendingWithAI.value = !!choice.destination
  retryReports.value = []
  uploadedIds.value = []
  uploadSummary.value = ''
  error.value = ''
  input.value = ''
  const prior = interruptedSend.value
  const sameRequest = prior?.content === content && prior.reportIds.join(',') === reportIds.join(',')
    && prior.choice?.destination === choice.destination && prior.choice?.includeHistory === choice.includeHistory
    && prior.choice?.includeHealthContext === choice.includeHealthContext
  const investigationRequestId = choice.destination && reportIds.length
    ? (sameRequest ? prior?.investigationRequestId : undefined) || comparisonRequestId() : undefined
  if (prior?.content === content) messages.value = messages.value.filter(message => message.id !== prior.userId && message.id !== prior.replyId)
  interruptedSend.value = undefined
  const optimistic: Message = { id: -Date.now(), role: 'user', content, created_at: new Date().toISOString() }
  messages.value.push(optimistic)
  await scrollToBottom()
  try {
    if (!isCurrent()) return false
    watchNetwork()
    const chatId = await ensureChat(reply.controller.signal)
    if (!isCurrent()) return false
    const response = await props.requestResponse(`/members/${member}/assistant/messages`, {
      headers: { Accept: chatStreamType }, signal: reply.controller.signal,
      method: 'POST', body: JSON.stringify({ content, report_ids: reportIds, conversation_id: chatId,
        model_destination: choice.destination,
        include_report_history: choice.includeHistory,
        include_health_context: choice.includeHealthContext,
        include_long_term_memory: choice.includeLongTermMemory,
        confirmed_scope_digest: choice.scopeDigest,
        standing_consent_revision: choice.standingConsentRevision,
        followup_supplement: choice.followupSupplement,
        investigation_request_id: investigationRequestId }),
    })
    const saved = await readChatReply<Message>(response, text => {
      if (isCurrent() && !reply.controller.signal.aborted) reply.reveal.append(text)
    }, watchNetwork, stage => {
      if (isCurrent()) {
        reportStage.value = stage
        void scrollToBottom(false)
      }
    })
    clearTimeout(reply.timeout)
    if (!isCurrent()) return false
    const answer = saved.find(message => message.role === 'assistant')
    if (answer?.content && !reportFailure(answer)) {
      revealingSavedReply.value = true
      const animation = reply.reveal.finish(answer.content)
      if (reply.stopRequested) reply.reveal.showAll()
      await animation
    }
    if (!isCurrent()) return false
    messages.value = messages.value.filter(m => m.id !== optimistic.id).concat(saved)
    draftReply.value = ''
    const savedQuestion = saved.find(message => message.role === 'user')
    if (answer?.mode === 'plan_create' && savedQuestion && props.canWrite && props.canSupervise) {
      if (!answer.plan_draft) {
        openInlinePlanDraft(answer.id, content, !!savedQuestion.local_only, savedQuestion.id)
      }
      void refreshChats().catch(() => { /* The reply is already saved. */ })
      await scrollToReply(answer.id)
      return true
    }
    const selection = saved.find(message => message.mode === 'report_selection')
    if (selection) openReportPicker(selection)
    if (followingLatest && selection && answer) {
      await scrollToReply(answer.id)
    }
    void refreshChats().catch(() => { /* The reply is already saved. */ })
    return true
  } catch (e) {
    const failure = e as Error & { status?: number; code?: string }
    if (isCurrent() && failure?.status === 409 && (
      ['outbound_scope_changed', 'model_destination_changed', 'ai_consent_changed', 'ai_scope_unconsented'].includes(failure.code || '')
      || /配置已变化|发送对象|范围.*已变化|授权/.test(failure.message || '')
    )) {
      await loadAIPrivacy()
      messages.value = messages.value.filter(m => m.id !== optimistic.id)
      discardActiveReply()
      void requestReportAnalysis(content, reportIds, true, {
        includeHistory: !!choice.includeHistory,
        includeHealthContext: !!choice.includeHealthContext,
        includeLongTermMemory: !!choice.includeLongTermMemory,
        notice: failure.message || '授权状态、资料范围或接收服务已变化，请重新核对本次外发内容后再确认发送。',
      })
      return false
    }
    if (isCurrent()) {
      const incomplete = reply.stopRequested ? '已停止生成。' : reply.timedOut ? '连接超时，回答未完成。'
        : e instanceof TypeError ? '连接中断，回答未完成。' : (e as Error).message || '回答未完成。'
      const replyId = optimistic.id - 1
      messages.value.push({ id: replyId, role: 'assistant', content: draftReply.value, incomplete,
        mode: choice.destination && draftReply.value ? 'model' : undefined, created_at: new Date().toISOString() })
      interruptedSend.value = { userId: optimistic.id, replyId, content, reportIds: [...reportIds], useAI: !!choice.destination,
        investigationRequestId, choice }
      input.value = content
      retryReports.value = [...reportIds]
    }
    return false
  } finally {
    if (activeReply === reply) {
      discardActiveReply()
      await scrollToBottom(false)
    }
  }
}
watch(() => [props.memberId, props.canRead], () => {
  void loadAIPrivacy()
  void initializeChats()
})
watch(() => props.sourceTarget, async target => {
  if (!target || historyLoading.value || !props.canRead) return
  await jumpToConversationMessage(target.conversationId, target.messageId)
  emit('sourceOpened')
})
watch(() => [props.memberId, props.canRead, activeChat.value], () => {
  if (resolveAnalysis) finishAnalysis(null)
  closePrivacyInspector()
  closeUploadConsent()
  openMoreMenuId.value = null
})
watch(() => props.memberId, () => { uploadedIds.value = []; confirmedSubjectIds.value = {}; batchExcludedIds.value = {}; previewDialog.value?.close(); imagePreview.value = null })
watch(() => props.reports.map(report => report.id + ':' + report.ocr_status + ':' + report.revision).join(','), async () => {
  // Keep failed/missing selections visible so the user can retry or replace them.
  const ids = new Set(messages.value.flatMap(message => [
    ...(message.report_ids || []), ...(message.attachments?.map(attachment => attachment.report_id) || []),
  ]))
  if (messages.value.some(message => analysisPending(message) || message.auto_analysis === 'blocked')) void refreshAutomaticAnalysis(true)
  else if (!sending.value && !uploading.value && !interruptedSend.value &&
    (ids.size || messages.value.some(message => !!message.report_sources?.length))) await loadHistory()
})

let analysisPoll: ReturnType<typeof setInterval> | undefined
let refreshingAnalysis = false
let analysisUpdates = 0
const updatingAnalysis = ref<number>()
async function refreshAutomaticAnalysis(includeBlocked = false) {
  if (refreshingAnalysis || updatingAnalysis.value || uploading.value || historyLoading.value || !activeChat.value || !props.canRead) return
  const jobs = new Set(messages.value.filter(message => analysisPending(message) || message.comparison_task?.state === 'running' || message.investigation_task?.state === 'running'
    || (includeBlocked && message.auto_analysis === 'blocked')).map(message => message.id))
  if (!jobs.size) return
  const current = version
  const updateVersion = analysisUpdates
  refreshingAnalysis = true
  try {
    const query = new URLSearchParams({ conversation_id: String(activeChat.value) })
    for (const id of [...jobs].slice(0, 64)) query.append('message_ids', String(id))
    const rows: Message[] = await props.request(`/members/${props.memberId}/assistant/messages?${query}`)
    if (current !== version || updateVersion !== analysisUpdates) return
    const updates = new Map(rows.filter(row => jobs.has(row.id)).map(row => [row.id, row]))
    messages.value = messages.value.map(message => updates.get(message.id) || message)
    await scrollToBottom(false)
  } catch { /* Retry on the next poll. */ }
  finally { refreshingAnalysis = false }
}
async function changeAutomaticAnalysis(message: Message, action: 'stop' | 'retry') {
  if (updatingAnalysis.value) return
  const current = version
  analysisUpdates++
  updatingAnalysis.value = message.id
  try {
    const updated: Message = await props.request(`/members/${props.memberId}/assistant/automatic-analysis/${message.id}`, {
      method: 'POST', body: JSON.stringify({ action }),
    })
    if (version === current) messages.value = messages.value.map(row => row.id === updated.id ? updated : row)
  } catch (e) {
    if (version === current) {
      error.value = (e as Error).message
      if (action === 'retry' && (e as { code?: string }).code === 'model_destination_changed') retryReportAnalysis(message, true)
    }
  } finally { updatingAnalysis.value = undefined }
}
async function refreshModelStatus() {
  try {
    const status = await props.request('/assistant/status')
    agentFeatures.value = { 'compare-reports': status.agent_features?.['compare-reports'] !== false,
      'prepare-followup': status.agent_features?.['prepare-followup'] !== false }
    modelDestination.value = status.configured ? (status.memory_destination || '') : ''
    visionOcrOptions.value = Array.isArray(status.vision_ocr_options) ? status.vision_ocr_options : []
    if (visionOcrOptions.value.length && !visionOcrOptions.value.some(o => o.destination === uploadOcrDestination.value)) {
      uploadOcrDestination.value = visionOcrOptions.value[0]!.destination
    }
    modelLabel.value = /^deepseek/i.test(status.model || '') ? 'DeepSeek' : 'AI'
    modelStatus.value = modelDestination.value ? '' : 'AI 服务未配置，当前使用本地档案'
  } catch {
    modelDestination.value = ''
    modelStatus.value = '暂时无法读取模型连接状态'
  }
}
onMounted(async () => {
  document.addEventListener('click', handleDocumentClick)
  window.addEventListener('jiahe-close-popovers', closePopovers)
  analysisPoll = setInterval(refreshAutomaticAnalysis, 1000)
  conversationObserver = new ResizeObserver(() => {
    if (followingLatest) conversation.value?.scrollTo({ top: conversation.value.scrollHeight })
  })
  if (conversation.value) conversationObserver.observe(conversation.value)
  await Promise.all([refreshModelStatus(), loadAIPrivacy()])
  initialModelStatusLoading.value = false
  await initializeChats()
  if (props.requestedReport) {
    const identifier = props.requestedReport
    await newChat()
    emit('analyzed')
    await requestReportAnalysis('请解读这份报告的主要发现。', [identifier])
  }
})
onUnmounted(() => { document.removeEventListener('click', handleDocumentClick); window.removeEventListener('jiahe-close-popovers', closePopovers); ++version; ++memberVersion; clearInterval(analysisPoll); clearPendingFiles(); discardActiveReply(); finishAnalysis(null); conversationObserver?.disconnect(); clearTimeout(copyStateTimer) })
</script>

<template>
  <section class="xiaokang-screen" :inert="historyOpen">
    <header class="assistant-header">
      <button ref="historyTrigger" class="icon-btn" aria-label="打开对话列表" @click="historyOpen = true"><Menu :size="23" /></button>
      <h1 :title="activeTitle">小康<small class="active-chat-title">{{ activeTitle }}</small></h1>
      <button class="icon-btn" aria-label="新建对话" :disabled="sending || uploading || historyLoading" @click="newChat"><SquarePen :size="20" /></button>
      <button class="member-switch member-avatar-trigger" aria-label="切换当前成员" :disabled="sending || uploading || loading" @click="emit('members')"><MemberAvatar :member-id="memberId" :relation="memberRelation" /><span>{{ memberName || '选择成员' }}</span><ChevronDown :size="14" /></button>
    </header>
    <AgentInbox :member-id="memberId" :can-read="canRead" :can-supervise="canSupervise"
      :can-prepare="!!modelDestination && agentFeatures['prepare-followup']" :request="request"
      @prepare="id => openComparison(undefined, '', [], 'prepare-followup', id)" @followups="emit('openFollowups')"
      @week="(week, id) => emit('openWeeklyReview', week, id)" @report="id => emit('openReport', id)" />
    <Teleport to="body"><div v-if="historyOpen" class="chat-history-backdrop" @click.self="historyOpen = false" @keydown.esc="historyOpen = false" tabindex="-1">
      <aside ref="historyPanel" class="chat-history-panel" role="dialog" aria-modal="true" aria-label="对话列表">
        <header><b>小康</b><button class="icon-btn" aria-label="关闭对话列表" autofocus @click="historyOpen = false"><X :size="22" /></button></header>
        <button class="history-new" :disabled="sending || uploading || historyLoading || !canRead" @click="newChat"><SquarePen :size="20" />新建对话</button>
        <label class="history-search"><Search :size="17" /><input v-model="search" aria-label="搜索对话" placeholder="搜索对话"></label>
        <p class="history-member">{{ memberName }}的对话</p>
        <div class="history-list">
          <p v-if="historyLoading" class="empty">正在加载…</p>
          <p v-else-if="!visibleChats.length" class="empty">{{ search ? '没有找到相关对话' : '开始第一段对话吧' }}</p>
          <section v-for="group in groupedChats" :key="group.label"><h2>{{ group.label }}</h2>
            <div v-for="chat in group.chats" :key="chat.id" class="history-row" :class="{ active: chat.id === activeChat }">
              <form v-if="editingChat === chat.id" @submit.prevent="renameChat(chat)"><input v-model="editTitle" aria-label="对话名称" maxlength="100" @keydown.esc.stop="editingChat = null"><button class="icon-btn" aria-label="保存对话名称"><Check :size="17" /></button><button class="icon-btn" type="button" aria-label="取消重命名" @click="editingChat = null"><X :size="17" /></button></form>
              <template v-else><button class="history-select" :disabled="sending || uploading" @click="selectChat(chat.id)"><MessageCircle :size="16" /><span>{{ chat.title }}</span></button><button class="icon-btn history-rename" :aria-label="'重命名 ' + chat.title" @click="editingChat = chat.id; editTitle = chat.title"><Pencil :size="15" /></button></template>
            </div>
          </section>
        </div>
        <footer><span>{{ memberName }}</span><small>每段对话独立保存</small></footer>
      </aside>
    </div></Teleport>
    <div ref="conversation" class="conversation" @scroll.passive="trackScroll">
      <p v-if="historyLoading" class="empty">正在加载对话…</p>
      <div v-else-if="!messages.length" class="assistant-welcome-wrap">
        <div class="assistant-intro">
          <span class="xiaokang-avatar"><HeartPulse :size="28" :stroke-width="1.9" /><i></i></span>
          <p class="hello">你好，我是小康</p>
          <h2>今天想了解什么健康近况？</h2>
          <p class="intro-description">直接告诉我{{ memberName || '家人' }}的体检报告、症状变化或日常安排，也可以随时上传图片与 PDF 报告。</p>
        </div>
        <div class="suggested-questions"><p>试试这样开始对话</p><button v-for="question in questions" :key="question" :disabled="initialModelStatusLoading || preparingAnalysis || sending || loading || !canRead" @click="submitPrompt(question)"><span>{{ question }}</span><ArrowUp :size="15" /></button></div>
        <div class="assistant-shortcuts">
          <button :disabled="uploading" @click="canWrite ? uploadInput?.click() : emit('navigate', '病历夹')"><span class="shortcut-icon peach"><FileHeart :size="19" /></span><b>上传报告</b><small>图片 / PDF 归档</small></button>
          <button @click="emit('navigate', '慢病跟踪')"><span class="shortcut-icon violet"><Activity :size="19" /></span><b>指标趋势</b><small>查看历史变化</small></button>
          <button @click="emit('navigate', '生活计划')"><span class="shortcut-icon mint"><CalendarCheck :size="19" /></span><b>健康计划</b><small>今日执行与打卡</small></button>
        </div>
      </div>
      <div v-else class="chat-messages" aria-live="polite" @load.capture="scrollToBottom(false)">
        <p class="conversation-context">正在聊 · {{ memberName }}的健康档案</p>
        <template v-for="message in displayMessages" :key="message.id">
        <div v-if="message.dayLabel" class="chat-date-divider"><span>{{ message.dayLabel }}</span></div>
        <article class="chat-message" :class="message.role" :data-message-id="message.id">
          <div v-if="message.role === 'assistant'" class="message-author"><span class="mini-avatar"><HeartPulse :size="17" /></span>小康</div>
          <div v-if="message.attachments?.length" class="chat-attachments">
            <template v-for="attachment in message.attachments" :key="attachment.url">
              <button v-if="attachment.mime.startsWith('image/')" class="chat-photo" :aria-label="'查看上传图片 ' + attachment.name" @click="openImage(attachment, message.fullTime)"><img :src="attachment.url" :alt="attachment.name" loading="lazy"><span v-if="message.uploading" class="photo-uploading">正在上传…</span></button>
              <a v-else class="chat-document" :href="attachment.url" target="_blank" rel="noopener"><FileText :size="28" /><span><b>{{ attachment.name }}</b><small>{{ message.uploading ? '正在上传…' : 'PDF · 查看原件' }}</small></span></a>
            </template>
          </div>
          <div v-if="message.failure" class="chat-bubble chat-report-failure">
            <MarkdownMessage v-if="message.failure.comparison" :content="message.failure.comparison" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
            <strong>报告解读未完成</strong>
            <p v-if="message.failure.reason">{{ message.failure.reason }}</p>
            <small v-if="message.failure.trace">查询编号 {{ message.failure.trace }}</small>
            <div v-if="messageReportIds(message).length" class="report-failure-action">
              <p>已保留所选报告，可直接重试。</p>
              <button type="button" class="secondary" :disabled="sending || uploading || loading || !canRead" @click="retryReportAnalysis(message)">重试解读</button>
            </div>
            <details v-if="message.failure.details">
              <summary>查看本地报告整理</summary>
              <MarkdownMessage :content="message.failure.details" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
            </details>
          </div>
          <div v-else-if="!message.upload_receipt && (message.incomplete || message.auto_analysis ? !!message.content : !message.attachments?.length || (message.content && (isReportUpload(message) || !message.content.startsWith('上传报告「'))))" class="chat-bubble" :class="{ 'is-structured-reply': message.hasVisual, 'is-daily-qa': message.role === 'assistant' && !message.hasVisual }">
            <template v-if="message.hasVisual && message.report_visual && message.sections">
              <!-- Section 1 (报告总结 + 重点异常指标) or Mode 3 (长期健康分析) -->
              <ReportVisualSummary :visual="message.report_visual" part="top">
                <template v-if="message.sections.lead" #lead>
                  <MarkdownMessage :content="message.sections.lead" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
                </template>
              </ReportVisualSummary>
              <!-- Section 2: 重点指标与关联分析 -->
              <div v-if="message.sections.analysis" class="xk-report-analysis">
                <MarkdownMessage :content="message.sections.analysis" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
              </div>
              <!-- Section 3: 其他检查结果 (Collapsed by default, non-abnormal items only) -->
              <ReportVisualSummary v-if="message.report_visual.mode !== 'longterm'" :visual="message.report_visual" part="groups" />
              <!-- Section 4: 下一步建议 -->
              <div v-if="message.sections.nextSteps" class="xk-next-steps">
                <MarkdownMessage :content="message.sections.nextSteps" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
              </div>
              <FollowupQuestionsCard v-if="message.followup_questions" :card="message.followup_questions" :disabled="sending || uploading || loading || !canRead" @submit="submitFollowup($event, messageReportIds(message))" />
              <div v-if="reportActionPackFor(message)" class="xk-report-to-plan">
                <div v-if="actionPackSaved[message.id]" class="xk-rtp-saved" role="status">
                  <span>✓ 已为「{{ memberName }}」加入 {{ actionPackSaved[message.id]!.plans }} 项每日计划{{ actionPackSaved[message.id]!.followup ? '与 1 项复查提醒' : '' }}</span>
                  <button type="button" class="text-link" @click="emit('navigate', '生活计划')">前往计划页查看 →</button>
                </div>
                <template v-else-if="openActionPackId === message.id">
                  <div class="xk-rtp-panel">
                    <div class="xk-rtp-head">
                      <strong>将本次建议转为「{{ memberName }}」的健康计划</strong>
                      <button type="button" class="text-link" @click="openActionPackId = null">收起</button>
                    </div>
                    <p class="xk-rtp-sub">根据 {{ reportActionPackFor(message)!.systems.join('、') }} 异常定制，勾选后立即生效（不含药物剂量调整）</p>
                    <ul class="xk-rtp-list">
                      <li v-for="habit in reportActionPackFor(message)!.habits" :key="habit.key">
                        <label>
                          <input type="checkbox" :checked="isActionPackItemChecked(message.id, habit.key)" :disabled="!!actionPackBusy[message.id]" @change="toggleActionPackItem(message.id, habit.key)">
                          <span class="xk-rtp-item-body">
                            <b>{{ habit.title }}</b>
                            <small>{{ habit.reasonTag }} · 持续 {{ habit.days }} 天</small>
                          </span>
                        </label>
                      </li>
                      <li v-if="reportActionPackFor(message)!.followup" class="is-followup">
                        <label>
                          <input type="checkbox" :checked="isActionPackItemChecked(message.id, '__followup__')" :disabled="!!actionPackBusy[message.id]" @change="toggleActionPackItem(message.id, '__followup__')">
                          <span class="xk-rtp-item-body">
                            <b>复查提醒：{{ reportActionPackFor(message)!.followup!.title }}</b>
                            <small>{{ reportActionPackFor(message)!.followup!.daysAfter }} 天后 · {{ reportActionPackFor(message)!.followup!.conditions }}</small>
                          </span>
                        </label>
                      </li>
                    </ul>
                    <p v-if="actionPackError[message.id]" class="source-note" role="alert">{{ actionPackError[message.id] }}</p>
                    <div class="xk-rtp-actions">
                      <button type="button" class="primary" :disabled="!!actionPackBusy[message.id] || !actionPackSelectedCount(message.id, reportActionPackFor(message)!)"
                        @click="applyReportActionPack(message, reportActionPackFor(message)!)">
                        {{ actionPackBusy[message.id] ? '正在加入计划…' : `一键加入计划（共 ${actionPackSelectedCount(message.id, reportActionPackFor(message)!)} 项）` }}
                      </button>
                    </div>
                  </div>
                </template>
                <button v-else type="button" class="xk-rtp-trigger" @click="openActionPackId = message.id">
                  <CalendarCheck :size="15" aria-hidden="true" />
                  <span>把这些建议转为「{{ memberName }}」的健康计划与复查提醒</span>
                </button>
              </div>
            </template>
            <template v-else-if="message.role === 'assistant'">
              <!-- Mode 2: Daily Health Q&A (ChatGPT-style natural conversation) + Reliable Plain-Text Fallback -->
              <MarkdownMessage :content="message.content" :citations="citations(message)" @citation="showCitation(message.id, $event)" />
              <FollowupQuestionsCard v-if="message.followup_questions && !message.analysis_stale" :card="message.followup_questions" :disabled="sending || uploading || loading || !canRead" @submit="submitFollowup($event, messageReportIds(message))" />
            </template>
            <template v-else>{{ message.content }}</template>
          </div>
          <div v-if="message.auto_analysis" class="chat-interrupted" role="status">
            <span>{{ message.auto_analysis_note }}</span>
            <button v-if="analysisPending(message)" type="button" class="secondary" :disabled="!!updatingAnalysis" @click="changeAutomaticAnalysis(message, 'stop')">停止解读</button>
            <button v-else-if="message.auto_analysis === 'stopped' || message.auto_analysis === 'failed'" type="button" class="secondary" :disabled="!!updatingAnalysis" @click="changeAutomaticAnalysis(message, 'retry')">重试解读</button>
          </div>
          <details v-if="message.analysis_attempts?.length" class="chat-interrupted">
            <summary>解读过程</summary>
            <ol>
              <li v-for="attempt in message.analysis_attempts" :key="attempt.id">
                <time :datetime="attempt.started_at">{{ new Date(attempt.started_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) }}</time>
                · 开始解读<span v-if="attempt.generating_at"> → 生成结果</span><span v-if="attempt.checking_at"> → 核对依据</span> · {{ attemptResult(attempt) }}
              </li>
            </ol>
          </details>
          <div v-if="message.analysis_stale && messageReportIds(message).length" class="chat-interrupted" role="status">
            <span>这条历史解读的报告依据已更新。</span>
            <button v-for="id in message.changed_report_ids" :key="id" type="button" class="secondary" @click="emit('openReport', id)">核对报告 #{{ id }}</button>
            <button type="button" class="secondary" :disabled="sending || uploading || comparisonBusy || loading || !canRead"
              @click="message.comparison_task ? openComparison(message) : retryReportAnalysis(message, true)">使用最新报告解读</button>
          </div>
          <div v-if="message.investigation_task" class="chat-interrupted">
            <template v-if="message.investigation_task.state === 'waiting_answer' && message.investigation_task.question">
              <label :for="'investigation-answer-' + message.id">{{ message.investigation_task.question }}</label>
              <input :id="'investigation-answer-' + message.id" v-model="investigationDrafts[message.id]" maxlength="800"
                :disabled="!!continuingInvestigation || sending || !canRead" placeholder="补充本次解读所需信息">
              <button type="button" class="secondary" :disabled="!!continuingInvestigation || sending || !canRead || !investigationDrafts[message.id]?.trim()"
                @click="continueInvestigation(message, investigationDrafts[message.id]?.trim())">提交并继续分析</button>
              <button type="button" class="secondary" :disabled="!!continuingInvestigation || sending || !canRead"
                @click="continueInvestigation(message)">按现有资料解读</button>
            </template>
            <button v-else-if="['failed', 'interrupted'].includes(message.investigation_task.state)" type="button" class="secondary"
              :disabled="!!continuingInvestigation || sending || !canRead" @click="continueInvestigation(message)">继续深入解读</button>
            <span v-if="continuingInvestigation === message.id" role="status">正在用当前资料重新分析…</span>
            <details v-if="message.investigation_task.trace.some(attempt => attempt.steps.length)">
              <summary>取证过程</summary>
              <ol>
                <li v-for="(attempt, i) in message.investigation_task.trace" :key="i">
                  {{ attempt.state === 'waiting_answer' ? '等待补充' : attempt.state === 'done' ? '已完成' : '未完成' }}
                  <ul v-if="attempt.steps.length">
                    <li v-for="(step, j) in attempt.steps" :key="j">{{ comparisonToolNames[step.tool] }}{{ step.ok ? (step.count == null ? '' : ' · ' + step.count + ' 条') : ' · 未取得结果' }}</li>
                  </ul>
                </li>
              </ol>
            </details>
          </div>
          <div v-if="message.comparison_task" class="chat-interrupted">
            <button v-if="['waiting_reports', 'failed', 'interrupted'].includes(message.comparison_task.state)"
              type="button" class="secondary" :disabled="comparisonBusy" @click="openComparison(message)">{{ message.comparison_task.skill_name === 'prepare-followup' ? '重试准备' : '选择报告并继续' }}</button>
            <button v-if="message.comparison_task.followup_id" type="button" class="secondary" @click="emit('openFollowups')">查看复查安排</button>
            <template v-if="message.comparison_task.followup_stale">
              <span>这份清单所用的复查安排已更新。</span>
              <button type="button" class="secondary" :disabled="comparisonBusy" @click="openComparison(message)">重新准备</button>
            </template>
            <details v-if="message.comparison_task.trace.length">
              <summary>{{ message.comparison_task.skill_name === 'prepare-followup' ? '复查准备过程' : '报告比较过程' }} · {{ message.comparison_task.skill_version }}</summary>
              <ol>
                <li v-for="(attempt, i) in message.comparison_task.trace" :key="i">
                  {{ attempt.state === 'waiting_reports' ? '等待报告' : attempt.state === 'done' ? '已完成' : '未完成' }}
                  <span v-if="attempt.fallback"> · 本地整理</span>
                  <span v-if="attempt.context?.omitted_turns"> · 已压缩早期工具上下文</span>
                  <ul v-if="attempt.steps.length">
                    <li v-for="(step, j) in attempt.steps" :key="j">{{ comparisonToolNames[step.tool] }}{{ step.ok ? '' : ' · 未执行' }}</li>
                  </ul>
                </li>
              </ol>
            </details>
          </div>
          <button v-if="message.mode === 'report_upload' && message.content && message.attachments?.length && message.attachments.length === message.report_ids?.length && message.attachments.every(attachment => reports.some(report => report.id === attachment.report_id && report.ocr_status === 'done'))"
            type="button" class="secondary chat-upload-question" :disabled="sending || uploading || loading || !canRead" @click="requestReportAnalysis(message.content, messageReportIds(message))">让小康回答</button>
          <div v-if="message.incomplete" class="chat-interrupted">
            <span>{{ message.incomplete }}</span>
            <button v-if="interruptedSend?.replyId === message.id" class="secondary" type="button"
              :disabled="sending || uploading || loading || !canRead" @click="retryInterruptedSend">重试</button>
          </div>
          <ReportAnalysisDetails v-if="message.report_details && !message.analysis_stale" :details="message.report_details" @citation="showCitation(message.id, $event)" />
          <div v-if="batchSubjectCandidates(message).length" class="chat-interrupted batch-subject-card" role="note" aria-label="核对并批量确认同批报告受检者">
            <span>为避免混淆不同家庭成员，多张截图需先明确确认受检者归属（可取消勾选以单独排除不属于「{{ memberName }}」的报告）：</span>
            <ul class="batch-subject-list">
              <li v-for="rep in batchSubjectCandidates(message)" :key="'batch-' + rep.id" class="batch-subject-item" :class="{ 'is-conflict': rep.subject_status === 'conflict', 'is-excluded': !isBatchReportSelected(message.id, rep) }">
                <label class="batch-subject-check">
                  <input type="checkbox" :checked="isBatchReportSelected(message.id, rep)" :disabled="rep.subject_status === 'conflict' || batchConfirmBusy"
                    @change="toggleBatchReport(message.id, rep)">
                  <span class="batch-subject-name">报告 #{{ rep.id }} · {{ reportLabel(rep) }}</span>
                </label>
                <span v-if="rep.subject_status === 'conflict'" class="batch-subject-badge is-conflict">受检者冲突 · 已自动排除</span>
                <span v-else-if="!isBatchReportSelected(message.id, rep)" class="batch-subject-badge is-muted">已排除</span>
                <span v-else-if="isReportSubjectConfirmed(rep)" class="batch-subject-badge is-ok">已核对</span>
                <span v-else class="batch-subject-badge">待确认</span>
                <button type="button" class="text-link batch-subject-inspect" :disabled="batchConfirmBusy" @click="openInlineReview(rep)">核对</button>
              </li>
            </ul>
            <p v-if="batchConfirmError" class="source-note" role="alert">{{ batchConfirmError }}</p>
            <div class="batch-subject-actions">
              <button type="button" class="primary" :disabled="batchConfirmBusy || !selectedBatchReports(message).length || sending || uploading || loading || !canRead"
                @click="confirmBatchSubjectsAndAnalyze(message)">
                {{ batchConfirmBusy ? '正在确认并解读…' : `确认已选的 ${selectedBatchReports(message).length} 张同属「${memberName}」并立即解读` }}
              </button>
              <button type="button" class="secondary" :disabled="batchConfirmBusy || sending || uploading"
                @click="openInlineReview(batchSubjectCandidates(message)[0]!)">逐份核对指标</button>
            </div>
          </div>
          <details v-if="hasMessageEvidence(message)" class="chat-evidence-drawer">
            <summary>
              <BookOpen :size="14" />
              <span>参考依据</span>
              <span v-for="badge in evidenceBadges(message)" :key="badge" class="evidence-summary-badge">{{ badge }}</span>
              <ChevronDown :size="15" class="evidence-chevron" />
            </summary>
            <div class="chat-evidence-body">
              <div v-if="extraSourceReportIds(message).length || message.measurement_sources?.length" class="evidence-section">
                <h4 class="evidence-section-title">报告与历史指标</h4>
                <template v-for="sourceReportId in extraSourceReportIds(message)" :key="sourceReportId">
                  <details :id="reportCitationTarget(message, sourceReportId)" class="evidence-subdetails" tabindex="-1" @toggle="loadReportSource($event, sourceReportId)">
                    <summary>报告明细 · {{ reportLabel(reports.find(report => report.id === sourceReportId)!) }}</summary>
                    <p v-if="sourceLoading[sourceReportId]" class="source-note">正在加载报告明细…</p>
                    <p v-if="sourceErrors[sourceReportId]" class="source-note" role="status">{{ sourceErrors[sourceReportId] }}</p>
                    <template v-for="report in reports.filter(report => report.id === sourceReportId).map(report => sourceReports[report.id] || report)" :key="report.id">
                      <a class="text-link" :href="`/api/v1/members/${memberId}/reports/${report.id}/file`" target="_blank" rel="noopener noreferrer">查看报告原件 ↗</a>
                      <template v-if="report.indicators?.length">
                        <ul v-if="report.indicators.some(item => isAbnormalFlag(item.flag))" class="source-indicators">
                          <li v-for="(item, index) in report.indicators.filter(item => isAbnormalFlag(item.flag))" :key="'abn-' + index">
                            <strong>{{ item.name }}</strong>
                            <span>{{ item.value }} {{ item.unit }} · {{ item.flag }}</span>
                            <small>报告参考范围 {{ item.reference || '未识别' }}</small>
                          </li>
                        </ul>
                        <details v-if="report.indicators.some(item => !isAbnormalFlag(item.flag))" class="normal-readings">
                          <summary>参考范围内指标（{{ report.indicators.filter(item => !isAbnormalFlag(item.flag)).length }} 项）</summary>
                          <ul class="source-indicators">
                            <li v-for="(item, index) in report.indicators.filter(item => !isAbnormalFlag(item.flag))" :key="'norm-' + index">
                              <strong>{{ item.name }}</strong>
                              <span>{{ item.value }} {{ item.unit }} · {{ item.flag }}</span>
                              <small>报告参考范围 {{ item.reference || '未识别' }}</small>
                            </li>
                          </ul>
                        </details>
                      </template>
                      <p v-else class="source-note">指标明细请查看报告原件。</p>
                    </template>
                  </details>
                </template>
                <details v-if="message.measurement_sources?.length" class="evidence-subdetails">
                  <summary>可核对的历史读数（{{ message.measurement_sources.length }} 条）</summary>
                  <ul class="source-indicators">
                    <li v-for="source in message.measurement_sources" :key="source.record_id">
                      {{ source.date }} · {{ source.name }} {{ source.value }} {{ source.unit }} · {{ source.condition }} · {{ source.evidence_type }}
                      <button v-if="source.report_id" type="button" class="text-link" @click="emit('openReport', source.report_id)">查看报告</button>
                    </li>
                  </ul>
                </details>
              </div>

              <div v-if="message.fact_sources?.length" class="evidence-section">
                <h4 class="evidence-section-title">引用的健康档案（{{ message.fact_sources.length }}）</h4>
                <ul class="source-indicators">
                  <li v-for="source in message.fact_sources" :id="citationTarget(message.id, source.id)" :key="source.id" tabindex="-1">
                    <strong>{{ source.subject }} · {{ source.name }}</strong>
                    <span>{{ factSourceLabels[source.source_kind] || '档案填报' }}<template v-if="source.occurred_on"> · 事件时间 {{ source.occurred_on }}</template><template v-if="source.recorded_at"> · 登记 {{ source.recorded_at.slice(0, 10) }}</template><template v-if="source.clinical_review !== 'verified'"> · 未经临床核验</template></span>
                    <div class="source-fact-links">
                      <button v-if="source.id.startsWith('FACT-')" type="button" class="text-link"
                        @click="emit('openFact', Number(source.id.slice(5)))">查看档案记录</button>
                      <button v-if="source.conversation_id && source.message_id" type="button" class="text-link"
                        @click="jumpToConversationMessage(source.conversation_id, source.message_id)">打开原对话</button>
                    </div>
                  </li>
                </ul>
              </div>

              <div v-if="message.knowledge_sources?.length || message.knowledge_notice" class="evidence-section">
                <h4 class="evidence-section-title">{{ message.knowledge_sources?.length ? `医学文献（${message.knowledge_sources.length}）` : '证据说明' }}</h4>
                <ol v-if="message.knowledge_sources?.length" class="source-indicators knowledge-references">
                  <li v-for="(source, index) in message.knowledge_sources" :id="citationTarget(message.id, source.id)" :key="source.id" tabindex="-1">
                    <div class="knowledge-reference-title">
                      <span>文献 {{ index + 1 }}</span>
                      <a :href="source.source_url || source.url" target="_blank" rel="noopener noreferrer">{{ source.document || source.title }}</a>
                    </div>
                    <small>{{ [publicationYear(source), source.publisher].filter(Boolean).join(' · ') }}</small>
                    <small>{{ source.chapter_path || source.section }}</small>
                    <small v-if="source.printed_page || source.physical_page || source.page">
                      {{ [source.printed_page && `印刷第 ${source.printed_page} 页`, source.physical_page && `PDF 第 ${source.physical_page} 页`, !source.physical_page && !source.printed_page && source.page && `第 ${source.page} 页`].filter(Boolean).join(' · ') }}
                    </small>
                    <small v-if="source.excerpt || source.summary" class="knowledge-quote-label">{{ source.excerpt_kind === 'summary' ? '知识摘要' : source.excerpt_kind === 'original' ? '原文片段' : '引用片段' }}</small>
                    <blockquote v-if="source.excerpt || source.summary" class="source-quote">{{ source.excerpt || source.summary }}</blockquote>
                    <template v-if="source.local_pdf_url">
                      <a class="source-pdf-link" :href="source.local_pdf_url" target="_blank" rel="noopener">打开 PDF 对应页</a>
                      <button type="button" class="text-link source-pdf-link" :aria-expanded="knowledgePagePreview === citationTarget(message.id, source.id)" @click="previewKnowledgePage(message.id, source.id)">{{ knowledgePagePreview === citationTarget(message.id, source.id) ? '收起页图' : '预览原文页图' }}</button>
                      <img v-if="knowledgePagePreview === citationTarget(message.id, source.id)" class="source-pdf-preview" :src="knowledgePreviewUrl(source)" :alt="'PDF 物理页 ' + source.physical_page">
                    </template>
                  </li>
                </ol>
                <small v-if="message.knowledge_notice" class="knowledge-mode-note">{{ message.knowledge_notice }}</small>
              </div>
            </div>
          </details>
          <div v-if="message.mode === 'report_selection' && !(reportPicker && reportTask?.messageId === message.id)" class="report-task-actions">
            <button class="secondary" :disabled="sending || uploading || loading || !canRead" @click="openReportPicker(message)">选择已有报告</button>
            <button v-if="canWrite" class="secondary" :disabled="sending || uploading || loading || !canRead" @click="uploadForReportTask(message)">上传报告</button>
          </div>
          <button v-if="message.role === 'assistant' && message.mode === 'archive' && !message.failure && messageReportIds(message).some(id => reports.some(report => report.id === id && report.ocr_status === 'done'))"
            type="button" class="secondary" :disabled="sending || uploading || loading || !canRead" @click="retryReportAnalysis(message)">{{ modelDestination ? '让小康解读' : '整理报告' }}</button>
          <button v-if="message.role === 'assistant' && message.mode === 'archive' && messageReportIds(message).length === 1 && reports.some(report => report.id === messageReportIds(message)[0])"
            class="text-link" type="button" :disabled="sending || uploading || loading" @click="emit('openReport', messageReportIds(message)[0]!)">打开报告</button>
          <form v-if="reportPicker && reportTask?.messageId === message.id" class="chat-report-picker" :aria-label="pickingForReview ? '选择待核对报告' : '选择分析报告'" @submit.prevent="submitReportChoice">
            <header><strong>{{ pickingForReview ? '选择待核对的报告' : `选择要分析的${selectionTarget ? ` ${selectionTarget} 份` : ''}报告` }}</strong><button type="button" class="icon-btn" aria-label="收起报告选择" @click="closeReportPicker"><X :size="18" /></button></header>
            <p class="report-picker-member">当前健康档案：<b>{{ memberName }}</b><button type="button" class="text-link" :disabled="sending || uploading" @click="emit('members')">切换成员</button></p>
            <p v-if="!pickingForReview" class="report-picker-hint">同次检查一起解读，不同日期比较变化。</p>
            <p v-if="reportTask.count && reportTask.count > 6" class="report-picker-hint">每次最多分析 6 份，请分批选择。</p>
            <fieldset v-if="pickerReports.length || unavailableChoices.length" class="report-choice-list"><legend class="sr-only">{{ memberName }}的报告</legend>
              <label v-for="id in unavailableChoices" :key="`missing-${id}`" class="report-choice selected"><input v-model="reportChoices" type="checkbox" :value="id"><span><b>报告 #{{ id }} 暂不可用</b><small>可取消选择后重新添加报告</small></span></label>
              <label v-for="report in pickerReports" :key="report.id" class="report-choice" :class="{ selected: reportChoices.includes(report.id) }">
                <input v-model="reportChoices" type="checkbox" :value="report.id" :disabled="sending || uploading || (!reportChoices.includes(report.id) && (report.ocr_status !== 'done' || reportChoices.length >= (selectionTarget || 6)))">
                <span><b>{{ report.test_name ? reportTitle(report) : report.name }}</b><small>{{ report.report_date || '日期待确认' }} · {{ memberName }}<span v-if="report.ocr_status !== 'done'"> · {{ report.ocr_status === 'failed' ? '识别失败' : '正在识别' }}</span></small></span>
              </label>
            </fieldset>
            <p v-else class="report-picker-hint">{{ memberName }}的档案还没有报告{{ canWrite ? '，可以直接上传。' : '，请联系有维护权限的家人上传。' }}</p>
            <p class="report-selection-count" role="status">已选 {{ reportChoices.length }}{{ selectionTarget ? ` / ${selectionTarget}` : '' }} 份<span v-if="selectionWaiting"> · 正在识别</span><span v-else-if="selectionFailed"> · 识别失败，请取消该份或前往病历夹重试</span><span v-else-if="selectionTarget && reportChoices.length < selectionTarget"> · 请再选择 {{ selectionTarget - reportChoices.length }} 份</span></p>
            <div class="actions">
              <button v-if="canWrite" type="button" class="secondary" :disabled="uploading || sending || reportChoices.length >= (selectionTarget || 6)" @click="uploadForReportTask()"><Plus :size="16" />上传报告</button>
              <button v-if="selectionFailed" type="button" class="secondary" @click="emit('navigate', '病历夹')">查看识别进度</button>
              <button type="submit" class="primary" :disabled="!canAnalyzeSelection || sending || uploading || loading || !canRead">{{ selectionWaiting ? '等待识别完成' : pickingForReview ? '核对所选报告' : (selectionTarget || reportChoices.length ? `分析这 ${selectionTarget || reportChoices.length} 份报告` : '分析所选报告') }}</button>
              <button v-if="modelDestination && agentFeatures['compare-reports'] && selectionTarget === 2 && !pickingForReview" type="button" class="secondary"
                :disabled="comparisonBusy || sending || uploading || loading || !canRead"
                @click="openComparison(undefined, reportTask?.question, reportChoices)">启动报告比较任务</button>
            </div>
          </form>
          <div v-if="message.role === 'user' && !isReportUpload(message) && (message.report_ids?.length || 0) > 1" class="message-selected-reports"><span v-for="report in reports.filter(report => message.report_ids?.includes(report.id))" :key="report.id"><FileText :size="14" />{{ reportLabel(report) }}</span></div>
          <div v-if="message.role === 'assistant' && message.upload_receipt && messageReportIds(message).length" class="chat-report-card-list">
            <section v-for="report in reports.filter(report => messageReportIds(message).includes(report.id))" :key="report.id" class="chat-report-card" :aria-label="'报告状态 · ' + reportLabel(report)">
              <header class="chat-report-card-head">
                <strong>{{ report.test_name ? reportTitle(report) : report.name }}</strong>
                <span class="chat-report-badge" :class="reportCardState(report).tone">{{ reportCardState(report).label }}</span>
              </header>
              <p v-if="['queued', 'processing', 'analyzing'].includes(report.ocr_status) || ['queued', 'processing'].includes(report.vision_ocr_status || '')" role="status">
                正在识别报告原件，识别完成后将自动刷新指标与操作入口…
              </p>
              <template v-else-if="report.ocr_status === 'done'">
                <p>
                  <template v-if="report.report_date">报告日期 {{ report.report_date }} · </template>
                  已识别 {{ report.indicator_count ?? report.indicators?.length ?? 0 }} 项指标
                  <template v-if="report.abnormal_indicators?.length">，其中 <strong>{{ report.abnormal_indicators.length }} 项超出参考范围</strong></template>
                </p>
                <ul v-if="report.abnormal_indicators?.length" class="chat-abnormal-list" aria-label="异常指标预览">
                  <li v-for="(item, idx) in report.abnormal_indicators" :key="idx">
                    {{ item.name }} {{ item.value }} {{ item.unit }}（{{ item.flag }}）
                  </li>
                </ul>
                <p v-if="report.status !== '已确认入档'">未经核对的识别候选不会写入可信健康档案。</p>
              </template>
              <template v-else>
                <p v-if="report.vision_ocr_status === 'failed' && (report.vision_ocr_error || report.ocr_error)" class="error" role="status">{{ report.vision_ocr_error || report.ocr_error }}</p>
                <p>原件已安全保存，未写入可信健康档案。可直接发起云端识别或对照原件人工核对。</p>
              </template>
              <div class="chat-report-card-actions">
                <template v-if="!['queued', 'processing', 'analyzing'].includes(report.ocr_status) && !['queued', 'processing'].includes(report.vision_ocr_status || '')">
                  <button v-if="report.ocr_status === 'done' && report.status !== '已确认入档' && canWrite" type="button" class="primary" :disabled="sending || uploading" @click="openInlineReview(report)">核对指标并入档</button>
                  <button v-if="report.ocr_status === 'done'" type="button" :class="report.status === '已确认入档' && !analyzedReportIds.has(report.id) ? 'primary' : 'secondary'" :disabled="sending || uploading || loading || !canRead"
                    @click="requestReportAnalysis('请解读这份报告的主要发现，并结合异常指标给出后续建议。', [report.id], true)">{{ analyzedReportIds.has(report.id) ? '重新医学分析' : '开始医学分析' }}</button>
                  <button v-if="report.status === '已确认入档'" type="button" class="secondary" :disabled="sending || uploading" @click="openInlineReview(report)">查看已核对指标</button>
                  <button v-if="report.ocr_status === 'failed' && canWrite && visionOcrOptions.length" type="button" class="primary" :disabled="sending || uploading || chatVisionBusy" @click="openChatVisionOcr(report)">
                    {{ report.vision_ocr_status === 'failed' ? '重试云端识别' : '云端识别原件' }}
                  </button>
                  <button v-if="report.ocr_status === 'failed' && canWrite" type="button" class="secondary" :disabled="sending || uploading" @click="openInlineReview(report)">对照原件人工核对</button>
                  <button v-if="report.ocr_status === 'done' && canWrite && visionOcrOptions.length" type="button" class="text-link" :disabled="sending || uploading || chatVisionBusy" @click="openChatVisionOcr(report)">重新识别</button>
                </template>
                <a class="text-link" :href="`/api/v1/members/${memberId}/reports/${report.id}/file`" target="_blank" rel="noopener noreferrer">查看原件</a>
              </div>
            </section>
          </div>
          <div v-if="message.role === 'assistant' && !message.upload_receipt && (message.auto_analysis === 'blocked' || ['report_review', 'report_pending'].includes(message.mode || '')) && messageReportIds(message).length" class="report-task-actions">
            <button v-for="report in reports.filter(report => messageReportIds(message).includes(report.id))" :key="report.id" type="button" class="secondary" @click="emit('openReport', report.id)">
              <FileText :size="15" />{{ report.ocr_status === 'failed' && message.auto_analysis === 'blocked' ? (canWrite ? '查看原因并重试' : '查看识别状态') : message.mode === 'report_pending' && report.ocr_status !== 'done' && report.ocr_status !== 'failed' ? '查看识别进度' : message.mode !== 'report_review' ? '打开报告' : canWrite ? '核对报告' : '查看报告原件' }}{{ messageReportIds(message).length > 1 ? ` · ${reportLabel(report)}` : '' }}
            </button>
          </div>
          <div v-if="message.memory_proposal" class="chat-memory-proposal">
            <h3>手动保存到{{ memberName }}的健康记忆</h3>
            <template v-if="message.memory_proposal.saved">
              <p>{{ message.memory_proposal.state === 'deleted' ? '这条记忆已移入回收站，可在健康记忆页面恢复。' : '已手动保存，可在健康记忆查看或编辑。' }}</p>
              <button class="text-link" @click="emit('navigate', '健康记忆')">管理健康记忆</button>
            </template>
            <template v-else-if="!message.memory_proposal.too_long && canWrite">
              <label>核对内容
                <textarea :value="memoryDrafts[message.id] ?? message.memory_proposal.content" maxlength="500" rows="3"
                  @input="memoryDrafts[message.id] = ($event.target as HTMLTextAreaElement).value"></textarea>
              </label>
              <label>分类
                <select :value="memoryCategory(message)" @change="memoryCategories[message.id] = ($event.target as HTMLSelectElement).value">
                  <option value="other">其他健康信息</option>
                  <option value="allergy">过敏与不耐受</option>
                  <option value="medication">用药情况</option>
                  <option value="history">既往情况</option>
                  <option value="family_history">家族病史</option>
                  <option value="preference">生活偏好</option>
                </select>
              </label>
              <small>{{ aiPrivacy?.mode === 'standing' && aiPrivacy.categories.long_term_memory?.active ? '当前已开启长期记忆授权，保存后可参与 AI 个体化回答。' : '请核对成员与内容。这条记忆默认仅在本地使用。' }}</small>
              <button class="secondary" :disabled="memorySaving || !(memoryDrafts[message.id] ?? message.memory_proposal.content).trim()" @click="saveMemory(message)">
                <Check :size="15" />{{ memorySaving ? '保存中…' : '确认保存这条记忆' }}
              </button>
              <button class="text-link" @click="emit('navigate', '健康记忆')">前往 Gemini 提取</button>
            </template>
            <p v-else>{{ message.memory_proposal.too_long ? '信息过长，请缩短后重新发送。' : '需要健康记录维护权限才能保存。' }}</p>
          </div>
          <div v-if="message.suggest_memory_save && canExtractMessage(message) && !message.memory_proposal && inlineExtractionMessageId !== message.id && !dismissedMemoryHints[message.id]"
            class="chat-memory-hint" role="note" aria-label="长期健康记忆提示">
            <span>这条健康陈述可记入<strong>{{ memberName }}</strong>的档案，核对后才会生效。</span>
            <div class="chat-memory-hint-actions">
              <button type="button" class="secondary" :disabled="sending" @click="openInlineExtraction(message.id)">核对并保存</button>
              <button type="button" class="text-link" @click="dismissedMemoryHints[message.id] = true">忽略</button>
            </div>
          </div>
          <div v-if="isSavedUserText(message) && message.mode !== 'out_of_scope' && (hasFactExtractionIntent(message) || hasPlanIntent(message) || message.mode === 'health_correction')" class="chat-fact-actions">
            <button v-if="hasFactExtractionIntent(message)" type="button" class="chat-inline-action chat-extract-fact"
              :disabled="sending" @click="openInlineExtraction(message.id)">提取健康事实</button>
            <button v-if="hasPlanIntent(message)" type="button" class="chat-inline-action"
              :disabled="sending" @click="openInlinePlanDraft(message.id, message.content, !!message.local_only, message.id)">用这条需求制定计划</button>
            <button v-if="message.mode === 'health_correction'" type="button" class="chat-inline-action"
              :disabled="sending" @click="emit('navigate', '健康档案')">查看并更正已有记录</button>
          </div>
          <div v-if="inlineExtractionMessageId === message.id && canExtractMessage(message)" class="chat-inline-extraction">
            <div class="chat-inline-extraction-bar">
              <strong>对话内记忆提取与核对 · {{ memberName }}</strong>
              <div class="chat-inline-extraction-links">
                <button v-if="canRead" type="button" class="text-link" @click="emit('openFact')">查看或手动维护健康档案</button>
                <button type="button" class="text-link" @click="emit('openMemoryExtraction', message.id)">在健康记忆页打开</button>
                <button type="button" class="text-link" @click="closeInlineExtraction">收起</button>
              </div>
            </div>
            <MemoryExtraction :key="'inline-extract-' + message.id" :member-id="memberId" :initial-message-id="message.id"
              :request="request" @extracted="onInlineExtracted" />
            <HealthFacts v-if="canRead" :key="'inline-facts-' + message.id" :refresh-key="inlineCandidatesRevision"
              :source-message-id="message.id" :member-id="memberId" :member-name="memberName" :can-write="canWrite"
              :reports="reports" :request="request" candidates-only
              @open-fact="emit('openFact', $event)"
              @open-chat="jumpToConversationMessage" />
          </div>
          <ChatPlanDraft v-if="canWrite && canSupervise && planDraftContextFor(message)"
            :key="'inline-plan-' + message.id + '-' + (planDraftContextFor(message)!.initialDraft?.id || 0)"
            :member-id="memberId"
            :member-name="memberName"
            :prompt-text="planDraftContextFor(message)!.text"
            :source-message-id="planDraftContextFor(message)!.sourceMessageId"
            :local-only="planDraftContextFor(message)!.localOnly"
            :model-destination="modelDestination"
            :reply-mode="replyMode"
            :initial-draft="planDraftContextFor(message)!.initialDraft"
            :superseded="isSupersededPlanDraft(message)"
            :request="request"
            @open-wizard="emit('startPlan', planDraftContextFor(message)!.text, planDraftContextFor(message)!.localOnly, planDraftContextFor(message)!.sourceMessageId || 0)"
            @open-plans="emit('navigate', '生活计划')"
            @confirmed="emit('planCreated'); void loadHistory()"
            @dismiss="dismissInlinePlanDraft(message.id)" />
          <ChatPlanChange v-if="canWrite && canSupervise && message.plan_change_draft"
            :key="'inline-plan-change-' + message.id + '-' + message.plan_change_draft.base_revision"
            :member-id="memberId"
            :member-name="memberName"
            :change-draft="message.plan_change_draft"
            :superseded="isSupersededPlanChange(message)"
            :request="request"
            @applied="emit('planCreated'); void loadHistory()"
            @open-plans="emit('navigate', '生活计划')" />
          <div class="chat-message-meta">
            <small v-if="message.role === 'assistant' && message.mode && !isReportUpload(message) && !message.auto_analysis && !['report_selection', 'report_pending'].includes(message.mode)" class="answer-mode">{{ answerModeLabel(message) }}</small>
            <button v-if="message.role === 'assistant' && message.outbound_manifest" type="button" class="message-manifest-chip" @click="openPrivacyInspector(message)">
              <ShieldCheck :size="12" />外发明细
            </button>
            <time v-if="message.clock" :datetime="message.created_at || undefined" :title="message.fullTime">{{ message.clock }}</time>
            <button v-if="message.role === 'assistant' && message.content.trim()" type="button" class="message-copy-button" :aria-label="copyState?.messageId === message.id && copyState.status === 'copied' ? '已复制小康回复' : '复制小康回复'" :title="copyState?.messageId === message.id && copyState.status === 'copied' ? '已复制' : '复制'" @click="copyAssistantMessage(message)"><Check v-if="copyState?.messageId === message.id && copyState.status === 'copied'" :size="14" /><Copy v-else :size="14" />{{ copyState?.messageId === message.id ? (copyState.status === 'copied' ? '已复制' : '复制失败') : '复制' }}</button>
            <div v-if="(isSavedUserText(message) && message.mode !== 'out_of_scope' && (canManage || canSupervise)) || (message.role === 'assistant' && !isReportUpload(message) && (unverifiedAnalyzedReports(message).length > 0 || (message.mode === 'archive' && messageReportIds(message).length === 1 && reports.some(report => report.id === messageReportIds(message)[0])) || (!message.comparison_task && message.report_sources?.length && message.content.trim() && modelDestination && agentFeatures['compare-reports'] && canRead)))" class="chat-more-wrap">
              <button type="button" class="chat-more-trigger" aria-label="更多操作" :aria-expanded="openMoreMenuId === message.id" @click.stop="toggleMoreMenu(message.id)"><MoreHorizontal :size="16" /></button>
              <div v-if="openMoreMenuId === message.id" class="chat-more-menu" role="menu">
                <template v-if="message.role === 'user'">
                  <button v-if="canExtractMessage(message)" type="button" role="menuitem" :disabled="sending" @click="openMoreMenuId = null; openInlineExtraction(message.id)">提取健康事实</button>
                  <button v-else-if="message.local_only || memberRelation !== '本人'" type="button" role="menuitem" :disabled="sending" @click="openMoreMenuId = null; emit('navigate', '健康档案')">前往档案手动登记</button>
                  <button v-if="canSupervise && !message.memory_proposal" type="button" role="menuitem" :disabled="sending" @click="openMoreMenuId = null; openInlinePlanDraft(message.id, message.content, !!message.local_only, message.id)">用这条需求制定计划</button>
                  <button v-if="canRead" type="button" role="menuitem" @click="openMoreMenuId = null; emit('navigate', '健康档案')">查看健康档案</button>
                </template>
                <template v-else>
                  <button v-for="report in unverifiedAnalyzedReports(message)" :key="'more-verify-' + report.id" type="button" role="menuitem" :disabled="sending || uploading" @click="openMoreMenuId = null; openInlineReview(report)">核对指标并入档{{ unverifiedAnalyzedReports(message).length > 1 ? ` · ${reportLabel(report)}` : '' }}</button>
                  <button v-if="message.mode === 'archive' && messageReportIds(message).length === 1 && reports.some(report => report.id === messageReportIds(message)[0])" type="button" role="menuitem" :disabled="sending || uploading || loading" @click="openMoreMenuId = null; emit('openReport', messageReportIds(message)[0]!)">打开报告原件</button>
                  <button v-if="!message.comparison_task && message.report_sources?.length && message.content.trim() && modelDestination && agentFeatures['compare-reports'] && canRead" type="button" role="menuitem" :disabled="comparisonBusy || sending || uploading" @click="openMoreMenuId = null; openComparison(undefined, '比较报告中的指标变化', message.report_sources.map(source => source.report_id))">选报告比较变化</button>
                </template>
              </div>
            </div>
          </div>
        </article>
        </template>
        <article v-if="sending && draftReply" class="chat-message assistant" aria-live="off">
          <div class="message-author"><span class="mini-avatar"><HeartPulse :size="17" /></span>小康</div>
          <div class="chat-bubble chat-live-reply"><MarkdownMessage :content="draftReply" /></div>
          <small v-if="reportStage && !revealingSavedReply" class="chat-stream-progress" role="status">
            {{ reportStage === 'checking_report' ? '正在核对后续段落' : '正在生成后续解读' }}
          </small>
        </article>
        <div v-else-if="sending" class="thinking" role="status"><span></span><span></span><span></span>{{ reportStage === 'checking_report' ? '小康正在核对报告依据' : sendingReport ? '小康正在解读报告' : sendingWithAI ? '小康正在思考' : '小康正在整理记录' }}</div>
      </div>
      <p v-if="!canRead && !loading" class="chat-access-note">当前账号可查看获授权的生活计划。开启档案问答需要成员资料查看权限。</p>
    </div>
    <div class="composer-area" :class="{ 'is-dragging': isDraggingFiles }" @dragover.prevent="isDraggingFiles = true" @dragleave.self="isDraggingFiles = false" @drop.prevent="onComposerDrop">
      <div class="composer-inner">
      <input ref="uploadInput" type="file" accept=".jpg,.jpeg,.png,.pdf" multiple hidden aria-label="小康报告文件上传" @change="chooseAttachments">
      <p v-if="uploading" class="folder-progress" role="status">正在上传报告，请稍候…</p>
      <div v-if="uploadedIds.length" class="chat-folder-receipt-wrap">
        <button type="button" class="chat-folder-receipt" @click="uploadedIds.length === 1 ? emit('openReport', uploadedIds[0]!) : emit('navigate', '病历夹')">
          <FileHeart :size="17" aria-hidden="true" />
          <span>{{ uploadSummary || (uploadedIds.length + ' 份报告已放入病历夹') }}<small>查看报告原件与识别状态</small></span>
          <ChevronRight :size="15" aria-hidden="true" />
        </button>
        <button type="button" class="icon-btn chat-folder-receipt-dismiss" aria-label="关闭报告提示" @click="uploadedIds = []; uploadSummary = ''">
          <X :size="14" />
        </button>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div v-if="showTools" class="composer-tools">
        <button v-if="canWrite" :disabled="uploading" @click="uploadInput?.click()"><FileHeart :size="17" />上传报告</button>
        <button v-if="replyMode === 'ai' && modelDestination && agentFeatures['compare-reports'] && canRead" :disabled="comparisonBusy || sending || loading" @click="showTools = false; openComparison()"><FileText :size="17" />比较两份报告</button>
        <button v-if="replyMode === 'ai' && modelDestination && agentFeatures['prepare-followup'] && canRead" :disabled="comparisonBusy || sending || loading" @click="showTools = false; openComparison(undefined, '', [], 'prepare-followup')"><CalendarCheck :size="17" />准备复查</button>
        <button @click="emit('navigate', '病历夹'); showTools = false"><FileHeart :size="17" />病历夹</button>
        <button v-if="canWrite" @click="emit('record'); showTools = false"><Activity :size="17" />记指标</button>
        <button @click="emit('navigate', '健康记忆'); showTools = false"><MessageCircle :size="17" />健康记忆</button>
        <button class="icon-btn" aria-label="收起工具" @click="showTools = false"><X :size="16" /></button>
      </div>
      <ul v-if="pendingFiles.length" class="chat-upload-drafts" aria-label="待发送附件">
        <li v-for="({ file, url }, index) in pendingFiles" :key="url">
          <img v-if="file.type.startsWith('image/')" :src="url" alt=""><FileText v-else :size="20" />
          <div class="draft-file-meta">
            <span :title="file.name">{{ file.name }}</span>
            <small>{{ file.type === 'application/pdf' || /\.pdf$/i.test(file.name) ? 'PDF' : '图片' }} · {{ formatFileSize(file.size) }}</small>
          </div>
          <button type="button" :aria-label="'移除 ' + file.name" :disabled="uploading" @click="removePendingFile(index)"><X :size="15" /></button>
        </li>
      </ul>
      <form class="chat-composer" @submit.prevent="submitComposer">
        <button v-if="canWrite" type="button" class="chat-attach-button" aria-label="添加照片或报告" title="上传图片或 PDF 报告" :disabled="sending || uploading || loading || !canRead" @click="uploadInput?.click()"><ImagePlus :size="20" /></button>
        <MessageCircle v-else :size="20" class="composer-symbol" />
        <textarea ref="composerTextarea" v-model="input" rows="1" aria-label="向小康提问" :placeholder="pendingFiles.length ? '补充你想问的问题（选填）…' : '问问小康，或上传体检报告…'" :maxlength="pendingFiles.length ? 2000 : 16000" :disabled="sending || uploading || loading || !canRead" autocomplete="off" @input="resizeComposer" @keydown="composerKey" @paste="onComposerPaste"></textarea>
        <button v-if="sending" class="stop-reply" type="button" @click="stopReply">
          <Square v-if="!revealingSavedReply" :size="13" aria-hidden="true" />{{ revealingSavedReply ? '显示全文' : '停止生成' }}
        </button>
        <button v-else-if="input.trim() || pendingFiles.length" class="send-message" type="submit" aria-label="发送消息" :aria-describedby="pendingFiles.length ? 'chat-attachment-upload-note' : undefined" :disabled="uploading || initialModelStatusLoading || preparingAnalysis || loading || memorySaving || historyLoading || !canRead"><ArrowUp :size="20" /></button>
        <button v-else class="composer-plus" type="button" aria-label="打开快捷操作" :aria-expanded="showTools" @click="showTools = !showTools"><Plus :size="22" /></button>
      </form>
      <div v-if="pendingFiles.length" class="chat-upload-options">
        <p id="chat-attachment-upload-note" class="assistant-mode">{{ pendingUploadHint }}</p>
      </div>
      <div v-else-if="modelDestination && (replyMode === 'local' || aiPrivacy?.mode === 'local_only')" class="chat-local-only-strip" role="status">
        <Lock :size="12" aria-hidden="true" />
        <span>当前为仅本地档案模式</span>
        <button type="button" class="text-link" :disabled="sending || preparingAnalysis" @click="chooseReplyMode('ai')">切回 AI</button>
      </div>
      <p v-else-if="!modelDestination" class="assistant-mode">{{ modelStatus }}</p>
      <p v-if="comparisonBusy" class="assistant-mode" role="status">正在整理所选资料…</p>
      </div>
    </div>
    <dialog ref="comparisonDialog" class="modal" :aria-label="comparisonDraft?.skill === 'prepare-followup' ? '复查准备任务' : '报告比较任务'" @cancel.prevent="closeComparison">
      <form v-if="comparisonDraft" @submit.prevent="submitComparison">
        <h2>{{ comparisonDraft.skill === 'prepare-followup' ? '准备复查' : comparisonDraft.messageId ? '继续比较报告' : '比较两份报告' }}</h2>
        <p style="overflow-wrap:anywhere">接收服务：{{ comparisonDraft.destination }}</p>
        <label v-if="!comparisonDraft.messageId">要整理的问题
          <input v-model="comparisonDraft.question" maxlength="1000" required>
        </label>
        <template v-if="comparisonDraft.skill === 'prepare-followup'">
          <p>本次使用所选报告和已选复查日期。资料不足时，准备清单会标出缺项。</p>
          <label>关联已登记复查
            <select v-model="comparisonDraft.followupId" :disabled="!!comparisonDraft.messageId">
              <option :value="null">暂不关联</option>
              <option v-for="row in followupOptions" :key="row.id" :value="row.id">{{ row.title }} · {{ row.due_date }}</option>
            </select>
          </label>
        </template>
        <p v-else>将发送本次问题和所选报告的结构化结果。报告不足时，可以先创建任务，之后补选。</p>
        <fieldset v-if="comparisonReports.length">
          <legend>选择已完成识别的报告</legend>
          <label v-for="report in comparisonReports" :key="report.id">
            <input v-model="comparisonDraft.ids" type="checkbox" :value="report.id"
              :disabled="comparisonDraft.ids.length === 2 && !comparisonDraft.ids.includes(report.id)">
            {{ report.test_name || report.name }} · {{ report.report_date || '日期待核对' }}
          </label>
        </fieldset>
        <p v-else>当前没有已完成识别的报告。</p>
        <div class="actions">
          <button type="button" class="secondary" @click="closeComparison">取消</button>
          <button type="submit" class="primary"
            :disabled="!comparisonDraft.question.trim() || (!!comparisonDraft.messageId && comparisonDraft.skill === 'compare-reports' && comparisonDraft.ids.length !== 2)">
            {{ comparisonDraft.messageId ? '确认发送并继续' : '确认发送并创建任务' }}
          </button>
        </div>
      </form>
    </dialog>
    <dialog ref="consentDialog" tabindex="-1" class="modal consent-dialog consent-lite-dialog" aria-label="AI 健康问答授权" @cancel.prevent="finishAnalysis(null)">
      <template v-if="pendingAnalysis">
        <header class="consent-head consent-lite-head">
          <div class="consent-lite-title">
            <span class="consent-lite-shield"><ShieldCheck :size="18" aria-hidden="true" /></span>
            <div>
              <h2>{{ aiPrivacy?.mode === 'confirm_each' && aiPrivacy.has_configured ? '确认发送给小康 AI' : `开启「${memberName}」的 AI 健康问答` }}</h2>
              <span class="consent-lite-sub">当前成员：{{ memberName }}</span>
            </div>
          </div>
          <button type="button" class="icon-btn consent-lite-close" aria-label="关闭" @click="finishAnalysis(null)"><X :size="18" /></button>
        </header>
        <p v-if="consentScopeNotice" class="consent-notice-banner" role="alert">{{ consentScopeNotice }}</p>
        <p v-else class="consent-lite-intro">
          小康会结合医学资料为你解答健康问题。发送前会自动隐去姓名与出生日期。
        </p>
        <p v-if="consentDialogError" class="error" role="alert">{{ consentDialogError }}</p>
        <p v-if="!looksLikePastedReport(pendingAnalysis.question)" class="chat-consent-question">{{ pendingAnalysis.question }}</p>

        <div class="consent-lite-summary">
          <div class="consent-lite-bullet">
            <span class="consent-lite-check" aria-hidden="true">✓</span>
            <span>发送本次提问{{ pendingAnalysis.ids.length ? `及所选 ${pendingAnalysis.ids.length} 份报告的结构化指标` : '与同会话必要追问' }}</span>
          </div>
          <div class="consent-lite-bullet">
            <span class="consent-lite-check" aria-hidden="true">✓</span>
            <span>为你生成结构化、有医学依据的健康参考</span>
          </div>
        </div>

        <div class="consent-lite-drawer">
          <button type="button" class="consent-lite-drawer-toggle" :aria-expanded="chatConsentDetailsOpen" @click="chatConsentDetailsOpen = !chatConsentDetailsOpen">
            <div>
              <strong>结合更多档案或查看服务详情</strong>
              <small>{{ consentSummaryItems.join(' · ') }}</small>
            </div>
            <ChevronRight :size="16" class="consent-lite-caret" :class="{ open: chatConsentDetailsOpen }" aria-hidden="true" />
          </button>

          <div v-if="chatConsentDetailsOpen" class="consent-lite-drawer-body">
            <template v-if="canIncludeHealthContext">
              <label class="consent-lite-toggle-row" :class="{ 'is-needed': pendingAnalysis.neededCategory === 'report_history' }">
                <div>
                  <strong>参考历次体检趋势 <span v-if="pendingAnalysis.neededCategory === 'report_history'" class="consent-need-tag">本次涉及</span></strong>
                  <small>附带已核对受检者的历次测量与报告指标</small>
                </div>
                <input type="checkbox" class="consent-ios-toggle" :checked="includeHistory" @change="onToggleChatConsentCategory('report_history', ($event.target as HTMLInputElement).checked)">
              </label>
              <label class="consent-lite-toggle-row" :class="{ 'is-needed': pendingAnalysis.neededCategory === 'health_context' }">
                <div>
                  <strong>参考病史、家族史与用药 <span v-if="pendingAnalysis.neededCategory === 'health_context'" class="consent-need-tag">本次涉及</span></strong>
                  <small>附带已确认的健康档案、医生目标与复查安排</small>
                </div>
                <input type="checkbox" class="consent-ios-toggle" :checked="includeHealthContext" @change="onToggleChatConsentCategory('health_context', ($event.target as HTMLInputElement).checked)">
              </label>
              <label class="consent-lite-toggle-row" :class="{ 'is-needed': pendingAnalysis.neededCategory === 'long_term_memory' }">
                <div>
                  <strong>参考历史健康记忆 <span v-if="pendingAnalysis.neededCategory === 'long_term_memory'" class="consent-need-tag">本次涉及</span></strong>
                  <small>附带该成员已确认的对话健康记忆</small>
                </div>
                <input type="checkbox" class="consent-ios-toggle" :checked="includeLongTermMemory" @change="onToggleChatConsentCategory('long_term_memory', ($event.target as HTMLInputElement).checked)">
              </label>
            </template>
            <p v-else-if="pendingAnalysis.ids.length" class="muted" style="margin:0;font-size:12px">
              提示：核对报告原件受检者后，才可附加该成员的历史指标、健康档案与长期记忆。
            </p>
            <label v-if="!aiPrivacy?.has_configured && canWrite && visionOcrOptions.length" class="consent-lite-toggle-row">
              <div>
                <strong>同时开启报告云端识别</strong>
                <small>后续上传体检报告图片或 PDF 时自动识别并解读</small>
              </div>
              <input type="checkbox" class="consent-ios-toggle" :checked="consentVisionOcr" @change="onToggleChatConsentCategory('vision_ocr', ($event.target as HTMLInputElement).checked)">
            </label>
            <div class="consent-lite-tech">
              <div>AI 服务提供方：<strong>{{ modelLabel }}</strong></div>
              <div class="consent-lite-url">{{ outboundPreview?.destination || pendingAnalysis.destination }}</div>
              <div v-if="outboundPreview?.scope_digest" class="consent-lite-url">范围校验摘要：{{ outboundPreview.scope_digest }}</div>
              <div v-if="outboundPreviewLoading && !outboundPreview" role="status">正在核对本次将发送的资料范围…</div>
              <ul v-else-if="outboundPreview" class="outbound-preview-list" style="margin-top:6px">
                <li v-if="outboundPreview.followup_questions.length">同会话追问：最近 {{ outboundPreview.followup_questions.length }} 条</li>
                <li v-if="outboundPreview.reports.length">所选报告（{{ outboundPreview.reports.length }}）：{{ outboundPreview.reports.map(row => `${row.name}${row.report_date ? '（' + row.report_date + '）' : ''}`).join('、') }}</li>
                <li v-if="outboundPreview.structured_facts.length">健康事实（{{ outboundPreview.structured_facts.length }}）：{{ outboundPreview.structured_facts.map(f => f.name).join('、') }}</li>
                <li v-if="outboundPreview.text_memories.length">健康记忆（{{ outboundPreview.text_memories.length }} 条）</li>
                <li v-if="outboundPreview.historical_measurements.length">历史测量指标（{{ outboundPreview.historical_measurements.length }} 条）</li>
              </ul>
            </div>
          </div>
        </div>

        <label class="consent-lite-remember">
          <input v-model="chatRememberChoice" type="checkbox">
          <div>
            <strong>以后给「{{ memberName }}」提问不再重复询问</strong>
            <small>随时可在输入框下方「🛡️」或「我的 → 隐私与 AI 授权」关闭</small>
          </div>
        </label>

        <div class="consent-stacked-actions consent-lite-actions">
          <button type="button" class="primary" :disabled="privacySaving" @click="confirmChatPrimary">
            {{ privacySaving ? '正在保存…' : '同意并发送' }}
          </button>
          <button type="button" class="consent-lite-secondary-link" :disabled="privacySaving" @click="finishAnalysis({})">
            暂不使用 AI，仅查本地档案
          </button>
        </div>
      </template>
    </dialog>

    <dialog ref="uploadConsentDialog" tabindex="-1" class="modal consent-dialog consent-lite-dialog" aria-label="报告识别与解读确认" @cancel.prevent="closeUploadConsent">
      <header class="consent-head consent-lite-head">
        <div class="consent-lite-title">
          <span class="consent-lite-shield"><ShieldCheck :size="18" aria-hidden="true" /></span>
          <div>
            <h2>让小康帮「{{ memberName }}」看懂这份报告</h2>
            <span class="consent-lite-sub">自动隐去姓名与出生日期</span>
          </div>
        </div>
        <button type="button" class="icon-btn consent-lite-close" aria-label="关闭" @click="closeUploadConsent"><X :size="18" /></button>
      </header>
      <p v-if="uploadConsentNotice" class="consent-notice-banner" role="alert">{{ uploadConsentNotice }}</p>
      <p v-else class="consent-lite-intro">
        小康会先读取化验单上的项目与数值，再为你生成通俗的健康解读。识别结果需你核对后才会写入正式档案。
      </p>
      <p v-if="uploadConsentError" class="error" role="alert">{{ uploadConsentError }}</p>

      <div class="consent-lite-summary">
        <div v-if="visionOcrOptions.length" class="consent-lite-bullet">
          <span class="consent-lite-check" aria-hidden="true">✓</span>
          <span>识别报告图片中的检验项目与数值</span>
        </div>
        <div v-if="modelDestination" class="consent-lite-bullet">
          <span class="consent-lite-check" aria-hidden="true">✓</span>
          <span>结合指标生成通俗解读与就医参考</span>
        </div>
      </div>

      <div class="consent-lite-drawer">
        <button type="button" class="consent-lite-drawer-toggle" :aria-expanded="uploadConsentDetailsOpen" @click="uploadConsentDetailsOpen = !uploadConsentDetailsOpen">
          <div>
            <strong>结合更多档案或查看服务详情</strong>
            <small>
              {{ [uploadConsentHistory ? '历次趋势' : '', uploadConsentHealthContext ? '病史用药' : '', uploadConsentMemory ? '健康记忆' : ''].filter(Boolean).length
                ? '已额外开启：' + [uploadConsentHistory ? '历次趋势' : '', uploadConsentHealthContext ? '病史用药' : '', uploadConsentMemory ? '健康记忆' : ''].filter(Boolean).join('、')
                : `历史趋势 · 病史用药 · 健康记忆 · ${selectedUploadOcrLabel || modelLabel}` }}
            </small>
          </div>
          <ChevronRight :size="16" class="consent-lite-caret" :class="{ open: uploadConsentDetailsOpen }" aria-hidden="true" />
        </button>

        <div v-if="uploadConsentDetailsOpen" class="consent-lite-drawer-body">
          <label v-if="visionOcrOptions.length > 1" class="privacy-subselect" style="margin:0 0 6px">
            云端识别服务
            <select v-model="uploadOcrDestination" :disabled="privacySaving">
              <option v-for="opt in visionOcrOptions" :key="opt.destination" :value="opt.destination">{{ opt.label }}</option>
            </select>
          </label>
          <template v-if="modelDestination">
            <label class="consent-lite-toggle-row">
              <div>
                <strong>参考历次体检趋势</strong>
                <small>核对受检者入档后，结合以往指标分析变化</small>
              </div>
              <input type="checkbox" class="consent-ios-toggle" :checked="uploadConsentHistory" @change="onToggleUploadConsent('report_history', ($event.target as HTMLInputElement).checked)">
            </label>
            <label class="consent-lite-toggle-row">
              <div>
                <strong>参考病史、家族史与用药</strong>
                <small>核对受检者入档后，结合已确认健康档案解读</small>
              </div>
              <input type="checkbox" class="consent-ios-toggle" :checked="uploadConsentHealthContext" @change="onToggleUploadConsent('health_context', ($event.target as HTMLInputElement).checked)">
            </label>
            <label class="consent-lite-toggle-row">
              <div>
                <strong>参考历史健康记忆</strong>
                <small>核对受检者入档后，结合已确认对话健康记忆</small>
              </div>
              <input type="checkbox" class="consent-ios-toggle" :checked="uploadConsentMemory" @change="onToggleUploadConsent('long_term_memory', ($event.target as HTMLInputElement).checked)">
            </label>
          </template>
          <div class="consent-lite-tech">
            <div>识别与解读服务：<strong>{{ selectedUploadOcrLabel || modelLabel }}</strong></div>
            <div v-if="uploadOcrDestination || modelDestination" class="consent-lite-url">{{ uploadOcrDestination || modelDestination }}</div>
          </div>
        </div>
      </div>

      <label class="consent-lite-remember">
        <input v-model="uploadRememberChoice" type="checkbox">
        <div>
          <strong>以后给「{{ memberName }}」传报告不再重复询问</strong>
          <small>随时可在右上角「🛡️」或「我的 → 隐私与 AI 授权」关闭</small>
        </div>
      </label>

      <div class="consent-stacked-actions consent-lite-actions">
        <button type="button" class="primary" :disabled="privacySaving" @click="confirmUploadPrimary">
          {{ privacySaving ? '正在保存…' : '同意并开始解读' }}
        </button>
        <button type="button" class="consent-lite-secondary-link" :disabled="privacySaving" @click="confirmUploadLocalOnly">
          暂不解读，仅保存报告原件
        </button>
      </div>
    </dialog>

    <dialog ref="privacyStatusDialog" class="modal consent-dialog privacy-inspector-dialog" aria-label="AI 资料使用状态与外发明细" @cancel.prevent="closePrivacyInspector">
      <header class="consent-head">
        <h2>AI 资料使用状态</h2>
        <button type="button" class="icon-btn" aria-label="关闭状态面板" @click="closePrivacyInspector"><X :size="19" /></button>
      </header>
      <p v-if="privacyStatusNotice" class="message success" role="status">{{ privacyStatusNotice }}</p>
      <p v-if="privacyStatusError" class="error" role="alert">{{ privacyStatusError }}</p>

      <section class="inspector-card">
        <div class="inspector-card-head">
          <strong>{{ memberName }} · 当前授权策略</strong>
          <span class="consent-member-chip">{{ chatPrivacyLabel }}</span>
        </div>
        <p v-if="aiPrivacy?.mode === 'standing' && standingCategoryShorts.length" class="inspector-desc">
          已主动开启：<strong>{{ standingCategoryShorts.join('、') }}</strong>。在已授权类别与当前接收服务内，跨会话问答及新增报告可直接执行；超出类别、切换未授权成员或服务变更时将重新确认。
        </p>
        <p v-else-if="aiPrivacy?.mode === 'local_only'" class="inspector-desc">
          当前设为<strong>仅在本地处理</strong>，不向任何云端识别或 AI 模型外发个人健康资料。
        </p>
        <p v-else class="inspector-desc">
          当前为<strong>每次发送前确认</strong>，向云端 AI 发送资料前均会展示外发明细与校验摘要。
        </p>
        <div class="inspector-quick-modes">
          <button
            v-if="aiPrivacy?.mode !== 'confirm_each'"
            type="button"
            class="secondary"
            :disabled="privacySaving || privacyRevoking"
            @click="quickSwitchPrivacyMode('confirm_each')"
          >切换为每次发送前确认</button>
          <button
            v-if="aiPrivacy?.mode !== 'local_only'"
            type="button"
            class="secondary"
            :disabled="privacySaving || privacyRevoking"
            @click="quickSwitchPrivacyMode('local_only')"
          ><Lock :size="13" />切换为仅在本地处理</button>
        </div>
      </section>

      <section class="inspector-card">
        <div class="inspector-card-head">
          <strong>{{ inspectedManifestMessage ? '该条回复外发明细' : '本次会话最近一次外发明细' }}</strong>
          <small v-if="latestOutboundMessage?.outbound_manifest">{{ latestOutboundMessage.outbound_manifest.authorization_mode === 'standing' ? '持续分类授权' : '单次确认' }}</small>
        </div>
        <template v-if="latestOutboundMessage?.outbound_manifest">
          <ul class="outbound-preview-list inspector-manifest-list">
            <li>接收服务：<code>{{ latestOutboundMessage.outbound_manifest.destination }}</code></li>
            <li v-if="latestOutboundMessage.outbound_manifest.scope_digest" class="consent-digest">
              范围校验摘要（scope_digest）：{{ latestOutboundMessage.outbound_manifest.scope_digest }}
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.followup_turns">
              同会话追问上下文：最近 {{ latestOutboundMessage.outbound_manifest.followup_turns }} 轮提问
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.reports.length">
              外发结构化报告（{{ latestOutboundMessage.outbound_manifest.reports.length }}）：{{ latestOutboundMessage.outbound_manifest.reports.map(r => `${r.name}${r.date ? '（' + r.date + '）' : ''}`).join('、') }}
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.structured_facts.length">
              健康档案事实（{{ latestOutboundMessage.outbound_manifest.structured_facts.length }}）：{{ latestOutboundMessage.outbound_manifest.structured_facts.join('；') }}
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.text_memories.length">
              长期记忆（{{ latestOutboundMessage.outbound_manifest.text_memories.length }}）：{{ latestOutboundMessage.outbound_manifest.text_memories.join('；') }}
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.historical_count">
              历史测量指标：共 {{ latestOutboundMessage.outbound_manifest.historical_count }} 条
            </li>
            <li v-if="latestOutboundMessage.outbound_manifest.other_background.length">
              其他档案背景：{{ latestOutboundMessage.outbound_manifest.other_background.join('、') }}
            </li>
            <li v-if="!latestOutboundMessage.outbound_manifest.reports.length && !latestOutboundMessage.outbound_manifest.structured_facts.length && !latestOutboundMessage.outbound_manifest.text_memories.length && !latestOutboundMessage.outbound_manifest.historical_count && !latestOutboundMessage.outbound_manifest.other_background.length">
              附加个人档案：仅发送提问文本，未附带报告、档案事实、历史指标或长期记忆
            </li>
          </ul>
        </template>
        <p v-else class="inspector-desc">当前对话尚未向云端 AI 发送过个人健康资料。</p>
      </section>

      <div class="consent-stacked-actions">
        <button type="button" class="primary" @click="closePrivacyInspector(); emit('openPrivacy')">
          管理分类授权设置（我的 → 隐私与 AI 授权）
        </button>
        <button
          v-if="hasAnyPrivacyGrant"
          type="button"
          class="secondary privacy-revoke-btn"
          :disabled="privacySaving || privacyRevoking"
          @click="revokeStandingPrivacy"
        >
          <RotateCcw :size="14" />{{ privacyRevoking ? '正在撤回…' : `一键撤回${memberName}的全部持续授权` }}
        </button>
      </div>
    </dialog>
    <dialog ref="chatVisionDialog" class="modal" aria-label="确认发送原件进行云端识别" @cancel.prevent="closeChatVisionOcr">
      <template v-if="chatVisionReport">
        <h2>确认发送原件进行云端识别</h2>
        <p>{{ reportTitle(chatVisionReport) }} · {{ chatVisionReport.name }}</p>
        <p>仅提取报告日期与指标候选；原件已保留，未经核对不会写入可信健康档案。</p>
        <details class="auth-details">
          <summary>查看授权详情</summary>
          <label v-if="visionOcrOptions.length > 1">识别服务
            <select v-model="chatVisionDestination" :disabled="chatVisionBusy">
              <option v-for="opt in visionOcrOptions" :key="opt.destination" :value="opt.destination">{{ opt.label }}</option>
            </select>
          </label>
          <p>接收地址：{{ chatVisionDestination }}</p>
          <p>将发送报告页面图片（PDF 会逐页转为图片）。原图可能包含姓名及检验结果。</p>
        </details>
        <p v-if="chatVisionError" class="error" role="alert">{{ chatVisionError }}</p>
        <div class="actions">
          <button type="button" class="secondary" :disabled="chatVisionBusy" autofocus @click="closeChatVisionOcr">取消</button>
          <button type="button" class="primary" :disabled="chatVisionBusy || !chatVisionDestination" @click="confirmChatVisionOcr">{{ chatVisionBusy ? '正在提交…' : '确认发送并识别' }}</button>
        </div>
      </template>
    </dialog>
    <ReportReview v-if="reviewingReport" :key="memberId + ':chat-review:' + reviewingReport.id"
      :member-id="memberId" :member-name="memberName" :report-id="reviewingReport.id"
      :report-name="reviewingReport.name" :mime="reviewingReport.mime" :can-write="canWrite" :can-plan="canSupervise"
      :request="request"
      @close="reviewingReport = null"
      @saved="onInlineReviewSaved"
      @analyze="onInlineReviewAnalyze(reviewingReport.id)"
      @duplicate="reviewingReport = null; emit('openReport', $event)"
      @trend="reviewingReport = null; emit('navigate', '慢病跟踪')"
      @plan="reviewingReport = null; emit('navigate', '生活计划')"
      @followup="reviewingReport = null; emit('openFollowups')" />
    <dialog ref="previewDialog" class="chat-image-dialog" aria-label="上传图片原图预览" @close="imagePreview = null" @click="($event.target === previewDialog) && previewDialog?.close()">
      <template v-if="imagePreview">
        <button class="image-preview-close" aria-label="关闭图片预览" autofocus @click="previewDialog?.close()"><X :size="24" /></button>
        <img :src="imagePreview.attachment.url" :alt="imagePreview.attachment.name">
        <footer><span>{{ imagePreview.attachment.name }}</span><time v-if="imagePreview.time">{{ imagePreview.time }}</time><a :href="imagePreview.attachment.url" target="_blank" rel="noopener">打开原图 ↗</a></footer>
      </template>
    </dialog>
  </section>
</template>
