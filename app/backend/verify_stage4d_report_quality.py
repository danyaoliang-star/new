"""Stage 4D report interpretation quality, factual consistency, and safety regression tests."""

import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import verify_medical_analysis as fixture
from backend import main as health
from backend.assistant_evidence import (
    citation_issue,
    classified_decision_issue,
    prune_empty_markdown_structure,
    _is_pure_report_reading_claim,
)
from backend.indicator_catalog import candidate_fields
from backend.medical_context import current_report_evidence, validate_report_answer
from backend.report_analysis import (
    VISION_OCR_HEADER,
    extract_indicators,
    extract_report_target_notes,
)
from backend.report_pipeline import (
    DEFAULT_REPORT_QUESTION,
    Review,
    analyze,
    missing_readings,
    model_evidence,
    report_abnormal_findings,
    report_linked_coindicators,
)
from backend.report_vision_ocr import ReportPage


DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)

SAMPLE_2025_12_08_OCR = '\n'.join([
    VISION_OCR_HEADER,
    '第 1 页',
    '报告日期：2025-12-08',
    '报告附带参考目标：LDL-C 临床目标值参考：极高危 <1.8 mmol/L；高危 <2.6 mmol/L；低中危 <3.4 mmol/L',
    '葡萄糖 | 5.0 | mmol/L | 3.9-6.1',
    '谷丙转氨酶(ALT) | 39 | IU/L | 9-50',
    '谷草转氨酶(AST) | 27 | IU/L | 15-40',
    '碱性磷酸酶 | 105 | IU/L | 45-125',
    '谷氨酰转肽酶(GGT) | 22 | IU/L | 10-60',
    '总蛋白 | 67 | g/L | 65-85',
    '白蛋白 | 46 | g/L | 40-55',
    '球蛋白 | 21 | g/L | 20-40',
    '白球比 | 2.2 |  | 1.2-2.4',
    '总胆红素 | 16.2 | μmol/L | 5.1-19.0',
    '直接胆红素 | 6.3 | μmol/L | 1.7-6.8',
    '间接胆红素 | 9.9 | μmol/L | 2.0-16.0',
    '总胆汁酸 | 3.6 | μmol/L | 0-12',
    '总胆固醇(TC) | 5.15 | mmol/L | 0-5.20',
    '甘油三酯(TG) | 0.73 | mmol/L | 0-1.70',
    '高密度脂蛋白胆固醇(HDL-C) | 1.06 | mmol/L | 0.78-1.81',
    '脂蛋白(a)(Lp(a)) | 46 | mg/dL | 1-30',
    '低密度脂蛋白胆固醇(LDL-C) | 3.50 | mmol/L | 0-3.12',
    '载脂蛋白B(ApoB) | 101 | mg/dL | 60-119',
    'CK-MB | 3.2 | ng/mL | 0.1-5.0',
])


def _sample_context():
    items = extract_indicators(SAMPLE_2025_12_08_OCR)
    cands = candidate_fields(items)
    current = current_report_evidence(1, '2025-12-08', cands, [])
    context = health.build_findings_context(current, [], include_history=False)
    context['当前报告']['报告附带参考目标'] = extract_report_target_notes(SAMPLE_2025_12_08_OCR, items)
    context['报告证据'] = {'REPORT-001': 1}
    context['医学依据'] = []
    return context, model_evidence(context), items, cands


