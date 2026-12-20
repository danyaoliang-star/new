"""Deterministic visual summary builders (Mode 1: Report Interpretation, Mode 3: Long-term Analysis)
and contextual follow-up question builders.

All numeric values, units, reference intervals, clinical header notes, tiered targets,
historical comparisons, and authorized background tags come strictly from verified structured
context—never LLM-generated markup. Mode 2 (Daily Health Q&A) intentionally emits no visual card.
"""
import re
from backend.indicator_catalog import CATALOG
from backend.medical_context import comparison_calculations, report_near_boundaries


_SHORT_LABELS = {
    'ldl': 'LDL-C',
    'sdldl': 'sdLDL-C',
    'hdl': 'HDL-C',
    'tc': 'TC',
    'tg': 'TG',
    'lpa': 'Lp(a)',
    'lpa_mg_l': 'Lp(a)',
    'lpa_nmol': 'Lp(a)',
    'apob': 'ApoB',
    'apoa1': 'ApoA-I',
    'apoe': 'ApoE',
    'alt': 'ALT',
    'ast': 'AST',
    'alp': 'ALP',
    'ggt': 'GGT',
    'tbil': 'TBIL',
    'dbil': 'DBIL',
    'ibil': 'IBIL',
    'tba': 'TBA',
    'tp': 'TP',
    'alb': 'ALB',
    'prealb': 'PA',
    'glob': 'GLOB',
    'ag': 'A/G',
    'fbg': 'FBG',
    'glucose': 'GLU',
    'hba1c': 'HbA1c',
    'creatinine': 'Cr',
    'urea': 'Urea',
    'egfr': 'eGFR',
    'ua': 'UA',
    'ckmb': 'CK-MB',
    'ck': 'CK',
    'ldh': 'LDH',
    'k': 'K+',
    'na': 'Na+',
    'cl': 'Cl-',
    'tsh': 'TSH',
    'ft3': 'FT3',
    'ft4': 'FT4',
    'hgb': 'HGB',
    'wbc': 'WBC',
    'neut': 'NEUT#',
    'neut_pct': 'NEUT%',
    'rbc': 'RBC',
    'plt': 'PLT',
    'sbp': 'SBP',
    'dbp': 'DBP',
}

_TWO_DECIMAL_CODES = {'ldl', 'sdldl', 'hdl', 'tc', 'tg', 'non_hdl'}

_CLINICAL_PRIORITY = {
    'ckmb': 8,
    'ck': 9,
    'k': 9,
    'na': 10,
    'ldl': 10,
    'sbp': 10,
    'hba1c': 11,
    'egfr': 11,
    'lpa': 12,
    'lpa_mg_l': 12,
    'lpa_nmol': 12,
    'dbp': 12,
    'fbg': 13,
    'apob': 14,
    'creatinine': 14,
    'sdldl': 15,
    'alt': 15,
    'hgb': 15,
    'glucose': 16,
    'ast': 16,
    'tsh': 16,
    'wbc': 17,
    'neut': 17,
    'neut_pct': 18,
    'tc': 18,
    'plt': 18,
    'ft4': 18,
    'tbil': 19,
    'ft3': 19,
    'tg': 20,
    'dbil': 21,
    'hdl': 22,
    'ggt': 22,
    'ua': 24,
    'urea': 24,
    'ldh': 24,
    'alp': 24,
    'tba': 25,
    'alb': 26,
    'prealb': 27,
    'cl': 27,
    'rbc': 26,
    'tp': 28,
    'glob': 30,
    'ag': 32,
    'ibil': 33,
}

# Neutral, plain-language 1-sentence explanations (strictly non-diagnostic, never assigning risk tiers)
_PLAIN_EXPLANATIONS = {
    ('ldl', 'high'): '与动脉粥样硬化密切相关的胆固醇指标，长期偏高需要重点关注。',
    ('ldl', 'low'): '低于本次实验室参考下限，通常需结合整体营养、用药及既往血脂水平评估。',
    ('lpa', 'high'): '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
    ('lpa_mg_l', 'high'): '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
    ('lpa_nmol', 'high'): '受遗传因素影响较大，升高时需要结合其他心血管危险因素一起评估。',
    ('apob', 'high'): '反映致动脉粥样硬化脂蛋白颗粒总数，升高提示需要重视血脂整体管理。',
    ('sdldl', 'high'): '颗粒较小、更容易沉积于血管壁的 LDL 亚型，升高时建议结合血脂全项关注。',
    ('tc', 'high'): '反映血液中各类胆固醇的总量，偏高时通常需要结合 LDL-C 等分项一起看。',
    ('tg', 'high'): '与日常饮食、体重及代谢状态关系较密切，偏高时建议先核对抽血前是否空腹。',
    ('hdl', 'low'): '常被称为保护性胆固醇，偏低时需要结合其他血脂项及运动、饮食习惯综合关注。',
    ('fbg', 'high'): '反映空腹状态下的血糖水平，偏高时建议确认是否严格空腹，并结合糖化血红蛋白评估。',
    ('fbg', 'low'): '空腹血糖低于参考下限，需结合禁食时间、用药情况及有无心慌出汗等不适判断。',
    ('glucose', 'high'): '反映采血当时的血糖水平，偏高时需先核对是否空腹，并结合糖化血红蛋白等综合看。',
    ('glucose', 'low'): '采血时血糖低于参考下限，需结合禁食时间、用药及有无低血糖不适判断。',
    ('hba1c', 'high'): '反映近 2～3 个月的平均血糖水平，升高提示需要关注近期整体糖代谢状况。',
    ('alt', 'high'): '主要反映肝细胞是否受到刺激，常见影响因素包括脂肪肝、饮酒、作息或药物。',
    ('ast', 'high'): '存在于肝脏和肌肉组织中，升高时需结合 ALT 等肝功指标及近期运动情况一起看。',
    ('ggt', 'high'): '与胆道系统及饮酒、代谢因素关系密切，升高时建议结合其他肝功指标综合判断。',
    ('alp', 'high'): '与肝胆及骨骼代谢相关，升高时需结合 GGT、胆红素等指标一起评估。',
    ('tbil', 'high'): '反映胆红素整体代谢水平，轻度偏高可能受空腹、疲劳或胆道因素影响，需结合肝酶看。',
    ('dbil', 'high'): '反映结合胆红素排泄情况，轻度升高需结合总胆红素、GGT 及 ALP 综合判断。',
    ('ibil', 'high'): '反映未结合胆红素代谢水平，轻度偏高需结合总胆红素与既往变化趋势查看。',
    ('tba', 'high'): '反映肝脏对胆汁酸的代谢和排泄情况，需结合空腹状态及其他肝功指标一起看。',
    ('tp', 'low'): '反映血液中蛋白质总量，偏低时需结合白蛋白、球蛋白及营养状况综合看。',
    ('tp', 'high'): '反映血液中蛋白质总量，偏高时需结合白蛋白与球蛋白分项一起看。',
    ('alb', 'low'): '反映肝脏合成功能与营养状态，偏低时需结合总蛋白及近期饮食、基础情况评估。',
    ('glob', 'low'): '反映免疫与蛋白代谢状态，轻度偏低常需结合总蛋白、白蛋白及复查变化一起看。',
    ('glob', 'high'): '与免疫球蛋白及慢性炎症状态相关，升高时需结合白蛋白与其他检查综合评估。',
    ('ag', 'high'): '白蛋白与球蛋白的比值，本身不是独立疾病信号，需结合两者的原值一起看。',
    ('ag', 'low'): '白蛋白与球蛋白的比值，本身不是独立疾病信号，需结合两者的原值一起看。',
    ('creatinine', 'high'): '反映肾脏排出代谢废物的能力，也受肌肉量和饮食影响，需结合 eGFR 与既往结果看。',
    ('egfr', 'low'): '用于估算肾脏滤过功能，偏低时需结合肌酐、尿检及既往趋势由医生综合评估。',
    ('ua', 'high'): '反映体内嘌呤代谢水平，长期偏高与痛风及代谢风险相关，需结合有无关节不适关注。',
    ('ckmb', 'high'): '与心肌或骨骼肌损伤有关，若伴胸闷、胸痛等不适需尽快线下就医核实。',
    ('hgb', 'low'): '反映血液携氧能力，偏低常见于不同原因引起的贫血，需结合血常规其他项进一步评估。',
    ('wbc', 'high'): '与机体免疫和炎症反应相关，单次轻度波动可能受感染、应激或用药影响。',
    ('wbc', 'low'): '反映白细胞数量，偏低可能受病毒感染、药物或个体基线差异影响，需结合复查判断。',
    ('neut', 'high'): '中性粒细胞是白细胞主要亚群，升高常与急性细菌感染、炎症或应激反应相关，需结合白细胞及症状综合评估。',
    ('neut', 'low'): '中性粒细胞计数偏低可能受病毒感染、药物或免疫因素影响，需结合白细胞总数与复查情况评估。',
    ('neut_pct', 'high'): '反映中性粒细胞在白细胞中的比例，偏高需结合中性粒细胞绝对值、白细胞总数及临床症状一起看。',
    ('neut_pct', 'low'): '反映中性粒细胞比例，偏低需结合绝对值、淋巴细胞比例及近期感染/用药史综合评估。',
    ('plt', 'high'): '与凝血和止血功能有关，偏离参考范围时需结合血常规其他项及复查情况评估。',
    ('plt', 'low'): '与凝血和止血功能有关，偏低时需留意有无皮肤瘀斑或出血倾向，并遵医嘱复核。',
    ('tsh', 'high'): '反映甲状腺功能调节状态，升高时需结合 FT3、FT4 一起判断甲状腺功能。',
    ('tsh', 'low'): '反映甲状腺功能调节状态，偏低时需结合 FT3、FT4 一起判断甲状腺功能。',
    ('ft4', 'high'): '反映游离甲状腺激素水平，需结合 TSH、FT3 及有无心慌、怕热等症状一起看。',
    ('ft4', 'low'): '反映游离甲状腺激素水平，需结合 TSH、FT3 及有无乏力、怕冷等症状一起看。',
    ('sbp', 'high'): '反映动脉收缩压水平，单次偏高易受情绪与活动影响，建议结合规范多次测量评估。',
    ('dbp', 'high'): '反映动脉舒张压水平，单次偏高易受测量状态影响，建议结合规范多次测量评估。',
}

