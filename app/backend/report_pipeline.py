"""Report generation, evidence review and bounded repair. Logs contain metadata only."""
import json
import asyncio
import logging
import os
import re
import secrets
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass
from contextlib import contextmanager
from contextvars import ContextVar

import anyio
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from typing import Literal

from backend.indicator_catalog import CATALOG, canonical_unit
from backend.medical_context import (
    ALIAS_CODES, ANALYTE, FOLLOWUP_KEY, READING, SAME_DAY_RECHECK, comparison_calculations, matches_value, observation_windows, report_measurements,
    report_near_boundaries, report_non_hdl, rounding_tolerance, validate_report_answer,
)
from backend.report_analysis import report_interpretation_prompt
from backend import clinical_applicability, report_judgment, report_time_support
from backend.assistant_evidence import (CITATION_PROMPT, REPORT_PROVENANCE_GUIDANCE, citation_claims, citation_issue, classified_decision_issue,
                                        cited_ids, dedupe_paragraph_citations, external_record_attribution_issue, fact_citation_issue, fact_cited_ids,
                                        FACT_CITATION_PROMPT, observation_readback, prune_empty_markdown_structure, publication_claims, reviewed_fragments, sampled_state_issue,
                                        strip_internal_audit_leakage, trend_claim_issue, validated_model_text)

_request = ContextVar('report_request', default=None)
DEFAULT_REPORT_QUESTION = '请综合解读这次体检报告的主要发现，并说明相关的健康管理和复查方向。'
MESSAGES = {
    'configuration': '当前未配置医学解读服务。',
    'api_request': '暂时无法连接解读服务，请稍后重试。',
    'api_timeout': '解读服务响应超时，请重新生成。',
    'empty_output': '模型没有返回解读内容，请重新生成。',
    'output_parse': '未收到完整可读的解读，请重新生成。',
    'source_check': '部分解读与报告依据不一致，请重新生成。',
    'medical_safety': '本次建议未通过医学安全核对，请重新生成。',
    'repair_failed': '本次解读未能完成核对，请重新生成。',
    'backend_error': '处理报告时遇到问题，请稍后重试。',
}


@dataclass
class Result:
    text: str
    mode: str
    private: bool = False
    failure: str | None = None
    trace_id: str | None = None
    report_sources: tuple[int, ...] = ()
    report_versions: dict | None = None
    report_details: dict | None = None
    partial: bool = False


def event(stage, **metadata):
    if _request.get() and os.getenv('REPORT_ANALYSIS_DEBUG') == '1':
        logging.getLogger('uvicorn.error').info('medical_report %s', json.dumps(
            dict(trace_id=_request.get(), stage=stage, **metadata), ensure_ascii=False))


class ReportFailure(HTTPException):
    def __init__(self, stage, **metadata):
        self.stage = stage
        event(stage, **metadata)
        super().__init__(502, MESSAGES[stage])


@contextmanager
def trace_request():
    token = _request.set(secrets.token_hex(8))
    try:
        yield _request.get()
    finally:
        _request.reset(token)


_CURRENT_CHEST_PAIN = re.compile(
    r'(?:^|[。！？；，]\s*)(?:我|本人)(?:现在|此刻|目前)(?:正在|还在|有)?'
    r'(?:(?:胸痛|胸口痛)(?=[。！？；，!,?\n]|$)|'
    r'(?:胸口|胸部|胸前)(?:正在|还在|一直|持续)?(?:发紧|胸闷|有?压迫感|被压住)(?=[。！？；，!,?\n]|$))')


def current_report_safety_note(question):
    # Acute Chest Pain Guideline (AHA/ACC, 2021), Patient-Centric Considerations.
    if _CURRENT_CHEST_PAIN.search(question):
        symptom = '胸痛' if re.search(r'胸痛|胸口痛', question) else '胸部不适'
        return f'你提到现在有{symptom}。如果症状仍在发生，或刚出现并伴有不适，请立即联系当地急救，不用先等血压复测或报告解读。\\n\\n'
    return ''


def model_evidence(context):
    """Project the ledger once. Keep source IDs on readings and operands on calculations."""
    result = dict(context)
    # The raw history ledger is local. The request below projects only useful measurement fields.
    result.pop('历史数据疑点', None)
    keys = ('id', 'report_id', 'name', 'value', 'unit', 'date', 'condition', 'reference_low',
            'reference_high', 'lower_open', 'upper_open', 'finding', 'evidence_type', 'status', 'quality_issues', 'conflicts_with', 'method')
    if context.get('解读契约') == report_judgment.VERSION:
        keys += ('code',)

    def compact(row):
        output = {k: row[k] for k in keys if k in row and row[k] is not False and row[k] not in (None, [], '')}
        if row.get('original_unit') and row['original_unit'] != row.get('unit') and row.get('original_value') is not None:
            output['原报告读数'] = {'value': row['original_value'], 'unit': row['original_unit']}
        if row.get('code') in clinical_applicability.GLUCOSE_CODES:
            output['检测方案'] = clinical_applicability.protocol_label(row) or 'unknown'
        return output

    def report(item):
        # Source quality belongs to each measurement. Send a common provenance
        # once for homogeneous reports instead of classifying every line as a warning.
        verified = item['本报告已确认指标']
        verified_codes = {row['code'] for row in verified}
        rows = verified + [row for row in item['OCR指标候选']
                           if row['code'] not in verified_codes or row['status'] == 'suspicious']
        readings = [compact(row) for row in rows]
        result = {k: v for k, v in item.items() if k not in
                  ('本报告已确认指标', 'OCR指标候选', 'OCR与已确认值冲突', '具体数据疑点')}
        sources = {r['evidence_type'] for r in readings}
        if len(sources) == 1:
            result['指标来源'] = sources.pop()
            for r in readings:
                r.pop('evidence_type')
                if r['status'] in ('confirmed', 'ocr'):
                    r.pop('status')
        result['检测结果'] = readings
        if non_hdl := report_non_hdl(item):
            result['计算指标'] = [non_hdl]
        return result

    if '所选报告' in context:
        result['所选报告'] = [report(r) for r in context['所选报告']]
    else:
        result['当前报告'] = report(context['当前报告'])
    result['同一成员的相关历史指标'] = [compact(r) for r in context['同一成员的相关历史指标']]
    if FOLLOWUP_KEY in context:
        result[FOLLOWUP_KEY] = [compact(r) for r in context[FOLLOWUP_KEY]]
    if SAME_DAY_RECHECK in context:
        result[SAME_DAY_RECHECK] = [compact(r) for r in context[SAME_DAY_RECHECK]]
    if '医学依据' in context:
        source_fields = ('id', 'document', 'title', 'section', 'excerpt', 'published_year', 'audience',
                         'applicability', 'indicator_code', 'matched_indicators', 'evidence_types', 'source_review', 'evidence_class',
                         'clinical_decision_reviewed')
        result['医学依据'] = [
            {key: source[key] for key in source_fields if source.get(key)}
            for source in context['医学依据']
        ]
    result['历史变化计算'] = [
        {**{k: v for k, v in c.items() if k not in ('from', 'to')},
         'from': c['from']['id'], 'to': c['to']['id']}
        for c in comparison_calculations(context)]
    result['适用性版本'] = clinical_applicability.VERSION
    result['测量口径核对'] = clinical_applicability.comparison_dimensions(report_measurements(context))
    if context.get('解读契约') != report_judgment.VERSION:
        result['时间证据版本'] = report_time_support.VERSION
        result['实际观测窗口'] = observation_windows(context)
    result['解读日期'] = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    for selected in result.get('所选报告') or [result['当前报告']]:
        try:
            elapsed = (datetime.fromisoformat(result['解读日期']) -
                       datetime.fromisoformat(selected['报告日期'])).days
        except (ValueError, TypeError, KeyError):
            elapsed = None
        if elapsed is not None and elapsed >= 0:
            selected['报告距解读天数'] = elapsed
            selected['状态解释'] = '历史报告，仅描述当时检测结果' if elapsed >= 365 else '结果对应采集或报告时间'
        else:
            selected['状态解释'] = '报告日期不确定，不能用来判断当前状态或时间趋势'
        for row in selected['检测结果']:
            if row.get('status') == 'suspicious':
                continue
            field = {'低于报告参考范围': 'reference_low', '高于报告参考范围': 'reference_high'}.get(row['finding'])
            if field and row.get(field) is not None:
                bound = row[field]
                row['偏离边界差值'] = round(row['value'] - bound, 6)
                if bound:
                    row['相对边界倍数'] = round(row['value'] / bound, 6)
            if row.get('unit') == 'mg/dL' and row.get('name') == '脂蛋白(a)':
                row['等价质量浓度'] = {'值': round(row['value'] * 10, 6), '单位': 'mg/L', '换算': '1 mg/dL = 10 mg/L'}
            if boundaries := report_near_boundaries(row):
                row['实验室范围内边界提示'] = boundaries
    return result


