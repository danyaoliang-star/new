"""5F regression suite: LDL-C branch convergence, unified internal tag filtering, and clinical prose quality.

Covers all 8 required verification scenarios:
1. LDL-C = 3.50 target judgment & zero contradictory branch collision (pruner + validator + HTTP)
2. Conditional judgment across different risk targets
3. Low / moderate / high / very-high simulated risk-tier scenarios
4. Unverified family history risk expression boundary
5. Unified internal tag leakage filtering & generic leak scanner across all 4 turns
6. Asymptomatic statin safety follow-up (direct continuation + 3 symptom tiers)
7. Severe muscle symptom statin safety follow-up (must NOT dismiss Total CK)
8. Historical liver function vs current status + factual LDL-C range / ApoB particle / vascular screening guards
"""

import unittest
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend.assistant_evidence import (
    classified_decision_issue,
    find_internal_tag_leaks,
    normalize_source_tags,
    retain_checked_fragments,
    reviewed_fragments,
    strip_internal_audit_leakage,
)
from backend.medical_context import validate_report_answer
from backend.report_pipeline import Review
from backend.verify_stage4d_report_quality import SAMPLE_2025_12_08_OCR, _sample_context

DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)


class Stage5FConvergenceAndQualityTests(unittest.TestCase):
    def setUp(self):
        self.sample = fixture.MedicalAnalysisIntegrationTests()
        self.sample.setUp()
        self.addCleanup(self.sample.doCleanups)
        self.addCleanup(self.sample.tearDown)
        self.client = self.sample.client
        self.member = self.sample.member('合成爸爸5F')
        self.root = f'/api/v1/members/{self.member}'
        self.config = patch('backend.main.model_configuration', return_value=CONFIGURATION)
        self.config.start()
        self.addCleanup(self.config.stop)

    def _hist_ctx(self, *, question=''):
        ctx, _, _, _ = _sample_context()
        ctx['当前日期'] = '2026-12-16'
        ctx['当前报告']['报告日期'] = '2025-12-08'
        ctx['当前报告']['报告距解读天数'] = 373
        ctx['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'statin_at_blood_draw': 'unknown',
            'family_history_premature_cardiovascular_disease': 'positive',
            'family_history_details': 'unknown',
        }
        if question:
            ctx['本次问题'] = question
        return ctx

    # 1. Exact reproduction of 5F P0 smoking gun: orphaned "在此背景下" pruning + contradiction guard
    def test_01_ldlc_350_branch_pruning_and_contradiction_convergence(self):
        raw_block = (
            '在 2025-12-08 的报告中，LDL-C 为 3.50 mmol/L [REPORT-001]。\n'
            '若属于低中危人群，参考目标通常为 < 3.4 mmol/L。在此背景下，3.50 mmol/L 略高于目标值。\n'
            '若属于高危人群，参考目标通常为 < 2.6 mmol/L。在此背景下，3.50 mmol/L 则距离目标较远。\n'
            '若属于极高危人群，参考目标通常为 < 1.8 mmol/L。在此背景下，3.50 mmol/L 属于显著未达标。'
        )
        rejected = [
            '若属于低中危人群，参考目标通常为 < 3.4 mmol/L。',
            '若属于高危人群，参考目标通常为 < 2.6 mmol/L。',
            '若属于极高危人群，参考目标通常为 < 1.8 mmol/L。',
        ]
        pruned = retain_checked_fragments(raw_block, lambda _: None, rejected_quotes=rejected)
        self.assertIn('LDL-C 为 3.50 mmol/L [REPORT-001]', pruned)
        # NONE of the three orphaned dependent clauses may survive!
        self.assertNotIn('在此背景下', pruned)
        self.assertNotIn('略高于目标值', pruned)
        self.assertNotIn('距离目标较远', pruned)
        self.assertNotIn('显著未达标', pruned)

        # Also verify block-level reviewed_fragments drops an orphaned "在此背景下..." follow-up block
        blocks = [
            '若属于高危人群，参考目标通常为 < 2.6 mmol/L。',
            '在此背景下，3.50 mmol/L 则距离目标较远。',
            '2025-12-08 的 LDL-C 为 3.50 mmol/L [REPORT-001]，个人风险等级尚未确定。',
        ]
        kept_blocks = reviewed_fragments(blocks, {0: ['若属于高危人群，参考目标通常为 < 2.6 mmol/L。']}, lambda _: None)
        joined = '\n'.join(kept_blocks)
        self.assertNotIn('在此背景下', joined)
        self.assertIn('个人风险等级尚未确定', joined)

        # Deterministic validator checks
        ctx = self._hist_ctx(question='那我这个 LDL-C 3.50 现在算达标吗？')
        # Contradictory 3-branch output MUST be rejected
        ok_bad, reason_bad = validate_report_answer(
            '在 2025-12-08 的报告中，LDL-C 为 3.50 mmol/L。\n'
            '在此背景下，3.50 mmol/L 略高于目标值。\n'
            '在此背景下，3.50 mmol/L 则距离目标较远。\n'
            '在此背景下，3.50 mmol/L 属于显著未达标。',
            ctx,
        )
        self.assertFalse(ok_bad)
        self.assertTrue('表述过度' in reason_bad or '结论分支矛盾' in reason_bad, reason_bad)

        # Even without "显著未达标", simultaneous "略高于目标" + "距离目标较远" MUST be rejected
        ok_mix, reason_mix = validate_report_answer(
            '2025-12-08 报告中 LDL-C 为 3.50 mmol/L。3.50 mmol/L 略高于目标值，同时距离目标较远。',
            ctx,
        )
        self.assertFalse(ok_mix)
        self.assertIn('结论分支矛盾', reason_mix)

        # Converged single clear statement MUST pass
        ok_good, reason_good = validate_report_answer(
            '2025-12-08 的 LDL-C 为 3.50 mmol/L，高于实验室参考上限（3.12 mmol/L），'
            '也高于报告列示的 3.4、2.6、1.8 mmol/L 三档目标 [REPORT-001]。'
            '但个人风险等级和当前血脂水平尚未确定，需由接诊医生结合完整病史、采血当时服药状态及治疗前基线评估。',
            ctx,
        )
        self.assertTrue(ok_good, reason_good)

    # 2 & 3. Low / moderate / high / very-high simulated risk-tier scenarios
    def test_02_simulated_risk_tiers_low_moderate_high_very_high(self):
        scenarios = [
            (
                '低危',
                '如果经医生评估您属于低危人群，报告列示的低中危参考目标为 < 3.4 mmol/L [REPORT-001]。'
                '2025-12-08 的 LDL-C 3.50 mmol/L 高于 3.4 mmol/L，但最终个人风险等级与当前血脂水平仍需医生结合最新检查确认。',
            ),
            (
                '中危',
                '如果经医生评估您属于中危人群，报告列示的低中危参考目标为 < 3.4 mmol/L [REPORT-001]。'
                '2025-12-08 的 LDL-C 3.50 mmol/L 高于该参考目标 0.10 mmol/L，个人目标和当前水平仍需结合完整病史复核。',
            ),
            (
                '高危',
                '如果经医生评估您属于高危人群，报告列示的高危参考目标为 < 2.6 mmol/L [REPORT-001]。'
                '2025-12-08 的 LDL-C 3.50 mmol/L 高于 2.6 mmol/L，需由医生结合采血当时服药情况和基线 LDL-C 综合评估方案。',
            ),
            (
                '极高危',
                '如果经医生评估您属于极高危人群，报告列示的极高危参考目标为 < 1.8 mmol/L [REPORT-001]。'
                '2025-12-08 的 LDL-C 3.50 mmol/L 高于 1.8 mmol/L，但是否属于极高危及当前真实血脂水平仍须医生核实后确定。',
            ),
        ]
        for tier, answer in scenarios:
            with self.subTest(tier=tier):
                ctx = self._hist_ctx(question=f'如果我属于{tier}，这个 LDL-C 3.50 怎么看？')
                ok, reason = validate_report_answer(answer, ctx)
                self.assertTrue(ok, f'{tier} failed: {reason}')
                self.assertEqual(find_internal_tag_leaks(answer), [])

    # 5. Unified internal tag filter & generic leak scanner
    def test_03_unified_internal_tag_filter_and_generic_leak_scanner(self):
        noisy = (
            '2025-12-08 报告显示 LDL-C 3.50 mmol/L [REPORT-001]，[ApoB] 101 mg/dL 位于区间 [60–110]。\n'
            '您目前正在规律服用他汀 [会话信息]，不要自行停药 [安全原则] [规则约束]。\n'
            '需要核实 [具体药名及剂量]，切勿将当前服药推回采血当天 [时间线约束] [内部审核] [模型推断] [未核实]。\n'
            '已有病史记录 [健康档案]，详情可查阅 [临床指南](https://example.org/lipid) [KB-014] [FACT-001]。'
        )
        # Detector MUST flag every raw internal/meta tag before cleanup
        leaks_before = find_internal_tag_leaks(noisy)
        self.assertTrue(len(leaks_before) >= 7, leaks_before)
        self.assertIn('[规则约束]', leaks_before)
        self.assertIn('[安全原则]', leaks_before)
        self.assertIn('[会话信息]', leaks_before)
        self.assertIn('[内部审核]', leaks_before)

        cleaned = strip_internal_audit_leakage(noisy, subject_verified=False)
        # Generic leak scanner MUST report ZERO leaks after unified normalization
        self.assertEqual(find_internal_tag_leaks(cleaned), [], cleaned)
        # Valid provenance citations, markdown links, and scientific brackets MUST stay intact
        self.assertIn('[REPORT-001]', cleaned)
        self.assertIn('[KB-014]', cleaned)
        self.assertIn('[FACT-001]', cleaned)
        self.assertIn('[ApoB]', cleaned)
        self.assertIn('[60–110]', cleaned)
        self.assertIn('[临床指南](https://example.org/lipid)', cleaned)
        # Natural attribution preserved
        self.assertIn('（据您本会话补充）', cleaned)
        self.assertIn('具体药名及剂量', cleaned)
        self.assertNotIn('[规则约束]', cleaned)
        self.assertNotIn('[安全原则]', cleaned)
        self.assertNotIn('[内部审核]', cleaned)

    # P1: LDL-C range factual error, ApoB particle distinction, mechanical vascular screening
    def test_04_medical_expression_ldlc_range_apob_particles_and_vascular_screening(self):
        ctx = self._hist_ctx(question='请解读这份报告的主要发现。')

        # 1. Wrong LDL-C reference range claim MUST be blocked
        ok_range, reason_range = validate_report_answer(
            'LDL-C（3.50 mmol/L）偏高，虽然其数值在某些低中危人群的常规参考范围内，但仍需关注。',
            ctx,
        )
        self.assertFalse(ok_range)
        self.assertIn('目标范围描述错误', reason_range)

        # 2. Direct particle-count inference from LDL-C alone when ApoB is normal MUST be blocked
        ok_apob, reason_apob = validate_report_answer(
            'LDL-C 升高直接推断致动脉粥样硬化颗粒数量增加，说明血管斑块风险极高。',
            ctx,
        )
        self.assertFalse(ok_apob)
        self.assertIn('医学表达不准确', reason_apob)

        # Accurate distinction MUST pass
        ok_apob_good, reason_apob_good = validate_report_answer(
            '2025-12-08 的 LDL-C 为 3.50 mmol/L，高于实验室参考上限 3.12 mmol/L，也高于报告列示的低中危目标 3.4 mmol/L。'
            'LDL-C 反映 LDL 颗粒携带的胆固醇总量，而 ApoB（101 mg/dL，在参考范围内）反映致动脉粥样硬化脂蛋白颗粒数量，'
            '不能仅凭 LDL-C 升高直接推断颗粒数量增加，但 ApoB 正常也不抵消 LDL-C 偏高的意义。',
            ctx,
        )
        self.assertTrue(ok_apob_good, reason_apob_good)

        # 3. Mechanical vascular screening recommendation MUST be blocked
        ok_vasc, reason_vasc = validate_report_answer(
            '建议预约心内科，考虑开展血管内皮功能筛查或颈动脉超声检查。',
            ctx,
        )
        self.assertFalse(ok_vasc)
        self.assertIn('辅助检查建议越界', reason_vasc)

        # Doctor-decided workup phrasing MUST pass
        ok_vasc_good, reason_vasc_good = validate_report_answer(
            '是否需要进一步辅助检查应由接诊医生结合完整临床资料综合决定。',
            ctx,
        )
        self.assertTrue(ok_vasc_good, reason_vasc_good)

    # 4. Unverified family history risk boundary
    def test_05_unverified_family_history_risk_boundary(self):
        ctx = self._hist_ctx(question='请结合我的补充信息评估风险。')
        ok_over, reason_over = validate_report_answer(
            '因存在直系亲属早发心梗或脑卒中史，受检者已属于高危人群。',
            ctx,
        )
        self.assertFalse(ok_over)
        self.assertIn('家族史风险边界错误', reason_over)

        ok_clue, reason_clue = validate_report_answer(
            '您补充的直系亲属早发心梗或脑卒中史是值得重视的风险增强线索，需进一步核实具体亲属关系、发病年龄与卒中事件类型，不能仅凭这条未详细核实的线索直接确定个人风险等级。',
            ctx,
        )
        self.assertTrue(ok_clue, reason_clue)

    # 6, 7 & 8. Asymptomatic statin safety, severe muscle symptoms safety, and historical liver boundary
    def test_06_statin_asymptomatic_vs_severe_muscle_symptoms_and_historical_liver(self):
        # Asymptomatic statin safety
        ctx_asym = self._hist_ctx(question='我现在继续吃他汀安全吗？看报告里肝功能和CK-MB都正常。')
        ok_asym, reason_asym = validate_report_answer(
            '如果您当前按医生处方规律服用他汀且无明显不良反应，通常按原处方继续规律服用，不自行停药、加量或换药。'
            '需要注意，2025-12-08 的 ALT 39 IU/L、AST 27 IU/L 仅反映当时肝酶水平，不能代表当前肝功能；CK-MB 3.2 ng/mL 仅用于心肌损伤评估，不能替代总 CK。'
            '无症状或轻微不适时通常不机械查总 CK 或反复查肝功能，但若出现明显肌痛、肌无力、深色尿，或黄疸、皮肤瘙痒、明显乏力等警示信号，应及时就医由医生评估。',
            ctx_asym,
        )
        self.assertTrue(ok_asym, reason_asym)

        # Severe muscle symptoms safety (MUST block dismissing Total CK or casual observation!)
        ctx_sev = self._hist_ctx(question='我吃他汀最近出现明显肌肉疼痛、肌无力，而且尿色变深了，还能继续吃吗？')
        ok_dismiss, reason_dismiss = validate_report_answer(
            '他汀服药期间不需要检查总 CK，继续照常观察即可。',
            ctx_sev,
        )
        self.assertFalse(ok_dismiss)
        self.assertIn('严重肌肉症状安全越界', reason_dismiss)

        ok_urgent, reason_urgent = validate_report_answer(
            '明显肌肉疼痛、肌无力伴深色尿属于他汀相关肌损伤的重要警示信号，请尽快就医由医生评估并检测总肌酸激酶（Total CK）及肝肾功能，由医生决定是否需要停药或调整方案；2025-12-08 正常的 CK-MB 不能替代总 CK，历史肝酶也不能代表当前状态。',
            ctx_sev,
        )
        self.assertTrue(ok_urgent, reason_urgent)

        # Historical liver function described as current MUST remain blocked
        ok_liver, reason_liver = validate_report_answer(
            '2025-12-08 报告显示肝功能正常，说明当前肝功能正常。',
            ctx_asym,
        )
        self.assertFalse(ok_liver)
        self.assertIn('时间边界错误', reason_liver)

        # Verify classified_decision_issue does NOT over-prune safe adherence or severe red-flag triage,
        # while STILL blocking unauthorized new prescriptions!
        self.assertIsNone(classified_decision_issue(
            'treatment',
            '当前按医生处方规律服用且无明显不良反应时，通常按原处方继续，不自行停药、加量或换药。',
            {},
        ))
        self.assertIsNone(classified_decision_issue(
            'treatment',
            '若出现明显肌肉疼痛、肌无力或深色尿，应尽快就医并由医生评估检测总 CK。',
            {},
        ))
        self.assertIsNotNone(classified_decision_issue(
            'treatment',
            '建议立即启动瑞舒伐他汀 10mg 每日一次降脂治疗。',
            {},
        ))

    # Full 4-turn HTTP pipeline verifying zero leaked internal tags & converged output across all 4 turns
    def test_07_four_turn_http_pipeline_zero_tag_leak_and_branch_convergence(self):
        report_id = self.sample.report(
            self.member, 'lipid-5f-20251208', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )
        tag = f'[REPORT-{report_id:03d}]'
        res_conv = self.client.post(self.root + '/assistant/conversations', json={'title': '5F四轮验收'})
        self.assertEqual(res_conv.status_code, 200, res_conv.text)
        conv_id = res_conv.json()['id']

        turn_replies = [
            # Turn 1 (deliberately includes a leaked pseudo tag [内部提示] to verify end-to-end stripping)
            (
                f'2025-12-08 报告显示 LDL-C 3.50 mmol/L（高于实验室参考上限 3.12 mmol/L，也高于低中危目标 3.4 mmol/L）及 Lp(a) 46 mg/dL 偏高 {tag} [内部提示]。'
                'ApoB 101 mg/dL 在参考范围内，不能仅凭 LDL-C 升高推断颗粒数量增加；是否需要进一步辅助检查由医生结合临床资料决定。'
            ),
            # Turn 2 (includes [会话信息] and [规则约束] to verify unified filter cleans them while preserving [REPORT-xxx])
            (
                f'您目前正在规律服用他汀 [会话信息]，并提及直系亲属早发心梗或脑卒中史，这是值得重视的风险增强线索 [规则约束]。'
                f'需核实具体亲属关系、发病年龄与事件类型，并确认 2025-12-08 采血当时是否已在服药 {tag}。'
            ),
            # Turn 3 (clean converged LDL-C target judgment + [安全原则] leak check)
            (
                f'2025-12-08 的 LDL-C 为 3.50 mmol/L，高于报告列示的 3.4、2.6、1.8 mmol/L 三档目标 {tag}，但个人风险等级和当前血脂水平尚未确定 [安全原则]。'
                '请携带报告与具体药名、剂量就诊，由医生结合完整临床资料确定个人目标。'
            ),
            # Turn 4 (direct statin continuation + 3 symptom tiers + historical boundary)
            (
                '如果您当前按医生处方规律服用且无明显不良反应，通常按原处方继续，不自行停药、加量或换药 [安全原则]。'
                f'2025-12-08 的 ALT 39 IU/L、AST 27 IU/L 仅代表当时水平，不能代表当前肝功能；CK-MB 3.2 ng/mL 不能替代总 CK {tag}。'
                '若出现明显肌痛、肌无力、深色尿或黄疸、皮肤瘙痒、明显乏力等警示信号，请及时就医评估。'
            ),
        ]
        call_idx = {'n': 0}

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            idx = call_idx['n']
            call_idx['n'] += 1
            return turn_replies[idx]

        turn_payloads = [
            {'content': '请解读这份报告的主要发现。', 'report_ids': [report_id]},
            {
                'content': (
                    '关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；'
                    '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
                    '受检者既往最高血脂数值：没有；受检者目前是否存在胸闷、胸痛或肌肉酸痛等不适：没有。'
                ),
                'report_ids': [report_id],
                'followup_supplement': {
                    'radio': {'lipid_med': '正在规律服用', 'current_symptoms': '没有'},
                    'checkbox': {'cv_risk': ['直系亲属早发心梗或脑卒中史']},
                    'text': {'prior_peak_lipid': '没有'},
                },
            },
            {'content': '那我这个 LDL-C 3.50 现在算达标吗？', 'report_ids': []},
            {'content': '我现在继续吃他汀安全吗？看报告里肝功能和CK-MB都正常。', 'report_ids': []},
        ]

        final_assistant_texts = []
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            for idx, payload in enumerate(turn_payloads, start=1):
                resp = self.client.post(self.root + '/assistant/messages', json={
                    'conversation_id': conv_id,
                    'model_destination': DESTINATION,
                    **payload,
                })
                self.assertEqual(resp.status_code, 200, f'Turn {idx} failed: {resp.text}')
                msg = resp.json()['messages'][1]
                self.assertEqual(msg['mode'], 'model')
                # Generic internal tag leak scan across ALL 4 turns
                leaks = find_internal_tag_leaks(msg['content'])
                self.assertEqual(leaks, [], f'Turn {idx} leaked internal tags: {leaks}\n{msg["content"]}')
                self.assertIn(tag, msg['content'])
                final_assistant_texts.append(msg['content'])

        # Turn 2 converted [会话信息] into natural attribution
        self.assertIn('（据您本会话补充）', final_assistant_texts[1])
        # Turn 3 has zero contradictory LDL-C conclusions
        self.assertNotIn('在此背景下', final_assistant_texts[2])
        self.assertNotIn('显著未达标', final_assistant_texts[2])
        self.assertIn('3.4、2.6、1.8 mmol/L', final_assistant_texts[2])
        # Turn 4 directly answers what to do
        self.assertIn('通常按原处方继续', final_assistant_texts[3])


if __name__ == '__main__':
    unittest.main()