# Codes where a lower value generally moves toward normal when previously elevated
_LOWER_IS_IMPROVEMENT = {
    'ldl', 'sdldl', 'tc', 'tg', 'lpa', 'lpa_mg_l', 'lpa_nmol', 'apob',
    'fbg', 'glucose', 'hba1c', 'alt', 'ast', 'alp', 'ggt', 'tbil', 'dbil', 'ibil', 'tba',
    'creatinine', 'ua', 'sbp', 'dbp', 'ckmb',
}
_HIGHER_IS_IMPROVEMENT = {'hdl', 'egfr'}

_OP_TEXT = {
    '<': '低于',
    '<=': '不超过',
    '>': '高于',
    '>=': '不低于',
}


def _fmt_num(val, code='', *, keep_two_decimals=False):
    if val is None or isinstance(val, bool):
        return ''
    if isinstance(val, (int, float)):
        fval = float(val)
        if keep_two_decimals and code in _TWO_DECIMAL_CODES and fval != 0:
            return f'{fval:.2f}'
        if fval.is_integer() and abs(fval) >= 10:
            return str(int(fval))
        if fval == 0:
            return '0'
        text = f'{fval:.2f}'.rstrip('0').rstrip('.')
        return text
    return str(val)


def _fmt_signed(val, code=''):
    if val is None or isinstance(val, bool):
        return ''
    fval = float(val)
    sign = '+' if fval > 0 else ('-' if fval < 0 else '')
    return f'{sign}{_fmt_num(abs(fval), code, keep_two_decimals=code in _TWO_DECIMAL_CODES)}'


def _fmt_signed_pct(pct):
    if pct is None or isinstance(pct, bool):
        return ''
    fval = float(pct)
    sign = '+' if fval > 0 else ('-' if fval < 0 else '')
    return f'{sign}{abs(fval):.1f}%'


def _fmt_ref(row):
    low, high = row.get('reference_low'), row.get('reference_high')
    unit = row.get('unit') or ''
    if low is not None and high is not None:
        base = f'{_fmt_num(low)}–{_fmt_num(high)}'
        return f'{base} {unit}'.strip()
    if high is not None:
        return f'< {_fmt_num(high)} {unit}'.strip()
    if low is not None:
        return f'> {_fmt_num(low)} {unit}'.strip()
    return ''


def _fmt_ref_compact(row):
    low, high = row.get('reference_low'), row.get('reference_high')
    if low is not None and high is not None:
        return f'{_fmt_num(low)}–{_fmt_num(high)}'
    if high is not None:
        return f'< {_fmt_num(high)}'
    if low is not None:
        return f'> {_fmt_num(low)}'
    return ''


def _is_high(finding):
    return bool(re.search(r'高于|偏高|升高', finding or ''))


def _is_low(finding):
    return bool(re.search(r'低于|偏低|降低', finding or ''))


def _is_abnormal(finding):
    return _is_high(finding) or _is_low(finding) or '异常' in (finding or '')


def _plain_explanation(code, direction):
    hit = _PLAIN_EXPLANATIONS.get((code, direction))
    if hit:
        return hit
    if direction == 'high':
        return '高于本次实验室参考范围，建议结合同组其他指标及个人健康背景综合评估。'
    return '低于本次实验室参考范围，单次偏离需结合同组指标与复查情况综合判断。'


def _trend_tone(code, delta, to_finding):
    if delta == 0:
        return 'muted'
    if _is_abnormal(to_finding):
        if code in _LOWER_IS_IMPROVEMENT:
            return 'danger' if delta > 0 else 'ok'
        if code in _HIGHER_IS_IMPROVEMENT:
            return 'ok' if delta > 0 else 'danger'
        return 'warn'
    # Latest reading is within reference range
    if code in _LOWER_IS_IMPROVEMENT and delta < 0:
        return 'ok'
    if code in _HIGHER_IS_IMPROVEMENT and delta > 0:
        return 'ok'
    return 'muted'


def _collect_rows(report_block):
    """Deduplicate confirmed + OCR readings for one report, preferring confirmed."""
    confirmed = list(report_block.get('本报告已确认指标') or ())
    ocr = list(report_block.get('OCR指标候选') or ())
    chosen = []
    seen_codes = set()
    for row in confirmed + ocr:
        code = row.get('code')
        if not code or row.get('status') == 'suspicious' or row.get('quality_issues'):
            continue
        if code in seen_codes:
            continue
        seen_codes.add(code)
        chosen.append(row)
    return chosen


