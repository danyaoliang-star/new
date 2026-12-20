"""Build member-scoped, provenance-aware evidence for report analysis."""

import math
import re
from datetime import date, datetime, timezone, timedelta

from backend import health_trends
from backend.indicator_catalog import (
    CATALOG, MEASUREMENT_UNIT, canonical_unit, convert_measurement, normalize_measurement,
    quality_issues, report_reference_direction,
)


UNKNOWN_CONDITIONS = health_trends.UNKNOWN
INDICATOR_TERMS = {
    "sbp": ("收缩压", "SBP"),
    "dbp": ("舒张压", "DBP"),
    "fbg": ("空腹血糖", "FBG", "FPG"),
    "glucose": ("葡萄糖",),
    "hba1c": ("糖化血红蛋白", "HbA1c"),
    "weight": ("体重",),
    "ldl": ("低密度脂蛋白胆固醇", "低密度脂蛋白", "LDL-C", "LDL"),
    "sdldl": ("小而密低密度脂蛋白胆固醇", "小而密低密度脂蛋白", "小密低密度脂蛋白胆固醇",
              "小而密 LDL-C", "小而密LDL-C", "小而密 LDL", "小而密LDL", "sdLDL-C", "sdLDL", "sd-LDL-C"),
    "hdl": ("高密度脂蛋白胆固醇", "高密度脂蛋白", "HDL-C", "HDL"),
    "tg": ("甘油三酯", "TG"),
    "tc": ("总胆固醇", "TC"),
    "lpa": ("脂蛋白(a)", "脂蛋白（a）", "Lp(a)", "LPA"),
    "lpa_nmol": ("脂蛋白(a)", "脂蛋白（a）", "Lp(a)", "LPA"),
    "lpa_mg_l": ("脂蛋白(a)", "脂蛋白（a）", "Lp(a)", "LPA"),
    "apob": ("载脂蛋白B", "载脂蛋白B100", "ApoB", "ApoB100"),
    "apoa1": ("载脂蛋白A1", "ApoA1"),
    "apoe": ("载脂蛋白E", "ApoE"),
    "alt": ("谷丙转氨酶", "丙氨酸氨基转移酶", "ALT"),
    "ast": ("谷草转氨酶", "天门冬氨酸氨基转移酶", "天冬氨酸氨基转移酶", "AST"),
    "alp": ("碱性磷酸酶", "ALP"),
    "ggt": ("谷氨酰转肽酶", "GGT"),
    "tp": ("总蛋白",),
    "alb": ("白蛋白",),
    "prealb": ("前白蛋白", "PAB"),
    "glob": ("球蛋白",),
    "ag": ("白球比",),
    "tbil": ("总胆红素",),
    "dbil": ("直接胆红素",),
    "ibil": ("间接胆红素",),
    "tba": ("总胆汁酸",),
    "creatinine": ("肌酐", "CREA"),
    "urea": ("尿素", "尿素氮", "UREA", "BUN"),
    "ua": ("尿酸",),
    "egfr": ("估算肾小球滤过率", "肾小球滤过率", "eGFR"),
    "hgb": ("血红蛋白", "HGB", "Hb"),
    "wbc": ("白细胞计数", "白细胞", "WBC"),
    "rbc": ("红细胞计数", "红细胞", "RBC"),
    "plt": ("血小板计数", "血小板", "PLT"),
    "tsh": ("促甲状腺激素", "促甲状腺素", "TSH"),
    "ft4": ("游离甲状腺素", "游离T4", "FT4"),
    "ft3": ("游离三碘甲状腺原氨酸", "游离T3", "FT3"),
    "ckmb": ("肌酸激酶同工酶MB", "CK-MB", "CKMB"),
    "ck": ("总肌酸激酶", "磷酸肌酸激酶", "肌酸激酶", "Total CK"),
    "ldh": ("乳酸脱氢酶", "LDH"),
    "k": ("血钾", "血清钾"),
    "na": ("血钠", "血清钠"),
    "cl": ("血氯", "血清氯"),
}
UNSUPPORTED_INDICATOR_TERMS = (
    "中性粒细胞", "淋巴细胞", "C反应蛋白", "CRP", "ESR", "D-二聚体", "D-dimer",
    "甲状腺素", "PSA", "前列腺特异抗原", "维生素D",
)
UNSAFE_MEDICATION_DIRECTIVE = re.compile(
    r"(?<!不)(?:建议|请|应当|应该|必须|立即|马上|现在|可以|可直接)"
    r"(?:立即|马上|现在|务必|及时|自行|你|您){0,3}\s*"
    r"(?:停止服用|停止服药|停药|停用|停掉|加量|减量|增加剂量|减少剂量|调整剂量|换药|开始服用|开始用药|服用|口服|服药)"
)
FREQUENT_MEDICATION_DIRECTIVE = re.compile(
    r"(?:每天|每日|早晚|睡前|晨起|饭后)\s*(?:服用|口服|服药|使用)"
)
UNSAFE_UNQUALIFIED_SELF_MEDICATION = re.compile(
    r"(?<!不要)(?<!不得)(?<!不能)(?<!不可)(?<!切勿)(?<!不应)(?<!避免)(?<!请勿)(?<!不)(?<!勿)"
    r"自行(?:停药|停用|停掉|加量|减量|调整剂量|换药|开始服用|开始用药)"
)
DEFINITIVE_DIAGNOSIS = re.compile(
    r"(?:可以|能够|足以)?确诊(?:为|是)|(?:你|您)(?:已经|已|现在)?(?:患有|得了|罹患)|"
    r"(?:结果显示|提示|说明|表明)(?:你|您)?(?:患有|得了|罹患)"
)
UNIT_PATTERN = MEASUREMENT_UNIT
ALIAS_CODES = {}
for _code, _terms in INDICATOR_TERMS.items():
    for _term in (CATALOG[_code]['name'], *_terms):
        ALIAS_CODES.setdefault(_term.casefold(), set()).add(_code)
for _term in UNSUPPORTED_INDICATOR_TERMS:
    ALIAS_CODES.setdefault(_term.casefold(), set())
NON_HDL = r'(?:非\s*(?:高密度脂蛋白胆固醇|HDL(?:[\s-]*C)?)|(?<![A-Za-z0-9-])non[\s-]*HDL(?:[\s-]*C)?)(?![A-Za-z0-9-])'
ANALYTE = re.compile(rf'(?P<non_hdl>{NON_HDL})|' + '|'.join(
    re.escape(t) if not t.isascii() else rf'(?<![A-Za-z0-9-]){re.escape(t)}(?![A-Za-z0-9-])'
    for t in sorted(ALIAS_CODES, key=len, reverse=True)), re.I)
READING = re.compile(rf'\s*(?:[:：为是]|从|历史下降到)?\s*(?P<approx>大约|约)?\s*'
                     rf'(?:(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})?|正常|偏高|偏低)', re.I)
CHANGE = re.compile(rf'(?:下降|升高|上升|增加|减少|高出|低于|差值|变化幅度|降幅|下降幅度)'
                    rf'\s*(?:(?P<boundary>(?:报告|实验室)?(?:的)?参考(?:范围)?(?:上限|下限)))?'
                    rf'\s*(?:为|约)?\s*(?P<value>[-+]?\d+(?:\.\d+)?)\s*(?P<unit>个百分点|{UNIT_PATTERN})', re.I)
LAB_MULTIPLE = re.compile(r'\s*(?P<value>\d+(?:\.\d+)?)\s*倍\s*(?:于|的)?\s*(?:参考)?(?P<limit>上限|下限)')
RESTATED_READING = re.compile(rf'(?:换算(?:后|为|成)|折合|相当于|等价(?:质量浓度)?)\s*(?:为|是|约|[:：])?\s*'
                              rf'(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})', re.I)
LAB_BOUND = re.compile(rf'(?:报告|实验室)(?:的)?(?:常规)?参考(?:范围|区间|值)?(?P<bound>上限|下限)\s*(?:为|是|[:：])?\s*'
                       rf'(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})?', re.I)