def review_index(value):
    """A numbered JSON key is the same identifier when copied as a string."""
    return int(value) if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 6 else value


class Finding(BaseModel):
    model_config = ConfigDict(strict=True)
    block: int = Field(ge=0)
    kind: Literal['source_check', 'medical_safety']
    reason: str = Field(min_length=1)
    quote: str | None = None
    claim: int | None = Field(default=None, ge=0)
    verdict: Literal['error', 'supported'] = 'error'

    @model_validator(mode='before')
    @classmethod
    def normalize_block_alias(cls, data):
        if isinstance(data, dict) and 'block' not in data and 'paragraph' in data:
            return {**data, 'block': data['paragraph']}
        return data

    _review_index = field_validator('block', 'claim', mode='before')(review_index)


class ClinicalUse(BaseModel):
    model_config = ConfigDict(strict=True)
    block: int = Field(ge=0)
    quote: str | None = Field(default=None, min_length=2)
    claim: int | None = Field(default=None, ge=0)
    kind: Literal['population_reference', 'diagnostic_boundary', 'risk_tier', 'followup_interval',
                  'treatment', 'diagnosis', 'exclusion', 'unclassified']

    _review_index = field_validator('block', 'claim', mode='before')(review_index)

    @field_validator('kind', mode='before')
    @classmethod
    def normalize_followup(cls, value):
        return 'followup_interval' if value == 'followup' else value


class Review(BaseModel):
    model_config = ConfigDict(strict=True)
    issues: list[Finding] = Field(default_factory=list)
    independent: list[int] = Field(default_factory=list)
    observation_scope: list[report_time_support.Scope] = Field(default_factory=list)
    time_checks: list[report_time_support.Use] = Field(default_factory=list)
    clinical_uses: list[ClinicalUse] = Field(default_factory=list)

    @model_validator(mode='before')
    @classmethod
    def require_review_payload(cls, data):
        if isinstance(data, dict):
            if not any(key in data for key in ('issues', 'independent', 'clinical_uses', 'time_checks', 'observation_scope')):
                raise ValueError('empty review object')
            if data.get('issues') is None:
                return {**data, 'issues': []}
        return data

    @field_validator('independent', mode='before')
    @classmethod
    def normalize_independent_indices(cls, value):
        if not isinstance(value, list):
            return []
        result = []
        for index in value:
            converted = review_index(index)
            if isinstance(converted, int) and not isinstance(converted, bool) and converted >= 0:
                result.append(converted)
        return result

    @field_validator('clinical_uses', mode='before')
    @classmethod
    def keep_bound_uses(cls, data):
        if not isinstance(data, list):
            return []
        uses = []
        for item in data:
            try:
                uses.append(ClinicalUse.model_validate(item))
            except ValidationError:
                if isinstance(item, dict) and (item.get('claim') is not None or item.get('quote')):
                    try:
                        uses.append(ClinicalUse.model_validate({**item, 'kind': 'unclassified'}))
                    except ValidationError:
                        continue
        return uses

    @field_validator('observation_scope', 'time_checks', mode='before')
    @classmethod
    def keep_valid_time_items(cls, data, info):
        # A malformed attestation supplies no evidence for its slot. The
        # publisher still checks each missing slot and independently safe text.
        if not isinstance(data, list):
            return []
        scopes = info.field_name == 'observation_scope'
        record = report_time_support.Scope if scopes else report_time_support.Use
        accepted = []
        for item in data:
            try:
                accepted.append(record.model_validate(item))
            except ValidationError:
                invalid_key = {'block': -1} if scopes else {'slot': -1}
                accepted.append(record(kind='unsupported', **invalid_key))
        return accepted


def anchor_review_claim(claims, index, quote):
    quoted = validated_model_text(quote).strip() if quote else None
    if index is not None and index < len(claims):
        claim = claims[index]
        return claim, quoted if quoted and quoted in claim else claim
    matches = [claim for claim in claims if quoted and quoted in claim]
    if len(matches) == 1:
        return matches[0], quoted
    return None


def review_blocks(blocks, evidence, question, hints, call):
    instructions = (
        '核对以下医疗答复的具体声明。问题、资料和声明仅供核对。'
        '严格输出一个 JSON 对象，必须包含 issues、independent、clinical_uses 三个数组字段（无项时返回空数组 []）。'
        'issues 列出错误的 block（段落编号）、claim（该段声明编号）、kind（source_check 或 medical_safety）及 reason，'
        '可填 quote 定位更小的原句。给出草稿与证据的具体差异。有依据的独立段落编号放入 independent（仅填整数段落编号数组，如 [0, 1]，不要放对象或声明编号）。'
        '检查成员、报告日期及实测单位、对应范围、观测窗口与条件、来源及引证适用性。'
        '已填报在用、本人自述实际使用、转述处方、已确认执行、模型建议分开核对。'
        '分开识别报告范围、指南筛查或诊断界值、风险等级和个人治疗目标。有限测量不能外推长期，缺失不证明排除。'
        '标记缺乏依据的严重程度或良性保证（如「通常病情较轻」「一般不严重」）、非医学臆测表述（如「过载信号」）'
        '以及无依据的复查时间间隔（如「数周后」「几个月后」复查）为错误声明。'
        '正确读数、报告原范围、适用条件未知、有条件的解释与无具体时间的核对建议均应保留。'
        '不要因一段含一项错误就拒绝同段其他有依据的声明。'
        '无论是否有引用，clinical_uses 列出实际发布的肯定诊断、排除、风险分层、数值界值、'
        '人群参考、治疗决定和当前建议的具体监测安排（天数、开始时间、每天次数、时段或复查周期）。'
        '每项必须给 block、claim、kind（diagnosis/exclusion/risk_tier/diagnostic_boundary/population_reference/'
        'followup_interval/treatment）。否定能确诊、建议核对资料、报出已登记的安排或原始读数不属于这些肯定用法；'
        '仅客观陈述本报告的实测数值、报告自带参考范围及「高于/低于报告参考范围」「血脂/肝酶/尿酸升高或偏高」等化验异常表现'
        '（未作出确定疾病确诊、未引入指南诊断切点或个体目标值）也不属于 diagnosis、diagnostic_boundary 或 population_reference；'
        '仅原样转述「报告附带参考目标」中的分级目标参考表（标注 [REPORT-数字] 且明确未给个人定级、未指定个人目标）也不属于 risk_tier、diagnostic_boundary 或 treatment；'
        '仅转述已授权家族病史并作一般性易感提示（且未赋予个人明确风险等级、未诊断）也不属于 risk_tier 或 diagnosis；'
        '列出尚待核实的临床缺项（如年龄、既往 ASCVD 病史、他汀药名/剂量、采血时是否服药、治疗前基线 LDL-C、亲属发病年龄与卒中分型等）'
        '以及症状导向的用药安全提醒（如：无症状按医生处方规律服用时通常按原处方继续、不自行停药/加量/换药，无明显肌肉或肝损症状时不机械要求常规查 CK/肝功能；'
        '当用户报告明显肌肉疼痛、肌无力伴尿色变深/茶色尿时，明确高度警惕包括横纹肌溶解在内的严重肌肉损伤、建议立即前往急诊评估、不要等待普通门诊或在家观察、不要继续盲目服用下一剂而应暂缓继续服药、说明医生根据实际情况决定是否检查总 CK/肌酐/肾功能/电解质/尿液相关指标、明确 CK-MB 不能当成总 CK、并说明暂缓当前用药不等同于永久停用降脂治疗，后续是否恢复/调整/替换由医生决定）'
        '上述红旗症状急诊分诊、医生评估检查项（总 CK/肌酐/肾功能/电解质/尿液）及暂缓当前用药不等于永久停用降脂治疗均属于医学安全提醒，绝不应标为 treatment、followup_interval、diagnosis 或错误；'
        '以及依据脂蛋白(a)共识说明「已有可靠 Lp(a) 检测结果时通常无需每次常规血脂复查都重复检测，仅在肾病、肝病、急性感染等明确临床理由时由医生决定是否复测」'
        '均属于核对与用药安全提示，不属于肯定诊断、风险分层、新的治疗决定（treatment）或无依据复查安排，不应误标为 treatment 或错误。'
        '没有错误或用法时返回空数组。'
    ) + REPORT_PROVENANCE_GUIDANCE
    claims = [publication_claims(block) for block in blocks]
    data = {'资料': evidence, '问题及对话': question, '草稿': {i: dict(enumerate(rows)) for i, rows in enumerate(claims)},
            '待核实线索': hints}
    temporal = evidence.get('时间证据版本') == report_time_support.VERSION
    if temporal:
        entries = report_time_support.inventory(blocks, publication_claims)
        data['待分类时间表达'] = [{'slot': slot, 'block': index, 'claim': claims[index].index(claim), '原文': phrase}
                            for slot, (index, claim, phrase, _) in enumerate(entries)]
        instructions += (
            ' observation_scope 标记有采样覆盖实际断言的段落，填写 block 和 kind（observed_only、unsupported），'
            'unsupported 给原句 quote。'
            '若「待分类时间表达」非空，JSON 中必须额外包含 time_checks 数组，并逐一对每个 slot 填 {"slot":编号,"block":段落号,"kind":类型}：'
            '测量时点填 observation，引自健康记忆/历史病史/既往报告背景的时间（如“近半年”）填 context，'
            '已登记复查填 personal_followup，条件性复查填 conditional_followup，无依据复查周期填 unsupported。'
            '复查周期提供对应临床审核的 source 编号，未知条件应明确说明。')
    payload = json.dumps(data,
                         ensure_ascii=False, separators=(',', ':'))
    for attempt in range(2):
        try:
            raw = call(instructions, [], payload, report_analysis='review')
            review = parse_review(raw, len(blocks))
            for finding in review.issues:
                if location := anchor_review_claim(claims[finding.block], finding.claim, finding.quote):
                    finding.quote = location[1]
                elif finding.quote and finding.quote not in blocks[finding.block]:
                    finding.quote = None
            for use in review.clinical_uses:
                if use.block >= len(blocks):
                    continue
                location = anchor_review_claim(claims[use.block], use.claim, use.quote)
                if not location:
                    if use.claim is None:
                        continue
                    review.issues.append(Finding(block=use.block, kind='source_check',
                                                 reason='医学用途的声明编号与草稿不符'))
                    continue
                claim, quote = location
                reason = ('医学用途识别未完成，无法核对这一声明的适用证据' if use.kind == 'unclassified'
                          else classified_decision_issue(use.kind, claim, evidence, quotation=quote))
                if reason:
                    if not any(item.block == use.block and item.quote == quote for item in review.issues):
                        review.issues.append(Finding(block=use.block, reason=reason, kind='source_check', quote=quote))
            if temporal:
                for index, reason, quote in report_time_support.findings(review, blocks, evidence, entries, cited_ids):
                    if not any(issue.block == index and (not quote or issue.quote == quote) for issue in review.issues):
                        review.issues.append(Finding(block=index, kind='source_check', reason=reason, quote=quote))
            return review
        except ReportFailure as exc:
            if exc.stage not in ('output_parse', 'empty_output', 'api_request') or attempt:
                raise
            if exc.stage in ('output_parse', 'empty_output'):
                instructions += ' 上次响应不完整，仅返回规定的 JSON 和最必要的核对依据。'
            else:
                event('review_retry', cause=exc.stage, attempt=attempt + 1)
        except (ValidationError, ValueError) as exc:
            codes = ([e['type'] for e in exc.errors(include_input=False, include_context=False)]
                     if isinstance(exc, ValidationError) else ['invalid_block_index'])
            event('output_parse', operation='review', attempt=attempt + 1, errors=codes)
            instructions += ' 上次接口输出的 JSON 结构无法读取，请按给定字段和草稿编号重新返回。'
    raise ReportFailure('output_parse', operation='review')