def _unit_group_key(unit):
    return re.sub(r'\s+', '', str(unit or '')).replace('µ', 'μ').lower()


def _collect_grouped_rows(report_block):
    """Group clean confirmed + OCR readings by (code, unit) while preserving EVERY distinct report_id and date.

    - Within the same (report_id, code, unit), confirmed overrides OCR.
    - Across different report_ids or dates with the SAME (code, unit), all raw readings are retained
      in `source_readings` (never deleted or overwritten).
    - Readings with DIFFERENT units (e.g. mg/L vs nmol/L, mmol/L vs mg/dL) are NEVER merged.
    """
    default_rid = report_block.get('报告编号')
    default_date = report_block.get('报告日期')
    confirmed = list(report_block.get('本报告已确认指标') or ())
    ocr = list(report_block.get('OCR指标候选') or ())

    seen_per_report = set()
    groups = {}
    group_order = []

    for row in confirmed + ocr:
        code = row.get('code')
        if not code or row.get('status') == 'suspicious' or row.get('quality_issues'):
            continue
        rid = row.get('report_id') if row.get('report_id') is not None else default_rid
        rdate = row.get('date') or default_date
        unit = row.get('unit') or ''
        ukey = _unit_group_key(unit)
        per_report_sig = (rid, code, ukey)
        if per_report_sig in seen_per_report:
            continue
        seen_per_report.add(per_report_sig)
        enriched = dict(row)
        enriched['report_id'] = rid
        enriched['date'] = rdate
        gkey = (code, ukey)
        if gkey not in groups:
            groups[gkey] = []
            group_order.append(gkey)
        groups[gkey].append(enriched)

    result = []
    for gkey in group_order:
        items = groups[gkey]
        # Order newest confirmed date first, then highest report_id
        items_sorted = sorted(
            items,
            key=lambda r: (1 if r.get('date') else 0, r.get('date') or '', r.get('report_id') or 0),
            reverse=True,
        )
        # Prefer latest abnormal if any date in this group is abnormal so abnormal results are never hidden
        primary = next((r for r in items_sorted if _is_abnormal(r.get('finding') or '')), items_sorted[0])
        code = primary.get('code') or ''
        source_readings = [
            {
                'report_id': r.get('report_id'),
                'date': r.get('date') or None,
                'value': _fmt_num(r.get('value'), code, keep_two_decimals=True),
                'unit': r.get('unit') or '',
                'reference': _fmt_ref_compact(r) or '—',
                'finding': r.get('finding') or '',
                'abnormal': _is_abnormal(r.get('finding') or ''),
            }
            for r in items_sorted
        ]
        distinct_dates = {sr['date'] for sr in source_readings if sr['date']}
        primary_out = dict(primary)
        primary_out['_source_readings'] = source_readings
        primary_out['_multi_date'] = len(distinct_dates) > 1
        primary_out['_date_unconfirmed'] = any(not sr['date'] for sr in source_readings)
        primary_out['_distinct_values'] = len({(sr['value'], sr['unit']) for sr in source_readings}) > 1
        result.append(primary_out)
    return result


def _resolve_report_block(context):
    """Return (report_block, source_report_count, report_ids, has_unconfirmed_date, distinct_dates).

    Preserves every row's exact `report_id` and `date` across multi-report selections so
    different dates and units are never silently dropped or merged.
    """
    single = context.get('当前报告')
    if isinstance(single, dict):
        rid = single.get('报告编号')
        rdate = single.get('报告日期')
        dates = [rdate] if rdate else []
        return single, 1, ({rid} if rid is not None else set()), (not bool(rdate)), dates

    selected = [r for r in (context.get('所选报告') or ()) if isinstance(r, dict)]
    if not selected:
        return None, 0, set(), True, []

    distinct_dates = sorted({r.get('报告日期') for r in selected if r.get('报告日期')})
    has_unconfirmed_date = any(not r.get('报告日期') for r in selected)

    merged_confirmed = []
    merged_ocr = []
    merged_targets = []
    merged_derived = []
    merged_notes = []
    seen_derived = set()
    seen_notes = set()
    report_ids = set()

    for block in selected:
        rid = block.get('报告编号')
        rdate = block.get('报告日期')
        if rid is not None:
            report_ids.add(rid)
        for row in block.get('本报告已确认指标') or ():
            merged_confirmed.append({**row, 'report_id': row.get('report_id') if row.get('report_id') is not None else rid, 'date': row.get('date') or rdate})
        for row in block.get('OCR指标候选') or ():
            merged_ocr.append({**row, 'report_id': row.get('report_id') if row.get('report_id') is not None else rid, 'date': row.get('date') or rdate})
        merged_targets.extend(block.get('报告附带参考目标') or ())
        for calc in block.get('派生计算指标') or ():
            sig = (calc.get('code') or '', calc.get('name') or '', calc.get('value'))
            if sig not in seen_derived:
                seen_derived.add(sig)
                merged_derived.append(calc)
        note = (block.get('原件临床备注') or '').strip()
        if note and note not in seen_notes:
            seen_notes.add(note)
            merged_notes.append(note)

    merged = {
        '报告编号': selected[0].get('报告编号'),
        '报告日期': distinct_dates[0] if (len(distinct_dates) == 1 and not has_unconfirmed_date) else None,
        '本报告已确认指标': merged_confirmed,
        'OCR指标候选': merged_ocr,
        '报告附带参考目标': merged_targets,
        '派生计算指标': merged_derived,
        '原件临床备注': '；'.join(merged_notes),
    }
    return merged, len(selected), report_ids, has_unconfirmed_date, distinct_dates


def _build_history_links(context, current_report_ids, current_date):
    """Build deterministic verified previous->current comparison records for one report (or same-batch screenshots)."""
    if isinstance(current_report_ids, int):
        current_report_ids = {current_report_ids}
    elif not current_report_ids:
        current_report_ids = set()
    by_code = {}
    changes = []
    try:
        calcs = comparison_calculations(context)
    except Exception:
        calcs = []
    # Prefer the most recent prior point comparing directly into the current report
    candidates = []
    for calc in calcs:
        src = calc.get('from') or {}
        dst = calc.get('to') or {}
        if not src.get('date') or not dst.get('date') or src.get('date') == dst.get('date'):
            continue
        if current_report_ids and dst.get('report_id') not in current_report_ids:
            if current_date and dst.get('date') != current_date:
                continue
        candidates.append(calc)
    # Sort so latest prior date wins per code
    candidates.sort(key=lambda c: (c['from'].get('date') or '', c['to'].get('date') or ''), reverse=True)
    for calc in candidates:
        code = calc.get('code') or ''
        if not code or code in by_code:
            continue
        src, dst = calc['from'], calc['to']
        delta = calc.get('delta', 0)
        pct = calc.get('percent_change')
        unit = calc.get('unit') or dst.get('unit') or ''
        to_finding = dst.get('finding') or ''
        entry = {
            'code': code,
            'short': _SHORT_LABELS.get(code, ''),
            'name': calc.get('name') or CATALOG.get(code, {}).get('name') or code,
            'prev_date': src.get('date') or '',
            'prev_value': _fmt_num(src.get('value'), code, keep_two_decimals=True),
            'curr_date': dst.get('date') or '',
            'curr_value': _fmt_num(dst.get('value'), code, keep_two_decimals=True),
            'unit': unit,
            'delta': _fmt_signed(delta, code),
            'percent': _fmt_signed_pct(pct),
            'direction': 'up' if delta > 0 else ('down' if delta < 0 else 'flat'),
            'tone': _trend_tone(code, delta, to_finding),
            'curr_abnormal': _is_abnormal(to_finding),
            'condition_limitation': bool(calc.get('condition_limitation')),
            'method_limitation': bool(calc.get('method_limitation')),
        }
        by_code[code] = entry
        changes.append(entry)
    changes.sort(key=lambda item: (
        0 if item['curr_abnormal'] else 1,
        0 if item['tone'] in ('danger', 'ok') else 1,
        _CLINICAL_PRIORITY.get(item['code'], 50),
    ))
    return by_code, changes[:6]