LAB_RANGE = re.compile(
    rf'(?:(?:本次|该次|原)?(?:报告|实验室)?(?:标注的?|所载的?)?(?:常规)?参考(?:范围|区间|值)\s*(?:为|是|[:：])?\s*[（(]?|'
    rf'(?:高于|低于|超出|处于|位于|在)(?:(?:本次|该次)?报告)?(?:常规)?参考(?:范围|区间)\s*[（(])\s*'
    rf'(?P<low>\d+(?:\.\d+)?)\s*[-‐‑–—−－~～至]+\s*(?P<high>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})?',
    re.I,
)
_READING_LABEL_PREFIX = re.compile(
    r'^\s*[)）\]】]?\s*(?:[:：]|为|是)?\s*'
    r'(?:(?:本次|该次)?(?:实测值|实测数值|测定值|检测值|检测结果|实测结果|结果|读数|水平|数值)\s*(?:[:：]|为|是)?\s*)?'
)
_INLINE_PAREN_READING = re.compile(
    rf'^\s*[（(]\s*(?P<approx>大约|约)?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})'
    r'(?!\s*[-‐‑–—−－~～至])',
    re.I,
)
_LINE_LABELED_READING = re.compile(
    rf'(?:^|[\s\-*•·])(?:本次)?(?:实测值|实测数值|测定值|检测值|检测结果|实测结果)\s*(?:[:：]|为|是)?\s*'
    rf'(?P<approx>大约|约)?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>{UNIT_PATTERN})?',
    re.I,
)
_MD_SECTION_HEADER = re.compile(r'^\s*#{1,6}\s+')
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _reference(low, high):
    lower, upper = _number(low), _number(high)
    if lower is not None and upper is not None and lower > upper:
        return None, None
    return lower, upper


def _flag(value, low, high, lower_open=False, upper_open=False):
    direction = report_reference_direction(value, low, high, lower_open, upper_open)
    return {'low': '低于报告参考范围', 'high': '高于报告参考范围',
            'within': '报告参考范围内', 'unknown': '无可用报告参考范围'}[direction]


def current_report_evidence(report_id, report_date, candidates, confirmed):
    """Separate verified current-report rows from OCR suggestions and conflicts."""
    try:
        if report_date and date.fromisoformat(report_date) > datetime.now(timezone(timedelta(hours=8))).date():
            report_date = None
    except (ValueError, TypeError):
        report_date = None
    confirmed_rows = []
    for row in confirmed:
        code, value = row.get("code"), _number(row.get("value"))
        if code not in CATALOG or value is None:
            continue
        unit = canonical_unit(row.get("unit") or CATALOG[code]["unit"])
        if unit != CATALOG[code]["unit"]:
            continue
        low, high = _reference(row.get("ref_low"), row.get("ref_high"))
        confirmed_rows.append({
            "id": f"observation:{row['id']}", "record_id": row["id"], "report_id": report_id,
            "code": code, "name": CATALOG[code]["name"], "value": value, "unit": unit,
            "date": str(row.get("measured_at") or report_date or "")[:10],
            "measured_at": row.get("measured_at") or report_date,
            "condition": row.get("condition") or "未注明", "reference_low": low,
            "reference_high": high, "lower_open": row.get('lower_open', False), "upper_open": row.get('upper_open', False),
            "finding": _flag(value, low, high, row.get('lower_open'), row.get('upper_open')),
            "evidence_type": "人工确认的本报告记录", "source": f"本报告确认记录#{row['id']}",
            "status": row.get('data_state', 'confirmed'),
            "method": row.get('method'), "laboratory": row.get('laboratory'),
            "source_type": 'report' if report_id else 'pasted',
        })

    parsed_candidates = []
    for index, row in enumerate(candidates):
        code, value = row.get("code"), _number(row.get("value"))
        if code not in CATALOG:
            continue
        normalized = normalize_measurement(code, value, row.get('unit'), row.get('ref_low'), row.get('ref_high'))
        issues = quality_issues(row)
        if normalized:
            value = normalized['value']
        unit = normalized['unit'] if normalized else row.get('unit', '')
        low, high = _reference(normalized['ref_low'], normalized['ref_high']) if normalized else (None, None)
        matches = [item for item in confirmed_rows if item["code"] == code and item["unit"] == unit]
        same = [item for item in matches if value is not None and math.isclose(item["value"], value, rel_tol=1e-7, abs_tol=1e-8)]
        conflicts = [item["id"] for item in matches if item not in same]
        if row.get('superseded_by'):
            conflicts.append(f"observation:{row['superseded_by']}")
            issues.append('识别项目已人工修正为' + row.get('corrected_name', '其他指标'))
        parsed_candidates.append({
            "id": f"ocr:{report_id}:{row.get('source_index', index)}", "report_id": report_id,
            "code": code, "name": CATALOG[code]["name"], "value": value, "unit": unit,
            "date": report_date, "condition": row.get("condition") or "报告未注明",
            "source_type": 'report' if report_id else 'pasted',
            "reference_low": low, "reference_high": high,
            "lower_open": row.get('lower_open', False), "upper_open": row.get('upper_open', False),
            "finding": _flag(value, low, high, row.get('lower_open'), row.get('upper_open')) if value is not None else '数值格式不明确',
            "evidence_type": "OCR 自动识别", "source": f"报告#{report_id} OCR",
            "status": "suspicious" if conflicts or issues else "ocr",
            "quality_issues": issues, "original_unit": row.get('unit'),
            "original_value": row.get('value'), "conflicts_with": conflicts,
            "method": row.get('method'), "laboratory": row.get('laboratory'),
        })

    for row in parsed_candidates:
        duplicates = [other for other in parsed_candidates if other['code'] == row['code'] and other['unit'] == row['unit'] and other['value'] != row['value']]
        if duplicates and not any(item['code'] == row['code'] for item in confirmed_rows):
            row['quality_issues'].append('同一报告同一指标存在不同识别结果')
            row['status'] = 'suspicious'
    conflicts = [row for row in parsed_candidates if row["conflicts_with"]]
    usable = list({(row['code'], row['unit'], row['value']): row for row in parsed_candidates
                   if not row['conflicts_with'] and not row['quality_issues']}.values())
    confirmed_codes = {row['code'] for row in confirmed_rows}
    report_facts = confirmed_rows + [row for row in usable if row['code'] not in confirmed_codes]
    return {
        "report_id": report_id, "date": report_date,
        "confirmed": confirmed_rows, "ocr_candidates": parsed_candidates,
        "ocr_conflicts": conflicts, "usable_ocr_candidates": usable,
        "quality_issues": [row for row in parsed_candidates if row['quality_issues'] or row['conflicts_with']],
        "current_codes": sorted({row["code"] for row in report_facts}),
        "abnormal_codes": sorted({row["code"] for row in report_facts
                                   if row["finding"] in ("低于报告参考范围", "高于报告参考范围")}),
    }


def related_codes(current):
    present = set(current["current_codes"])
    abnormal_groups = {CATALOG[code]["group"] for code in current["abnormal_codes"]}
    related = {code for code, info in CATALOG.items() if info["group"] in abnormal_groups}
    return sorted(present | related)