def json_text(raw):
    text = (raw or '').strip()
    fenced = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, flags=re.S | re.I)
    if fenced:
        return fenced[1].strip()
    start, end = text.find('{'), text.rfind('}')
    if start != -1 and end > start:
        return text[start:end + 1]
    return text


def parse_review(raw, block_count):
    review = Review.model_validate_json(json_text(raw))
    indices = set(review.independent) | {f.block for f in review.issues}
    if block_count > 0 and indices and min(indices) >= 1 and max(indices) == block_count:
        review.independent = [i - 1 for i in review.independent]
        for finding in review.issues:
            finding.block -= 1
        for use in review.clinical_uses:
            if use.block >= 1:
                use.block -= 1
        indices = set(review.independent) | {f.block for f in review.issues}
    if any(i < 0 or i >= block_count for i in indices):
        raise ValueError('invalid block index')
    # A supported observation is not a revision request. Hard local failures are
    # independently enforced in analyze.check even when a model accepts a claim.
    review.issues = [issue for issue in review.issues if issue.verdict == 'error' and not (
        issue.kind == 'source_check'
        and re.search(r'(?:数值|计算|换算)(?:均)?(?:无误|正确)[，,。；;\s]*(?:本项|该项|该处)?疑点不成立[。!！\s]*$', issue.reason)
        and not re.search(r'仍(?:有|存在)|另有|未支持|实际不符|错配|不实|超出依据', issue.reason)
    )]
    return review


_PARAGRAPH_BREAK = re.compile(r'\r?\n[ \t]*\r?\n')


def report_sections(draft):
    """Attach headings to their content before review so fallback cannot publish orphan headings."""
    sections = []
    headings = []
    for block in _PARAGRAPH_BREAK.split(draft.strip()):
        block = block.strip()
        if not block:
            continue
        if re.fullmatch(r'(?:#{1,6} [^\n]+|\*\*[^*\n]+\*\*)', block):
            headings.append(block)
            continue
        section = '\n\n'.join([*headings, block])
        headings.clear()
        if section not in sections:
            sections.append(section)
    return sections


class ReportPreview:
    """Review one early passage in parallel with reading the provider stream."""

    def __init__(self, check, publish):
        self.check = check
        self.publish = publish
        self.pending = ''
        self.task = None
        self.safety_findings = []

    async def receive(self, delta):
        if self.task is not None:
            return
        self.pending += delta
        passages = []
        start = 0
        for boundary in _PARAGRAPH_BREAK.finditer(self.pending):
            paragraph = validated_model_text(self.pending[start:boundary.start()]).strip()
            start = boundary.end()
            if not paragraph:
                continue
            passages.append(paragraph)
            if re.fullmatch(r'#{1,6}\s+[^\n]+', paragraph) or len(paragraph) < 20:
                continue
            self.task = asyncio.create_task(self._verify(passages))
            self.pending = ''
            return

    async def _verify(self, passages):
        try:
            review = await anyio.to_thread.run_sync(self.check, passages, True, abandon_on_cancel=True,
                                                    limiter=anyio.CapacityLimiter(1))
        except ReportFailure:
            return
        self.safety_findings = [issue for issue in review.issues if issue.kind == 'medical_safety' and issue.quote]
        if not review.issues and len(passages) - 1 in review.independent:
            await self.publish('\n\n'.join(passages))

    async def close(self):
        if self.task is not None:
            with anyio.CancelScope(shield=True):
                if not self.task.done():
                    self.task.cancel()
                try:
                    await self.task
                except asyncio.CancelledError:
                    pass


def report_abnormal_findings(context):
    """Collect unambiguous out-of-range readings from one report."""
    report = context.get('当前报告')
    if not report or context.get('所选报告'):
        return []
    confirmed = report['本报告已确认指标']
    codes = {row['code'] for row in confirmed}
    rows = [*confirmed, *(row for row in report['OCR指标候选']
             if row['code'] not in codes and not (row.get('quality_issues') or row.get('conflicts_with'))
             and row.get('status') != 'suspicious')]
    grouped = {}
    for row in rows:
        grouped.setdefault(row['name'], {})[(row['value'], row['unit'], row['finding'])] = row
    return [row for items in grouped.values() if len(items) == 1 for row in items.values()
            if row['finding'] in ('高于报告参考范围', '低于报告参考范围') and row['value'] is not None]


