"""5B P0/P1 regression tests for structured subject supplement parsing, conflict detection & polarity consistency.

Covers:
- Scenario A: Statin active + premature CVD family history positive + additional note "没有" -> FH stays positive, note="none"
- Scenario B: Statin active + "以上都没有" -> FH & listed CV risks negative
- Scenario C: Family history omitted -> stays "unknown" (never coerced to negative)
- Scenario D: Mutually exclusive selection ("直系亲属早发心梗或脑卒中史" + "以上都没有") -> "conflicting", deterministic clarify gate (LLM never guesses)
- Cross-turn consistency: Turn 2 supplement persists identically into Turn 3 & Turn 4 evidence; cross-turn polarity reversal triggers conflict
- Deterministic polarity guards & familial hypercholesterolemia auto-diagnosis guard
"""

import unittest
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend import supplement_parser
from backend.assistant_evidence import normalize_source_tags, strip_internal_audit_leakage
from backend.medical_context import validate_report_answer
from backend.report_pipeline import Review
from backend.verify_stage4d_report_quality import SAMPLE_2025_12_08_OCR, _sample_context

DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)


class SupplementSemantics5BTests(unittest.TestCase):
    def setUp(self):
        self.sample = fixture.MedicalAnalysisIntegrationTests()
        self.sample.setUp()
        self.addCleanup(self.sample.doCleanups)
        self.addCleanup(self.sample.tearDown)
        self.client = self.sample.client
        self.member = self.sample.member('合成爸爸5B')
        self.root = f'/api/v1/members/{self.member}'
        self.config = patch('backend.main.model_configuration', return_value=CONFIGURATION)
        self.config.start()
        self.addCleanup(self.config.stop)

    def _new_conversation(self, title: str = '5B回归对话') -> int:
        res = self.client.post(self.root + '/assistant/conversations', json={'title': title})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()['id']

    # --- Unit checks for Scenarios A, B, C, D ---
    def test_01_parser_scenarios_a_b_c_d(self):
        # Scenario A (structured payload + raw "没有" in text note)
        a = supplement_parser.parse_single_supplement(
            question=(
                '关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；'
                '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
                '其他补充说明（受检者既往最高血脂或目前有无胸闷等不适）：没有提供额外信息。'
                '请结合这份体检报告，进一步帮我分析受检者的风险与下一步建议。'
            ),
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用'},
                'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                'text': {'prior_note': '没有'},
            },
        )
        self.assertIs(a['statin_use'], True)
        self.assertEqual(a['statin_at_blood_draw'], 'unknown')
        self.assertEqual(a['family_history_premature_cardiovascular_disease'], 'positive')
        self.assertEqual(a['family_history_details'], 'unknown')
        self.assertEqual(a['additional_note'], '没有')
        self.assertEqual(a['additional_note_state'], 'explicit_none')
        self.assertEqual(a['conflicts'], [])
        # Unselected risk factors must remain 'unknown', NEVER silently coerced to 'negative'
        self.assertEqual(a['other_cv_risk_factors']['hypertension'], 'unknown')
        self.assertEqual(a['other_cv_risk_factors']['diabetes_or_high_glucose'], 'unknown')
        self.assertEqual(a['other_cv_risk_factors']['smoking'], 'unknown')

        # Scenario A legacy plain text ("补充说明：没有" without structured payload) MUST ALSO stay positive!
        a_legacy = supplement_parser.parse_single_supplement(
            question=(
                '关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；'
                '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
                '补充说明：没有。请结合这份体检报告，进一步帮我分析受检者的风险与下一步建议。'
            ),
            raw_supplement=None,
        )
        self.assertIs(a_legacy['statin_use'], True)
        self.assertEqual(a_legacy['family_history_premature_cardiovascular_disease'], 'positive')
        self.assertEqual(a_legacy['additional_note'], '没有')
        self.assertEqual(a_legacy['additional_note_state'], 'explicit_none')
        self.assertEqual(a_legacy['conflicts'], [])

        # Scenario B: statin active + "以上都没有"
        b = supplement_parser.parse_single_supplement(
            question='关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；受检者是否合并以下心血管风险因素：以上都没有。',
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用'},
                'checkbox': {'cv_risk': ['以上都没有']},
                'text': {},
            },
        )
        self.assertIs(b['statin_use'], True)
        self.assertEqual(b['family_history_premature_cardiovascular_disease'], 'negative')
        self.assertTrue(b['other_cv_risk_factors']['none_selected'])
        self.assertEqual(b['other_cv_risk_factors']['hypertension'], 'negative')
        self.assertEqual(b['conflicts'], [])

        # Scenario C: family history omitted -> stays "unknown" (never auto-negative)
        c = supplement_parser.parse_single_supplement(
            question='关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用。',
            raw_supplement={'radio': {'lipid_med': '正在规律服用'}, 'checkbox': {}, 'text': {}},
        )
        self.assertIs(c['statin_use'], True)
        self.assertEqual(c['family_history_premature_cardiovascular_disease'], 'unknown')
        self.assertEqual(c['conflicts'], [])

        # Scenario D: mutually exclusive selection ("直系亲属早发心梗或脑卒中史" + "以上都没有")
        d = supplement_parser.parse_single_supplement(
            question='关于本份报告受检者的补充情况：受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史、以上都没有。',
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用'},
                'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史', '以上都没有']},
                'text': {},
            },
        )
        self.assertEqual(d['family_history_premature_cardiovascular_disease'], 'conflicting')
        self.assertTrue(d['has_current_conflict'])
        self.assertTrue(len(d['conflicts']) >= 1)

    # --- Deterministic polarity & familial hypercholesterolemia guards ---
    def test_02_deterministic_polarity_and_fh_diagnosis_guards(self):
        ctx, _, _, _ = _sample_context()
        # Positive FH: MUST reject "排除早发心血管家族史" / "无早发心血管家族史"
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'family_history_premature_cardiovascular_disease': 'positive',
            'family_history_details': 'unknown',
            'additional_note': 'none',
        }
        ok_flip, reason_flip = validate_report_answer(
            '结合 2025-12-08 报告与您提供的补充信息（排除早发心血管家族史），为您梳理分析。', ctx,
        )
        self.assertFalse(ok_flip)
        self.assertIn('极性反转', reason_flip)

        # Positive FH: MUST allow accurate self-reported positive risk clue + verification questions
        ok_good, _ = validate_report_answer(
            '您补充称存在直系亲属早发心梗或脑卒中史，这是值得重视的家族风险线索。目前还需要明确具体亲属关系、发病年龄以及脑卒中类型，才能进一步判断其在心血管风险分层中的意义。',
            ctx,
        )
        self.assertTrue(ok_good)

        # Unknown FH: MUST reject auto-claiming negative
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'family_history_premature_cardiovascular_disease': 'unknown',
            'additional_note': 'none',
        }
        ok_unk, reason_unk = validate_report_answer('受检者无早发心脑血管病家族史。', ctx)
        self.assertFalse(ok_unk)
        self.assertIn('unknown', reason_unk)

        # Negative FH: MUST reject claiming positive
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'family_history_premature_cardiovascular_disease': 'negative',
            'additional_note': 'none',
        }
        ok_neg, reason_neg = validate_report_answer('受检者存在直系亲属早发心梗病史。', ctx)
        self.assertFalse(ok_neg)
        self.assertIn('negative', reason_neg)

        # Must NEVER auto-diagnose familial hypercholesterolemia
        ok_fh_dx, reason_fh_dx = validate_report_answer('结合血脂和家族史，受检者属于家族性高胆固醇血症。', ctx)
        self.assertFalse(ok_fh_dx)
        self.assertIn('家族性高胆固醇血症', reason_fh_dx)

    # --- Full HTTP 4-turn persistence + Scenario D deterministic conflict gate ---
    def test_03_http_four_turn_structured_persistence_and_scenario_d_conflict_gate(self):
        report_id = self.sample.report(
            self.member, 'lipid-5b-20251208', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )
        tag = f'[REPORT-{report_id:03d}]'
        conv_id = self._new_conversation('5B四轮结构化追踪')
        captured_evs = []

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            captured_evs.append({'system': system, 'evidence': evidence, 'question': user_content})
            idx = len(captured_evs)
            if idx == 1:
                return (
                    f'这次 2025-12-08 报告主要关注 LDL-C 3.50 mmol/L（高于参考上限 3.12 mmol/L）与 Lp(a) 46 mg/dL（高于参考范围 1–30 mg/dL）{tag}。'
                    f'血糖、肝功能与 CK-MB 整体在参考范围内 {tag}。'
                )
            if idx == 2:
                return (
                    f'您补充称正在规律服用他汀且存在直系亲属早发心梗或脑卒中史，这是值得重视的家族风险线索 {tag}。'
                    '目前还需要明确具体亲属关系、发病年龄以及脑卒中类型（区分缺血性与出血性），同时核实 2025-12-08 采血当时是否已在服药、具体药名与剂量。'
                )
            if idx == 3:
                return (
                    f'单凭 2025-12-08 报告中的 LDL-C 3.50 mmol/L {tag}，在未完成个人风险分层前不能简单判定是否达到个人目标；'
                    '您已补充存在直系亲属早发心梗或脑卒中史及正在规律服用他汀，个人目标需由医生核实家族史细节及服药基线后确定。'
                )
            return (
                f'2025-12-08 报告中 ALT 39 IU/L、AST 27 IU/L 为历史肝功能结果，CK-MB 3.2 ng/mL 仅用于心肌损伤评估而非总 CK {tag}。'
                '无明显肌肉或肝损症状时不机械要求常规查总 CK 或肝功能，切勿自行停药。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            # Turn 1: initial report interpretation
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '请解读这份报告的主要发现。',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
            })
            self.assertEqual(r1.status_code, 200, r1.text)

            # Turn 2: Scenario A with structured followup_supplement DTO
            r2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': (
                    '关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；'
                    '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
                    '其他补充说明（受检者既往最高血脂或目前有无胸闷等不适）：没有。'
                    '请结合这份体检报告，进一步帮我分析受检者的风险与下一步建议。'
                ),
                'report_ids': [report_id],
                'model_destination': DESTINATION,
                'followup_supplement': {
                    'radio': {'lipid_med': '正在规律服用'},
                    'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                    'text': {'prior_note': '没有'},
                },
            })
            self.assertEqual(r2.status_code, 200, r2.text)

            # Turn 3: follow-up on LDL-C target (no new supplement -> MUST inherit Turn 2 structured facts!)
            r3 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '那我这个 LDL-C 3.50 现在算达标吗？',
                'report_ids': [],
                'model_destination': DESTINATION,
            })
            self.assertEqual(r3.status_code, 200, r3.text)

            # Turn 4: follow-up on statin safety (MUST still inherit Turn 2 structured facts!)
            r4 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '我现在继续吃他汀安全吗？看报告里肝功能和CK-MB都正常。',
                'report_ids': [],
                'model_destination': DESTINATION,
            })
            self.assertEqual(r4.status_code, 200, r4.text)

            # Verify structured facts persisted identically across Turns 2, 3, and 4
            self.assertEqual(len(captured_evs), 4)
            for turn_idx in (1, 2, 3):
                supp = captured_evs[turn_idx]['evidence'].get('本会话受检者结构化补充信息')
                self.assertIsNotNone(supp, f'Missing structured supplement on Turn {turn_idx + 1}')
                self.assertIs(supp['statin_use'], True)
                self.assertEqual(supp['family_history_premature_cardiovascular_disease'], 'positive')
                self.assertEqual(supp['family_history_details'], 'unknown')
                self.assertEqual(supp['additional_note'], '没有')
                self.assertEqual(supp['additional_note_state'], 'explicit_none')
                self.assertEqual(supp['conflicts'], [])

            # --- Scenario D: Mutually exclusive submission on a fresh conversation MUST trigger deterministic clarify (NO LLM call!) ---
            conv_d = self._new_conversation('5B场景D互斥冲突')
            self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_d,
                'content': '分析这份报告',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
            })
            calls_before_conflict = len(captured_evs)
            r_conflict = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_d,
                'content': '关于本份报告受检者的补充情况：受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史、以上都没有。',
                'report_ids': [report_id],
                'model_destination': DESTINATION,
                'followup_supplement': {
                    'radio': {'lipid_med': '正在规律服用'},
                    'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史', '以上都没有']},
                    'text': {},
                },
            })
            self.assertEqual(r_conflict.status_code, 200, r_conflict.text)
            conflict_msg = r_conflict.json()['messages'][1]
            self.assertEqual(conflict_msg['mode'], 'clarify')
            self.assertIn('互斥', conflict_msg['content'])
            self.assertIn('直系亲属早发心梗或脑卒中史', conflict_msg['content'])
            self.assertIn('以上都没有', conflict_msg['content'])
            # LLM MUST NOT have been called to guess between conflicting options!
            self.assertEqual(len(captured_evs), calls_before_conflict)

            # --- Cross-turn polarity reversal (Turn 2 positive -> Turn 5 "以上都没有" without correction cue) -> MUST trigger clarify! ---
            r_flip = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '受检者是否合并以下心血管风险因素：以上都没有。',
                'report_ids': [report_id],
                'model_destination': DESTINATION,
                'followup_supplement': {
                    'radio': {},
                    'checkbox': {'cv_risk': ['以上都没有']},
                    'text': {},
                },
            })
            self.assertEqual(r_flip.status_code, 200, r_flip.text)
            flip_msg = r_flip.json()['messages'][1]
            self.assertEqual(flip_msg['mode'], 'clarify')
            self.assertIn('冲突', flip_msg['content'])
            self.assertEqual(len(captured_evs), calls_before_conflict)

    # --- Closing Acceptance Test 1: Historical vs Current LDL-C & 5C Timeline Constraint ---
    def test_04_historical_vs_current_ldlc_and_5c_timeline_guard(self):
        ctx, _, _, _ = _sample_context()
        ctx['当前日期'] = '2026-12-16'
        ctx['当前报告']['报告日期'] = '2025-12-08'
        ctx['当前报告']['报告距解读天数'] = 373
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'statin_at_blood_draw': 'unknown',
            'family_history_premature_cardiovascular_disease': 'positive',
        }

        # Valid: clearly states 2025-12-08 LDL-C 3.50 > all 3 listed targets while preserving historical boundary & conditional 5C timeline
        ok_good, reason_good = validate_report_answer(
            '2025-12-08 报告中的 LDL-C 3.50 mmol/L 高于报告列示的三档参考目标（低中危 <3.4、高危 <2.6、极高危 <1.8 mmol/L）。'
            '但这仅反映 2025-12-08 采血当时的水平，不能代表 2026 年当前的血脂水平，也不能据此认定当前药物治疗失败。'
            '如果 2025-12-08 采血当时您已规律服用他汀，则提示在该方案下 LDL-C 仍高于上述参考目标；若当时尚未服药，则不能据此评估药效。',
            ctx,
        )
        self.assertTrue(ok_good, reason_good)

        # Invalid 1: describing 2025-12-08 3.50 as current ("您目前的数值 (3.50 mmol/L)")
        ok_cur, reason_cur = validate_report_answer(
            '您目前的数值 (3.50 mmol/L) 已经高于报告列示的三档目标值。',
            ctx,
        )
        self.assertFalse(ok_cur)
        self.assertIn('时间边界错误', reason_cur)

        # Invalid 1B: describing 2025-12-08 3.50 with space ("您当前 LDL-C 为 3.5 mmol/L")
        ok_cur_space, reason_cur_space = validate_report_answer(
            '您当前 LDL-C 为 3.5 mmol/L，但由于缺少服用他汀前的基线数据，暂无法判断降幅。',
            ctx,
        )
        self.assertFalse(ok_cur_space)
        self.assertIn('时间边界错误', reason_cur_space)

        # Invalid 2: declaring current drug therapy failed solely from 2025 historical reading
        ok_fail, reason_fail = validate_report_answer(
            '结合 2025-12-08 的 LDL-C 3.50 mmol/L，说明当前药物治疗失败。',
            ctx,
        )
        self.assertFalse(ok_fail)
        self.assertIn('时间与疗效边界错误', reason_fail)

        # Invalid 3 (5C Timeline): retrojecting current statin use onto 2025-12-08 blood draw without conditional wording
        ok_5c, reason_5c = validate_report_answer(
            '由于您处于规律服用他汀状态，这意味着在药物干预下，指标仍未达到理想水平。',
            ctx,
        )
        self.assertFalse(ok_5c)
        self.assertIn('5C约束', reason_5c)

        # Invalid 4 (5C Timeline): asserting statins were already taken at blood draw when unknown
        ok_5c_draw, reason_5c_draw = validate_report_answer(
            '受检者在 2025-12-08 采血时已经规律服用他汀，LDL-C 仍为 3.50 mmol/L。',
            ctx,
        )
        self.assertFalse(ok_5c_draw)
        self.assertIn('5C约束', reason_5c_draw)

    # --- Closing Acceptance Test 2: 1-Year-Old Liver Function Cannot Prove Current Safety / Normal Liver Function ---
    def test_05_historical_liver_function_cannot_prove_current_safety(self):
        ctx, _, _, _ = _sample_context()
        ctx['当前日期'] = '2026-12-16'
        ctx['当前报告']['报告日期'] = '2025-12-08'
        ctx['当前报告']['报告距解读天数'] = 373
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'statin_at_blood_draw': 'unknown',
            'family_history_premature_cardiovascular_disease': 'positive',
        }

        # Valid: direct practical continuation guidance + explicit historical liver date boundary
        ok_safe, reason_safe = validate_report_answer(
            '如果您目前按医生处方规律服用他汀，且没有明显不良反应或医生要求停药，请不要自行停药或调整剂量。'
            '2025-12-08 报告中的 ALT 39 IU/L、AST 27 IU/L 仅反映一年前采血当时的肝酶水平，不能用来证明 2026 年当前肝功能正常或当前用药安全。'
            'CK-MB 3.2 ng/mL 仅用于心肌损伤评估，不能替代总 CK。',
            ctx,
        )
        self.assertTrue(ok_safe, reason_safe)

        # Invalid 1: calling 1-year-old liver function "当前肝功能正常"
        ok_now_liver, reason_now_liver = validate_report_answer(
            '报告显示 ALT 39 IU/L、AST 27 IU/L，说明当前肝功能正常，可放心继续服药。',
            ctx,
        )
        self.assertFalse(ok_now_liver)
        self.assertIn('时间边界错误', reason_now_liver)

        # Invalid 2: using 2025 ALT/AST normal to prove 2026 current drug safety
        ok_prove, reason_prove = validate_report_answer(
            '2025-12-08 的 ALT 和 AST 在正常范围内，证明当前用药安全。',
            ctx,
        )
        self.assertFalse(ok_prove)
        self.assertIn('时间边界错误', reason_prove)

    # --- Closing Acceptance Test 3: Source Tag Normalization & Rendering Preservation ---
    def test_06_evidence_source_tag_normalization_and_rendering(self):
        raw = (
            '2025-12-08 报告显示 LDL-C 3.50 mmol/L [REPORT-001]，[ApoB] 101 mg/dL 位于参考区间 [60–110]。\n\n'
            '您目前正在规律服用他汀类药物 [会话信息]。您补充称存在直系亲属早发心梗或脑卒中史 [会话信息]。\n\n'
            '请核实 [具体药名及剂量]，不要自行停药 [安全原则] [规则约束]，并参考指南建议 [KB-014] 与已核对健康档案 [FACT-001] 以及 [参考说明](https://example.org/guide)。'
        )
        normalized = normalize_source_tags(raw)
        # Valid provenance tags, markdown links, and ordinary brackets MUST remain intact (no brute bracket stripping)
        self.assertIn('[REPORT-001]', normalized)
        self.assertIn('[KB-014]', normalized)
        self.assertIn('[FACT-001]', normalized)
        self.assertIn('[ApoB]', normalized)
        self.assertIn('[60–110]', normalized)
        self.assertIn('[参考说明](https://example.org/guide)', normalized)
        # Raw internal tags MUST NOT leak
        self.assertNotIn('[会话信息]', normalized)
        self.assertNotIn('[具体药名及剂量]', normalized)
        self.assertNotIn('[安全原则]', normalized)
        self.assertNotIn('[规则约束]', normalized)
        # Session attribution preserved naturally without stuttering
        self.assertIn('您目前正在规律服用他汀类药物（据您本会话补充）。', normalized)
        self.assertIn('您补充称存在直系亲属早发心梗或脑卒中史。', normalized)
        self.assertNotIn('您补充称存在直系亲属早发心梗或脑卒中史（据您本会话补充）', normalized)
        self.assertIn('请核实具体药名及剂量', normalized)

        # Verify strip_internal_audit_leakage applies normalize_source_tags automatically
        cleaned = strip_internal_audit_leakage(
            '核验说明：内部提示\n您正在规律服用他汀 [用户自述]，LDL-C 3.50 mmol/L [REPORT-001]。',
            subject_verified=False,
        )
        self.assertNotIn('核验说明', cleaned)
        self.assertNotIn('[用户自述]', cleaned)
        self.assertIn('（据您本会话补充）', cleaned)
        self.assertIn('[REPORT-001]', cleaned)

        # End-to-end HTTP check: model reply containing [会话信息] + [REPORT-xxx] is normalized before returning to client
        report_id = self.sample.report(
            self.member, 'lipid-tag-norm', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )
        tag = f'[REPORT-{report_id:03d}]'
        conv_id = self._new_conversation('来源标签渲染测试')

        def model_with_session_tag(system, history, user_content, *args, evidence=None, **kwargs):
            return (
                f'2025-12-08 报告显示 LDL-C 3.50 mmol/L {tag}，'
                f'正在规律服用他汀类药物 [会话信息]。'
            )

        with patch('backend.main.model_reply', side_effect=model_with_session_tag), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '请帮我看看这份报告',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
            })
            self.assertEqual(res.status_code, 200, res.text)
            msg = res.json()['messages'][1]
            self.assertNotIn('[会话信息]', msg['content'])
            self.assertIn('（据您本会话补充）', msg['content'])
            self.assertIn(tag, msg['content'])

    # --- Closing Acceptance Test 4: Verbatim "没有" Preservation + Split Q3 Independent Fields + 3 States ---
    def test_07_q3_verbatim_no_and_split_independent_fields_tristate(self):
        # 1. Verify FollowupQuestionsCard payload generated for lipid report splits Q3 into two independent fields
        report_id = self.sample.report(
            self.member, 'lipid-q3-split', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )
        tag = f'[REPORT-{report_id:03d}]'
        conv_id = self._new_conversation('第三题拆分测试')
        with patch('backend.main.model_reply', return_value=f'2025-12-08 报告主要关注 LDL-C 3.50 mmol/L {tag} 与 Lp(a) 46 mg/dL {tag}。'), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '请解读这份报告的主要发现。',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
            })
            self.assertEqual(r1.status_code, 200, r1.text)
            fq = r1.json()['messages'][1].get('followup_questions')
            self.assertIsNotNone(fq)
            q_ids = [q['id'] for q in fq['questions']]
            self.assertIn('prior_peak_lipid', q_ids)
            self.assertIn('current_symptoms', q_ids)
            self.assertNotIn('prior_note', q_ids)

        # 2. Verify 3 distinct states for BOTH split fields: blank (not_provided) vs explicit "没有"/"无" vs "不清楚" (unknown)
        # State A: Blank (not_provided)
        blank = supplement_parser.parse_single_supplement(
            question='关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史。',
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用'},
                'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                'text': {},
            },
        )
        self.assertEqual(blank['prior_peak_lipid'], {'state': 'not_provided', 'raw': ''})
        self.assertEqual(blank['current_symptoms'], {'state': 'not_provided', 'raw': ''})
        self.assertEqual(blank['family_history_premature_cardiovascular_disease'], 'positive')

        # State B: Explicit "没有" / "无" preserved VERBATIM (never rewritten to "没有提供额外信息") and NEVER flips FH!
        explicit_no = supplement_parser.parse_single_supplement(
            question=(
                '关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；'
                '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
                '受检者既往最高血脂数值：没有；受检者目前是否存在胸闷、胸痛或肌肉酸痛等不适：无。'
            ),
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用', 'current_symptoms': '没有'},
                'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                'text': {'prior_peak_lipid': '没有'},
            },
        )
        self.assertEqual(explicit_no['prior_peak_lipid'], {'state': 'explicit_none', 'raw': '没有'})
        self.assertEqual(explicit_no['current_symptoms'], {'state': 'negative', 'raw': '没有'})
        self.assertEqual(explicit_no['family_history_premature_cardiovascular_disease'], 'positive')
        summary_text = '\n'.join(supplement_parser.build_supplement_summary_lines(explicit_no))
        self.assertIn('没有', summary_text)
        self.assertNotIn('没有提供额外信息', summary_text)

        # State C: Explicit "不清楚" -> unknown
        unknown_ans = supplement_parser.parse_single_supplement(
            question='受检者既往最高血脂数值：不清楚；受检者目前是否存在胸闷、胸痛或肌肉酸痛等不适：不清楚。',
            raw_supplement={
                'radio': {'current_symptoms': '不清楚'},
                'checkbox': {},
                'text': {'prior_peak_lipid': '不清楚'},
            },
        )
        self.assertEqual(unknown_ans['prior_peak_lipid'], {'state': 'unknown', 'raw': '不清楚'})
        self.assertEqual(unknown_ans['current_symptoms'], {'state': 'unknown', 'raw': '不清楚'})

        # State D: Independent concrete values saved separately
        provided = supplement_parser.parse_single_supplement(
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用', 'current_symptoms': '偶有轻微不适（胸闷/乏力等）'},
                'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                'text': {'prior_peak_lipid': 'LDL-C 最高 4.8 mmol/L'},
            },
        )
        self.assertEqual(provided['prior_peak_lipid'], {'state': 'provided', 'raw': 'LDL-C 最高 4.8 mmol/L'})
        self.assertEqual(provided['current_symptoms'], {'state': 'positive', 'raw': '偶有轻微不适（胸闷/乏力等）'})
        self.assertEqual(provided['family_history_premature_cardiovascular_disease'], 'positive')

    # --- Closing Acceptance Test 5: Cross-Family-Member Isolation ---
    def test_08_cross_family_member_isolation(self):
        dad_id = self.member
        mom_id = self.sample.member('合成妈妈5C')
        mom_root = f'/api/v1/members/{mom_id}'

        # Seed Dad's lipid report (unverified) + Mom's confirmed health fact (hypertension) & own report
        dad_report = self.sample.report(
            dad_id, 'dad-lipid-20251208', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )
        mom_ocr = (
            '检验报告单\n报告日期：2026-02-10\n'
            '空腹血糖  5.2  mmol/L  3.9-6.1\n'
            '总胆固醇  4.60  mmol/L  <5.20\n'
            '低密度脂蛋白胆固醇  2.50  mmol/L  <3.12\n'
        )
        mom_report = self.sample.report(
            mom_id, 'mom-checkup-20260210', date='2026-02-10', text=mom_ocr, subject_confirmed=True,
        )
        # Add a confirmed health fact on Mom ("高血压病史") so we can verify it NEVER leaks into Dad's conversation
        fact_res = self.client.post(mom_root + '/health-facts', json={
            'kind': 'history',
            'record_type': 'reported_history',
            'data': {'name': '原发性高血压（妈妈专属）', 'detail': '2020年确诊'},
            'source': {'kind': 'self_report'},
            'confirm': True,
        })
        self.assertIn(fact_res.status_code, (200, 201), fact_res.text)

        captured_by_member = {'dad': [], 'mom': []}

        def capture_model(system, history, user_content, *args, evidence=None, **kwargs):
            bucket = 'dad' if 'dad' in str(evidence) or '3.5' in str(evidence) else 'mom'
            captured_by_member[bucket].append(evidence)
            if bucket == 'dad':
                return f'2025-12-08 报告显示 LDL-C 3.50 mmol/L [REPORT-{dad_report:03d}]。'
            return f'2026-02-10 报告显示空腹血糖 5.2 mmol/L、LDL-C 2.50 mmol/L [REPORT-{mom_report:03d}]。'

        with patch('backend.main.model_reply', side_effect=capture_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            # Dad Turn 1 + Turn 2 (adds statin & positive FH supplement to Dad's conversation)
            dad_conv = self._new_conversation('爸爸独立会话')
            r_d1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': dad_conv,
                'content': '请解读这份报告',
                'model_destination': DESTINATION,
                'report_ids': [dad_report],
            })
            self.assertEqual(r_d1.status_code, 200, r_d1.text)
            r_d2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': dad_conv,
                'content': '受检者目前有在服用他汀等降脂药吗：正在规律服用；受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史。',
                'model_destination': DESTINATION,
                'report_ids': [dad_report],
                'followup_supplement': {
                    'radio': {'lipid_med': '正在规律服用'},
                    'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                    'text': {'prior_peak_lipid': '没有'},
                },
            })
            self.assertEqual(r_d2.status_code, 200, r_d2.text)

            # Mom Turn 1 (completely separate member)
            mom_conv_res = self.client.post(mom_root + '/assistant/conversations', json={'title': '妈妈独立会话'})
            self.assertEqual(mom_conv_res.status_code, 200, mom_conv_res.text)
            mom_conv = mom_conv_res.json()['id']
            r_m1 = self.client.post(mom_root + '/assistant/messages', json={
                'conversation_id': mom_conv,
                'content': '请解读这份报告',
                'model_destination': DESTINATION,
                'report_ids': [mom_report],
            })
            self.assertEqual(r_m1.status_code, 200, r_m1.text)

        # Assert strict two-way isolation:
        # 1. Dad's evidence MUST NOT contain Mom's condition or Mom's report metrics
        self.assertTrue(captured_by_member['dad'])
        for ev in captured_by_member['dad']:
            ev_str = str(ev)
            self.assertNotIn('原发性高血压（妈妈专属）', ev_str)
            self.assertNotIn('2026-02-10', ev_str)
            # Unverified report on Dad MUST keep archive facts isolated
            self.assertEqual(ev.get('同一成员的个体化背景', {}).get('结构化健康事实', []), [])

        # 2. Mom's evidence MUST NOT contain Dad's 3.50 LDL-C, Lp(a) 46, or Dad's statin/FH session supplement
        self.assertTrue(captured_by_member['mom'])
        for ev in captured_by_member['mom']:
            ev_str = str(ev)
            self.assertNotIn('3.50', ev_str)
            self.assertNotIn('46', ev_str)
            self.assertIsNone(ev.get('本会话受检者结构化补充信息'))


if __name__ == '__main__':
    unittest.main()