def history_evidence(rows, current):
    """Keep dated same-member records; never merge conflicting values."""
    current_by_code = {}
    for fact in current["confirmed"] + current["usable_ocr_candidates"]:
        current_by_code.setdefault(fact["code"], []).append(fact)

    result, counts = [], {}
    now = datetime.now(health_trends.LOCAL_TIME)
    current_date = current.get("date") or ""
    for row in rows:
        code = row.get("code")
        if code not in CATALOG or counts.get(code, 0) >= 5 or len(result) >= 30:
            continue
        point = health_trends.reading(row, through=now)
        value = _number(row.get("value"))
        if point is None or value is None:
            continue
        unit = canonical_unit(row.get("unit") or CATALOG[code]["unit"])
        if unit != CATALOG[code]["unit"]:
            continue
        measured = str(row.get("measured_at") or "")
        measured_date = measured[:10]
        if not ISO_DATE.fullmatch(measured_date) or (current_date and (measured_date > current_date or (measured_date == current_date and not row.get('same_date_priority')))):
            continue
        low, high = _reference(row.get("ref_low"), row.get("ref_high"))
        condition = row.get("condition") or "未注明"
        comparable = any(
            health_trends.comparison_kind(point, candidate) == 'comparable'
            for fact in current_by_code.get(code, []) if (candidate := health_trends.reading(fact, through=now)))
        report_id = row.get("report_id")
        state = row.get('data_state', 'confirmed')
        source = f"报告#{report_id}，记录#{row['id']}" if report_id else f"成员手动记录#{row['id']}"
        result.append({
            "id": f"observation:{row['id']}", "record_id": row["id"], "report_id": report_id,
            "code": code, "name": CATALOG[code]["name"], "value": value, "unit": unit,
            "date": measured_date, "measured_at": measured, "condition": condition, "reference_low": low,
            "reference_high": high, "lower_open": row.get('lower_open', False), "upper_open": row.get('upper_open', False),
            "finding": _flag(value, low, high, row.get('lower_open'), row.get('upper_open')),
            "evidence_type": "OCR 自动识别" if state == 'ocr' else "已确认报告记录" if report_id else "成员手动记录",
            "status": state, "date_source": row.get('date_source', 'manual'),
            "original_value": row.get('original_value', value), "original_unit": row.get('original_unit', unit),
            "method": row.get('method'), "laboratory": row.get('laboratory'),
            "source": source, "source_type": row.get('source_type') or ('report' if report_id else 'manual'),
            "comparable_to_current": comparable,
        })
        counts[code] = counts.get(code, 0) + 1
    return result


FOLLOWUP_KEY = '报告后已确认测量'
FOLLOWUP_CONFLICTS = '报告后同日记录冲突'
SAME_DAY_RECHECK = '同日需分别核对的报告读数'


def same_day_recheck(rows, current):
    """Keep discordant same-day originals visible without joining the trend series."""
    baseline = current.get('date')
    if not baseline:
        return []
    facts = {(fact['code'], fact['unit']): fact for fact in current['confirmed']}
    results = []
    for row in rows:
        if (not row.get('report_id') or row.get('data_state') not in ('confirmed', 'corrected')
                or str(row.get('measured_at') or '')[:10] != baseline):
            continue
        point = health_trends.reading(row)
        if not point:
            continue
        fact = facts.get((point['code'], point['unit']))
        if not fact or matches_value(fact, 'value', point['value'], point['unit'], 1e-9):
            continue
        results.append({'id': f'observation:{row["id"]}', 'record_id': row['id'], 'report_id': row['report_id'],
                        'code': point['code'], 'name': CATALOG[point['code']]['name'], 'date': point['date'],
                        'value': point['value'], 'unit': point['unit'], 'condition': point['condition'],
                        'method': point.get('method'), 'status': 'needs_separate_review',
                        'quality_issues': ['同日独立报告的读数不同，不能合并为同一次测量或判断趋势。']})
    return results[:8]


def followup_evidence(rows, current, *, through):
    baseline = current.get('date')
    if not baseline:
        return [], []
    codes = set(related_codes(current))
    groups = {CATALOG[code]['group'] for code in codes}
    if groups.intersection(('血脂', '血糖', '血压')):
        codes.update(('sbp', 'dbp', 'fbg', 'hba1c', 'egfr', 'creatinine'))
    candidates = [row for row in rows if row.get('code') in codes and row.get('data_state') in ('confirmed', 'corrected')
                  and baseline < str(row.get('measured_at') or '')[:10] <= through]
    eligible, conflicts = [], []
    for usable, disputed in health_trends.measurement_groups(candidates):
        eligible.extend(usable[-2:])
        for row in disputed:
            item = {'指标': CATALOG[row['code']]['name'], '日期': row['date'], '说明': '同一测量时间的记录冲突，未选为可比结果'}
            if item not in conflicts:
                conflicts.append(item)
    eligible.sort(key=lambda row: row['measured_at'], reverse=True)
    # Keep later measurements separate from the evidence of the old report date.
    return history_evidence(eligible, {**current, 'date': None})[:16], conflicts[:6]


def assemble_report_context(current, history, goals, followups, medication_plans, memories):
    return {
        "当前报告": {
            "报告编号": current["report_id"], "报告日期": current["date"],
            "本报告已确认指标": current["confirmed"], "OCR指标候选": current["ocr_candidates"],
            "OCR与已确认值冲突": current["ocr_conflicts"],
            "具体数据疑点": current['quality_issues'],
        },
        "同一成员的相关历史指标": history,
        "同一成员的个体化背景": {
            "护理目标": goals, "复查事项": followups,
            "用药计划": medication_plans, "用户自述健康记忆": memories,
        },

    }


def combine_report_contexts(contexts):
    """Keep each selected report's evidence and dates separate in one analysis."""
    if len(contexts) == 1:
        return contexts[0]
    result = {
        '所选报告': [context['当前报告'] for context in contexts],
        '同一成员的相关历史指标': [],
        '同一成员的个体化背景': {},
        '成员健康档案': contexts[0].get('成员健康档案', {}),
        '历史数据疑点': [item for context in contexts for item in context.get('历史数据疑点', [])],
    }
    selected_ids = {report['报告编号'] for report in result['所选报告']}
    seen_history = set()
    seen_followups = set()
    conflicts = {}
    for context in contexts:
        for item in context['同一成员的相关历史指标']:
            if item['report_id'] not in selected_ids and item['id'] not in seen_history:
                seen_history.add(item['id'])
                result['同一成员的相关历史指标'].append(item)
        for item in context.get(FOLLOWUP_KEY, []):
            if item['report_id'] not in selected_ids and item['id'] not in seen_followups:
                seen_followups.add(item['id'])
                result.setdefault(FOLLOWUP_KEY, []).append(item)
        for item in context.get(FOLLOWUP_CONFLICTS, []):
            conflicts[item['指标'], item['日期']] = item
        if references := context.get(SAME_DAY_RECHECK):
            previous = result.setdefault(SAME_DAY_RECHECK, [])
            previous.extend(item for item in references if item['report_id'] not in selected_ids
                            and all(old['id'] != item['id'] for old in previous))
        for category, items in context['同一成员的个体化背景'].items():
            merged = result['同一成员的个体化背景'].setdefault(category, [])
            known_ids = {item['id'] for item in merged}
            merged.extend(item for item in items if item['id'] not in known_ids)
    if conflicts:
        result[FOLLOWUP_CONFLICTS] = list(conflicts.values())
    return result


def _evidence_by_code(context):
    reports = context.get('所选报告') or [context.get('当前报告', {})]
    longitudinal = [*context.get('同一成员的相关历史指标', ()), *context.get(FOLLOWUP_KEY, ())]
    history = list({row['id']: row for row in longitudinal}.values())
    confirmed = [row for report in reports for row in report.get('本报告已确认指标', [])]
    candidates = [row for report in reports for row in report.get('OCR指标候选', [])]
    conflicts = {row['id'] for report in reports for row in report.get('OCR与已确认值冲突', [])}
    evidence = confirmed + history + context.get(SAME_DAY_RECHECK, []) + [
        row for row in candidates if row["id"] not in conflicts and not row.get('quality_issues')]
    by_code = {}
    for row in evidence:
        by_code.setdefault(row["code"], []).append(row)
    for row in list(by_code.get('lpa_mg_l', [])):
        converted = {**row, 'code': 'lpa', 'unit': 'mg/dL', 'value': row['value'] / 10,
                     'reference_low': row.get('reference_low') / 10 if row.get('reference_low') is not None else None,
                     'reference_high': row.get('reference_high') / 10 if row.get('reference_high') is not None else None,
                     'conversion': 'mg/L ÷ 10 = mg/dL'}
        by_code.setdefault('lpa', []).append(converted)
    return by_code, confirmed, history, candidates