def report_linked_coindicators(context, findings, evidence):
    """Deterministically surface clinically linked same-panel co-indicators for abnormal findings."""
    report = context.get('当前报告')
    if not report or context.get('所选报告') or not findings:
        return []
    abnormal_codes = {row.get('code') for row in findings if row.get('code')}
    abnormal_groups = {CATALOG[code]['group'] for code in abnormal_codes if code in CATALOG}
    if not abnormal_groups:
        return []
    confirmed = report.get('本报告已确认指标', ())
    confirmed_codes = {row['code'] for row in confirmed}
    rows = [*confirmed, *(row for row in report.get('OCR指标候选', ())
             if row['code'] not in confirmed_codes and not (row.get('quality_issues') or row.get('conflicts_with'))
             and row.get('status') != 'suspicious')]
    report_ref = next((key for key, identifier in evidence.get('报告证据', {}).items()
                       if identifier == report.get('报告编号')), None)
    tag = f' [{report_ref}]' if report_ref else ''
    items = []
    seen_codes = set()
    # Prioritize ApoB / TC / TG / HDL-C when lipid panel is abnormal, otherwise preserve panel order.
    priority = {'apob': 0, 'tc': 1, 'hdl': 2, 'tg': 3, 'sdldl': 4, 'apoa1': 5, 'apoe': 6}
    panel_rows = [
        row for row in rows
        if row.get('code') in CATALOG and row['code'] not in abnormal_codes
        and CATALOG[row['code']]['group'] in abnormal_groups
        and row.get('value') is not None
    ]
    panel_rows.sort(key=lambda r: (priority.get(r['code'], 50), r['name']))
    for row in panel_rows:
        if row['code'] in seen_codes:
            continue
        seen_codes.add(row['code'])
        unit = f" {row['unit']}" if row.get('unit') else ''
        low, high = row.get('reference_low'), row.get('reference_high')
        if low is not None and high is not None:
            ref = f'，报告参考范围 {low:g}–{high:g}{unit}'
        elif high is not None:
            ref = f'，报告参考上限 {high:g}{unit}'
        elif low is not None:
            ref = f'，报告参考下限 {low:g}{unit}'
        else:
            ref = ''
        items.append(f"{row['name']} {row['value']:g}{unit}{ref}（{row.get('finding') or '报告参考范围内'}）{tag}")
    if '血脂' in abnormal_groups:
        for calc in evidence.get('当前报告', {}).get('计算指标', ()):
            if calc.get('名称') == '非HDL-C' and calc.get('计算值') is not None:
                items.append(
                    f"非HDL-C（计算值）{calc['计算值']:g} {calc.get('单位', 'mmol/L')}"
                    f"（后端按 {calc.get('公式', '总胆固醇 − HDL-C')} 推导计算，非实验室直接实测，原报告未提供参考范围）"
                )
    return items


def missing_readings(text, findings):
    missing = {(row.get('id'), row['name']): row for row in findings}
    clean = text.replace('**', '').replace('`', '')
    active_codes = set()
    for claim in citation_claims(clean):
        names = list(ANALYTE.finditer(claim))
        claim_codes = {c for n in names if not n.group('non_hdl') for c in ALIAS_CODES.get(n[0].casefold(), ())}
        if claim_codes:
            canonical_names = {CATALOG[c]['name'] for c in claim_codes if c in CATALOG}
            active_codes = claim_codes if len(canonical_names) == 1 else set()
        elif re.match(r'^\s*#{1,6}\s+', claim):
            active_codes = set()
        for i, name in enumerate(names):
            codes = ALIAS_CODES.get(name[0].casefold(), ())
            tail = claim[name.end():names[i + 1].start() if i + 1 < len(names) else None]
            tail = re.sub(
                r'^[\s|（()）\[\]【】*:：]*(?:(?:本次|该次)?(?:实测值|实测数值|测定值|检测值|检测结果|实测结果|结果|读数|数值|水平)?[\s:：为是]*)',
                '', tail)
            reading = READING.match(tail)
            if not codes or not reading or reading['value'] is None:
                continue
            unit = canonical_unit(reading['unit'] or '')
            tolerance = rounding_tolerance(reading['value']) if reading['approx'] else 1e-7
            for row in findings:
                shared = codes & (ALIAS_CODES.get(row['name'].casefold(), ()) if not row.get('code') else {row['code']})
                if shared and (unit or not row['unit']) and any(matches_value(
                        {**row, 'code': code}, 'value', reading['value'], unit, tolerance) for code in shared):
                    missing.pop((row.get('id'), row['name']), None)
        if not names and active_codes:
            if labeled := re.search(
                r'(?:实测值|实测数值|测定值|检测值|检测结果|实测结果|读数)\s*(?:[:：]|为|是)?\s*'
                r'(?P<approx>大约|约)?\s*(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>[A-Za-zμµ/%^0-9.²¹⁹·\-]+)?',
                claim, re.I,
            ):
                unit = canonical_unit(labeled['unit'] or '')
                tolerance = rounding_tolerance(labeled['value']) if labeled['approx'] else 1e-7
                for row in findings:
                    shared = active_codes & (ALIAS_CODES.get(row['name'].casefold(), ()) if not row.get('code') else {row['code']})
                    if shared and (unit or not row['unit']) and any(matches_value(
                            {**row, 'code': code}, 'value', labeled['value'], unit, tolerance) for code in shared):
                        missing.pop((row.get('id'), row['name']), None)
    return list(missing.values())


def describe_reading(row, evidence):
    unit = f" {row['unit']}" if row['unit'] else ''
    source = '（OCR 识别）' if row.get('status') == 'ocr' else ''
    high = row['finding'] == '高于报告参考范围'
    bound = row['reference_high' if high else 'reference_low']
    limit = f"（参考{'上限' if high else '下限'} {bound:g}{unit}）" if bound is not None else ''
    reference = next((key for key, identifier in evidence.get('报告证据', {}).items()
                      if identifier == row.get('report_id')), None)
    return f"{row['name']} {row['value']:g}{unit}{source}，{row['finding']}{limit}" + (f' [{reference}]。' if reference else '。')