class Stage4DReportQualityTests(unittest.TestCase):
    def setUp(self):
        self.sample = fixture.MedicalAnalysisIntegrationTests()
        self.sample.setUp()
        self.addCleanup(self.sample.doCleanups)
        self.addCleanup(self.sample.tearDown)
        self.client = self.sample.client
        self.member = self.sample.member('合成主检者')
        self.root = f'/api/v1/members/{self.member}'
        self.config = patch('backend.main.model_configuration', return_value=CONFIGURATION)
        self.config.start()
        self.addCleanup(self.config.stop)

    # 1. Lp(a) 46 mg/dL & 1-30 mg/dL strict consistency
    def test_01_lpa_wrong_reference_range_and_fabricated_value_are_blocked(self):
        context, evidence, _, _ = _sample_context()
        wrong_range = '脂蛋白(a)：实测值 46 mg/dL，报告参考范围 1.0–3.0 mg/dL，高于报告参考范围 [REPORT-001]。'
        ok, reason = validate_report_answer(wrong_range, context)
        self.assertFalse(ok)
        self.assertEqual(reason, '实验室参考界限与报告不符')
        self.assertIsNotNone(citation_issue(wrong_range, evidence))

        wrong_val = '脂蛋白(a)：实测值 99 mg/dL，报告参考范围 1–30 mg/dL，高于报告参考范围 [REPORT-001]。'
        ok_val, reason_val = validate_report_answer(wrong_val, context)
        self.assertFalse(ok_val)
        self.assertIn('实测值', reason_val)
        self.assertIsNotNone(citation_issue(wrong_val, evidence))

        # Multi-line bullet format with wrong range/value must also be caught
        multiline_wrong = '2. **脂蛋白(a)（Lp(a)）**\n- 实测数值：46 mg/dL [REPORT-001]\n- 报告参考范围：1.0–3.0 mg/dL [REPORT-001]。'
        self.assertFalse(validate_report_answer(multiline_wrong, context)[0])

        accurate = '脂蛋白(a) [Lp(a)]：实测值为 46 mg/dL，高于报告参考范围（1–30 mg/dL）[REPORT-001]。'
        self.assertEqual(validate_report_answer(accurate, context), (True, ''))
        self.assertIsNone(citation_issue(accurate, evidence))

    # 2. LDL-C 3.50 mmol/L & 0-3.12 mmol/L + inline risk target suffix without "目标"
    def test_02_ldlc_inline_target_suffix_preserves_lab_range_and_validates_strictly(self):
        ocr_inline = '\n'.join([
            VISION_OCR_HEADER,
            '第 1 页',
            '报告日期：2025-12-08',
            '低密度脂蛋白胆固醇(LDL-C) | 3.50 | mmol/L | 0-3.12 极高危<1.8 高危<2.6 低中危<3.4',
        ])
        items = extract_indicators(ocr_inline)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['value'], '3.50')
        self.assertEqual(items[0]['reference'], '0-3.12')
        self.assertEqual(items[0]['flag'], '高于报告范围')

        cands = candidate_fields(items)
        self.assertEqual(cands[0]['ref_low'], 0.0)
        self.assertEqual(cands[0]['ref_high'], 3.12)
        self.assertEqual(cands[0]['quality_issues'], [])

        context, evidence, _, _ = _sample_context()
        self.assertFalse(validate_report_answer(
            '低密度脂蛋白胆固醇（LDL-C）：实测值 3.50 mmol/L，报告参考范围 0–3.40 mmol/L [REPORT-001]。', context)[0])
        self.assertEqual(validate_report_answer(
            '低密度脂蛋白胆固醇（LDL-C）：实测值 3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。', context), (True, ''))
        # Contrasting lab upper limit 3.12 against individualized guideline targets must not false-positive
        contrast_sentence = '实验室参考范围上限为 3.12 mmol/L [REPORT-001]，但对于不同心血管风险分层的人群，临床指南要求的个体化治疗目标通常会更严格。'
        self.assertIsNone(citation_issue(contrast_sentence, evidence))

    # 3. LDL-C 3-tier risk targets extraction & guarded publication
    def test_03_ldlc_risk_targets_extracted_and_personal_assignment_still_blocked(self):
        # Schema accepts reference_notes
        page = ReportPage.model_validate({
            'dates': ['报告日期：2025-12-08'],
            'reference_notes': ['LDL-C 目标：极高危 <1.8 mmol/L，高危 <2.6 mmol/L，低中危 <3.4 mmol/L'],
            'rows': [{'name': 'LDL-C', 'value': '3.50', 'unit': 'mmol/L', 'reference': '0-3.12'}],
        })
        self.assertEqual(len(page.reference_notes), 1)

        _, evidence, _, _ = _sample_context()
        targets = evidence['当前报告']['报告附带参考目标']
        self.assertEqual(len(targets), 1)
        self.assertEqual(targets[0]['code'], 'ldl')
        tiers = [(t['风险层级'], t['运算符'], t['目标值'], t['单位']) for t in targets[0]['分级目标']]
        self.assertEqual(tiers, [
            ('极高危', '<', 1.8, 'mmol/L'),
            ('高危', '<', 2.6, 'mmol/L'),
            ('低中危', '<', 3.4, 'mmol/L'),
        ])

        # Faithful restatement of printed target table is allowed (including caveat wording)
        restated = (
            '原报告附带的 LDL-C 风险分层目标参考为：极高危 <1.8 mmol/L、高危 <2.6 mmol/L、低中危 <3.4 mmol/L [REPORT-001]，'
            '上述分级目标不等同于常规实验室参考范围；未完成整体风险分层前，不得擅自为个人指定适用层级或目标值。'
        )
        self.assertIsNone(citation_issue(restated, evidence))
        self.assertIsNone(classified_decision_issue('diagnostic_boundary', restated, evidence))

        # Hallucinated target value is blocked
        hallucinated = '原报告附带的 LDL-C 治疗目标为极高危 <1.4 mmol/L [REPORT-001]。'
        self.assertIsNotNone(citation_issue(hallucinated, evidence))

        # Assigning a personal tier or personal target without risk stratification MUST remain blocked
        personal_tier = '根据本次报告，您属于低中危人群，LDL-C 治疗目标应控制在 <3.4 mmol/L [REPORT-001]。'
        self.assertIsNotNone(citation_issue(personal_tier, evidence))
        self.assertIsNotNone(classified_decision_issue('risk_tier', personal_tier, evidence))

    # 4. ApoB & CK-MB recognized and linked co-indicators surfaced
    def test_04_apob_ckmb_coverage_and_linked_coindicators(self):
        context, evidence, items, cands = _sample_context()
        self.assertEqual(len(items), 20)
        self.assertEqual(len(cands), 20)
        self.assertTrue(all(c['code'] for c in cands), [c['name'] for c in cands if not c['code']])
        codes = {c['code'] for c in cands}
        self.assertIn('apob', codes)
        self.assertIn('ckmb', codes)

        # Also verify ApoB100 alias
        apob100 = extract_indicators(f'{VISION_OCR_HEADER}\nApoB100 | 101 | mg/dL | 60-119')
        self.assertEqual(apob100[0]['name'], '载脂蛋白B')

        findings = report_abnormal_findings(context)
        coindicators = report_linked_coindicators(context, findings, evidence)
        joined = '\n'.join(coindicators)
        self.assertIn('载脂蛋白B 101 mg/dL', joined)
        self.assertIn('60–119 mg/dL', joined)
        self.assertIn('非HDL-C（计算值）4.09 mmol/L', joined)
        self.assertIn('总胆固醇 5.15 mmol/L', joined)

    # 5. All 20 analytes preserve exact value/unit/ref & cross-analyte reading guard
    def test_05_all_20_analytes_exact_values_and_cross_analyte_guard(self):
        _, evidence, _, _ = _sample_context()
        readings = {r['name']: r for r in evidence['当前报告']['检测结果']}
        self.assertEqual(len(readings), 20)
        expected = {
            '葡萄糖': (5.0, 'mmol/L', 3.9, 6.1, '报告参考范围内'),
            '谷丙转氨酶': (39.0, 'IU/L', 9.0, 50.0, '报告参考范围内'),
            '谷草转氨酶': (27.0, 'IU/L', 15.0, 40.0, '报告参考范围内'),
            '碱性磷酸酶': (105.0, 'IU/L', 45.0, 125.0, '报告参考范围内'),
            '谷氨酰转肽酶': (22.0, 'IU/L', 10.0, 60.0, '报告参考范围内'),
            '总蛋白': (67.0, 'g/L', 65.0, 85.0, '报告参考范围内'),
            '白蛋白': (46.0, 'g/L', 40.0, 55.0, '报告参考范围内'),
            '球蛋白': (21.0, 'g/L', 20.0, 40.0, '报告参考范围内'),
            '白球比': (2.2, '', 1.2, 2.4, '报告参考范围内'),
            '总胆红素': (16.2, 'μmol/L', 5.1, 19.0, '报告参考范围内'),
            '直接胆红素': (6.3, 'μmol/L', 1.7, 6.8, '报告参考范围内'),
            '间接胆红素': (9.9, 'μmol/L', 2.0, 16.0, '报告参考范围内'),
            '总胆汁酸': (3.6, 'μmol/L', 0.0, 12.0, '报告参考范围内'),
            '总胆固醇': (5.15, 'mmol/L', 0.0, 5.2, '报告参考范围内'),
            '甘油三酯': (0.73, 'mmol/L', 0.0, 1.7, '报告参考范围内'),
            '高密度脂蛋白胆固醇': (1.06, 'mmol/L', 0.78, 1.81, '报告参考范围内'),
            '脂蛋白(a)': (46.0, 'mg/dL', 1.0, 30.0, '高于报告参考范围'),
            '低密度脂蛋白胆固醇': (3.5, 'mmol/L', 0.0, 3.12, '高于报告参考范围'),
            '载脂蛋白B': (101.0, 'mg/dL', 60.0, 119.0, '报告参考范围内'),
            '肌酸激酶同工酶MB': (3.2, 'ng/mL', 0.1, 5.0, '报告参考范围内'),
        }
        for name, (val, unit, low, high, finding) in expected.items():
            row = readings[name]
            self.assertAlmostEqual(row['value'], val, places=4, msg=name)
            self.assertEqual(row.get('unit', ''), unit, msg=name)
            self.assertAlmostEqual(row['reference_low'], low, places=4, msg=name)
            self.assertAlmostEqual(row['reference_high'], high, places=4, msg=name)
            self.assertEqual(row['finding'], finding, msg=name)

        # Cross-analyte number mix-up (attaching LDL's 3.12 to Lp(a)) must fail pure reading check
        self.assertFalse(_is_pure_report_reading_claim(
            '脂蛋白(a) 实测 46 mg/dL，参考范围 0–3.12 mmol/L [REPORT-001]。', evidence))

    # 6. Intra-answer consistency + missing_readings alias fix + indicator heading preservation
    def test_06_intra_answer_consistency_and_heading_preservation(self):
        context, _, _, _ = _sample_context()
        findings = report_abnormal_findings(context)

        # Bracketed alias & multiline reading must be recognized as covered
        answer_with_brackets = (
            '### 重点异常指标\n\n'
            '1. **低密度脂蛋白胆固醇（LDL-C）**\n'
            '- 实测数值：3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。\n\n'
            '2. **脂蛋白(a) [Lp(a)]**：实测值为 46 mg/dL，高于报告参考范围（1–30 mg/dL）[REPORT-001]。'
        )
        self.assertEqual(missing_readings(answer_with_brackets, findings), [])

        # Numbered indicator headings MUST NOT be stripped when followed by sub-bullets
        pruned = prune_empty_markdown_structure(
            '### 重点异常指标\n\n'
            '1. **低密度脂蛋白胆固醇（LDL-C）**\n'
            '- 实测数值：3.50 mmol/L，报告参考范围 0–3.12 mmol/L [REPORT-001]。\n\n'
            '2. **脂蛋白(a)（Lp(a)）**\n'
            '- 实测数值：46 mg/dL，报告参考范围 1–30 mg/dL [REPORT-001]。\n\n'
            '- **空壳条目：**\n'
            '- **肝功能**：均在参考范围内。'
        )
        self.assertIn('1. **低密度脂蛋白胆固醇（LDL-C）**', pruned)
        self.assertIn('2. **脂蛋白(a)（Lp(a)）**', pruned)
        self.assertNotIn('空壳条目', pruned)
        self.assertIn('肝功能', pruned)

    # 7. Unverified subject phrasing & in-chat "核对指标并入档" CTA
    def test_07_unverified_subject_explains_unlinked_archive_and_matches_chat_cta(self):
        report_id = self.sample.report(self.member, 'unverified-20251208', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False)
        with health.Session(health.engine) as db:
            member = db.get(health.Member, self.member)
            db.add(health.HealthMemory(
                member_id=self.member, category='history', content='PRIVATE_SYNTH_HISTORY_FACT',
                model_base=DESTINATION, created_by=member.owner_id, revision=1,
            ))
            db.commit()

        captured = {}

        def fake_model(*_, evidence=None, **__):
            captured['evidence'] = evidence
            return (
                '当前报告尚未完成受检者身份核对，因此暂未关联已有健康档案、历史报告及长期健康记忆。\n\n'
                '### 重点异常指标\n\n'
                '1. **低密度脂蛋白胆固醇（LDL-C）**：实测值 3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。\n\n'
                '2. **脂蛋白(a)（Lp(a)）**：实测值 46 mg/dL，高于报告参考范围（1–30 mg/dL）[REPORT-001]。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '分析一下', 'model_destination': DESTINATION,
                'report_ids': [report_id], 'include_health_context': False, 'include_report_history': False,
            })
        self.assertEqual(res.status_code, 200, res.text)
        ev = captured['evidence']
        self.assertIn('尚未完成受检者身份核对', ev['受检者范围'])
        self.assertIn('待核对受检者', ev['本次查询范围']['病史、用药与健康记忆'])
        self.assertNotIn('PRIVATE_SYNTH_HISTORY_FACT', json.dumps(ev, ensure_ascii=False))
        reply = res.json()['messages'][1]['content']
        self.assertIn('核对指标并入档', reply)
        self.assertIn('核对受检者', reply)

    # 8. Verified & authorized report links own health archive while isolating other family members
    def test_08_verified_subject_links_own_archive_and_isolates_other_members(self):
        other_member = self.sample.member('合成其他成员')
        report_id = self.sample.report(self.member, 'verified-20251208', text=SAMPLE_2025_12_08_OCR, subject_confirmed=True)
        with health.Session(health.engine) as db:
            owner_id = db.get(health.Member, self.member).owner_id
            db.add(health.HealthMemory(
                member_id=self.member, category='family_history', content='OWN_MEMBER_CAD_HISTORY',
                model_base=DESTINATION, created_by=owner_id, revision=1,
            ))
            db.add(health.HealthMemory(
                member_id=other_member, category='family_history', content='OTHER_MEMBER_SECRET_HISTORY',
                model_base=DESTINATION, created_by=owner_id, revision=1,
            ))
            db.commit()

        captured = {}

        def fake_model(*_, evidence=None, **__):
            captured['evidence'] = evidence
            return (
                '### 重点异常指标\n\n'
                '1. **低密度脂蛋白胆固醇（LDL-C）**：实测值 3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。\n\n'
                '2. **脂蛋白(a)（Lp(a)）**：实测值 46 mg/dL，高于报告参考范围（1–30 mg/dL）[REPORT-001]。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '分析一下', 'model_destination': DESTINATION,
                'report_ids': [report_id], 'include_health_context': True, 'include_report_history': True,
            })
        self.assertEqual(res.status_code, 200, res.text)
        ev_text = json.dumps(captured['evidence'], ensure_ascii=False)
        self.assertIn('OWN_MEMBER_CAD_HISTORY', ev_text)
        self.assertNotIn('OTHER_MEMBER_SECRET_HISTORY', ev_text)

    # 9. Deterministic pipeline intercepts wrong Lp(a) range even when semantic review misses it
    def test_09_pipeline_blocks_wrong_lpa_range_and_repairs_even_if_reviewer_misses(self):
        context, _, _, _ = _sample_context()
        calls = []

        def fake_generate(system, history, question, *, report_analysis=True, evidence=None, delta=None):
            calls.append(evidence)
            if len(calls) == 1:
                return (
                    '### 重点异常指标\n\n'
                    '1. **低密度脂蛋白胆固醇（LDL-C）**：实测值 3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。\n\n'
                    '2. **脂蛋白(a)（Lp(a)）**：实测值 46 mg/dL，报告参考范围 1.0–3.0 mg/dL，高于报告参考范围 [REPORT-001]。'
                )
            return (
                '### 重点异常指标\n\n'
                '1. **低密度脂蛋白胆固醇（LDL-C）**：实测值 3.50 mmol/L，高于报告参考范围（0–3.12 mmol/L）[REPORT-001]。\n\n'
                '2. **脂蛋白(a)（Lp(a)）**：实测值 46 mg/dL，高于报告参考范围（1–30 mg/dL）[REPORT-001]。'
            )

        def blind_reviewer(passages, evidence, query, hints):
            return Review(issues=[], independent=list(range(len(passages))))

        output = analyze(context, [], DEFAULT_REPORT_QUESTION, fake_generate, blind_reviewer, structured=False)
        self.assertEqual(len(calls), 2)
        self.assertNotIn('1.0–3.0', output)
        self.assertIn('1–30 mg/dL', output)
        self.assertNotIn('部分临床解释未完成交叉核验', output)

    # 10. Final-round polish: clinical header diagnosis, no "总白蛋白", calculated non-HDL-C boundary, KB retrieval
    def test_10_final_round_terminology_nonhdl_range_and_clinical_header(self):
        context, evidence, _, _ = _sample_context()
        context['当前报告']['原件临床备注'] = '高脂血症,高低密度脂蛋白胆固醇血症'

        # 1) "总白蛋白" mashup must be rejected
        ok, reason = validate_report_answer('肝功能方面，总白蛋白及胆红素均在报告参考范围内 [REPORT-001]。', context)
        self.assertFalse(ok)
        self.assertIn('总白蛋白', reason)

        # 2) Assigning a fabricated reference range to backend-calculated non-HDL-C must be rejected
        ok_nh, reason_nh = validate_report_answer(
            '非HDL-C（计算值）为 4.09 mmol/L，参考范围 0–4.1 mmol/L。', context)
        self.assertFalse(ok_nh)
        self.assertIn('非HDL-C', reason_nh)

        # Explicitly stating no report reference range for non-HDL-C must pass
        ok_nh_good, _ = validate_report_answer(
            '非HDL-C（后端计算值，非实验室直接实测）为 4.09 mmol/L，原报告未提供参考范围。', context)
        self.assertTrue(ok_nh_good)

        # 3) Quoting doctor's header clinical diagnosis must be allowed without triggering definitive diagnosis block
        ok_diag, _ = validate_report_answer(
            '原报告页眉医生记录的临床诊断为「高脂血症、高低密度脂蛋白胆固醇血症」[REPORT-001]，该记录与本次 AI 基于检验数值作出的分析相区分。',
            context,
        )
        self.assertTrue(ok_diag)

        # 4) Linked co-indicator text explicitly marks non-HDL-C as backend-calculated with no report reference range
        findings = report_abnormal_findings(context)
        co = '\n'.join(report_linked_coindicators(context, findings, evidence))
        self.assertIn('非HDL-C（计算值）4.09 mmol/L', co)
        self.assertIn('原报告未提供参考范围', co)

    # 11. Conversational follow-up after initial interpretation must route to report_followup, not repeat full template
    def test_11_report_followup_routes_naturally_after_initial_interpretation(self):
        from backend.chat_intent import classify_chat_task
        # First turn with explicit report -> full report interpretation
        self.assertEqual(
            classify_chat_task('分析一下', has_explicit_reports=True, has_bound_report=True, report_count=1, report_already_interpreted=False),
            'report_interpretation',
        )
        # Second turn conversational follow-up ("你觉得严重吗" / "平时饮食怎么注意") with report_ids attached -> report_followup
        for q in ('你觉得严重吗', '平时饮食怎么注意', '需要吃药吗'):
            self.assertEqual(
                classify_chat_task(q, has_explicit_reports=True, has_bound_report=True, report_count=1, report_already_interpreted=True),
                'report_followup',
                q,
            )
        # Explicit re-interpretation request still routes to report_interpretation
        self.assertEqual(
            classify_chat_task('再帮我分析一下这份报告', has_explicit_reports=True, has_bound_report=True, report_count=1, report_already_interpreted=True),
            'report_interpretation',
        )

    # 12. Regression guards for unitless A/G ratio, non-HDL-C report citation, and carrying report-dated sheet to doctor
    def test_12_unitless_ag_nonhdl_and_report_date_visit_no_false_positives(self):
        _, evidence, _, _ = _sample_context()
        # 1) Unitless 白球比 2.2 (1.2-2.4) inside a multi-analyte liver summary must NOT false-trigger citation_issue
        liver_summary = (
            '肝功能指标均在参考范围内：总蛋白 67 g/L（参考范围 65–85 g/L）、白蛋白 46 g/L（参考范围 40–55 g/L）、'
            '球蛋白 21 g/L（参考范围 20–40 g/L）、白球比 2.2（参考范围 1.2–2.4）[REPORT-001]。'
        )
        self.assertIsNone(citation_issue(liver_summary, evidence))

        # 2) Citing [REPORT-001] on backend-calculated non-HDL-C 4.09 mmol/L must NOT false-trigger
        nonhdl_line = '非HDL-C（计算值）为 4.09 mmol/L（由总胆固醇减去高密度脂蛋白胆固醇推导计算得出，非实验室直接实测，原报告未提供参考范围）[REPORT-001]。'
        self.assertIsNone(citation_issue(nonhdl_line, evidence))

        # 3) Advising to bring the existing 2025-12-08 report to a doctor must NOT be mistaken for a future scheduled visit date
        visit_line = '建议携带这份2025年12月8日的体检报告 [REPORT-001]，前往心内科或全科医学科就诊评估。'
        self.assertIsNone(citation_issue(visit_line, evidence))


if __name__ == '__main__':
    unittest.main()