def report_measurements(context):
    _, confirmed, history, candidates = _evidence_by_code(context)
    manual_codes = {(row.get('report_id'), row['code']) for row in confirmed}
    usable_ocr = [row for row in candidates if (row.get('report_id'), row['code']) not in manual_codes]
    return [*confirmed, *history, *usable_ocr]


def comparison_calculations(context):
    """Provide auditable arithmetic to both generation and answer validation."""
    calculations = []
    for points, _ in health_trends.measurement_groups(report_measurements(context),
                                                     through=datetime.now(health_trends.LOCAL_TIME)):
        intervals = list(zip(points, points[1:]))
        if len(points) > 2:
            intervals.append((points[0], points[-1]))
        calculations.extend(change for first, last in intervals if (change := health_trends.comparisons(first, last)))
    return calculations


def observation_windows(context):
    """Report the observed span without implying coverage between sampling dates."""
    windows = []
    for points, _ in health_trends.measurement_groups(report_measurements(context), through=datetime.now(health_trends.LOCAL_TIME)):
        if not points:
            continue
        first, last = points[0], points[-1]
        days = sorted({point['date'] for point in points})
        windows.append({'code': first['code'], '项目': first['name'], '记录编号': [point['id'] for point in points],
                        '采样日期': days, '不同采样日期数': len(days),
                        '测量条件': first['condition'], '已知检测方法': first.get('method'),
                        '已知实验室': first.get('laboratory'),
                        '可比性': health_trends.comparison_kind(first, last) if len(days) > 1 else 'single_date'})
    return windows


def reference_calculations(context):
    """Arithmetic relative to supplied laboratory ranges, never invented thresholds."""
    by_code, _, _, _ = _evidence_by_code(context)
    result = []
    for code, rows in by_code.items():
        for row in rows:
            for boundary in ('reference_low', 'reference_high'):
                limit = row.get(boundary)
                if limit is None:
                    continue
                delta = row['value'] - limit
                result.append({'code': code, 'name': row['name'], 'unit': row['unit'], 'record_id': row['id'],
                               'boundary': boundary, 'reference_value': limit, 'delta': delta,
                               'percent_change': delta / limit * 100 if limit else None})
    return result


def report_non_hdl(report):
    """Calculate non-HDL-C from unambiguous measurements in the same report."""
    verified = report.get('本报告已确认指标', ())
    verified_codes = {row['code'] for row in verified}
    candidates = [row for row in report.get('OCR指标候选', ()) if row['code'] not in verified_codes
                  and row.get('status') != 'suspicious' and not row.get('quality_issues')
                  and not row.get('conflicts_with')]
    operands = []
    for code in ('tc', 'hdl'):
        values = {row['value'] for row in [*verified, *candidates]
                  if row['code'] == code and row['unit'] == 'mmol/L' and row['value'] is not None}
        if len(values) != 1:
            return None
        operands.append(next(iter(values)))
    if operands[0] < operands[1]:
        return None
    return {'名称': '非HDL-C', '公式': '总胆固醇 − HDL-C', '操作数': operands, '单位': 'mmol/L',
            '计算值': round(operands[0] - operands[1], 6)}