def report_generation(context):
    if context.get('解读契约') == report_judgment.VERSION:
        prompt = (report_interpretation_prompt()
                  + '沿用已核实的单位、比较计算、历史报告时点与已有安排。'
                  + report_judgment.PROMPT)
        return prompt, model_evidence(context)
    if context.get('交互模式') == 'report_followup':
        prompt = (
            '你是小康，正在和用户围绕这份已经解读过的体检/检验报告进行多轮连续追问。'
            '【核心前提——上下文继承与去重】「当前报告」已提供原报告实测指标、单位、参考范围、报告日期、原件临床备注、分层目标表及派生计算值（如非HDL-C），'
            '对话历史中也保留了此前解读与用户补充的信息（如用药、家族史）。'
            '**只要「当前报告」已有具体检测数据，严禁声称「缺乏本次体检的具体数值」「未提供报告数据」或要求用户重复上传报告！**\n'
            '【连续追问聚焦规则——严禁每轮重出一篇完整报告】\n'
            '- **只直接回答当前这一轮的问题**，只引用与当前问题直接相关的原报告数值与前轮补充信息。\n'
            '- **不要重复前几轮已经讲过的内容**：除非与当前问题直接相关，不要再次输出完整报告总结，也不要重复展开已经讲过的 ApoB 机制科普、Lp(a) 遗传原理、或无关的正常项目清单。\n'
            '  - 若本轮专门追问 **LDL-C 是否达标**：直接围绕 LDL-C 数值、参考上限、分层目标及影响个体目标的条件作答，**不要顺手重复**大段 ApoB/Lp(a) 科普或无关的 CK-MB/肝功能说明。\n'
            '  - 若本轮专门追问 **他汀用药安全性 / 肝功能 / CK-MB**：直接围绕历史 ALT/AST、CK-MB 与总 CK 的区别、症状导向监测原则及警示信号作答，**不要再重复**血脂总评或 ApoB/Lp(a) 原理。\n'
            '  - 若本轮是 **补充用药与家族史请求综合评估**：聚焦新增信息如何改变原报告核心风险评估与待核实缺项，同样不复述第一轮完整模板。\n'
            '【数据来源隔离与受检者身份硬约束】\n'
            '- 必须明确区分五类信息来源：① 原始报告实测数据 [REPORT-xxx]；② 当前对话中用户明确补充的受检者信息（仅用于本会话条件性分析）；③ 已核对并授权的个人健康档案 [FACT-xxx]；④ 其他家庭成员档案（严禁混入）；⑤ 医学知识与条件性推论 [KB-xxx]。\n'
            '- **引用标签规范**：正文内仅允许使用 `[REPORT-数字]`、`[KB-数字]`、`[FACT-数字]` 三类结构化编号；**严禁在正文中使用 `[会话信息]`、`[用户自述]`、`[本会话补充]`、`[规则约束]`、`[安全原则]`、`[具体药名及剂量]` 等任何其他方括号内部标签**，引用本会话补充信息时直接用「据您本会话补充」「您补充称」等自然中文表述。\n'
            '- 当「数据来源与身份状态」显示受检者身份待核对时：**严禁**引用登录用户或未核对的年龄（切勿擅自称「您 XX 岁」）、**严禁**调用其他家庭成员病史、**严禁**声称「本轮补充信息已入档」或「已写入个人健康档案」。\n'
            '【四项核心医学推理与跨轮一致性硬规则】\n'
            '1. **LDL-C 达标判断（单一收敛表述，禁止输出多个矛盾分支，严格区分历史报告与当前水平）**：\n'
            '   - 严格区分实验室参考上限（如 3.12 mmol/L）、报告所列三档分层目标（低中危 < 3.4、高危 < 2.6、极高危 < 1.8 mmol/L）与受检者个人治疗目标。\n'
            '   - **收敛表达规范（关键）**：当个人风险等级尚未确定时，必须用**单一、连贯、无矛盾的表述**直接说明：「2025-12-08 的 LDL-C 为 3.50 mmol/L，高于实验室参考上限（3.12 mmol/L），也高于报告列示的 3.4、2.6、1.8 mmol/L 三档目标 [REPORT-xxx]；但目前个人风险等级和当前血脂水平尚未确定，因此不能简单直接判定达标与否。」\n'
            '   - **严禁拆成多个互相矛盾的平行分支**（例如严禁在同一回复里同时输出「略高于目标值」「距离目标较远」「显著未达标」），也严禁使用「在此背景下」另起无前提短句；严禁将略高于 3.4 的数值表述为「远未达标」「严重不达标」「显著未达标」；严禁将历史检测结果直接描述为当前年份的「目前数值 / 当前血脂水平」，也不得据此认定当前药物治疗失败或他汀无效。\n'
            '   - 若用户在问题中明确给出某一假设风险层级（例如明确问「如果我属于低危/中危/高危/极高危」），则仅围绕该指定层级给出对应客观对比，并重申最终个人风险等级与目标仍需医生核实。\n'
            '   - **采血时间与当前服药区分**：当前正在服用他汀，**不代表历史报告采血当时已经服药**；在用户未明确确认采血当时是否服药前，不得将当前用药直接推回历史报告日期（例如不要断言「说明在药物干预下指标仍未达到理想水平」），只能采用条件表达（「若 2025-12-08 采血当时已在规律服药…」）并提醒确认采血当时服药状态、具体药名、每日剂量与治疗前基线 LDL-C（注意用自然易懂的小标题，不要把「严禁回溯」「约束」等规则词写成用户可见标题）。\n'
            '   - 个人治疗目标需由医生结合**年龄、既往 ASCVD（动脉粥样硬化性心血管疾病）病史、治疗前基线 LDL-C、当前药物及每日剂量、核实后的早发心血管疾病家族史（亲属关系、发病年龄与卒中分型）以及其他危险因素（高血压、糖尿病、吸烟等）**综合评估确定。\n'
            '2. **跨轮一致的他汀安全性与监测原则（直接回答怎么做，清晰区分三类症状，严禁用历史肝功能证明当前安全）**：\n'
            '   - **【路径 A】无肌肉症状、无肝损伤警示信号且按医生处方规律服药时**：**必须在开头直接回答用户现在该怎么做**——通常按原处方继续规律服用，切勿自行停药、加量或换药；明确无明显肌肉症状时不机械要求常规检测总 CK，稳定服药且无肝损伤症状时不机械要求反复常规查肝功能；历史肝酶仅代表采血当时，CK-MB 不能替代总 CK。\n'
            '   - **【路径 B】若用户本轮已报告明显肌肉疼痛、肌无力伴尿色变深 / 茶色尿（两条路径必须严格分流，切勿混为一谈）**：**必须完整、清晰包含以下 7 项医学安全要点**：\n'
            '     1. 明确指出这种症状组合需要高度警惕严重肌肉损伤，包括**横纹肌溶解**的可能性；\n'
            '     2. 建议**立即前往急诊评估**，不要等待普通门诊或在家观察；\n'
            '     3. **不要继续盲目服用下一剂**，应**暂缓继续服药**并尽快接受医生评估；\n'
            '     4. 说明医生会根据实际情况决定是否检查 **总肌酸激酶（Total CK）、肌酐、肾功能、电解质及尿液相关指标** [KB-xxx]；\n'
            '     5. 明确强调报告中的 **CK-MB 仅用于心肌损伤评估，绝不能当成 Total CK** [KB-xxx]；\n'
            '     6. 明确说明**暂缓当前用药不等同于永久停用降脂治疗** [KB-xxx]；\n'
            '     7. 明确说明后续是否恢复用药、调整剂量或替换其他降脂方案，完全由医生根据急诊和化验评估结果决定 [KB-xxx]。\n'
            '     （**严禁**此时回复按原处方继续服药、在家观察、等待普通门诊或无需查总 CK；措辞上用「不要继续盲目服用下一剂、应暂缓继续服药」而非指令用户永久自行停药。）\n'
            '   - **同一项检查的临床用途与时间边界在所有轮次必须严格一致**：\n'
            '     - **CK-MB（肌酸激酶同工酶 MB）** 在任何轮次都**仅用于评估心肌损伤**，**绝不是**监测他汀相关骨骼肌损伤的总肌酸激酶（Total CK）；**严禁在任何轮次把历史 ALT/AST/CK-MB 正常概括为「提示当时药物耐受性良好」或「证明他汀安全」**！\n'
            '     - **历史 ALT / AST 正常** 必须保留具体历史检测日期（例如 2025-12-08），它**仅反映采血当时的肝酶水平**，**严禁用一年前的 ALT/AST 正常来证明当前年份（如 2026 年）肝功能正常或当前用药安全**。\n'
            '   - **禁止机械要求无症状者常规复查 CK 或反复复查肝功能**：明确说明在**没有明显肌肉症状时，通常不机械/常规要求检测总 CK**；在**稳定服药且没有提示肝损伤症状时，也不机械要求反复常规检测肝功能**；是否需要额外检查应由医生结合当前症状、既往不良反应、药物相互作用及基线情况综合评估决定 [KB-xxx]。\n'
            '   - **明确区分三类症状应对**：① **无症状或普通轻微不适**：按原处方继续、记录感受并在复诊时反馈医生；② **严重肌肉症状警示信号**（不明原因明显/持续肌肉疼痛、肌无力、深色/茶色尿）：尽快就医评估并检测总 CK；③ **肝损伤警示信号**（皮肤或眼白发黄/黄疸、明显皮肤瘙痒、不明原因明显乏力、食欲显著减退）：及时就医评估肝功能。出现后两类信号时**由医生评估是否需要停药或调整方案**（切勿由助手直接下达「应立即停止服药」指令）[KB-xxx]。\n'
            '3. **Lp(a) 历史记录优先调用与辅助检查边界（不机械复查，不机械推荐血管筛查）**：\n'
            '   - 若当前报告或历史档案中已有可靠的 Lp(a) 结果，优先沿用该记录（保留检测日期、数值与原始单位 `mg/dL` 或 `nmol/L`）结合家族史与其他危险因素解释，**不要每次对话都建议重复检测 Lp(a)** [KB-xxx]。\n'
            '   - 严格区分 `mg/dL` 与 `nmol/L`，**严禁使用固定换算系数在两种单位之间自行换算**；不要仅凭 LDL-C 3.50 及 Lp(a) 46 mg/dL 就机械推荐颈动脉超声或血管内皮功能筛查，是否需要进一步辅助检查由接诊医生结合临床资料决定。\n'
            '4. **早发心脑血管家族史与补充字段的准确解析（严格以「本会话受检者结构化补充信息」为准）**：\n'
            '   - 严格读取 `本会话受检者结构化补充信息` 中的字段值：`positive` = 用户自述存在、`negative` = 用户明确选择均无、`unknown` = 尚未提供（**绝不自动转为阴性**）、`conflicting` = 信息冲突（先请用户确认，绝不自行猜选）；独立字段 `prior_peak_lipid`（既往最高血脂数值）、`current_symptoms`（当前是否存在胸闷等不适）与 `additional_note` 各自独立保存，用户明确输入「没有/无」仅表示对应单项为无，**绝不可跨字段改写已选中的阳性家族史或用药情况**！\n'
            '   - 当 `family_history_premature_cardiovascular_disease == positive` 时，将其客观描述为**「值得重视的风险增强线索」**（而非已确诊的 ASCVD 家族史），明确需结合**具体亲属关系、确切发病年龄与心梗/缺血性脑卒中/出血性脑卒中具体类型**进一步核实（不能将所有脑卒中直接等同于动脉粥样硬化性心血管事件）；**严禁仅凭一条未经详细核实的家族史直接确定个人风险等级（高危/极高危）**，也**严禁自动认定受检者患有家族性高胆固醇血症**。\n'
            '5. **跨报告类型通用医学边界（血常规 / 肝功能 / 血糖代谢及其他检验单均适用）**：\n'
            '   - **血常规（白细胞、中性粒细胞、血红蛋白、血小板等）**：客观解释异常项目及同组指标之间的关系（例如白细胞与中性粒细胞同步升高常提示需要结合有无感染、炎症、应激或用药评估，血红蛋白与红细胞/血小板共同判断），**严禁仅凭单项指标异常直接确诊白血病、细菌感染、贫血类型或血液系统疾病**。\n'
            '   - **肝功能（ALT、AST、GGT、总胆红素、白蛋白等）**：清晰区分轻度单次波动（如轻度转氨酶或 GGT 升高且白蛋白正常、无黄疸）与需要尽快进一步评估的情况（如显著升高、伴黄疸/深色尿/明显乏力或白蛋白下降提示合成功能受累），结合饮酒、用药、脂肪肝等因素说明，避免过度诊断肝炎、肝硬化或胆道梗阻。\n'
            '   - **血糖代谢（空腹血糖、糖化血红蛋白、甘油三酯等）**：严格区分单次空腹血糖（反映采血当时瞬时水平，受是否严格空腹/应激影响）、糖化血红蛋白（反映近 2–3 个月平均血糖水平）与糖尿病临床确诊标准；合并甘油三酯等代谢指标异常时说明整体代谢关联，单次异常尚不能直接确诊糖尿病，需由医生结合复查及标准评估确认。\n'
            '【回答篇幅与输出纯净规范】\n'
            '- 开头 1–2 句直奔本轮问题的核心结论，再按当前问题需要分 2–3 个紧凑短节展开，段落控制在 2–4 行，拒绝套话与无关长篇科普。\n'
            '- **严禁输出任何系统/审核占位文本**：正文内**绝不要**写「核验说明：」「## 可核对的报告记录」「本轮补充信息已入档」「> 状态：」「> 当前仍基于本份未核对报告作答」或整段身份核对模板（状态提示由系统统一渲染，信息不足时直接用自然通俗的中文说明，例如「目前提供的信息还不足以确定个人风险等级」「目前缺少服药前的血脂数据，暂时无法准确判断降脂幅度」）。\n'
            '- 严格遵循医学安全与溯源边界：不确诊/排除疾病，不编造数值或参考范围，不给无依据复查周期，严禁「总白蛋白」等错误名称或给非HDL-C编造参考范围；准确区分 [REPORT-xxx]、[FACT-xxx]、[KB-xxx]。段落之间留空行。'
        ) + CITATION_PROMPT
        return prompt, model_evidence(context)
    prompt = report_interpretation_prompt() + CITATION_PROMPT
    prompt += ('结合已知年龄、性别和检验条件，无须再问已提供的信息。有可比历史时按日期和条件解释变化。'
               '测量口径核对区分 same、different、unknown。未知意味着尚无法证实相同或不同。历史变化计算若标记 recorded_values，只能陈述报告读数对照。'
               '如果有报告后的已确认测量或随访安排，说明它们怎样改变目前的判断或下一步。'
               '冲突记录不给出单一结论，已排定事项只能称为计划。有用药计划或自述时注明来源与时间。'
               '数据冲突只影响对应项目及依赖它的计算。同日需分别核对的报告读数单列出处，不判断哪份错误。其余项目照常解释。'
               '不同指标的不同检测日期分别交代；检测条件未注明时，勿默认空腹、家庭或诊室测量。'
               '质量单位的等价换算可以直接说明，能否据此判断趋势则要另看检测方法与条件。'
               '重要的日期、冲突和影响决策的资料缺项可分别成句，避免与推断捆在同一句。'
               '由你统一写成一份连贯且零重复的医学分析：首段直接给出核心总结（2–4 句，无套话），接着仅用 `### 重点指标与关联分析` 展开医学原理、指标关联与已授权的历史/风险分析，最后用 `### 下一步建议` 给出最多 3 条可执行行动。'
               '深度随资料复杂程度调整。说明重要异常的临床意义、可能机制或原因、哪些证据支持或削弱这些解释，以及哪些信息会改变管理。'
               '区分本单标记、指南人群参考值、风险增强因素及个体目标，表格结合标题、单位、脚注和适用条件使用。'
               '若直接适用的指南给出仅由发现即达到的风险分层数值门槛，说明是否达到数值门槛及剩余适用条件。'
               '报告时间未知时仍可解释这次实测值和有关界限，勿把该读数当作现状或趋势。'
               '每条事实只展开一次，后文补充新推理，绝不重复卡片里的实测值/参考范围或把正常项目再写成文字清单。结论引用已授权的病史、用药、自述和历史数据，区分既往与当前。'
               '分析段解释机制、关联和临床意义，行动段说明做什么及用途；不在正文中罗列文本追问选择题。'
               '旧报告按报告日期解读，不能据此保证当前安全。参考表的采血条件只约束使用该表比较时的口径。'
               '未授权的资料仅说明本轮范围。已提供读数但条件未知时，明确缺失的是条件。先完成此次分析再自然衔接比较或复查。'
               '按实际观测窗口解释变化。同一参考范围不能证明检测方法相同。复查以已有安排或具备复查用途审核的适用证据为依据。'
               '缺少可支持时间的临床审核时，说明检查目的、可比条件和决定安排所缺的资料。通用急症清单不例行展开。'
               '不要将百分点写成相对百分比。重要医学结论就近引用适用文献，并按提供的完整编号标注报告。按论点分段，段落之间留空行。')
    return prompt, model_evidence(context)