def build_report_visual(prepared):
    """Build deterministic Mode 1 (single report) or Mode 3 (multi-report comparison) visual summary."""
    if not prepared:
        return None
    if prepared.kind == 'report_comparison':
        return build_longterm_visual_from_prepared(prepared)
    if prepared.kind not in ('report_interpretation', 'pasted_interpretation'):
        return None
    context = prepared.context or {}
    report_block, source_count, current_report_ids, has_unconfirmed_date, distinct_dates = _resolve_report_block(context)
    if not isinstance(report_block, dict):
        return None
    rows = _collect_grouped_rows(report_block)
    if not rows:
        return None

    report_id = report_block.get('报告编号')
    report_date = report_block.get('报告日期')

    # Verified historical comparisons (strictly gated by subject_verified AND confirmed dates; never infer trend on undated reports)
    history_by_code = {}
    history_changes = []
    if prepared.subject_verified and context.get('同一成员的相关历史指标') and not has_unconfirmed_date:
        history_by_code, history_changes = _build_history_links(context, current_report_ids, report_date)

    # Map printed risk targets by indicator code or name
    target_map = {}
    for entry in report_block.get('报告附带参考目标') or ():
        ind = entry.get('指标') or entry.get('indicator') or ''
        code_key = entry.get('code') or ''
        items = []
        for t in (entry.get('分级目标') or entry.get('targets') or ()):
            tier = t.get('风险层级') or t.get('tier') or ''
            raw_op = t.get('运算符') or t.get('operator') or ''
            op = _OP_TEXT.get(raw_op, raw_op)
            raw_val = t.get('目标值') if t.get('目标值') is not None else t.get('value')
            val = _fmt_num(raw_val)
            unit = t.get('单位') or t.get('unit') or ''
            if tier and val:
                items.append({'tier': tier, 'target': f'{op} {val} {unit}'.strip()})
        if items:
            if ind:
                target_map[ind] = items
            if code_key:
                target_map[code_key] = items

    # Near-boundary map for subtle amber badges (e.g. TC 5.15 vs 5.20 -> 接近上限)
    near_map = {}
    for row in rows:
        markers = report_near_boundaries(row)
        if markers and row.get('code'):
            near_map[row['code']] = markers[0]

    # Build abnormal hero cards, sorted by clinical priority
    abnormal_cards = []
    for row in rows:
        finding = row.get('finding') or ''
        if not _is_abnormal(finding):
            continue
        code = row.get('code') or ''
        name = row.get('name') or CATALOG.get(code, {}).get('name') or code
        short = _SHORT_LABELS.get(code, '')
        unit = row.get('unit') or ''
        val_str = _fmt_num(row.get('value'), code, keep_two_decimals=True)
        direction = 'high' if _is_high(finding) else 'low'
        status_label = '高于参考范围' if code.startswith('lpa') and direction == 'high' else ('偏高' if direction == 'high' else '偏低')
        equivalent = ''
        if code == 'lpa' and unit.lower() == 'mg/dl' and isinstance(row.get('value'), (int, float)):
            equivalent = f'等价质量浓度 {_fmt_num(row["value"] * 10)} mg/L'
        elif code == 'lpa_mg_l' and unit.lower() == 'mg/l' and isinstance(row.get('value'), (int, float)):
            equivalent = f'等价 {_fmt_num(row["value"] / 10)} mg/dL'
        hist_key = 'lpa' if code == 'lpa_mg_l' else code
        source_readings = row.get('_source_readings') or []
        date_unconfirmed = bool(row.get('_date_unconfirmed'))
        multi_date = bool(row.get('_multi_date'))
        hist = None if (date_unconfirmed or multi_date) else history_by_code.get(hist_key)
        abnormal_cards.append({
            'code': code,
            'name': name,
            'short': short,
            'value': val_str,
            'unit': unit,
            'status': status_label,
            'direction': direction,
            'reference': _fmt_ref(row),
            'explanation': _plain_explanation(code, direction),
            'equivalent': equivalent,
            'targets': target_map.get(code) or target_map.get(name, []),
            'history': hist,
            'report_id': row.get('report_id'),
            'source_readings': source_readings,
            'multi_date': multi_date,
            'date_unconfirmed': date_unconfirmed,
            'distinct_values': bool(row.get('_distinct_values')),
            '_order': _CLINICAL_PRIORITY.get(code, 50),
        })

    abnormal_cards.sort(key=lambda card: card['_order'])
    for idx, card in enumerate(abnormal_cards):
        card.pop('_order', None)
        card['priority'] = 'primary' if idx < 3 else 'secondary'

    # Group non-abnormal readings cleanly for Section 3 ("其他检查结果").
    # Abnormal indicators are already prominently displayed in Section 1 cards and must NOT be
    # duplicated or hidden inside collapsible groups.
    abnormal_groups = {
        (CATALOG.get(card['code'], {}).get('group') or '其他检查')
        for card in abnormal_cards
    }
    grouped = {}
    group_order = []
    for row in rows:
        finding = row.get('finding') or ''
        if _is_abnormal(finding):
            continue
        code = row.get('code') or ''
        info = CATALOG.get(code, {})
        base_grp = info.get('group') or '其他检查'
        grp = f'{base_grp}其余项' if base_grp in abnormal_groups else base_grp
        if grp not in grouped:
            grouped[grp] = []
            group_order.append(grp)
        name = row.get('name') or info.get('name') or code
        short = _SHORT_LABELS.get(code, '')
        display_name = f'{name} ({short})' if short and short.lower() not in name.lower() else name
        if code in near_map:
            badge, tone = ('接近上限' if '上' in near_map[code] else '接近下限'), 'warn'
        elif '参考范围内' in finding:
            badge, tone = '正常', 'ok'
        else:
            badge, tone = '已记录', 'muted'
        grouped[grp].append({
            'code': code,
            'name': display_name,
            'value': _fmt_num(row.get('value'), code, keep_two_decimals=True),
            'unit': row.get('unit') or '',
            'reference': _fmt_ref_compact(row) or '—',
            'badge': badge,
            'tone': tone,
            'report_id': row.get('report_id'),
            'source_readings': row.get('_source_readings') or [],
            'multi_date': bool(row.get('_multi_date')),
        })

    # Append backend-derived calculations (e.g. non-HDL-C) into the lipids remainder group with explicit label
    for calc in report_block.get('派生计算指标') or ():
        cname = calc.get('name') or ''
        if not cname:
            continue
        base_target = '血脂' if 'HDL' in cname.upper() or '胆固醇' in cname else (group_order[0] if group_order else '计算指标')
        target_grp = f'{base_target}其余项' if base_target in abnormal_groups else base_target
        if target_grp not in grouped:
            grouped[target_grp] = []
            group_order.append(target_grp)
        grouped[target_grp].append({
            'code': calc.get('code') or 'derived',
            'name': f'{cname}（计算值）',
            'value': _fmt_num(calc.get('value'), 'non_hdl', keep_two_decimals=True),
            'unit': calc.get('unit') or '',
            'reference': '原报告未提供',
            'badge': '计算值',
            'tone': 'muted',
        })

    groups_out = []
    for grp in group_order:
        items = grouped[grp]
        warn_count = sum(1 for it in items if it['tone'] == 'warn')
        summary_status = (
            f'均在范围内 · {warn_count} 项接近边界' if warn_count
            else '参考范围内' if len(items) == 1
            else '整体正常'
        )
        groups_out.append({
            'name': grp,
            'all_normal': True,
            'abnormal_count': 0,
            'warn_count': warn_count,
            'summary_status': summary_status,
            'count': len(items),
            'items': items,
        })
    # Keep pure normal systems first, remainder panel after
    groups_out.sort(key=lambda g: (1 if g['name'].endswith('其余项') else 0))

    result = {
        'version': 'gpt-visual-v2',
        'mode': 'report',
        'report_id': report_id,
        'date': report_date,
        'clinical_note': report_block.get('原件临床备注') or '',
        'subject_verified': bool(prepared.subject_verified),
        'all_normal': len(abnormal_cards) == 0,
        'total_count': len(rows),
        'abnormal_count': len(abnormal_cards),
        'abnormal': abnormal_cards,
        'history_changes': history_changes,
        'groups': groups_out,
    }
    if source_count > 1:
        result['source_report_count'] = source_count
        result['source_report_ids'] = sorted(current_report_ids)
        if distinct_dates:
            result['dates'] = distinct_dates
        if has_unconfirmed_date:
            result['has_unconfirmed_date'] = True
    return result


