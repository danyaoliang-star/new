export type AIPrivacyMode = 'standing' | 'confirm_each' | 'local_only'

export type AIPrivacyCategoryKey =
  | 'vision_ocr'
  | 'report_analysis'
  | 'report_history'
  | 'health_context'
  | 'long_term_memory'

export type AIPrivacyCategoryStatus = {
  granted: boolean
  active: boolean
  destination: string
  live_destination: string
  destination_changed: boolean
  granted_at: string | null
}

export type AIPrivacyPolicy = {
  member_id: number
  member_name: string
  member_relation: string
  can_write: boolean
  mode: AIPrivacyMode
  has_configured: boolean
  revision: number
  updated_at: string | null
  revoked_at: string | null
  categories: Record<AIPrivacyCategoryKey, AIPrivacyCategoryStatus>
  services: {
    model_configured: boolean
    model_name: string
    model_destination: string
    vision_ocr_options: { destination: string; label: string }[]
  }
  memory_extraction?: {
    owner: boolean
    self_profile?: boolean
    configured?: boolean
    destination?: string
    model?: string
    revision?: number
    granted?: boolean
    active?: boolean
  }
  memory_stats?: {
    active_total: number
    model_consented: number
  }
}

export type OutboundManifest = {
  destination: string
  scope_digest: string | null
  authorization_mode: 'standing' | 'confirmed_once' | string
  followup_turns: number
  reports: { id: number; name: string; date: string | null }[]
  structured_facts: string[]
  text_memories: string[]
  historical_measurements: string[]
  historical_count: number
  other_background: string[]
}

export const AI_CATEGORY_META: {
  key: AIPrivacyCategoryKey
  short: string
  title: string
  purpose: string
  dependsOnAnalysis?: boolean
}[] = [
  {
    key: 'vision_ocr',
    short: '云端识别',
    title: '报告云端识别',
    purpose: '上传体检报告图片或 PDF 时，发送页面图像至云端视觉服务提取日期与指标候选（未经核对不会写入正式档案）。',
  },
  {
    key: 'report_analysis',
    short: '解读问答',
    title: '报告解读与健康问答',
    purpose: '发送提问文本、同会话必要追问及当前所选/新上传报告的去标识化结构化指标，用于 AI 医学解读与问答。',
  },
  {
    key: 'report_history',
    short: '历史指标',
    title: '历史指标趋势',
    purpose: '进行趋势对比或综合评估时，附带该成员已核对受检者的相关历史测量与历次报告指标。',
    dependsOnAnalysis: true,
  },
  {
    key: 'health_context',
    short: '健康档案',
    title: '健康档案背景',
    purpose: '进行个体化咨询时，附带该成员已确认的结构化健康事实（病史、家族史、实际用药、过敏、生活限制）、医生目标与复查安排。',
    dependsOnAnalysis: true,
  },
  {
    key: 'long_term_memory',
    short: '长期记忆',
    title: '长期记忆',
    purpose: '允许该成员已确认的对话健康记忆参与 AI 个体化回答；在「本人」档案下同步联动对话记忆提取授权。',
    dependsOnAnalysis: true,
  },
]

export function activeStandingCategoryShorts(policy: AIPrivacyPolicy | null): string[] {
  if (!policy || policy.mode !== 'standing') return []
  return AI_CATEGORY_META.filter(item => policy.categories[item.key]?.active).map(item => item.short)
}