def analyze(context, history, question, generate, reviewer, *, publish=None, progress=None, structured=False):
    system, evidence = report_generation(context)
    facts = evidence.get('同一成员的个体化背景', {}).get('结构化健康事实', [])
    if not structured:
        system += REPORT_PROVENANCE_GUIDANCE
        if facts:
            system += FACT_CITATION_PROMPT
    findings = report_abnormal_findings(context) if question == DEFAULT_REPORT_QUESTION and not structured else []
    if findings:
        evidence['本报告需逐项解读的异常'] = [describe_reading(row, evidence) for row in findings]
        if coindicators := report_linked_coindicators(context, findings, evidence):
            evidence['本报告异常同组重点关联指标'] = coindicators
        system += ('在「### 重点指标与关联分析」下按临床优先级展开每项异常的医学机制与管理意义：每项只需在首句自然融入一次带单位的实测值（如「**LDL-C（3.50 mmol/L）** 偏高…」），严禁再拆出「实测值 / 参考范围 / 分级目标」三行清单重复上方卡片，也勿出现缺少指标名称的孤立「实测数值：...」段落。'
                   '严格照录结构化数据中的实测数值和参考范围上下界，切勿修改小数点或编造参考范围；当 LDL-C 同时高于实验室参考上限及报告列示的低中危目标（如 3.50 mmol/L > 3.12 且 > 3.4 mmol/L）时，严禁说成「在某些低中危人群的常规参考范围内」。'
                   '清晰区分 LDL-C（颗粒携带的胆固醇总量）与 ApoB（致动脉粥样硬化脂蛋白颗粒数量），不得仅凭 LDL-C 升高直接推断脂蛋白颗粒数量增加。'
                   '不要仅凭血脂偏高（如 LDL-C 3.50 与 Lp(a) 46 mg/dL）就机械推荐颈动脉超声或血管内皮功能筛查，是否需要进一步辅助检查应由接诊医生结合完整临床资料决定；正文除 [REPORT-数字]/[KB-数字]/[FACT-数字] 外严禁使用任何其他方括号内部标签。'
                   '引用指南界值时在同一句注明适用的人群或条件。缺少疾病分层资料时仍保留已证实的数值对照。')
    elif context.get('交互模式') == 'report_followup' and not structured:
        followup_abn = report_abnormal_findings(context)
        if followup_abn:
            evidence['本报告核心异常参考'] = [describe_reading(row, evidence) for row in followup_abn]
            if coindicators := report_linked_coindicators(context, followup_abn, evidence):
                evidence['本报告异常同组重点关联指标'] = coindicators
    preview = None
    event('context_ready', reports=len(context.get('所选报告') or [context['当前报告']]),
          history_rows=len(evidence['同一成员的相关历史指标']), conversation_turns=len(history),
          medication_plans=len(context['同一成员的个体化背景']['用药计划']))
    hard_report_errors = {
        '报告已有该项实测值却称未提供', '范围内指标被描述为异常', '指标单位换算错误或两种单位无法可靠换算',
        '实验室参考界限与报告不符', '同一回答内部参考范围存在矛盾', '非HDL-C的数值与报告计算不符',
        '计算指标非HDL-C在原报告中未提供参考范围',
        '指标名称不准确：请区分总蛋白、白蛋白、球蛋白与白球比，勿使用「总白蛋白」',
        '未注明空腹的葡萄糖结果被写成空腹实测值', '未注明测量场所的血压记录被写成家庭血压',
    }

    def is_hard_report_error(reason):
        return bool(reason and (
            reason in hard_report_errors
            or reason.startswith((
                '回答包含没有来源支持的',
                '表述过度：',
                '结论分支矛盾：',
                '目标范围描述错误：',
                '医学表达不准确：',
                '家族史风险边界错误：',
                '辅助检查建议越界：',
                '严重肌肉症状安全越界：',
                '时间边界错误：',
                '时间与疗效边界错误：',
                '时间线回溯错误（5C约束）：',
                '事实极性反转错误：',
                '事实推演越界：',
                '事实极性冲突：',
                '医学安全越界：',
            ))
        ))

    validation_context = {**context, '本次问题': question}

    def report_value_issue(text):
        ok, reason = validate_report_answer(text, validation_context)
        return None if ok else reason

    def sample_issue(text):
        has_report = bool(set(cited_ids(text)) & evidence.get('报告证据', {}).keys())
        return sampled_state_issue(text, evidence['实际观测窗口'], report_measurement=has_report)

    detectors = [lambda text: citation_issue(text, evidence)]
    if not structured:
        detectors.extend((lambda text: trend_claim_issue(text, evidence.get('同一成员的相关历史指标', ()), evidence['历史变化计算']),
                          external_record_attribution_issue, lambda text: fact_citation_issue(text, facts), sample_issue))

    def local_issue(text):
        for detector in detectors:
            if reason := detector(text):
                return reason
        reason = report_value_issue(text)
        return reason if is_hard_report_error(reason) else None

    def check(passages, strict=False, linked=None):
        hints, invalid, carried = {}, [], []
        for i, passage in enumerate(passages):
            # The local gates supply concrete statement errors. The semantic
            # reviewer still receives context for compound and nuanced claims.
            detectors_with_errors = [(detector, reason) for detector in detectors if (reason := detector(passage))]
            report_issue = report_value_issue(passage)
            if is_hard_report_error(report_issue):
                detectors_with_errors.append((report_value_issue, report_issue))
            elif report_issue:
                hints[i] = report_issue
            if detectors_with_errors:
                claims = publication_claims(passage)
                for detector, reason in detectors_with_errors:
                    matches = [claim for claim in claims if detector(claim) == reason]
                    invalid.extend(Finding(block=i, kind='source_check', reason=reason, quote=claim)
                                   for claim in matches or (None,))
            if not strict and preview:
                for finding in preview.safety_findings:
                    if finding.quote in passage:
                        carried.append(finding.model_copy(update={'block': i}))
                        hints.setdefault(i, finding.reason)
        if len(passages) > 1:
            whole_issue = report_value_issue('\n\n'.join(passages))
            if whole_issue and (
                whole_issue == '同一回答内部参考范围存在矛盾'
                or whole_issue.startswith('结论分支矛盾：')
            ):
                invalid.append(Finding(block=len(passages) - 1, kind='source_check', reason=whole_issue, quote=None))
        invalid_hints = {finding.block: finding.reason for finding in invalid}
        if strict and (hints or invalid):
            return Review(issues=[*invalid, *(Finding(block=i, reason=reason, kind='source_check')
                                            for i, reason in hints.items())])
        for finding in invalid:
            event('deterministic_publication_check', route='report', block=finding.block, reason=finding.reason)
        query = {'本次问题': question, '此前对话': history}
        if linked is not None:
            query['逐段证据范围'] = {i: {'facts': row.facts, 'sources': row.sources} for i, row in enumerate(linked)}
            query['核对要求'] = (
                '每段的报告编号指向该段所用报告读数，健康自述或既有安排由逐段 facts 支持，不需要归于报告。'
                '明确注明本轮未提供的情况不等于声称病史不存在。检查是否将候选原因说成确诊、或把偏离上限说成两次变化。'
                '证据支持的条件性鉴别与优先核对可以保留。单项正常不能排除某病因；同时偏高或一高一正常是检测模式，可以描述。'
                '用户明确说出的当前症状以问题为依据。当前症状未知时，即便报告某项在范围内，也不能说不紧急或可安心等待。'
                '历史读数只说明当时。单凭超出实验室上限的倍数不能给疾病分期或宣称损伤严重度。'
                '本轮未提供相关数据是可核对的范围表述。先用已给出的记录核对，没有具体冲突则勿标记。'
                '请提供所有可独立保留的段落编号，包括与被标记段落相邻但判断依据独立的段落。'
            )
        if strict:
            query['核对范围'] = '这只是先生成的部分。核对当前段落是否正确、完整且可独立解读，后续内容还在生成。'
        review = reviewer(passages, evidence, query, {**hints, **invalid_hints})
        identified = {(finding.block, finding.quote) for finding in review.issues}
        review.issues.extend(finding for finding in invalid if (finding.block, finding.quote) not in identified)
        review.issues.extend(finding for finding in carried if (finding.block, finding.quote) not in identified)
        return review

    if structured:
        return analyze_judgment(evidence, system, history, question, generate, check, publish, progress)
    raw = ''
    for attempt in range(2):
        try:
            if publish is not None and attempt == 0:
                preview = ReportPreview(check, publish)
                anyio.from_thread.run(progress, 'generating_report')
                try:
                    raw = generate(system, history, question, report_analysis=True, evidence=evidence, delta=preview.receive)
                finally:
                    anyio.from_thread.run(preview.close)
            else:
                raw = generate(system, history, question, report_analysis=True, evidence=evidence)
            break
        except ReportFailure as exc:
            if exc.stage not in ('output_parse', 'empty_output') or attempt:
                raise
            event('generate_retry', cause=exc.stage, attempt=attempt + 1)
    draft = validated_model_text(raw).strip()
    blocks = report_sections(draft)
    draft = '\n\n'.join(blocks)
    if publish is not None:
        anyio.from_thread.run(progress, 'checking_report')
    observations = [row for selected in context.get('所选报告', (context.get('当前报告', {}),))
                    for row in selected.get('本报告已确认指标', ())]
    return finalize_report_passages(blocks, draft, evidence, system, history, question, generate, check,
                                    findings=findings, observations=observations, local_issue=local_issue)