def _extract_context_tags(background):
    """Build compact verified context tags (medications, risk factors, follow-ups) for Mode 3."""
    if not isinstance(background, dict):
        return []
    tags = []
    seen = set()

    for med in (background.get('用药计划') or ())[:4]:
        name = med.get('名称') or med.get('title') or med.get('name') or ''
        if not name:
            continue
        key = ('med', name)
        if key in seen:
            continue
        seen.add(key)
        tags.append({
            'kind': 'medication',
            'label': name,
            'meta': '用药计划（非已服药证明）',
        })

    for fact in (background.get('结构化健康事实') or ())[:6]:
        fname = fact.get('name') or fact.get('名称') or ''
        if not fname:
            continue
        subject = fact.get('subject') or ''
        when = fact.get('occurred_on') or ''
        key = ('fact', fname)
        if key in seen:
            continue
        seen.add(key)
        meta_parts = [p for p in (subject, when) if p]
        tags.append({
            'kind': 'risk',
            'label': fname,
            'meta': ' · '.join(meta_parts) if meta_parts else '健康档案记录',
        })

    for fu in (background.get('复查事项') or ())[:3]:
        title = fu.get('名称') or fu.get('title') or ''
        due = fu.get('计划日期') or fu.get('due_date') or ''
        if not title:
            continue
        key = ('fu', title, due)
        if key in seen:
            continue
        seen.add(key)
        tags.append({
            'kind': 'followup',
            'label': title,
            'meta': f'计划日期 {due}' if due else '已登记复查计划',
        })

    return tags[:8]


def _build_longterm_trends(calcs):
    """Convert backend comparison_calculations into deterministic Mode 3 trend cards."""
    by_code = {}
    for calc in calcs or ():
        src = calc.get('from')
        dst = calc.get('to')
        if not isinstance(src, dict) or not isinstance(dst, dict):
            continue
        code = calc.get('code') or ''
        src_date, dst_date = src.get('date') or '', dst.get('date') or ''
        if not code or not src_date or not dst_date or src_date == dst_date:
            continue
        # Keep the widest span (earliest -> latest) per indicator code
        prev = by_code.get(code)
        if prev:
            prev_span = (prev['from'].get('date') or '', prev['to'].get('date') or '')
            if (src_date, dst_date) <= prev_span and dst_date <= prev_span[1]:
                continue
        by_code[code] = calc

    trends = []
    for code, calc in by_code.items():
        src, dst = calc['from'], calc['to']
        delta = calc.get('delta', 0)
        pct = calc.get('percent_change')
        unit = calc.get('unit') or dst.get('unit') or ''
        to_finding = dst.get('finding') or ''
        latest_abnormal = _is_abnormal(to_finding)
        latest_status = (
            '升高' if _is_high(to_finding) and code.startswith('lpa')
            else '偏高' if _is_high(to_finding)
            else '偏低' if _is_low(to_finding)
            else '参考范围内' if '参考范围内' in to_finding
            else '已记录'
        )
        trends.append({
            'code': code,
            'short': _SHORT_LABELS.get(code, ''),
            'name': calc.get('name') or CATALOG.get(code, {}).get('name') or code,
            'unit': unit,
            'from_date': src.get('date') or '',
            'from_value': _fmt_num(src.get('value'), code, keep_two_decimals=True),
            'to_date': dst.get('date') or '',
            'to_value': _fmt_num(dst.get('value'), code, keep_two_decimals=True),
            'delta': _fmt_signed(delta, code),
            'percent': _fmt_signed_pct(pct),
            'direction': 'up' if delta > 0 else ('down' if delta < 0 else 'flat'),
            'tone': _trend_tone(code, delta, to_finding),
            'latest_status': latest_status,
            'latest_abnormal': latest_abnormal,
            'reference': _fmt_ref(dst),
            'condition_limitation': bool(calc.get('condition_limitation')),
            'method_limitation': bool(calc.get('method_limitation')),
            '_order': (0 if latest_abnormal else 1, 0 if delta != 0 else 1, _CLINICAL_PRIORITY.get(code, 50)),
        })

    trends.sort(key=lambda t: t['_order'])
    for item in trends:
        item.pop('_order', None)
    return trends[:8]


def build_longterm_visual_from_prepared(prepared):
    """Build Mode 3 (Long-term / Multi-report Comparison) visual summary from PreparedReportAnalysis."""
    context = prepared.context or {}
    calcs = comparison_calculations(context)
    trends = _build_longterm_trends(calcs)
    reports = context.get('所选报告') or ([context['当前报告']] if isinstance(context.get('当前报告'), dict) else [])
    dates = sorted({r.get('报告日期') for r in reports if r.get('报告日期')}
                   | {t['from_date'] for t in trends if t.get('from_date')}
                   | {t['to_date'] for t in trends if t.get('to_date')})
    context_tags = _extract_context_tags(context.get('同一成员的个体化背景')) if prepared.subject_verified else []
    if not trends and not context_tags:
        return None
    date_span = f'{dates[0]} → {dates[-1]}' if len(dates) >= 2 else (dates[0] if dates else '')
    return {
        'version': 'gpt-visual-v2',
        'mode': 'longterm',
        'title': '长期健康与指标趋势分析',
        'date_span': date_span,
        'latest_date': dates[-1] if dates else '',
        'dates': dates,
        'subject_verified': bool(prepared.subject_verified),
        'trends': trends,
        'context_tags': context_tags,
        'has_condition_limitation': any(t.get('condition_limitation') or t.get('method_limitation') for t in trends),
    }