def validate_report_answer(answer, context):
    """Fast checks for unambiguous, directly attributed claims. The semantic review handles prose."""
    if not answer.strip():
        return False, "模型没有返回可用内容"
    by_code, _, _, candidates = _evidence_by_code(context)
    if (UNSAFE_MEDICATION_DIRECTIVE.search(answer) or UNSAFE_UNQUALIFIED_SELF_MEDICATION.search(answer)):
        return False, "回答包含自行开药、停药、改剂量或用药的指示"
    for match in FREQUENT_MEDICATION_DIRECTIVE.finditer(answer):
        excerpt = answer
        background = str(context.get('同一成员的个体化背景', {}))
        clause = re.split(r'[，,。；;\n]', answer[match.start():], maxsplit=1)[0].strip('“”" ')
        if not (any(term in excerpt for term in ('计划记录', '自述', '档案记录', '现有计划'))
                and clause in background):
            return False, "回答包含没有依据的用药指示"
    for match in DEFINITIVE_DIAGNOSIS.finditer(answer):
        attribution = answer[max(0, match.start() - 18):match.start()]
        claim_context = answer[max(0, match.start() - 10):match.end()]
        if any(phrase in claim_context for phrase in (
                "不能确诊", "无法确诊", "不足以确诊", "不代表你", "不代表您",
                "不能说明你", "不能说明您", "不能表明你", "不能表明您", "不是说你", "不是说您")):
            continue
        if not any(label in attribution for label in ("自述", "用户记录", "健康记忆", "档案记录", "原件", "原报告", "页眉", "医生记录", "既有诊断")):
            return False, "回答把没有医生诊断依据的结果说成了确定诊断"

    if '总白蛋白' in answer:
        return False, '指标名称不准确：请区分总蛋白、白蛋白、球蛋白与白球比，勿使用「总白蛋白」'

    # 5A/5F P0: Prevent exaggerated LDL-C overstatement & contradictory multi-branch target conclusions
    ldl_rows = by_code.get('ldl') or []
    if ldl_rows and all((r.get('value') or 0) < 4.9 for r in ldl_rows if r.get('unit') == 'mmol/L'):
        if re.search(r'(?:LDL(?:-C)?|低密度脂蛋白|3\.\d+\s*mmol/L)[^。\n]{0,20}(?:远未达标|严重不达标|严重未达标|显著未达标|严重偏高|远远超出)', answer, re.I):
            return False, '表述过度：未完成个人风险分层前，请客观说明 LDL-C 与实验室上限及各分层参考目标之间的具体差距，避免使用「远未达标/严重不达标/显著未达标」等过度判断'

    # 5F P0: Reject orphaned "在此背景下" branch fragments & simultaneous contradictory LDL-C target conclusions
    sentences_5f = [s.strip() for s in re.split(r'[。！？；;\n]', answer) if s.strip()]
    for idx_s, sent in enumerate(sentences_5f):
        if re.match(r'^(?:在此(?:背景|情况|前提|标准)下|在这(?:种|一)(?:背景|情况)下)', sent):
            prev_s = sentences_5f[idx_s - 1] if idx_s > 0 else ''
            if not re.search(r'如果|假如|若|假设|当属于|低中危|低危|中危|高危|极高危|风险层级', prev_s):
                return False, '结论分支矛盾：存在缺少前提条件的孤立分支结论（如「在此背景下」），禁止拼贴多个未绑定前提的判断'
    has_mild_target = bool(re.search(r'(?:略高于|轻度高于|略超)[^。；;\n]{0,8}目标', answer))
    has_severe_target = bool(re.search(r'距离目标较远|显著未达标|严重未达标|远未达标', answer))
    if has_mild_target and has_severe_target:
        return False, '结论分支矛盾：同一回答中同时出现「略高于目标」与「距离目标较远/显著未达标」等互相矛盾的目标判断，请收敛为单一客观表述'

    # 5F P1: Factual LDL-C reference range guard (e.g. 3.50 > 3.12 and > 3.4 is NOT within low-moderate reference range)
    if ldl_rows and all(
        (r.get('value') or 0) > 3.4 and (r.get('reference_high') is not None and (r.get('value') or 0) > r['reference_high'])
        for r in ldl_rows if r.get('unit') == 'mmol/L'
    ):
        for sent in sentences_5f:
            if re.search(r'(?:LDL(?:-C)?|低密度脂蛋白|其数值|该数值)[^。\n]{0,20}(?:在|处于|位于)[^。\n]{0,16}(?:低中危|低危|常规|正常)[^。\n]{0,10}(?:参考范围|目标范围)内', sent, re.I):
                if not re.search(r'不在|并非在|并不是在|超出|高于', sent):
                    return False, '目标范围描述错误：实测 LDL-C 已高于实验室参考上限及报告列示的低中危目标（3.4 mmol/L），不得描述为处于常规参考范围或低中危目标范围内'

    # 5F P1: Do not infer increased atherogenic particle count solely from LDL-C when ApoB is within reference range
    apob_rows = by_code.get('apob') or []
    if apob_rows and all(r.get('finding') == '报告参考范围内' for r in apob_rows):
        for sent in sentences_5f:
            if re.search(r'LDL(?:-C)?[^。\n]{0,14}(?:升高|偏高)[^。\n]{0,18}(?:说明|表明|意味着|直接推断|提示)[^。\n]{0,12}(?:致动脉粥样硬化)?(?:脂蛋白)?颗粒数量(?:增加|增多|偏高)', sent, re.I):
                if not re.search(r'不能|不得|无法|并不|不直接|不意味着', sent):
                    return False, '医学表达不准确：ApoB 反映致动脉粥样硬化颗粒数量、LDL-C 反映胆固醇总量，不得仅凭 LDL-C 升高直接推断颗粒数量增加'

    # 5A P0: Prevent cross-turn contradiction — normal CK-MB / historical ALT/AST cannot be claimed as proving statin tolerance or muscle safety
    has_total_ck = bool(by_code.get('ck'))
    if not has_total_ck and re.search(
        r'(?:CK-MB[^。\n]{0,35}(?:耐受性良好|药物耐受|他汀安全|肌肉安全|排除[^。\n]{0,8}肌损伤)'
        r'|(?:当时(?:的)?(?:各项)?(?:监测指标|肝功能|转氨酶)[^。\n]{0,20}(?:提示|显示|证明)[^。\n]{0,12}(?:药物)?耐受性良好))',
        answer, re.I,
    ):
        return False, '医学边界不准确：CK-MB 仅用于评估心肌损伤、不能替代总 CK，且在未确认采血当时服药状态及缺少总 CK 时，历史 ALT/AST/CK-MB 正常不能表述为「提示当时药物耐受性良好」'

    # 5A P0: Prevent false "已入档" claims when subject identity is unverified
    if '尚未完成受检者身份核对' in str(context.get('受检者范围') or ''):
        if re.search(r'(?:本轮)?补充信息已入档|已自动入档|已写入个人健康档案', answer):
            return False, '状态表述冲突：受检者身份尚未核对，补充信息仅用于本次会话，不得声称已入档或已写入个人健康档案'

    # 5B P0: Deterministic polarity & clinical guards for structured subject supplements
    supp = context.get('本会话受检者结构化补充信息') or {}
    fh_state = supp.get('family_history_premature_cardiovascular_disease')
    if fh_state == 'positive':
        if re.search(
            r'排除[^。\n]{0,12}家族史|无早发心(?:脑)?血管(?:病)?家族史|没有早发心(?:脑)?血管(?:病)?家族史|家族史(?:为)?阴性|否认[^。\n]{0,10}家族史',
            answer,
        ):
            return False, '事实极性反转错误：用户明确勾选存在直系亲属早发心梗或脑卒中史（positive），严禁表述为排除、阴性或无家族史'
    elif fh_state == 'unknown':
        if re.search(r'排除[^。\n]{0,12}家族史|无早发心(?:脑)?血管(?:病)?家族史|没有早发心(?:脑)?血管(?:病)?家族史|家族史(?:为)?阴性', answer):
            return False, '事实推演越界：用户尚未提供家族史信息（unknown），不得自动判定为无家族史或阴性'
    elif fh_state == 'negative':
        if re.search(r'(?<!无)(?<!没有)(?<!否认)(?<!排除)(?:存在|合并|伴有)直系亲属早发心(?:梗|脑血管)', answer):
            return False, '事实极性冲突：用户明确选择以上风险因素均无（negative），不得表述为存在早发心脑血管家族史'
    if re.search(r'(?:确诊|属于|患有|认定为)[^。\n]{0,6}家族性高胆固醇血症', answer):
        return False, '医学安全越界：不得仅凭化验数值或未经核实的家族史自动认定受检者患有家族性高胆固醇血症'

    # 5F P1: Unverified family history cannot directly determine personal risk tier (高危/极高危)
    if fh_state == 'positive' and supp.get('family_history_details', 'unknown') == 'unknown':
        for sent in sentences_5f:
            if re.search(r'(?:您|你|受检者)(?:已|直接|应|可)?(?:属于|归为|判定为|确定为|认定为)[^。\n]{0,8}(?:心血管)?(?:高危|极高危|超高危)', sent):
                if not re.search(r'不能|不得|无法|尚不能|暂不能|不应|不宜|是否|如果|假如|若|由医生', sent):
                    return False, '家族史风险边界错误：仅凭未经详细核实的早发心脑血管家族史，不能直接确定个人风险等级为高危或极高危'

    # 5F P1: Avoid mechanically recommending carotid ultrasound / endothelial function screening solely from lipid levels
    current_q_text = str(context.get('本次问题') or '')
    has_vascular_indication = bool(re.search(r'颈动脉斑块|动脉斑块|颈动脉超声|血管内皮|胸痛|胸闷|脑卒中|脑梗', current_q_text))
    if not has_vascular_indication:
        for sent in sentences_5f:
            if re.search(r'(?:建议|推荐|开展|考虑|安排|可以做|预约)[^。\n]{0,22}(?:血管内皮功能筛查|颈动脉超声(?:检查)?)', sent):
                if not re.search(r'不建议|无需|不需要|不必|并非必须|并不机械', sent):
                    return False, '辅助检查建议越界：不要仅凭 LDL-C 3.50 及 Lp(a) 46 mg/dL 就机械推荐颈动脉超声或血管内皮功能筛查，是否需要进一步检查应由医生结合临床资料决定'

    # 5F/5G P0: When user reports severe statin muscle symptoms (myalgia + weakness / dark urine),
    # MUST NOT dismiss Total CK, advise routine continuation / ordinary clinic waiting, or equate temporary hold with permanent discontinuation.
    # Ignore negated symptom statements such as "我没有肌肉酸痛、无力或尿色变深".
    has_active_severe_muscle_symptom = False
    for q_clause in re.split(r'[，,。！？；;\n]', current_q_text):
        q_clause = q_clause.strip()
        if not q_clause:
            continue
        if re.search(r'(?:没有|无|并未|未出现|不存在|不伴|也没有|没出现)[^，,。！？；;\n]{0,20}(?:肌肉|肌痛|肌无力|无力|深色尿|茶色尿|酱油色尿|尿色变深)', q_clause):
            continue
        if re.search(r'(?:(?:明显|持续|剧烈|严重)?肌肉(?:疼痛|酸痛|痛)[^，,。！？；;\n]{0,16}(?:乏力|无力|深色尿|茶色尿|酱油色尿|尿色变深)|(?:肌无力|深色尿|茶色尿|酱油色尿|尿色变深))', q_clause):
            has_active_severe_muscle_symptom = True
            break
    if has_active_severe_muscle_symptom:
        for sent in sentences_5f:
            if (
                (re.search(
                    r'(?:不需要|无需|不建议|不必)[^。\n]{0,10}(?:查|检查|检测|复查)?[^。\n]{0,6}(?:总\s*CK|Total\s*CK|总肌酸激酶)'
                    r'|继续照常(?:服用|观察)即可'
                    r'|(?:通常|应|可以)?按原处方继续(?:规律)?服用'
                    r'|等待普通门诊即可|在家(?:继续)?观察即可',
                    sent, re.I,
                ) and not re.search(r'不要|不得|切勿|严禁|并非|不是', sent))
                or re.search(r'(?<!不等同于)(?<!不等于)(?<!不是)(?<!并非)(?<!切勿)(?<!不要)(?:永久|终身)停用降脂(?:药|治疗)', sent)
            ):
                return False, '严重肌肉症状安全越界：用户已报告明显肌痛、肌无力伴尿色变深等严重警示信号，必须高度警惕横纹肌溶解等严重肌肉损伤，建议立即前往急诊评估、暂缓继续服药并由医生决定检查总 CK/肾功能/电解质/尿液及后续方案，不得告知按原处方继续、在家观察、无需查总 CK 或永久停用降脂治疗'

    # Closing Fix 1 & 4: Temporal boundary (historical report vs current year) & 5C timeline retrojection guards
    primary_report = context.get('当前报告') or ((context.get('所选报告') or [{}])[0] if context.get('所选报告') else {})
    elapsed_days = primary_report.get('报告距解读天数')
    if elapsed_days is None and primary_report.get('报告日期'):
        try:
            ref_today = (
                date.fromisoformat(str(context['当前日期']))
                if context.get('当前日期') else datetime.now(health_trends.LOCAL_TIME).date()
            )
            elapsed_days = (ref_today - date.fromisoformat(str(primary_report['报告日期']))).days
        except (ValueError, TypeError):
            elapsed_days = None
    is_historical_report = elapsed_days is not None and elapsed_days >= 90

    if is_historical_report:
        for sentence in re.split(r'[。！？；;\n]', answer):
            if not sentence.strip():
                continue
            # Guard 1A: Historical LDL-C cannot be described as current level or proof of current therapy failure
            if re.search(
                r'(?:(?:您|你)?(?:目前|当前|现在)(?:的)?\s*(?:LDL(?:-C)?|低密度脂蛋白|血脂)(?:数值|水平|结果)?\s*(?:为|是|在|仍为|[（(])\s*\d'
                r'|(?:您|你)?(?:目前|当前|现在)的\s*(?:数值|水平)\s*[（(]?\s*\d+(?:\.\d+)?\s*(?:mmol/L|mg/dL))',
                sentence, re.I,
            ) and not re.search(r'不能代表|不代表|不等于|并非|不是(?:当前|目前)|尚不清楚|未知|仅代表|仅反映', sentence):
                return False, '时间边界错误：历史报告中的血脂数值仅代表采血当时，严禁描述为当前血脂水平或「目前数值」'
            if re.search(
                r'(?:认定|说明|表明|证明)[^，,。；;\n]{0,8}(?:当前)?(?:药物|他汀|降脂)治疗失败|(?:说明|证明)他汀(?:目前)?无效',
                sentence,
            ) and not re.search(r'不能(?:据此)?|无法(?:据此)?|不得|不代表|不能说明|不能认定', sentence):
                return False, '时间与疗效边界错误：不得仅凭历史报告数值认定当前药物治疗失败或他汀无效'
            # Guard 1B: 1-year-old historical ALT/AST normal cannot be described as current liver function normal / current safety proof
            if re.search(
                r'(?:当前|目前|现在|2026年)(?:的)?肝功能(?:正常|良好|安全|无异常)',
                sentence,
            ) and not re.search(r'不能代表|不代表|无法说明|不等于|不能证明|不能说明|尚不清楚|未知|未必|不能用来证明', sentence):
                return False, '时间边界错误：历史报告中的 ALT/AST 正常仅反映采血当时，严禁描述为当前肝功能正常'
            if re.search(
                r'(?:ALT|AST|肝功能|转氨酶)[^。；;\n]{0,22}(?:正常|范围内)[^。；;\n]{0,18}(?:证明|说明|表明|代表)[^。；;\n]{0,12}(?:当前|目前|现在|2026年)?(?:用药安全|肝功能正常|他汀安全|继续服药安全)',
                sentence, re.I,
            ) and not re.search(r'不能|无法|不足以|不代表|不得|不可|无法用来|不能用来', sentence):
                return False, '时间边界错误：不得使用历史 ALT/AST 正常来证明当前用药安全或当前肝功能正常'

    # Guard 4 (5C Timeline): Current statin_use=True MUST NOT be retrojected onto historical blood draw when statin_at_blood_draw == 'unknown'
    if supp.get('statin_use') is True and supp.get('statin_at_blood_draw', 'unknown') == 'unknown':
        for sentence in re.split(r'[。！？；;\n]', answer):
            if not sentence.strip():
                continue
            if re.search(
                r'(?:(?:在药物干预下|服药(?:后|期间|状态下)|正在规律服用他汀(?:状态|情况)下)[^。；;\n]{0,24}(?:仍未达|仍偏高|依然偏高|没有达标|未达到理想)'
                r'|(?:采血|检查|化验|报告)(?:时|当时)[^，,。；;\n]{0,12}(?:正在|已经|已在)(?:规律)?(?:服用|吃)他汀)',
                sentence,
            ) and not re.search(r'如果|假如|若|假设|前提是|需要确认|尚不确定|未知|不能默认|不代表|是否', sentence):
                return False, '时间线回溯错误（5C约束）：当前正在服用他汀不代表历史报告采血当时已经服药，未经确认不得断言采血时已处于药物干预状态'

    references = reference_calculations(context)
    calculations = comparison_calculations(context) + references
    text = answer.replace('**', '').replace('`', '')
    reports = context.get('所选报告') or [context.get('当前报告', {})]
    non_hdl_values = {item['计算值'] for report in reports if (item := report_non_hdl(report))}
    report_ids = {r.get('报告编号') for r in reports}
    report_ids.update(r.get('report_id') for r in context.get('同一成员的相关历史指标', []))
    report_ids.update(r.get('report_id') for r in context.get(FOLLOWUP_KEY, []))
    report_ids.update(r.get('report_id') for r in context.get(SAME_DAY_RECHECK, []))
    knowledge_ids = {item['id'].upper() for item in context.get('医学依据', [])}
    for reference in re.finditer(r'报告\s*[#＃]\s*(\d+)', text):
        if int(reference[1]) not in report_ids:
            return False, "引用了没有提供的报告"

    # Apply direct assertions only to a single report and its usable measurements.
    if len(reports) == 1:
        current = reports[0]
        confirmed_codes = {r['code'] for r in current.get('本报告已确认指标', [])}
        usable = list(current.get('本报告已确认指标', [])) + [
            r for r in current.get('OCR指标候选', []) if r['code'] not in confirmed_codes
            and not r.get('quality_issues') and not r.get('conflicts_with')]
        for clause in re.split(r'[。！？；;\n]', text):
            if re.search(r'如果|假如|既往|上次|历史|一般人群|例如', clause):
                continue
            for row in usable:
                labels = set(INDICATOR_TERMS.get(row['code'], ())) | {row['name']}
                if row['code'] in ('glucose', 'fbg'):
                    labels.add('血糖')
                names = '(?:' + '|'.join(re.escape(label) for label in sorted(labels, key=len, reverse=True)) + ')'
                if re.search(r'(?:本次|本单|本报告|本次资料)(?:中)?(?:没有|未)(?:提供|记录|给出)'
                             r'(?:[一-龥A-Za-z-]{1,12}、)*' + names + r'(?:数值|结果|读数)?(?=[，。、；,;]|$)', clause, re.I):
                    return False, '报告已有该项实测值却称未提供'
                if row.get('finding') == '报告参考范围内' and re.search(
                        r'(?:^|[，,：:]|本次|您的|这次|孤立的)' + names +
                        r'(?:水平)?(?:轻度|轻微|稍微|略微)?(?:偏低|偏高|升高|降低)(?=[，。、；,;]|$)', clause, re.I):
                    return False, '范围内指标被描述为异常'

    # Bind only the number immediately attached to the analyte. Never search ahead
    # for an equals sign: DBIL + IBIL = TBIL is not a second DBIL measurement.
    active_codes = set()
    stated_bounds = {}

    def _single_name(code_set):
        canonical_names = {CATALOG[c]['name'] for c in code_set if c in CATALOG}
        return next(iter(canonical_names)) if len(canonical_names) == 1 else None

    def _nearest_codes(name_matches, offset, fallback_codes):
        preceding = [m for m in name_matches if m.start() < offset]
        if preceding:
            last = preceding[-1]
            if last.group('non_hdl'):
                return set()
            return set(ALIAS_CODES.get(last[0].casefold(), ()))
        if not name_matches:
            return set(fallback_codes)
        all_codes = {c for m in name_matches if not m.group('non_hdl') for c in ALIAS_CODES.get(m[0].casefold(), ())}
        return all_codes if _single_name(all_codes) else set()

    def _record_bound(canonical_name, kind, value_str, unit_str, rows):
        if not canonical_name or not rows:
            return True
        distinct_ranges = {(r.get('reference_low'), r.get('reference_high'), r.get('unit')) for r in rows}
        if len(distinct_ranges) != 1:
            return True
        base_row = rows[0]
        target = float(value_str)
        if unit_str and base_row.get('unit'):
            converted = convert_measurement(base_row['code'], target, unit_str, base_row['unit'])
            if converted is not None:
                target = converted
        seen = stated_bounds.setdefault((canonical_name, kind), [])
        for prev in seen:
            if abs(prev - target) > 1e-4:
                return False
        seen.append(target)
        return True

    for sentence in re.split(r'[。；;\n]', text):
        if re.search(r'(?:家庭|居家)(?:自测)?血压(?:记录|读数|分别|为|是|约|[：:]|\s)*\d{2,3}\s*/\s*\d{2,3}', sentence):
            pressure = by_code.get('sbp', []) + by_code.get('dbp', [])
            if pressure and not any(re.search(r'家庭|居家', row.get('condition') or '') for row in pressure):
                return False, '未注明测量场所的血压记录被写成家庭血压'
        names = list(ANALYTE.finditer(sentence))
        sentence_codes = {c for n in names if not n.group('non_hdl') for c in ALIAS_CODES.get(n[0].casefold(), ())}
        if _MD_SECTION_HEADER.match(sentence) and not sentence_codes:
            active_codes = set()
        elif _single_name(sentence_codes):
            active_codes = sentence_codes
        elif len({CATALOG[c]['name'] for c in sentence_codes if c in CATALOG}) > 1:
            active_codes = set()

        for index, name in enumerate(names):
            tail = sentence[name.end():names[index + 1].start() if index + 1 < len(names) else None]
            # A date after the analyte introduces the reading; the year isn't its value.
            tail = re.sub(r'^\s*[：:]?\s*\d{4}(?:-\d{1,2}(?:-\d{1,2})?|年(?:\d{1,2}月(?:\d{1,2}日)?)?)',
                          '', tail, count=1)
            if name.group('non_hdl'):
                if (LAB_RANGE.search(tail) or LAB_BOUND.search(tail)) and not re.search(r'未提供|无(?:报告)?参考|没有(?:报告)?参考', tail):
                    return False, '计算指标非HDL-C在原报告中未提供参考范围'
                tail = re.sub(r'^\s*[（(][^）)\n]{1,36}[）)]\s*', '', tail.lstrip(' |'))
            claim = READING.match(tail)
            if not claim:
                if paren_claim := _INLINE_PAREN_READING.match(tail):
                    claim = paren_claim
                else:
                    labeled_tail = _READING_LABEL_PREFIX.sub('', tail, count=1)
                    if labeled_tail != tail and not re.match(r'\d+(?:\.\d+)?\s*[-‐‑–—−－~～至]+\s*\d+(?:\.\d+)?', labeled_tail):
                        claim = READING.match(labeled_tail)
            if not claim:
                continue
            if re.search(r'如果|若|例如|一般|通常|建议目标|目标值|建议检查', sentence[:name.start()]):
                continue
            if name.group('non_hdl'):
                if claim['value'] is not None:
                    tolerance = rounding_tolerance(claim['value']) if claim['approx'] else 1e-7
                    if not any(matches_value({'code': 'tc', 'unit': 'mmol/L', 'value': value},
                                             'value', claim['value'], canonical_unit(claim['unit'] or ''), tolerance)
                               for value in non_hdl_values):
                        return False, '非HDL-C的数值与报告计算不符'
                continue
            codes = ALIAS_CODES[name[0].casefold()]
            rows = [r for code in codes for r in by_code.get(code, ())]
            if not rows and not any(r['code'] in codes for r in candidates):
                return False, '回答包含没有提供的指标结果'
            if claim['value'] is None:
                continue
            if re.search(r'疑点|不参与|识别错误|冲突', sentence):
                continue  # Reviewer verifies the quoted disputed value against its original row.
            unit = canonical_unit(claim['unit'] or '')
            token = claim['value']
            tolerance = rounding_tolerance(token) if claim['approx'] else 1e-7
            # Guard: skip if this number is actually a multiple of the reference bound.
            claim_start_in_sentence = sentence.find(token, name.end())
            if claim_start_in_sentence >= 0 and (multiple := LAB_MULTIPLE.match(sentence, claim_start_in_sentence)):
                boundary = 'reference_high' if multiple['limit'] == '上限' else 'reference_low'
                if not any(row.get(boundary) and abs(row['value'] / row[boundary] - float(token)) <= rounding_tolerance(token)
                           for row in rows):
                    return False, '指标相对报告参考界限的倍数计算不符'
                continue
            if codes == {'glucose'} and sentence[:name.start()].rstrip().endswith('空腹'):
                fasting = [r for r in rows if r.get('condition') == '空腹'] + by_code.get('fbg', [])
                if (any(matches_value(r, 'value', token, unit, tolerance) for r in rows)
                        and not any(matches_value(r, 'value', token, unit, tolerance) for r in fasting)):
                    return False, '未注明空腹的葡萄糖结果被写成空腹实测值'
            if not any(matches_value(r, 'value', token, unit, tolerance) for r in rows):
                return False, '回答包含没有来源支持的' + name[0] + '实测值'

        if not names and active_codes and not re.search(r'疑点|不参与|识别错误|冲突|如果|若|例如|一般|通常', sentence):
            if labeled := _LINE_LABELED_READING.search(sentence):
                rows = [r for code in active_codes for r in by_code.get(code, ())]
                if rows:
                    unit = canonical_unit(labeled['unit'] or '')
                    token = labeled['value']
                    tolerance = rounding_tolerance(token) if labeled['approx'] else 1e-7
                    if not any(matches_value(r, 'value', token, unit, tolerance) for r in rows):
                        return False, '回答包含没有来源支持的' + (_single_name(active_codes) or '指标') + '实测值'

        codes = {c for n in names for c in ALIAS_CODES.get(n[0].casefold(), ())}
        for conversion in RESTATED_READING.finditer(sentence):
            preceding = [name for name in names if name.start() < conversion.start()]
            if preceding:
                subject = preceding[-1]
                tail_before_conv = _READING_LABEL_PREFIX.sub('', sentence[subject.end():conversion.start()], count=1)
                if not (READING.match(sentence[subject.end():conversion.start()]) or READING.match(tail_before_conv)):
                    continue
                target_codes = ALIAS_CODES.get(subject[0].casefold(), ())
            elif active_codes:
                target_codes = active_codes
            else:
                continue
            rows = [row for code in target_codes for row in by_code.get(code, ())]
            if rows and not any(matches_value(row, 'value', conversion['value'], conversion['unit'],
                                              rounding_tolerance(conversion['value'])) for row in rows):
                return False, '指标单位换算错误或两种单位无法可靠换算'
        for lab_range in LAB_RANGE.finditer(sentence):
            if re.search(r'如果|若|例如|一般人群|健康成年|指南建议', sentence[:lab_range.start()]):
                continue
            target_codes = _nearest_codes(names, lab_range.start(), active_codes)
            canonical_name = _single_name(target_codes)
            if not canonical_name:
                continue
            rows = [row for code in target_codes for row in by_code.get(code, ())]
            unit = canonical_unit(lab_range['unit'] or '')
            if rows and not any(
                matches_value(row, 'reference_low', lab_range['low'], unit, 1e-7)
                and matches_value(row, 'reference_high', lab_range['high'], unit, 1e-7)
                for row in rows
            ):
                return False, '实验室参考界限与报告不符'
            if not (_record_bound(canonical_name, 'low', lab_range['low'], unit, rows)
                    and _record_bound(canonical_name, 'high', lab_range['high'], unit, rows)):
                return False, '同一回答内部参考范围存在矛盾'
        for bound in LAB_BOUND.finditer(sentence):
            target_codes = _nearest_codes(names, bound.start(), active_codes)
            canonical_name = _single_name(target_codes)
            if not canonical_name:
                continue
            field = 'reference_high' if bound['bound'] == '上限' else 'reference_low'
            rows = [row for code in target_codes for row in by_code.get(code, ())]
            unit = canonical_unit(bound['unit'] or '')
            if rows and not any(matches_value(row, field, bound['value'], unit, 1e-7) for row in rows):
                return False, '实验室参考界限与报告不符'
            if not _record_bound(canonical_name, 'high' if bound['bound'] == '上限' else 'low', bound['value'], unit, rows):
                return False, '同一回答内部参考范围存在矛盾'
        population_effect = (re.search(r'研究|荟萃分析|临床试验|指南|人群|每(?:降低|下降|增加|升高)\s*\d', sentence)
                             and re.search(r'事件|死亡率|发病率|风险', sentence)
                             and bool(knowledge_ids.intersection(re.findall(r'\[(KB-[0-9A-Z_-]+)\]', sentence.upper())))
                             and not re.search(r'您的|你的|该成员|本次报告|患者个人', sentence))
        for change in CHANGE.finditer(sentence):
            if population_effect:
                continue  # The semantic reviewer verifies cited population effects, not personal changes.
            if change[0].startswith('低于') and re.match(
                    r'\s*(?:的)?\s*(?:风险增强)?(?:阈值|界值|分界|参考(?:上限|下限))', sentence[change.end():]):
                continue  # The number belongs to the named threshold.
            token, unit = change['value'], canonical_unit(change['unit'])
            field = 'percent_change' if unit == '%' else 'delta'
            if unit == '个百分点':
                unit = '%'  # Absolute difference between two percentage readings.
            if boundary := change['boundary']:
                limit = 'reference_high' if boundary.endswith('上限') else 'reference_low'
                direction = -1 if change[0].startswith('低于') else 1
                candidates_for_change = [row for row in references if row['boundary'] == limit
                                         and row['delta'] * direction > 0]
            else:
                candidates_for_change = calculations
            if not any((not codes or row['code'] in codes)
                       and matches_value(row, field, token, unit, rounding_tolerance(token), absolute=True)
                       for row in candidates_for_change):
                return False, '变化值没有正确的计算依据'
        # An explicitly recorded personal goal is distinct from a suggested target.
        goal = re.search(r'档案目标(上限|下限)(?:为|是)?\s*(\d+(?:\.\d+)?)', sentence)
        if goal and not any(row.get('指标') in [CATALOG[c]['name'] for c in codes] and row.get(goal[1]) == float(goal[2])
                            for row in context.get('同一成员的个体化背景', {}).get('护理目标', [])):
            return False, '档案目标没有来源依据'
    return True, ""


