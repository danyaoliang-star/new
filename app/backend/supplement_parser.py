"""Structured parser, conflict detector, and cross-turn merger for report-session subject supplements.

Guarantees:
- Explicit positive selections (e.g. premature CVD family history) can NEVER be flipped to negative by
  an optional free-text answer like "没有" / "无".
- User's explicit "没有" / "无" input is preserved verbatim (state='explicit_none', raw='没有'),
  strictly separated from leaving a field blank (state='not_provided') and answering "不清楚/不知道" (state='unknown').
- Independent fields for prior peak lipid level (`prior_peak_lipid`) and current chest/muscle symptoms
  (`current_symptoms`) are stored and passed separately without overwriting each other.
- Timeline discipline (5C): current `statin_use=True` does NOT retroject onto historical blood-draw date
  (`statin_at_blood_draw='unknown'` unless explicitly confirmed).
- Mutually exclusive selections (Scenario D) or unresolved cross-turn polarity reversals are flagged as
  "conflicting" so the backend asks the user to confirm instead of letting an LLM guess.
"""

from __future__ import annotations

import re
from typing import Any

_NONE_OPTION_RE = re.compile(r'以上都没有|完全没有|均无|都没有')
_EXPLICIT_NONE_TEXT_RE = re.compile(
    r'^(?:没有|无|没有不适|无不适|没有症状|无症状|未测过|没测过|没有查过|没查过|暂无|没了|none)[。！!，,.\s]*$',
    re.I,
)
_EXPLICIT_UNKNOWN_TEXT_RE = re.compile(
    r'^(?:不清楚|不知道|不确定|记不清|记不得|忘了|不记得|未知|暂不确定|不清楚\s*/\s*暂不确定|unknown)[。！!，,.\s]*$',
    re.I,
)
_FAMILY_POS_OPTION_RE = re.compile(r'直系亲属早发心梗或脑卒中史|早发心(?:脑)?血管(?:病)?家族史|早发冠心病家族史')
_FAMILY_FREETEXT_POS_RE = re.compile(
    r'(?:父亲|母亲|爸爸|妈妈|父母|哥哥|姐姐|弟弟|妹妹|兄弟|姐妹|直系亲属)[^。；;\n]{0,20}(?:心梗|心肌梗死|冠心病|脑卒中|脑梗|中风|脑出血)'
)
_FAMILY_FREETEXT_NEG_RE = re.compile(
    r'(?:无|没有|不存在|否认)[^。；;\n]{0,8}(?:直系亲属)?早发心(?:脑)?血管|家族史(?:为)?(?:阴性|无|没有)'
)
_FAMILY_DETAILS_RE = re.compile(
    r'(?:父亲|母亲|爸爸|妈妈|哥哥|姐姐|弟弟|妹妹)[^。；;\n]{0,25}(?:\d{2}\s*岁|缺血性|出血性|脑梗|脑出血|心梗|心肌梗死)'
)
_HYPERTENSION_RE = re.compile(r'高血压')
_DIABETES_RE = re.compile(r'糖尿病|血糖偏高')
_SMOKING_RE = re.compile(r'吸烟习惯|吸烟|抽烟')
_CORRECTION_CUE_RE = re.compile(r'填错了|选错了|更正|改一下|说错了|其实是|纠正一下')

_STATIN_ACTIVE_RE = re.compile(r'正在规律服用|规律服用他汀|每天吃他汀|一直在吃他汀|在服用他汀|规律吃他汀|服用阿托伐他汀|服用瑞舒伐他汀')
_STATIN_NEVER_RE = re.compile(r'从未服用过|没吃过他汀|未服用过他汀|没有服用他汀|没服过降脂药')
_STATIN_STOPPED_RE = re.compile(r'之前吃过[，,]?现已停药|已经停药|停吃他汀')
_STATIN_ADJUSTED_RE = re.compile(r'近期调整过剂量或换药|刚换了他汀|刚调了剂量')
_STATIN_AT_DRAW_YES_RE = re.compile(r'采血(?:前|时|当时)(?:已经|已在|就已|就有)(?:规律)?(?:服用|吃)他汀')
_STATIN_AT_DRAW_NO_RE = re.compile(r'采血(?:前|时|当时)(?:还没|尚未|未|没有)(?:服用|吃)他汀|采血后才开始(?:服用|吃)他汀')