def build_longterm_visual(indicators, raw_calculations, background, *, synthesis_request=False):
    """Build Mode 3 (Long-term Health Analysis) visual summary for grounded_chat_reply.

    Returns None for Mode 2 (ordinary daily health Q&A) so chat replies are never forced into cards.
    """
    rows = list(indicators or ())
    calcs = list(raw_calculations or ())
    if not synthesis_request and not calcs:
        return None
    # Enrich id-based calculations if `from`/`to` were serialized as IDs
    by_id = {row.get('id'): row for row in rows if isinstance(row, dict) and row.get('id')}
    hydrated_calcs = []
    for calc in calcs:
        src = calc.get('from')
        dst = calc.get('to')
        if not isinstance(src, dict):
            src = by_id.get(src)
        if not isinstance(dst, dict):
            dst = by_id.get(dst)
        if isinstance(src, dict) and isinstance(dst, dict):
            hydrated_calcs.append({**calc, 'from': src, 'to': dst})

    trends = _build_longterm_trends(hydrated_calcs)
    dates = sorted({row.get('date') for row in rows if isinstance(row, dict) and row.get('date')}
                   | {t['from_date'] for t in trends if t.get('from_date')}
                   | {t['to_date'] for t in trends if t.get('to_date')})
    context_tags = _extract_context_tags(background)

    # Strict Mode 2 guard: require real longitudinal trends OR explicit synthesis with dated/background data
    if not trends and not (synthesis_request and (len(dates) >= 2 or context_tags)):
        return None

    date_span = f'{dates[0]} → {dates[-1]}' if len(dates) >= 2 else (dates[0] if dates else '')
    return {
        'version': 'gpt-visual-v2',
        'mode': 'longterm',
        'title': '长期健康与趋势分析',
        'date_span': date_span,
        'latest_date': dates[-1] if dates else '',
        'dates': dates,
        'subject_verified': True,
        'trends': trends,
        'context_tags': context_tags,
        'has_condition_limitation': any(t.get('condition_limitation') or t.get('method_limitation') for t in trends),
    }


_SYSTEM_CODES = {
    'lipid': {'ldl', 'lpa', 'lpa_mg_l', 'lpa_nmol', 'tc', 'tg', 'hdl', 'apob', 'sdldl'},
    'glucose': {'fbg', 'glucose', 'hba1c'},
    'liver': {'alt', 'ast', 'alp', 'ggt', 'tbil', 'dbil', 'ibil', 'tba', 'alb', 'prealb'},
    'kidney': {'creatinine', 'egfr', 'ua', 'urea'},
    'cbc': {'wbc', 'neut', 'neut_pct', 'hgb', 'rbc', 'plt'},
    'thyroid': {'tsh', 'ft3', 'ft4'},
    'bp': {'sbp', 'dbp'},
}
_PRIMARY_LIPID_CODES = {'ldl', 'lpa', 'lpa_mg_l', 'lpa_nmol', 'tc', 'hdl', 'apob', 'sdldl'}
_SYSTEM_LABELS = {
    'lipid': '血脂',
    'glucose': '血糖',
    'liver': '肝功能',
    'kidney': '肾功能',
    'cbc': '血常规',
    'thyroid': '甲状腺',
    'bp': '血压',
}