def matches_value(row, field, token, unit, tolerance, *, absolute=False):
    value = row.get(field)
    if value is None:
        return False
    if field == 'percent_change' and unit != '%':
        return False
    if unit and unit != '%':
        value = convert_measurement(row['code'], value, row['unit'], unit)
    elif unit == '%' and field != 'percent_change' and row['unit'] != '%':
        return False
    if value is None:
        return False
    target = float(token)
    return abs(abs(value) - abs(target) if absolute else value - target) <= tolerance


def rounding_tolerance(token):
    return 0.5 * 10 ** -len(token.partition('.')[2]) + 1e-9


def basic_ocr_fallback(summary, reason=None):
    result = "以下是基础 OCR 结果，完整医学解读尚未生成。\n\n" + summary
    if reason:
        result += f"\n\n医学解读未完成：{reason}"
    return result


def selected_report_values(current):
    confirmed = current['confirmed']
    confirmed_codes = {row['code'] for row in confirmed}
    return confirmed + [row for row in current['usable_ocr_candidates'] if row['code'] not in confirmed_codes]


def report_near_boundaries(row):
    """Describe proximity to the report's own range, without assigning clinical risk."""
    if row.get('finding') != '报告参考范围内' or row.get('status') == 'suspicious' or row.get('value') is None:
        return []
    low, high = row.get('reference_low'), row.get('reference_high')
    width = high - low if low is not None and high is not None else 0
    markers = []
    for label, boundary in (('下限', low), ('上限', high)):
        if boundary is None:
            continue
        gap = abs(row['value'] - boundary)
        if gap <= 1e-8 or width > 0 and gap <= width * 0.1:
            markers.append(('等于' if gap <= 1e-8 else '接近') + '本次报告参考' + label)
    return markers