def classify_text_field(raw: str | None) -> dict[str, str]:
    """Strictly separate blank (not_provided), explicit '没有/无' (explicit_none), '不清楚' (unknown), and concrete values."""
    val = (raw or '').strip()
    if not val:
        return {'state': 'not_provided', 'raw': ''}
    if _EXPLICIT_UNKNOWN_TEXT_RE.match(val):
        return {'state': 'unknown', 'raw': val}
    if _EXPLICIT_NONE_TEXT_RE.match(val):
        return {'state': 'explicit_none', 'raw': val}
    return {'state': 'provided', 'raw': val}


def classify_symptom_field(raw: str | None) -> dict[str, str]:
    """Classify current chest/muscle symptom answer into not_provided / negative / unknown / positive preserving raw text."""
    val = (raw or '').strip()
    if not val:
        return {'state': 'not_provided', 'raw': ''}
    if _EXPLICIT_UNKNOWN_TEXT_RE.match(val):
        return {'state': 'unknown', 'raw': val}
    if _EXPLICIT_NONE_TEXT_RE.match(val):
        return {'state': 'negative', 'raw': val}
    return {'state': 'positive', 'raw': val}


def _split_clauses(question: str) -> dict[str, str]:
    """Extract scoped key-value clauses from a structured follow-up prompt sentence without cross-field bleed."""
    text = (question or '').strip()
    if not text:
        return {}
    body = re.sub(r'^关于本份报告受检者的补充情况\s*[:：]\s*', '', text)
    body = re.sub(r'[。.]\s*请结合这份体检报告.*$', '', body).strip()
    clauses: dict[str, str] = {}
    for segment in re.split(r'[；;]\s*', body):
        segment = segment.strip()
        if not segment or ('：' not in segment and ':' not in segment):
            continue
        k, v = re.split(r'[:：]', segment, maxsplit=1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if any(tok in k for tok in ('他汀', '降脂药')):
            clauses['lipid_med'] = v
        elif any(tok in k for tok in ('心血管风险因素', '风险因素')):
            clauses['cv_risk'] = v
        elif '既往最高血脂' in k and '胸闷' not in k:
            clauses['prior_peak_lipid'] = v
        elif any(tok in k for tok in ('胸闷', '不适', '症状')) and '既往最高血脂' not in k:
            clauses['current_symptoms'] = v
        elif any(tok in k for tok in ('其他补充说明', '补充说明', '既往最高血脂')):
            clauses['prior_note'] = v
    return clauses


def parse_single_supplement(
    question: str = '',
    raw_supplement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse one turn's structured supplement payload and/or user text into canonical fields."""
    radio = dict((raw_supplement or {}).get('radio') or {})
    checkbox = dict((raw_supplement or {}).get('checkbox') or {})
    text_fields = dict((raw_supplement or {}).get('text') or {})

    if raw_supplement:
        for k, v in raw_supplement.items():
            if k in ('radio', 'checkbox', 'text', 'answers'):
                continue
            if isinstance(v, list):
                checkbox.setdefault(k, v)
            elif isinstance(v, str):
                if k in ('prior_peak_lipid', 'prior_note', 'additional_note', 'liver_note', 'kidney_note', 'note'):
                    text_fields.setdefault(k, v)
                else:
                    radio.setdefault(k, v)

    clauses = _split_clauses(question)

    # 1. Statin use + explicit 5C timeline boundary (current use != blood-draw use unless confirmed)
    med_raw = str(radio.get('lipid_med') or clauses.get('lipid_med') or '').strip()
    statin_use: Any = 'unknown'
    statin_label = ''
    statin_source = med_raw or question
    if med_raw:
        statin_label = med_raw
    if _STATIN_ACTIVE_RE.search(statin_source):
        statin_use = True
        statin_label = statin_label or '正在规律服用'
    elif _STATIN_NEVER_RE.search(statin_source):
        statin_use = False
        statin_label = statin_label or '从未服用过'
    elif _STATIN_STOPPED_RE.search(statin_source):
        statin_use = 'stopped'
        statin_label = statin_label or '之前吃过，现已停药'
    elif _STATIN_ADJUSTED_RE.search(statin_source):
        statin_use = 'adjusted'
        statin_label = statin_label or '近期调整过剂量或换药'

    statin_at_blood_draw = 'unknown'
    if _STATIN_AT_DRAW_YES_RE.search(question or ''):
        statin_at_blood_draw = 'yes'
    elif _STATIN_AT_DRAW_NO_RE.search(question or '') or statin_use is False:
        statin_at_blood_draw = 'no'

    # 2. Split Question 3 independent fields: prior_peak_lipid & current_symptoms (+ legacy additional_note)
    peak_raw = str(text_fields.get('prior_peak_lipid') or clauses.get('prior_peak_lipid') or '').strip()
    prior_peak_lipid = classify_text_field(peak_raw)

    symp_raw = str(
        radio.get('current_symptoms')
        or text_fields.get('current_symptoms')
        or clauses.get('current_symptoms')
        or ''
    ).strip()
    current_symptoms = classify_symptom_field(symp_raw)

    note_raw = ''
    for nk in ('prior_note', 'additional_note', 'note', 'liver_note', 'kidney_note'):
        if nk in text_fields and str(text_fields[nk]).strip():
            note_raw = str(text_fields[nk]).strip()
            break
    if not note_raw and 'prior_note' in clauses:
        note_raw = clauses['prior_note']
    note_info = classify_text_field(note_raw)
    # Preserve user's explicit verbatim answer ("没有"/"无") instead of erasing it!
    additional_note = note_info['raw'] if note_info['state'] != 'not_provided' else 'not_provided'
    additional_note_state = note_info['state']

    # 3. Cardiovascular risk factors & premature CVD family history (strictly isolated from note/peak/symptom text)
    cv_selected: list[str] = []
    if 'cv_risk' in checkbox and isinstance(checkbox['cv_risk'], list):
        cv_selected = [str(opt).strip() for opt in checkbox['cv_risk'] if str(opt).strip()]
    elif 'cv_risk' in clauses:
        cv_selected = [part.strip() for part in re.split(r'[、,，]', clauses['cv_risk']) if part.strip()]

    conflicts: list[dict[str, Any]] = []
    has_none_option = any(_NONE_OPTION_RE.search(opt) for opt in cv_selected)
    positive_options = [opt for opt in cv_selected if not _NONE_OPTION_RE.search(opt)]

    fh_state = 'unknown'
    fh_details = 'unknown'
    other_risks: dict[str, Any] = {
        'hypertension': 'unknown',
        'diabetes_or_high_glucose': 'unknown',
        'smoking': 'unknown',
        'none_selected': False,
    }

    if has_none_option and positive_options:
        conflicts.append({
            'field': 'cv_risk',
            'reason': f'互斥选项冲突：同时选择了「{"、".join(positive_options)}」与「以上都没有」',
            'options': cv_selected,
        })
        if any(_FAMILY_POS_OPTION_RE.search(opt) for opt in positive_options):
            fh_state = 'conflicting'
        if any(_HYPERTENSION_RE.search(opt) for opt in positive_options):
            other_risks['hypertension'] = 'conflicting'
        if any(_DIABETES_RE.search(opt) for opt in positive_options):
            other_risks['diabetes_or_high_glucose'] = 'conflicting'
        if any(_SMOKING_RE.search(opt) for opt in positive_options):
            other_risks['smoking'] = 'conflicting'
    elif has_none_option:
        fh_state = 'negative'
        other_risks = {
            'hypertension': 'negative',
            'diabetes_or_high_glucose': 'negative',
            'smoking': 'negative',
            'none_selected': True,
        }
    elif positive_options:
        if any(_FAMILY_POS_OPTION_RE.search(opt) for opt in positive_options):
            fh_state = 'positive'
        if any(_HYPERTENSION_RE.search(opt) for opt in positive_options):
            other_risks['hypertension'] = 'positive'
        if any(_DIABETES_RE.search(opt) for opt in positive_options):
            other_risks['diabetes_or_high_glucose'] = 'positive'
        if any(_SMOKING_RE.search(opt) for opt in positive_options):
            other_risks['smoking'] = 'positive'

    # Strip independent optional/symptom/peak clauses before scanning free text for family history
    non_note_text = re.sub(
        r'[；;]?\s*(?:(?:其他)?补充说明|受检者既往最高血脂|既往最高血脂|受检者目前是否存在胸闷|当前是否存在胸闷)[^。；;\n]*[:：][^。；;\n]*',
        '',
        question or '',
    )
    if fh_state == 'unknown':
        pos_hit = bool(_FAMILY_POS_OPTION_RE.search(non_note_text) or _FAMILY_FREETEXT_POS_RE.search(non_note_text))
        neg_hit = bool(_FAMILY_FREETEXT_NEG_RE.search(non_note_text))
        if pos_hit and neg_hit:
            fh_state = 'conflicting'
            conflicts.append({
                'field': 'family_history_premature_cardiovascular_disease',
                'reason': '文本陈述存在矛盾：同时包含存在与不存在早发心脑血管家族史的表述',
                'options': ['存在早发心脑血管家族史', '不存在早发心脑血管家族史'],
            })
        elif pos_hit:
            fh_state = 'positive'
        elif neg_hit:
            fh_state = 'negative'

    if fh_state == 'positive':
        detail_match = _FAMILY_DETAILS_RE.search(non_note_text)
        if detail_match:
            fh_details = detail_match.group(0).strip()

    has_any = bool(
        statin_use != 'unknown'
        or statin_at_blood_draw != 'unknown'
        or fh_state != 'unknown'
        or any(v != 'unknown' for k, v in other_risks.items() if k != 'none_selected')
        or other_risks['none_selected']
        or prior_peak_lipid['state'] != 'not_provided'
        or current_symptoms['state'] != 'not_provided'
        or additional_note_state != 'not_provided'
        or conflicts
    )

    return {
        'has_any': has_any,
        'statin_use': statin_use,
        'statin_use_label': statin_label or ('未知' if statin_use == 'unknown' else str(statin_use)),
        'statin_at_blood_draw': statin_at_blood_draw,
        'family_history_premature_cardiovascular_disease': fh_state,
        'family_history_details': fh_details,
        'other_cv_risk_factors': other_risks,
        'prior_peak_lipid': prior_peak_lipid,
        'current_symptoms': current_symptoms,
        'additional_note': additional_note,
        'additional_note_state': additional_note_state,
        'additional_note_raw': note_raw,
        'raw_selections': {
            'radio': radio,
            'checkbox': checkbox,
            'text': text_fields,
        },
        'conflicts': conflicts,
        'has_current_conflict': bool(conflicts),
    }


def _merge_tristate(prev: str, curr: str, *, allow_override: bool, field: str, label: str, conflicts: list) -> str:
    if curr == 'unknown':
        return prev
    if curr == 'conflicting':
        return 'conflicting'
    if prev in ('unknown', 'conflicting') or prev == curr:
        return curr
    if allow_override:
        return curr
    conflicts.append({
        'field': field,
        'reason': f'跨轮信息冲突：此前补充「{label}」为 {prev}，本轮为 {curr}，需确认最新实际情况',
        'options': [prev, curr],
    })
    return 'conflicting'


def merge_session_supplements(
    prior_user_texts: list[str],
    *,
    current_question: str = '',
    current_supplement: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Merge structured subject supplements across all turns in the active report session."""
    merged = parse_single_supplement('', None)
    prior_items = [parse_single_supplement(t, None) for t in (prior_user_texts or []) if (t or '').strip()]
    current_item = parse_single_supplement(current_question, current_supplement)

    for idx, item in enumerate([*prior_items, current_item]):
        if not item['has_any']:
            continue
        is_current = (idx == len(prior_items))
        raw_q = current_question if is_current else prior_user_texts[idx]
        allow_override = bool(_CORRECTION_CUE_RE.search(raw_q or ''))

        if item['statin_use'] != 'unknown':
            if merged['statin_use'] == 'unknown' or merged['statin_use'] == item['statin_use'] or allow_override:
                merged['statin_use'] = item['statin_use']
                merged['statin_use_label'] = item['statin_use_label']
        if item['statin_at_blood_draw'] != 'unknown':
            merged['statin_at_blood_draw'] = item['statin_at_blood_draw']

        turn_conflicts: list[dict[str, Any]] = list(item['conflicts'])
        merged['family_history_premature_cardiovascular_disease'] = _merge_tristate(
            merged['family_history_premature_cardiovascular_disease'],
            item['family_history_premature_cardiovascular_disease'],
            allow_override=allow_override,
            field='family_history_premature_cardiovascular_disease',
            label='直系亲属早发心脑血管病史',
            conflicts=turn_conflicts,
        )
        if item['family_history_details'] != 'unknown':
            merged['family_history_details'] = item['family_history_details']

        for rk, rlabel in (
            ('hypertension', '高血压'),
            ('diabetes_or_high_glucose', '糖尿病/血糖偏高'),
            ('smoking', '吸烟习惯'),
        ):
            merged['other_cv_risk_factors'][rk] = _merge_tristate(
                merged['other_cv_risk_factors'][rk],
                item['other_cv_risk_factors'][rk],
                allow_override=allow_override,
                field=rk,
                label=rlabel,
                conflicts=turn_conflicts,
            )
        if item['other_cv_risk_factors']['none_selected'] and not turn_conflicts:
            merged['other_cv_risk_factors']['none_selected'] = True

        if item['prior_peak_lipid']['state'] != 'not_provided':
            merged['prior_peak_lipid'] = item['prior_peak_lipid']
        if item['current_symptoms']['state'] != 'not_provided':
            merged['current_symptoms'] = item['current_symptoms']
        if item['additional_note_state'] != 'not_provided':
            merged['additional_note'] = item['additional_note']
            merged['additional_note_state'] = item['additional_note_state']
            merged['additional_note_raw'] = item['additional_note_raw']

        if item['raw_selections']['radio'] or item['raw_selections']['checkbox'] or item['raw_selections']['text']:
            merged['raw_selections'] = item['raw_selections']

        if turn_conflicts:
            merged['conflicts'].extend(turn_conflicts)
            if is_current:
                merged['has_current_conflict'] = True

        merged['has_any'] = True

    merged['summary_lines'] = build_supplement_summary_lines(merged)
    return merged


def build_supplement_summary_lines(supplement: dict[str, Any]) -> list[str]:
    """Human- and LLM-readable unambiguous fact summary preserving positive/negative/unknown/conflicting & 5C timeline."""
    lines: list[str] = []
    su = supplement.get('statin_use', 'unknown')
    at_draw = supplement.get('statin_at_blood_draw', 'unknown')
    draw_clause = (
        '采血当时确认已在服药' if at_draw == 'yes'
        else '采血当时尚未服药' if at_draw == 'no'
        else '采血当时是否已在服药未知（严禁将当前服药回溯到历史报告日期）'
    )
    if su is True:
        lines.append(
            f"当前服用他汀类降脂药：是（用户本会话自述：{supplement.get('statin_use_label', '正在规律服用')}；"
            f"{draw_clause}；药名与每日剂量待核实）"
        )
    elif su is False:
        lines.append('当前服用他汀类降脂药：否（用户本会话自述从未服用过）')
    elif su == 'stopped':
        lines.append(f'他汀类降脂药：之前服过、现已停药（用户本会话自述；{draw_clause}）')
    elif su == 'adjusted':
        lines.append(f'他汀类降脂药：近期调整过剂量或换药（用户本会话自述；{draw_clause}）')

    fh = supplement.get('family_history_premature_cardiovascular_disease', 'unknown')
    if fh == 'positive':
        det = supplement.get('family_history_details', 'unknown')
        det_note = '具体亲属关系、发病年龄与事件类型待核实' if det == 'unknown' else f'用户提及细节：{det}'
        lines.append(f'直系亲属早发心脑血管病史（family_history_premature_cardiovascular_disease = positive）：是（用户本会话自述阳性，绝不可写成排除或阴性；{det_note}）')
    elif fh == 'negative':
        lines.append('直系亲属早发心脑血管病史（family_history_premature_cardiovascular_disease = negative）：否（用户本会话明确选择「以上都没有」）')
    elif fh == 'conflicting':
        lines.append('直系亲属早发心脑血管病史（family_history_premature_cardiovascular_disease = conflicting）：存在互斥或前后矛盾，需用户先确认，严禁模型自行推断为有或无')
    else:
        lines.append('直系亲属早发心脑血管病史（family_history_premature_cardiovascular_disease = unknown）：尚未提供（未知，绝不可自动判定为没有）')

    other = supplement.get('other_cv_risk_factors') or {}
    if other.get('none_selected'):
        lines.append('所列其他心血管风险因素（高血压、糖尿病/血糖偏高、吸烟习惯）：用户本会话明确选择均无')
    else:
        pos_others = [
            label for k, label in (('hypertension', '高血压'), ('diabetes_or_high_glucose', '糖尿病/血糖偏高'), ('smoking', '吸烟习惯'))
            if other.get(k) == 'positive'
        ]
        if pos_others:
            lines.append(f'其他已勾选心血管风险因素：{"、".join(pos_others)}（用户本会话自述）')

    peak = supplement.get('prior_peak_lipid') or {'state': 'not_provided', 'raw': ''}
    if peak['state'] == 'provided':
        lines.append(f"既往最高血脂数值（用户本会话自述）：{peak['raw']}")
    elif peak['state'] == 'explicit_none':
        lines.append(f"既往最高血脂数值（用户本会话明确回复「{peak['raw']}」）：无既往更高血脂记录（原样保留，不影响其他风险因素）")
    elif peak['state'] == 'unknown':
        lines.append(f"既往最高血脂数值（用户本会话回复「{peak['raw']}」）：未知")

    symp = supplement.get('current_symptoms') or {'state': 'not_provided', 'raw': ''}
    if symp['state'] == 'positive':
        lines.append(f"当前是否存在胸闷等不适（用户本会话自述）：存在（{symp['raw']}）")
    elif symp['state'] == 'negative':
        lines.append(f"当前是否存在胸闷等不适（用户本会话明确回复「{symp['raw']}」）：无明显不适（仅对应症状字段，不影响家族史）")
    elif symp['state'] == 'unknown':
        lines.append(f"当前是否存在胸闷等不适（用户本会话回复「{symp['raw']}」）：不确定/未知")

    note_state = supplement.get('additional_note_state', 'not_provided')
    note_raw = supplement.get('additional_note_raw', '')
    if note_state == 'provided':
        lines.append(f'其他补充说明（用户本会话自述）：{note_raw}')
    elif note_state == 'explicit_none':
        lines.append(f'其他补充说明（用户本会话明确输入「{note_raw}」）：无额外补充（原样保留，绝不覆盖上方已选中的阳性风险因素）')
    elif note_state == 'unknown':
        lines.append(f'其他补充说明（用户本会话输入「{note_raw}」）：不确定')
    return lines


def format_conflict_clarification(supplement: dict[str, Any], *, report_date: str = '') -> str:
    """Deterministic user-facing clarification prompt when mutually exclusive options or contradictions occur."""
    reasons = [c['reason'] for c in (supplement.get('conflicts') or []) if c.get('reason')]
    detail = '\n'.join(f'- {r}' for r in reasons) if reasons else '- 所提交的风险因素选项存在互斥冲突'
    rep_ref = f' {report_date} 这份报告' if report_date else '这份体检报告'
    return (
        '我注意到您本轮提交的受检者补充信息中存在互斥或前后不一致的项目，为了避免误判，先请您确认一下：\n\n'
        f'{detail}\n\n'
        f'请直接回复确认受检者的实际情况（例如：「确实有直系亲属早发心梗或脑卒中史」或「以上风险因素都没有」），'
        f'确认后我再结合{rep_ref}为您继续分析。'
    )