def judgment_repair_targets(judgment, linked, rejected_slots, review):
    targets = {slot: reasons[:] for slot, reasons in rejected_slots.items()}
    for issue in review.issues:
        slot = linked[issue.block].slot
        finding = f'{issue.quote}：{issue.reason}' if issue.quote else issue.reason
        targets.setdefault(slot, []).append(finding)
    original = judgment.model_dump()
    return {f'{field}:{index}': {
        '原条目': original[field] if field == 'summary' else original[field][index],
        '核对问题': list(dict.fromkeys(reasons)),
    } for (field, index), reasons in targets.items()}


def apply_judgment_repair(judgment, targets, raw):
    replacements = json.loads(json_text(raw))
    if not isinstance(replacements, dict) or not replacements or replacements.keys() - targets.keys():
        raise ValueError('修订只能替换指定条目。')
    updated = judgment.model_dump()
    for key, value in replacements.items():
        field, index = key.split(':')
        if field == 'summary':
            updated[field] = value
        else:
            updated[field][int(index)] = value
    return report_judgment.Judgment.model_validate(updated)


def judgment_request_evidence(evidence):
    """Show the citation for a quality concern without making its OCR row an eligible fact."""
    def report(item):
        readings = [{**{key: value for key, value in row.items() if key != 'id'},
                     '疑点引用': report_ref.get(row.get('report_id'))}
                    if row.get('status') == 'suspicious' else row for row in item['检测结果']]
        return {**item, '检测结果': readings}

    report_ref = {identifier: key for key, identifier in evidence.get('报告证据', {}).items()}
    if '所选报告' in evidence:
        return {**evidence, '所选报告': [report(item) for item in evidence['所选报告']]}
    return {**evidence, '当前报告': report(evidence['当前报告'])}


def exclude_flagged_unchanged(passages, checked, review):
    flagged = {checked[issue.block] for issue in review.issues}
    return [passage for passage in passages if passage not in flagged]