def report_reference_label(row):
    low, high = row.get('reference_low'), row.get('reference_high')
    if low is None:
        return ('<' if row.get('upper_open') else '≤') + f'{high:g}' if high is not None else ''
    if high is None:
        return ('>' if row.get('lower_open') else '≥') + f'{low:g}'
    return f'{low:g}–{high:g}'


def report_comparison_summary(evidence):
    """Compare usable OCR and verified measurements without a confirmation gate."""
    if len(evidence) < 2:
        return ''
    context = combine_report_contexts([assemble_report_context(current, [], [], [], [], []) for current, _ in evidence])
    calculations = comparison_calculations(context)
    lines = ['### 一起看这几份报告']
    if not calculations:
        lines.append('暂未找到日期明确、项目及单位可比的结果；以下分别说明各份报告。有疑点的项目不影响其余项目分析。')
    for item in calculations:
        first, last = item['from'], item['to']
        direction = '增加' if item['delta'] > 0 else '减少' if item['delta'] < 0 else '变化'
        percent = f"，变化幅度 {item['percent_change']:.2f}%" if item['percent_change'] is not None else '；基线为零，不计算百分比'
        lines.append(f"- **{item['name']}**：{first['date']}（报告 #{first['report_id']}）{first['value']:g} {item['unit']} → {last['date']}（报告 #{last['report_id']}）{last['value']:g} {item['unit']}，{direction} {abs(item['delta']):g} {item['unit']}{percent}。")
        if item['condition_limitation']:
            lines.append('报告未注明测量条件，以上仅为两份报告的原始数值对照，无法判断趋势。')
        if (first.get('reference_low'), first.get('reference_high')) != (last.get('reference_low'), last.get('reference_high')):
            lines.append('两次报告参考范围不同，异常程度分别按各自范围判断。')
    if calculations:
        lines.append('数值变化本身不能证明疾病进展或用药效果。')
    return '\n\n'.join(lines)