def _followup_question_pool(has_meds, abnormal_systems):
    """Build deterministic, clinically vetted question specs per organ system."""
    has_liver = 'liver' in abnormal_systems
    has_glucose = 'glucose' in abnormal_systems
    has_kidney = 'kidney' in abnormal_systems
    is_multi = len(abnormal_systems) >= 2

    lipid_med_label = (
        '受检者在本次采血前，降脂药的实际服用情况是？'
        if has_meds else
        '受检者目前有在服用他汀等降脂药吗？'
    )
    peak_placeholder = (
        '例如：之前 LDL-C 最高 4.8，或近期吃过护肝片/感冒药；若没有可填「没有」，不清楚可填「不清楚」或留空'
        if has_liver else
        '例如：之前 LDL-C 最高 4.8；若没有可填「没有」，不清楚可填「不清楚」或留空'
    )
    if has_liver:
        symp_label = '受检者目前是否存在胸闷/胸痛、肌肉酸痛，或乏力/右上腹不适/尿色加深等不适？'
        symp_opts = ['没有', '偶有轻微不适（胸闷/乏力/腹胀等）', '有明显不适（胸痛/明显肌痛/黄疸或尿色加深等）', '不清楚']
        symp_tag = '联动排查'
    else:
        symp_label = '受检者目前是否存在胸闷、胸痛或肌肉酸痛等不适？'
        symp_opts = ['没有', '偶有轻微不适（胸闷/乏力等）', '有明显不适（胸痛/明显肌痛等）', '不清楚']
        symp_tag = '血脂'

    return {
        'lipid': {
            'subtitle': '直接影响后续血脂风险分层与干预方向判断',
            'goal': '补充上述受检者信息后，小康可进一步帮您判断整体血脂管理方向。',
            'core': [
                {
                    'id': 'lipid_med',
                    'system_tag': '血脂',
                    'label': lipid_med_label,
                    'type': 'radio',
                    'options': ['从未服用过', '正在规律服用', '之前吃过，现已停药', '近期调整过剂量或换药'],
                },
                {
                    'id': 'cv_risk',
                    'system_tag': '血脂',
                    'label': '受检者是否合并以下心血管风险因素？（可多选）',
                    'type': 'checkbox',
                    'options': ['高血压', '糖尿病 / 血糖偏高', '吸烟习惯', '直系亲属早发心梗或脑卒中史', '以上都没有'],
                },
            ],
            'extra': [
                {
                    'id': 'prior_peak_lipid',
                    'system_tag': '联动补充' if is_multi else '血脂',
                    'label': '受检者既往最高血脂数值（选填）',
                    'type': 'text',
                    'placeholder': peak_placeholder,
                },
                {
                    'id': 'current_symptoms',
                    'system_tag': symp_tag,
                    'label': symp_label,
                    'type': 'radio',
                    'options': symp_opts,
                },
            ],
            'secondary': [
                {
                    'id': 'lipid_med',
                    'system_tag': '血脂',
                    'label': lipid_med_label,
                    'type': 'radio',
                    'options': ['从未服用过', '正在规律服用', '之前吃过，现已停药', '近期调整过剂量或换药'],
                },
            ],
        },
        'glucose': {
            'subtitle': '有助于更准确判断受检者本次血糖与代谢结果的临床意义',
            'goal': '结合采样条件、既往血糖与家族史，能给出更有针对性的复查与生活建议。',
            'core': [
                {
                    'id': 'fasting',
                    'system_tag': '血糖',
                    'label': '受检者本次抽血前是否严格空腹（至少 8 小时未进食）？',
                    'type': 'radio',
                    'options': ['是，严格空腹', '否，餐后或进食过', '记不清了'],
                },
                {
                    'id': 'glucose_med',
                    'system_tag': '血糖',
                    'label': '受检者既往是否诊断过糖尿病或正在用降糖药？',
                    'type': 'radio',
                    'options': ['未诊断，也未用药', '曾提示血糖偏高/糖耐量异常', '已确诊，正在规律用药'],
                },
            ],
            'extra': [
                {
                    'id': 'glucose_note',
                    'system_tag': '血糖',
                    'label': '受检者近期有无口渴多饮、体重明显变化或糖尿病家族史？（选填）',
                    'type': 'text',
                    'placeholder': '例如：父母有糖尿病，平时喜甜食',
                },
            ],
            'secondary': [
                {
                    'id': 'fasting',
                    'system_tag': '血糖',
                    'label': '受检者本次抽血前是否严格空腹（至少 8 小时未进食）？',
                    'type': 'radio',
                    'options': ['是，严格空腹', '否，餐后或进食过', '记不清了'],
                },
            ],
        },
        'liver': {
            'subtitle': '有助于排查受检者肝功能指标波动的常见诱因',
            'goal': '结合饮酒、用药/保健品与脂肪肝情况，能更有方向地安排调整与复查。',
            'core': [
                {
                    'id': 'liver_factor',
                    'system_tag': '肝功能',
                    'label': '受检者近期有以下哪些常见影响肝酶的因素？（可多选）' if is_multi else '受检者近期有以下哪些常见影响因素？（可多选）',
                    'type': 'checkbox',
                    'options': ['近期饮酒', '经常熬夜或剧烈运动', '正在服用药物或保健品/中药', '既往检查提示过脂肪肝', '以上都没有'],
                },
                {
                    'id': 'liver_symptom',
                    'system_tag': '肝功能',
                    'label': '受检者目前有没有乏力、右上腹不适、皮肤/眼白发黄或尿色加深？',
                    'type': 'radio',
                    'options': ['完全没有', '偶有轻微乏力或腹胀', '有明显不适'],
                },
            ],
            'extra': [
                {
                    'id': 'liver_note',
                    'system_tag': '肝功能',
                    'label': '如受检者正在服用药物或保健品，可填写名称（选填）',
                    'type': 'text',
                    'placeholder': '例如：近期吃了感冒药 / 护肝片 / 他汀',
                },
            ],
            'secondary': [
                {
                    'id': 'liver_factor',
                    'system_tag': '肝功能',
                    'label': '受检者近期有以下哪些常见影响肝酶的因素？（可多选）',
                    'type': 'checkbox',
                    'options': ['近期饮酒', '经常熬夜或剧烈运动', '正在服用药物或保健品/中药', '既往检查提示过脂肪肝', '以上都没有'],
                },
            ],
        },
        'kidney': {
            'subtitle': '有助于更准确判断受检者肾功能或尿酸指标的意义',
            'goal': '结合既往发作史、饮食与基础病情况，能提供更贴合实际的管理建议。',
            'core': [
                {
                    'id': 'kidney_bg',
                    'system_tag': '肾功能',
                    'label': '受检者有没有以下肾功能/尿酸相关情况？（可多选）' if is_multi else '受检者有没有以下相关情况？（可多选）',
                    'type': 'checkbox',
                    'options': ['曾有关节红肿热痛（疑似痛风）', '肾结石病史', '高血压或糖尿病', '体检前高蛋白饮食/饮酒/剧烈运动', '以上都没有'],
                },
            ],
            'extra': [
                {
                    'id': 'kidney_note',
                    'system_tag': '肾功能',
                    'label': '受检者既往复查结果或正在服用的药物（选填）',
                    'type': 'text',
                    'placeholder': '例如：去年体检尿酸 450，目前未服药',
                },
            ],
            'secondary': [
                {
                    'id': 'kidney_bg',
                    'system_tag': '肾功能',
                    'label': '受检者有没有以下肾功能/尿酸相关情况？（可多选）',
                    'type': 'checkbox',
                    'options': ['曾有关节红肿热痛（疑似痛风）', '肾结石病史', '高血压或糖尿病', '体检前高蛋白饮食/饮酒/剧烈运动', '以上都没有'],
                },
            ],
        },
        'cbc': {
            'subtitle': '有助于判断血常规异常是否与近期感染、贫血或用药相关',
            'goal': '结合近期症状、用药与既往血常规情况，能更准确评估是否需要复查或进一步排查。',
            'core': [
                {
                    'id': 'cbc_symptom',
                    'system_tag': '血常规',
                    'label': '受检者近期有无以下症状或情况？（可多选）',
                    'type': 'checkbox',
                    'options': ['发热、咳嗽、咽痛等感染症状', '乏力、头晕或面色苍白', '牙龈出血、皮肤瘀斑等出血倾向', '以上都没有'],
                },
                {
                    'id': 'cbc_med',
                    'system_tag': '血常规',
                    'label': '受检者近期是否正在服用感冒药、抗生素、激素或抗凝/抗血小板药物？',
                    'type': 'radio',
                    'options': ['没有服用相关药物', '近期服用过感冒药/抗生素', '正在长期服用抗凝或慢病药物', '不清楚'],
                },
            ],
            'extra': [
                {
                    'id': 'cbc_note',
                    'system_tag': '血常规',
                    'label': '受检者既往有无贫血史、血液病家族史或上次血常规异常？（选填）',
                    'type': 'text',
                    'placeholder': '例如：既往轻度缺铁性贫血；若没有可填「没有」',
                },
            ],
            'secondary': [
                {
                    'id': 'cbc_symptom',
                    'system_tag': '血常规',
                    'label': '受检者近期有无发热感染、乏力头晕或出血倾向等血常规相关症状？（可多选）',
                    'type': 'checkbox',
                    'options': ['发热、咳嗽、咽痛等感染症状', '乏力、头晕或面色苍白', '牙龈出血、皮肤瘀斑等出血倾向', '以上都没有'],
                },
            ],
        },
        'thyroid': {
            'subtitle': '有助于结合症状与既往甲功史评估甲状腺指标波动',
            'goal': '结合心率/畏寒畏热等表现与用药史，能更有针对性地安排甲功复查。',
            'core': [
                {
                    'id': 'thyroid_symptom',
                    'system_tag': '甲状腺',
                    'label': '受检者近期有无以下甲状腺相关表现？（可多选）',
                    'type': 'checkbox',
                    'options': ['心慌、怕热多汗或手抖', '怕冷、乏力、浮肿或体重增加', '颈部不适或既往提示甲状腺结节', '以上都没有'],
                },
                {
                    'id': 'thyroid_med',
                    'system_tag': '甲状腺',
                    'label': '受检者既往是否诊断过甲亢/甲减或正在服用甲状腺相关药物？',
                    'type': 'radio',
                    'options': ['未诊断，也未用药', '正在规律服用左甲状腺素/抗甲亢药', '既往诊断过，目前已停药', '不清楚'],
                },
            ],
            'extra': [
                {
                    'id': 'thyroid_note',
                    'system_tag': '甲状腺',
                    'label': '受检者既往甲功复查情况或正在服用的剂量（选填）',
                    'type': 'text',
                    'placeholder': '例如：半年前 TSH 正常，目前未服药',
                },
            ],
            'secondary': [
                {
                    'id': 'thyroid_symptom',
                    'system_tag': '甲状腺',
                    'label': '受检者近期有无心慌怕热、怕冷乏力或甲状腺病史？（可多选）',
                    'type': 'checkbox',
                    'options': ['心慌、怕热多汗或手抖', '怕冷、乏力、浮肿或体重增加', '颈部不适或既往提示甲状腺结节', '以上都没有'],
                },
            ],
        },
        'bp': {
            'subtitle': '有助于区分偶测血压波动与持续性血压偏高',
            'goal': '结合测量状态、家庭自测血压与降压药情况，能更准确评估血压管理方向。',
            'core': [
                {
                    'id': 'bp_measure',
                    'system_tag': '血压',
                    'label': '受检者本次测血压前是否静坐休息，以及平时自测血压情况如何？',
                    'type': 'radio',
                    'options': ['静坐休息后测得，平时也偏高', '测前紧张/活动过，平时家里正常', '平时很少测血压，不确定'],
                },
                {
                    'id': 'bp_med',
                    'system_tag': '血压',
                    'label': '受检者既往是否确诊高血压或正在规律服用降压药？',
                    'type': 'radio',
                    'options': ['未确诊，也未用药', '已确诊，正在规律服用降压药', '偶尔漏服或自行停过药'],
                },
            ],
            'extra': [
                {
                    'id': 'bp_note',
                    'system_tag': '血压',
                    'label': '受检者近期家庭自测血压范围或有无头晕头痛等不适（选填）',
                    'type': 'text',
                    'placeholder': '例如：家里晨起血压约 132/84，无头晕',
                },
            ],
            'secondary': [
                {
                    'id': 'bp_measure',
                    'system_tag': '血压',
                    'label': '受检者平时家庭自测血压是否偏高或正在服用降压药？',
                    'type': 'radio',
                    'options': ['平时血压正常，未用降压药', '平时也偏高，未用降压药', '正在规律服用降压药', '平时很少测，不确定'],
                },
            ],
        },
    }