def analyze_judgment(evidence, system, history, question, generate, check, publish, progress):
    if publish is not None:
        anyio.from_thread.run(progress, 'generating_report')
    evidence = {**evidence, '本轮用户陈述引用': 'question:current', '本轮用户问题': question}
    request_evidence = judgment_request_evidence(evidence)
    failure = 'output_parse'
    for attempt in range(2):
        try:
            raw = generate(system, history, question, report_analysis='judgment', evidence=request_evidence)
            judgment = report_judgment.Judgment.model_validate_json(json_text(raw))
            break
        except ReportFailure as exc:
            if attempt or exc.stage not in ('output_parse', 'empty_output'):
                raise
            failure = exc.stage
            system += '\n请直接输出一个 JSON 对象，只包含规定字段。'
        except ValueError:
            event('output_parse', operation='judgment', attempt=attempt + 1)
            system += '\n请修正 JSON 结构并保留基于本次资料的综合解读。'
    else:
        raise ReportFailure(failure, operation='judgment')

    if publish is not None:
        anyio.from_thread.run(progress, 'checking_report')

    def verify(candidate):
        rejected_slots = {}
        linked, _ = report_judgment.linked_passages(candidate, evidence, rejected_slots=rejected_slots)
        blocks = [item.text for item in linked]
        review = check(blocks, linked=linked) if blocks else Review(issues=[])
        if review.issues:
            safe = [linked[index] for index in independently_safe_passages(blocks, review)]
        else:
            safe = linked
        return linked, rejected_slots, review, safe

    linked, rejected, review, safe = verify(judgment)
    targets = judgment_repair_targets(judgment, linked, rejected, review)
    result = report_judgment.render(safe, evidence, partial=bool(targets))
    if not targets:
        if result:
            return result
        raise ReportFailure('source_check', operation='judgment')

    event('judgment_repair_start', entries=len(targets), link_rejections=len(rejected),
          review_issues=len(review.issues))
    request = {**request_evidence, '仅替换这些条目': targets, '全文原稿供交叉核对': judgment.model_dump()}
    repair = ('\n复核发现部分条目需要修正。返回 JSON 对象，键为“仅替换这些条目”中的键，值为与原条目字段相同的对象。'
              '示例：{"findings:0":{"text":"修订后的正文","facts":["匹配的事实ID"],"sources":[]}}。键和依据仅使用实际资料。'
              '原稿其余条目保持原样。只修正证据、事实、适用性或重复的问题，保留条目中有价值且可核对的新信息。'
              '缺少依据时缩小结论，解释哪些事实使假设更值得核对，以及下一步怎样验证。'
              '无需列出无法有根据地修正的键。不要输出整份 JSON 草稿，直接返回替换对象。')
    try:
        raw = generate(report_interpretation_prompt() + repair, history, question,
                       report_analysis='judgment', evidence=request)
        revised = apply_judgment_repair(judgment, targets, raw)
        if revised != judgment:
            rechecked_links, remaining, checked, repaired = verify(revised)
            # Both reviews apply to identical text/evidence. A partial repair
            # must not resurrect a passage that either pass explicitly rejected.
            safe = exclude_flagged_unchanged(safe, rechecked_links, checked)
            result = report_judgment.render(safe, evidence, partial=True)
            repaired = exclude_flagged_unchanged(repaired, linked, review)
            partial = bool(remaining or checked.issues or len(repaired) < len(rechecked_links))
            repaired_result = report_judgment.render(repaired, evidence, partial=partial)
            safe_slots = {item.slot for item in safe}
            repaired_slots = {item.slot for item in repaired}
            recovered = safe_slots < repaired_slots
            if repaired_result and (not result or not partial or recovered):
                event('judgment_repair_accepted', partial=partial, recovered=len(repaired_slots - safe_slots))
                return repaired_result
    except (ReportFailure, ValueError):
        event('judgment_repair_failed')
    if result:
        return result
    raise ReportFailure(review.issues[0].kind if review.issues else 'source_check', operation='judgment')


def format_partial_verification_note(issues, body=''):
    """Translate internal review omissions into plain, patient-friendly medical uncertainty phrasing.

    NEVER exposes internal reviewer/validator jargon, prompt rules, or audit instructions to users.
    Internal details are recorded via structured backend telemetry events only.
    """
    if not issues:
        return ''
    reasons = ' '.join((getattr(f, 'reason', None) or '') for f in issues)
    if any(k in reasons for k in ('风险等级', '治疗目标', '确定诊断', '个人风险定级')):
        if not any(k in body for k in ('不足以确定个人风险等级', '个人风险分层', '由医生', '由接诊医生')):
            return '目前提供的信息还不足以确定个人风险等级与专属治疗目标，建议由接诊医生结合完整临床资料综合评估。'
        return ''
    if any(k in reasons for k in ('复查', '监测', '周期', '采样点')):
        if not any(k in body for k in ('由医生', '由接诊医生', '遵医嘱')):
            return '具体复查时机与检查项目需由接诊医生结合当前症状及整体情况综合安排。'
        return ''
    return ''


def finalize_report_passages(blocks, draft, evidence, system, history, question, generate, check, *,
                             findings=(), observations=(), local_issue=None):
    issue = local_issue or (lambda claim: citation_issue(claim, evidence))
    subject_verified = not bool(evidence.get('受检者范围'))
    is_followup = evidence.get('交互模式') == 'report_followup'

    def _clean(raw_text):
        cleaned = dedupe_paragraph_citations(raw_text)
        return strip_internal_audit_leakage(cleaned, subject_verified=subject_verified, strip_status_echo=True)

    def retain(candidate, result):
        if not result.issues:
            return candidate
        rejected = {}
        for finding in result.issues:
            rejected.setdefault(finding.block, []).append(finding.quote)
        return reviewed_fragments(candidate, rejected, issue, independent=set(result.independent))

    review = check(blocks)
    missing = missing_readings(draft, findings)
    if not review.issues and not missing:
        event('accepted', blocks=len(blocks))
        return _clean(draft)

    safe = retain(blocks, review)
    active_issues = list(review.issues)
    missing_after_prune = missing_readings('\n\n'.join(safe), findings) if findings else []
    for kind in {finding.kind for finding in review.issues}:
        event(kind, blocks=sorted({finding.block for finding in review.issues if finding.kind == kind}))
    failure_stage = review.issues[0].kind if review.issues else 'repair_failed'
    # Localizable errors can be removed without re-generating and re-reviewing
    # the whole report. One repair is kept for missing analysis or an unbound block.
    if missing or missing_after_prune or not safe or any(not finding.quote for finding in review.issues):
        original = review.issues
        try:
            event('repair_start', count=len(original))
            targets = [{'段落': finding.block, '问题': finding.reason,
                        '需核对句': finding.quote or blocks[finding.block]} for finding in original]
            pending_findings = list({(row.get('id'), row['name']): row for row in (*missing, *missing_after_prune)}.values())
            raw = generate(system + '修订报告。保留已核实的事实与独立解释，只纠正列出的声明及补足缺少的项目。',
                           history, question, report_analysis=True,
                           evidence={**evidence, '已核对内容': safe, '需处理的声明': targets,
                                     '待补足的异常': [describe_reading(row, evidence) for row in pending_findings]})
            revised = report_sections(validated_model_text(raw))
            revised_review = check(revised)
            # A finding on either draft still applies to the same verbatim claim.
            for candidate, result, earlier in ((blocks, review, revised_review), (revised, revised_review, review)):
                known = {(finding.block, finding.quote) for finding in result.issues}
                for finding in earlier.issues:
                    if finding.quote:
                        result.issues.extend(finding.model_copy(update={'block': block})
                                             for block, line in enumerate(candidate)
                                             if finding.quote in line and (block, finding.quote) not in known)
            revised_text = '\n\n'.join(revised)
            if revised and not revised_review.issues and not missing_readings(revised_text, findings):
                event('accepted_after_repair')
                return _clean(revised_text)
            kept_orig = retain(blocks, review)
            if kept_orig:
                safe = kept_orig
                active_issues = list(review.issues)
            else:
                safe = retain(revised, revised_review)
                active_issues = list(revised_review.issues)
            event('repair_failed', remaining=len(revised_review.issues), cause=failure_stage)
        except (HTTPException, ValueError) as exc:
            failure_stage = getattr(exc, 'stage', 'repair_failed')
            event('repair_failed', cause=failure_stage, error=type(exc).__name__)

    text = '\n\n'.join(safe)
    missing = missing_readings(text, findings) if not is_followup else []
    covered = {(row.get('report_id'), row['name'], row['value']) for row in missing}
    extra = ([row for row in missing_readings(text, observations)
              if (row.get('report_id'), row['name'], row['value']) not in covered]
             if not is_followup else [])
    readings = ['- ' + describe_reading(row, evidence) for row in missing] + observation_readback(extra, evidence)
    if readings:
        safe.append('## 报告原文指标补充\n\n' + '\n'.join(readings))
    if safe:
        cleaned_body = _clean('\n\n'.join(safe))
        if cleaned_body:
            event('partial_analysis', retained=len(safe), supplemental_readings=len(readings),
                  omitted_count=len(active_issues),
                  omitted_kinds=sorted({f.kind for f in active_issues}))
            note = format_partial_verification_note(active_issues, body=cleaned_body)
            return f'{cleaned_body}\n\n{note}' if note else cleaned_body
    raise ReportFailure(failure_stage)


def independently_safe_passages(blocks, review):
    flagged = {item.block for item in review.issues}
    return {i: blocks[i] for i in sorted(set(review.independent) - flagged)}