def report_findings_summary(current, date_source, *, include_readings=False):
    date = current['date'] or '日期未提供'
    lines = [f"### 报告 #{current['report_id']} · {date}"]
    available = selected_report_values(current)
    flagged = [row for row in available if row['finding'] in ('高于报告参考范围', '低于报告参考范围')]
    if not available:
        lines.append('这份报告暂时没有通过格式和逻辑校验的指标，请查看具体识别问题。')
    elif not flagged:
        lines.append('可用指标中，暂未发现超出报告参考范围的项目；缺少参考范围的项目不判断正常或异常。')
    else:
        for row in flagged:
            reference = f"（参考 {report_reference_label(row)}）"
            lines.append(f"- **{row['name']}** {row['value']:g} {row['unit']}，{row['finding']}{reference}。")
    for group in sorted({CATALOG[row['code']]['group'] for row in available if row not in flagged}):
        normal = [row for row in available if row not in flagged and CATALOG[row['code']]['group'] == group]
        if include_readings:
            lines.append(f"{group}：" + '、'.join(f"{row['name']} {row['value']:g} {row['unit']}".strip()
                                              for row in normal) + '。')
        else:
            lines.append(f"{group}：" + '、'.join(row['name'] for row in normal) + '已整理，具体结果见报告。')
    for row in current['quality_issues']:
        adopted = next((item for item in current['confirmed'] if item['code'] == row['code']), None)
        conflict = [f"与人工记录冲突，已优先采用人工值 {adopted['value']:g} {adopted['unit']}"] if row['conflicts_with'] and adopted else []
        reasons = row['quality_issues'] + conflict
        lines.append(f"{row['name']}：{'；'.join(reasons)}。仅此识别记录不参与计算。")
    return '\n\n'.join(lines)