def _number_questions(questions):
    numbered = []
    for idx, q in enumerate(questions, start=1):
        item = dict(q)
        clean = re.sub(r'^\d+\.\s*', '', item['label'])
        item['label'] = f'{idx}. {clean}'
        numbered.append(item)
    return numbered


def build_followup_questions(prepared):
    """Build deterministic, system-aware interactive clarification questions tailored to abnormal findings.

    Supports both single-system and multi-system abnormal combinations (e.g. Lipid + Liver,
    Glucose + Lipid, Lipid + Liver + Kidney) while preserving stable structured supplement IDs,
    deduplicating overlapping medication/symptom questions, and capping at 5 crisp mobile questions.
    Returns None when all indicators are normal or during follow-up Q&A.
    """
    if not prepared or prepared.kind not in ('report_interpretation', 'pasted_interpretation'):
        return None
    context = prepared.context or {}
    report_block, source_count, _, _, _ = _resolve_report_block(context)
    if not isinstance(report_block, dict):
        return None
    rows = _collect_grouped_rows(report_block)
    abn_codes = {row.get('code') for row in rows if _is_abnormal(row.get('finding') or '')}
    if not abn_codes:
        return None

    bg = context.get('同一成员的个体化背景') or {}
    has_meds = bool(prepared.subject_verified and (bg.get('用药计划') or bg.get('结构化健康事实')))
    report_date = report_block.get('报告日期') or ''
    date_prefix = (
        f'{report_date} 这份报告' if report_date
        else f'这 {source_count} 张截图对应的报告' if source_count > 1
        else '当前这份报告'
    )
    subject_badge = '针对当前报告受检者'
    subject_note = (
        f'以下问题仅针对 {date_prefix} 的受检者本人（已核对受检者身份）'
        if prepared.subject_verified else
        f'以下问题针对 {date_prefix} 的受检者本人（当前尚未核对身份，请按报告实际受检者情况填写）'
    )

    # Detect ALL abnormal systems in deterministic clinical priority order.
    # Prioritize glucose when glucose/HbA1c is abnormal without primary LDL/Lp(a)/TC/HDL findings.
    glucose_first = bool((abn_codes & _SYSTEM_CODES['glucose']) and not (abn_codes & _PRIMARY_LIPID_CODES))
    order = (
        ('glucose', 'lipid', 'liver', 'kidney', 'cbc', 'thyroid', 'bp')
        if glucose_first else
        ('lipid', 'glucose', 'liver', 'kidney', 'cbc', 'thyroid', 'bp')
    )
    abnormal_systems = [sys_key for sys_key in order if abn_codes & _SYSTEM_CODES[sys_key]]
    if not abnormal_systems:
        return None

    pool = _followup_question_pool(has_meds, abnormal_systems)
    detected_labels = [_SYSTEM_LABELS[s] for s in abnormal_systems]
    primary = abnormal_systems[0]

    # Single-system abnormal report: full tailored panel for that system
    if len(abnormal_systems) == 1:
        spec = pool[primary]
        questions = _number_questions(spec['core'] + spec['extra'])
        title = '补充关键信息，帮您进一步评估' if primary == 'lipid' else f'补充 {len(questions)} 项关键信息，帮您进一步评估'
        return {
            'title': title,
            'subject_badge': subject_badge,
            'subject_note': subject_note,
            'detected_systems': detected_labels,
            'is_multi_system': False,
            'subtitle': spec['subtitle'],
            'goal': spec['goal'],
            'questions': questions,
        }

    # Multi-system abnormal report: compose primary core + secondary system core + unified safety/optional slot (max 5)
    max_questions = 5
    composed = []
    seen_ids = set()

    def _add(item):
        if len(composed) >= max_questions or item['id'] in seen_ids:
            return False
        seen_ids.add(item['id'])
        composed.append(item)
        return True

    # 1. Primary system core questions (up to 2)
    for q in pool[primary]['core'][:2]:
        _add(q)

    # 2. Each secondary abnormal system's highest-value non-overlapping question
    for sec in abnormal_systems[1:]:
        for q in pool[sec]['secondary']:
            _add(q)

    # 3. Ensure lipid safety symptom & optional peak/note slots stay present when lipid is abnormal
    if 'lipid' in abnormal_systems:
        lipid_extras = {q['id']: q for q in pool['lipid']['extra']}
        if 'current_symptoms' in lipid_extras:
            _add(lipid_extras['current_symptoms'])
        if 'prior_peak_lipid' in lipid_extras:
            _add(lipid_extras['prior_peak_lipid'])
    else:
        # When lipid is not involved, keep liver warning symptoms if liver is abnormal, then primary optional note
        if 'liver' in abnormal_systems:
            liver_sym = next((q for q in pool['liver']['core'] if q['id'] == 'liver_symptom'), None)
            if liver_sym:
                _add(liver_sym)
        for q in pool[primary]['extra']:
            _add(q)

    questions = _number_questions(composed)
    systems_text = '、'.join(detected_labels)
    return {
        'title': f'补充 {len(questions)} 项关键信息，帮您联动评估',
        'subject_badge': subject_badge,
        'subject_note': subject_note,
        'detected_systems': detected_labels,
        'is_multi_system': True,
        'subtitle': f'本次同时发现 {systems_text} 异常，已自动组合跨系统核心问题，避免重复询问',
        'goal': f'补充上述 {systems_text} 相关信息后，小康可一次性联动评估整体风险、诱因与复查重点。',
        'questions': questions,
    }
