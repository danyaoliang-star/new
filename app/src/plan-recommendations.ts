/**
 * Deterministic, clinically safe report-to-action recommendation builder.
 *
 * Converts abnormal lab indicators (from Xiaokang's ReportVisual or MedicalFolder reports)
 * into concrete lifestyle/monitoring habits and a doctor-guided follow-up reminder.
 * Never generates medication-dosing or prescription-change plans.
 */
import type { PlanMode } from './health-overview'

export type RecommendedHabit = {
  key: string
  title: string
  kind: '饮食' | '运动' | '血压记录' | '空腹血糖记录' | '血脂记录' | '体重记录' | '用药' | '健康记录' | '作息'
  input_mode: PlanMode
  target_amount: number | null
  target_unit: string | null
  days: number
  reasonTag: string
  note: string
}

export type RecommendedFollowup = {
  title: string
  daysAfter: number
  conditions: string
  note: string
  sourceReportId?: number | null
}

export type ReportActionPack = {
  abnormalSummary: string[]
  systems: string[]
  habits: RecommendedHabit[]
  followup: RecommendedFollowup | null
}

export type AbnormalSignal = {
  code?: string
  name: string
  value?: string | number
  unit?: string
  flag?: string
}

const CODE_TO_SYSTEM: Record<string, string> = {
  alt: 'liver', ast: 'liver', alp: 'liver', ggt: 'liver', tbil: 'liver', dbil: 'liver', ibil: 'liver', tba: 'liver', alb: 'liver', prealb: 'liver',
  ldl: 'lipid', sdldl: 'lipid', hdl: 'lipid', tg: 'lipid', tc: 'lipid', lpa: 'lipid', lpa_mg_l: 'lipid', lpa_nmol: 'lipid', apob: 'lipid', apoa1: 'lipid', apoe: 'lipid',
  fbg: 'glucose', glucose: 'glucose', hba1c: 'glucose',
  creatinine: 'kidney', ua: 'kidney', egfr: 'kidney', urea: 'kidney',
  wbc: 'cbc', neut: 'cbc', neut_pct: 'cbc', hgb: 'cbc', rbc: 'cbc', plt: 'cbc',
  sbp: 'bp', dbp: 'bp',
  tsh: 'thyroid', ft3: 'thyroid', ft4: 'thyroid',
}

function inferSystem(sig: AbnormalSignal): string | null {
  if (sig.code && CODE_TO_SYSTEM[sig.code]) return CODE_TO_SYSTEM[sig.code]!
  const n = (sig.name || '').toLowerCase()
  if (/谷丙|谷草|转氨酶|胆红素|胆汁酸|碱性磷酸酶|谷氨酰|白蛋白|alt|ast|ggt|tbil/.test(n)) return 'liver'
  if (/胆固醇|甘油三酯|脂蛋白|载脂蛋白|ldl|hdl|lpa|apob|\btg\b|\btc\b/.test(n)) return 'lipid'
  if (/血糖|葡萄糖|糖化|hba1c|fbg/.test(n)) return 'glucose'
  if (/尿酸|肌酐|尿素|滤过率|egfr|urea/.test(n)) return 'kidney'
  if (/白细胞|中性粒|血红蛋白|红细胞|血小板|wbc|neut|hgb|plt/.test(n)) return 'cbc'
  if (/收缩压|舒张压|血压|sbp|dbp/.test(n)) return 'bp'
  if (/甲状腺|tsh|ft3|ft4/.test(n)) return 'thyroid'
  return null
}

const SYSTEM_LABELS: Record<string, string> = {
  liver: '肝功能',
  lipid: '血脂',
  glucose: '血糖',
  kidney: '肾功能/尿酸',
  cbc: '血常规',
  bp: '血压',
  thyroid: '甲状腺',
}

export function addDaysIso(baseIso: string, days: number): string {
  const date = new Date(baseIso + 'T12:00:00Z')
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function buildReportActionPack(
  signals: AbnormalSignal[],
  sourceReportId?: number | null,
): ReportActionPack | null {
  if (!signals.length) return null
  const systemSet = new Set<string>()
  const summary: string[] = []
  const seenNames = new Set<string>()

  for (const sig of signals) {
    const sys = inferSystem(sig)
    if (sys) systemSet.add(sys)
    const key = sig.code || sig.name
    if (!seenNames.has(key) && summary.length < 4) {
      seenNames.add(key)
      const valPart = sig.value != null && sig.value !== '' ? ` ${sig.value}${sig.unit ? ' ' + sig.unit : ''}` : ''
      summary.push(`${sig.name}${valPart}`)
    }
  }

  if (!systemSet.size) return null

  const hasLiver = systemSet.has('liver')
  const hasLipid = systemSet.has('lipid')
  const hasGlucose = systemSet.has('glucose')
  const hasKidney = systemSet.has('kidney')
  const hasCbc = systemSet.has('cbc')
  const hasBp = systemSet.has('bp')
  const hasThyroid = systemSet.has('thyroid')

  const habits: RecommendedHabit[] = []
  const usedKeys = new Set<string>()
  const pushHabit = (h: RecommendedHabit) => {
    if (usedKeys.has(h.key) || habits.length >= 3) return
    usedKeys.add(h.key)
    habits.push(h)
  }

  // 1. Combined or system-specific highest-value daily habits (capped at 3 crisp items)
  if (hasLiver && hasLipid) {
    pushHabit({
      key: 'liver_lipid_diet',
      title: '严格限酒/戒酒，清淡少油少糖饮食',
      kind: '饮食',
      input_mode: 'completion',
      target_amount: null,
      target_unit: null,
      days: 28,
      reasonTag: '针对肝酶与血脂异常',
      note: '避免饮酒、高油高糖饮食及不明成分保健品，减轻肝脏与脂质代谢负担。',
    })
    pushHabit({
      key: 'aerobic_30',
      title: '规律有氧运动 30 分钟',
      kind: '运动',
      input_mode: 'number',
      target_amount: 30,
      target_unit: '分钟',
      days: 28,
      reasonTag: '改善脂肪肝与 HDL-C',
      note: '快走、慢跑、骑行或游泳等中等强度有氧运动，循序渐进。',
    })
    pushHabit({
      key: 'sleep_regular',
      title: '规律作息，避免熬夜',
      kind: '作息',
      input_mode: 'completion',
      target_amount: null,
      target_unit: null,
      days: 28,
      reasonTag: '护肝与代谢恢复',
      note: '尽量 23:00 前入睡，保证充足睡眠，有助于肝细胞修复。',
    })
  } else if (hasGlucose && hasLipid) {
    pushHabit({
      key: 'glucose_lipid_diet',
      title: '控糖低脂饮食（少含糖饮料与精制主食）',
      kind: '饮食',
      input_mode: 'completion',
      target_amount: null,
      target_unit: null,
      days: 28,
      reasonTag: '针对血糖与甘油三酯偏高',
      note: '增加全谷物与绿叶蔬菜，减少精制糖、油炸食品及夜宵。',
    })
    pushHabit({
      key: 'post_meal_walk',
      title: '餐后快走或散步 20 分钟',
      kind: '运动',
      input_mode: 'number',
      target_amount: 20,
      target_unit: '分钟',
      days: 28,
      reasonTag: '平稳餐后血糖与代谢',
      note: '晚餐后 30 分钟左右进行轻中度步行，有助于改善胰岛素敏感性。',
    })
    pushHabit({
      key: 'weight_track',
      title: '每周记录一次晨起体重',
      kind: '体重记录',
      input_mode: 'completion',
      target_amount: null,
      target_unit: null,
      days: 28,
      reasonTag: '代谢风险综合管理',
      note: '晨起空腹排便后称重，观察体重变化趋势。',
    })
  } else {
    if (hasBp) {
      pushHabit({
        key: 'bp_home',
        title: '早晚静坐自测并记录家庭血压',
        kind: '血压记录',
        input_mode: 'blood_pressure',
        target_amount: null,
        target_unit: null,
        days: 14,
        reasonTag: '针对血压偏高',
        note: '静坐休息 5 分钟后测量，复诊时带给医生评估。',
      })
    }
    if (hasGlucose) {
      pushHabit({
        key: 'glucose_diet',
        title: '控糖饮食（少甜饮与精制碳水）',
        kind: '饮食',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '针对血糖/HbA1c 偏高',
        note: '主食粗细搭配，减少甜饮料、糕点及高升糖零食。',
      })
      pushHabit({
        key: 'post_meal_walk',
        title: '餐后快走或散步 20 分钟',
        kind: '运动',
        input_mode: 'number',
        target_amount: 20,
        target_unit: '分钟',
        days: 28,
        reasonTag: '平稳血糖波动',
        note: '餐后适度活动，避免久坐。',
      })
    }
    if (hasLipid) {
      pushHabit({
        key: 'lipid_diet',
        title: '低饱和脂肪、清淡护心饮食',
        kind: '饮食',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '针对血脂异常',
        note: '减少动物内脏、肥肉与油炸食物，增加深海鱼、蔬菜与膳食纤维。',
      })
      pushHabit({
        key: 'aerobic_30',
        title: '规律有氧运动 30 分钟',
        kind: '运动',
        input_mode: 'number',
        target_amount: 30,
        target_unit: '分钟',
        days: 28,
        reasonTag: '改善血脂与心血管代谢',
        note: '中等强度有氧运动（快走、慢跑、骑车等），切勿盲目自行调药。',
      })
    }
    if (hasLiver) {
      pushHabit({
        key: 'liver_no_alcohol',
        title: '今日滴酒未沾、清淡护肝',
        kind: '饮食',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '针对肝功能异常',
        note: '严格限酒戒酒，不擅自服用不明成分保健品或伤肝药物。',
      })
      pushHabit({
        key: 'sleep_regular',
        title: '规律作息不熬夜（23点前入睡）',
        kind: '作息',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '护肝恢复',
        note: '避免过度劳累与熬夜，配合清淡饮食观察肝酶恢复。',
      })
    }
    if (hasKidney) {
      pushHabit({
        key: 'kidney_water',
        title: '低嘌呤饮食 + 充足饮水 2000 毫升',
        kind: '饮食',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '针对尿酸/肾功能异常',
        note: '减少啤酒、浓肉汤及高嘌呤海鲜，分次足量饮白开水（肾病限水者遵医嘱）。',
      })
    }
    if (hasCbc) {
      pushHabit({
        key: 'cbc_symptom_log',
        title: '每日记录体温与咳嗽/乏力症状变化',
        kind: '健康记录',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 14,
        reasonTag: '针对血常规异常',
        note: '观察有无发热加重、乏力或出血倾向，切勿自行滥用抗生素。',
      })
    }
    if (hasThyroid) {
      pushHabit({
        key: 'thyroid_log',
        title: '记录心慌/畏寒/乏力等甲功相关感受',
        kind: '健康记录',
        input_mode: 'completion',
        target_amount: null,
        target_unit: null,
        days: 28,
        reasonTag: '针对甲状腺指标异常',
        note: '如正在服用甲状腺药物，请遵医嘱规律服药，勿自行停改。',
      })
    }
  }

  // 2. Single concise, clinically appropriate follow-up recheck reminder
  let followup: RecommendedFollowup | null = null
  if (hasLiver && hasLipid) {
    followup = {
      title: '复查肝功能（ALT/AST）与血脂全项',
      daysAfter: 28,
      conditions: '建议空腹 8–12 小时采血，复查前避免饮酒与熬夜',
      note: '携带本次异常报告及近 4 周控酒/运动记录就诊，由医生决定是否加做腹部超声。',
      sourceReportId,
    }
  } else if (hasGlucose && hasLipid) {
    followup = {
      title: '复查空腹血糖、糖化血红蛋白与血脂',
      daysAfter: 28,
      conditions: '严格空腹至少 8 小时采血',
      note: '携带本次报告至内分泌/全科门诊，由医生评估复查时机与是否需要进一步糖耐量检查。',
      sourceReportId,
    }
  } else if (hasCbc) {
    followup = {
      title: '遵医嘱复查血常规',
      daysAfter: 14,
      conditions: '携带本次血常规原件；若持续高热或明显不适请提前就诊',
      note: '观察感染/症状恢复后白细胞与中性粒细胞是否回落正常。',
      sourceReportId,
    }
  } else if (hasBp) {
    followup = {
      title: '携带家庭血压记录门诊复诊',
      daysAfter: 14,
      conditions: '提前整理连续 7 天早晚静坐血压记录',
      note: '由医生结合家庭自测趋势决定后续管理方案。',
      sourceReportId,
    }
  } else if (hasLiver) {
    followup = {
      title: '复查肝功能（ALT/AST/胆红素）',
      daysAfter: 28,
      conditions: '空腹采血，复查前 3 天避免饮酒、剧烈运动与熬夜',
      note: '由临床医生结合复查结果评估是否需要腹部超声等进一步检查。',
      sourceReportId,
    }
  } else if (hasGlucose) {
    followup = {
      title: '内分泌科复查空腹血糖与糖化血红蛋白',
      daysAfter: 28,
      conditions: '严格空腹至少 8 小时采血',
      note: '单次结果不直接确诊，复查后由医生综合评估。',
      sourceReportId,
    }
  } else if (hasLipid) {
    followup = {
      title: '复查血脂全项并评估综合心血管风险',
      daysAfter: 42,
      conditions: '建议空腹 8–12 小时采血',
      note: '携带既往血脂记录与生活方式调整情况供医生综合评估。',
      sourceReportId,
    }
  } else if (hasKidney) {
    followup = {
      title: '复查尿酸与肾功能',
      daysAfter: 28,
      conditions: '采血前避免高嘌呤饮食、饮酒与剧烈运动',
      note: '结合饮水与饮食调整情况复查对比。',
      sourceReportId,
    }
  } else if (hasThyroid) {
    followup = {
      title: '内分泌科复查甲状腺功能',
      daysAfter: 28,
      conditions: '携带本次甲功报告原件就诊评估',
      note: '遵医嘱评估甲功波动情况。',
      sourceReportId,
    }
  }

  const systems = Array.from(systemSet).map(s => SYSTEM_LABELS[s] || s)
  return {
    abnormalSummary: summary,
    systems,
    habits,
    followup,
  }
}
