"""Acceptance tests for Xiaokang AI answer readability & 3-mode presentation redesign.

Covers:
- Case 1: 2025-12-08 lipid abnormality report (LDL-C, Lp(a), ApoB, non-HDL-C, risk targets, Mode 1)
- Case 2: Multi-abnormal report (clinical priority sorting, primary/secondary tiering, no wall of text)
- Case 3: All-normal report (no abnormal cards, no forced follow-up questionnaire, only present groups)
- Case 4: Verified historical report association (2025-12-08 -> 2026-04-24 date distinction & member isolation)
- Mode 2: Daily health Q&A & report follow-up (no forced report cards)
- Mode 3: Long-term health / multi-report comparison visual summary
"""

import json
import unittest
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend import main as health
from backend.report_analysis import VISION_OCR_HEADER, report_interpretation_prompt
from backend.report_pipeline import Review
from backend.report_visual_card import build_longterm_visual
from backend.verify_stage4d_report_quality import SAMPLE_2025_12_08_OCR

DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)

MULTI_ABNORMAL_OCR = '\n'.join([
    VISION_OCR_HEADER,
    '第 1 页',
    '报告日期：2026-02-18',
    '空腹血糖 | 7.6 | mmol/L | 3.9-6.1',
    '谷丙转氨酶(ALT) | 88 | IU/L | 9-50',
    '谷氨酰转肽酶(GGT) | 92 | IU/L | 10-60',
    '总蛋白 | 71 | g/L | 65-85',
    '白蛋白 | 45 | g/L | 40-55',
    '甘油三酯(TG) | 3.10 | mmol/L | 0-1.70',
    '低密度脂蛋白胆固醇(LDL-C) | 4.10 | mmol/L | 0-3.12',
    '高密度脂蛋白胆固醇(HDL-C) | 1.15 | mmol/L | 0.78-1.81',
    '尿酸 | 510 | μmol/L | 208-428',
    '肌酐 | 78 | μmol/L | 57-97',
])

ALL_NORMAL_OCR = '\n'.join([
    VISION_OCR_HEADER,
    '第 1 页',
    '报告日期：2026-03-10',
    '葡萄糖 | 5.1 | mmol/L | 3.9-6.1',
    '谷丙转氨酶(ALT) | 24 | IU/L | 9-50',
    '谷草转氨酶(AST) | 21 | IU/L | 15-40',
    '总胆固醇(TC) | 4.40 | mmol/L | 0-5.20',
    '甘油三酯(TG) | 0.95 | mmol/L | 0-1.70',
    '低密度脂蛋白胆固醇(LDL-C) | 2.45 | mmol/L | 0-3.12',
    '高密度脂蛋白胆固醇(HDL-C) | 1.32 | mmol/L | 0.78-1.81',
    'CK-MB | 2.1 | ng/mL | 0.1-5.0',
])

FOLLOWUP_2026_04_24_OCR = '\n'.join([
    VISION_OCR_HEADER,
    '第 1 页',
    '报告日期：2026-04-24',
    '谷丙转氨酶(ALT) | 55 | IU/L | 9-50',
    '谷草转氨酶(AST) | 28 | IU/L | 15-40',
    '碱性磷酸酶 | 108 | IU/L | 45-125',
    '谷氨酰转肽酶(GGT) | 30 | IU/L | 10-60',
    '总蛋白 | 70 | g/L | 65-85',
    '白蛋白 | 51 | g/L | 40-55',
    '球蛋白 | 19 | g/L | 20-40',
    '白球比 | 2.6 |  | 1.2-2.4',
    '总胆红素 | 17.7 | μmol/L | 5.1-19.0',
    '直接胆红素 | 7.8 | μmol/L | 1.7-6.8',
    '间接胆红素 | 9.9 | μmol/L | 2.0-16.0',
    '总胆固醇(TC) | 4.65 | mmol/L | 0-5.20',
    '甘油三酯(TG) | 0.72 | mmol/L | 0-1.70',
    '低密度脂蛋白胆固醇(LDL-C) | 3.00 | mmol/L | 0-3.12',
    'CK-MB | 2.8 | ng/mL | 0.1-5.0',
])


class ReadabilityRedesignTests(unittest.TestCase):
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

    # Case 1: 2025-12-08 Lipid abnormality report (Mode 1)
    def test_case1_lipid_report_2025_12_08_mode1_visual_and_accuracy(self):
        report_id = self.sample.report(
            self.member, 'lipid-20251208', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=False,
        )

        def fake_model(*_, **__):
            return (
                '这次检查主要需要关注两个指标：LDL-C（低密度脂蛋白胆固醇）和 Lp(a)（脂蛋白a）。'
                '前者高于实验室参考范围，后者也有所升高；血糖、肝功能和心肌标志物整体在参考范围内。\n\n'
                '当前报告尚未完成受检者身份核对，因此暂未关联已有健康档案、历史报告及长期健康记忆。\n\n'
                '### 这个指标为什么重要？\n\n'
                '1. **LDL-C（低密度脂蛋白胆固醇）**：本次 3.50 mmol/L，高于报告参考范围 0–3.12 mmol/L [REPORT-001]。'
                '原报告附带的分层目标参考为：极高危 < 1.8 mmol/L、高危 < 2.6 mmol/L、低中危 < 3.4 mmol/L [REPORT-001]，'
                '不等同于常规实验室参考范围，个人目标需由医生结合整体心血管风险确定。\n\n'
                '2. **Lp(a)（脂蛋白a）**：本次 46 mg/dL，高于报告参考范围 1–30 mg/dL [REPORT-001]。'
                '一般来说，该指标受遗传因素影响较大。\n\n'
                '### 指标之间的关联\n\n'
                '载脂蛋白B（ApoB）本次为 101 mg/dL（参考范围 60–119 mg/dL）[REPORT-001]，'
                'ApoB 在参考范围内并不代表 LDL-C 升高没有意义；非HDL-C（计算值）为 4.09 mmol/L，原报告未提供参考范围 [REPORT-001]。\n\n'
                '### 下一步建议\n\n'
                '1. 携带这份 2025-12-08 报告前往心内科或全科就诊，评估整体心血管风险 [REPORT-001]。\n'
                '2. 在医生指导下决定后续血脂复查与干预方向。\n'
                '3. 保持低饱和脂肪饮食与规律运动。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '分析一下', 'model_destination': DESTINATION,
                'report_ids': [report_id], 'include_health_context': False, 'include_report_history': False,
            })
        self.assertEqual(res.status_code, 200, res.text)
        assistant_msg = res.json()['messages'][1]
        visual = assistant_msg.get('report_visual')
        self.assertIsNotNone(visual)
        self.assertEqual(visual['version'], 'gpt-visual-v2')
        self.assertEqual(visual['mode'], 'report')
        self.assertEqual(visual['date'], '2025-12-08')
        self.assertFalse(visual['all_normal'])
        self.assertEqual(visual['abnormal_count'], 2)
        # Clinical priority: LDL-C must come first, then Lp(a)
        self.assertEqual([item['code'] for item in visual['abnormal']], ['ldl', 'lpa'])
        ldl_card, lpa_card = visual['abnormal']
        self.assertEqual(ldl_card['value'], '3.50')
        self.assertEqual(ldl_card['unit'], 'mmol/L')
        self.assertEqual(ldl_card['reference'], '0–3.12 mmol/L')
        self.assertTrue(ldl_card['explanation'])
        self.assertEqual(len(ldl_card['targets']), 3)
        self.assertEqual(lpa_card['value'], '46')
        self.assertEqual(lpa_card['reference'], '1–30 mg/dL')
        self.assertIn('460 mg/L', lpa_card['equivalent'])
        self.assertTrue(lpa_card['explanation'])
        # Groups only contain non-abnormal items (abnormal items are NEVER hidden in collapsed Section 3)
        group_names = {g['name'] for g in visual['groups']}
        self.assertEqual(group_names, {'血脂其余项', '血糖', '肝功能', '心肌标志物'})
        self.assertNotIn('肾功能', group_names)
        self.assertNotIn('血常规', group_names)
        for grp in visual['groups']:
            self.assertTrue(grp['all_normal'])
            self.assertEqual(grp['abnormal_count'], 0)
            self.assertTrue(all(it['tone'] != 'danger' for it in grp['items']))
        lipid_rem = next(g for g in visual['groups'] if g['name'] == '血脂其余项')
        lipid_rem_codes = {it['code'] for it in lipid_rem['items']}
        self.assertNotIn('ldl', lipid_rem_codes)
        self.assertNotIn('lpa', lipid_rem_codes)
        self.assertIn('apob', lipid_rem_codes)
        self.assertIn('tc', lipid_rem_codes)
        # Unverified subject: zero historical links
        self.assertEqual(visual['history_changes'], [])
        # Follow-up questionnaire present for lipid abnormality and explicitly specifies report subject
        fq = assistant_msg.get('followup_questions')
        self.assertIsNotNone(fq)
        self.assertEqual(fq['subject_badge'], '针对当前报告受检者')
        self.assertIn('受检者', fq['subject_note'])
        # Round 2 prompt checks: unified 4 sections, ban filler opening & normal-list prose duplication
        prompt_text = report_interpretation_prompt()
        self.assertIn('重点指标与关联分析', prompt_text)
        self.assertIn('我把这份报告逐项看了一遍', prompt_text)
        self.assertIn('严禁', prompt_text)

    # Case 2: Multiple abnormal metrics (priority ordering & primary/secondary tiering)
    def test_case2_multi_abnormal_report_prioritization(self):
        report_id = self.sample.report(
            self.member, 'multi-abn-20260218', date='2026-02-18', text=MULTI_ABNORMAL_OCR, subject_confirmed=False,
        )

        def fake_model(*_, **__):
            return (
                '这次检查有 6 项指标超出参考范围，最值得优先关注的是 LDL-C、空腹血糖和肝酶升高。\n\n'
                '当前报告尚未完成受检者身份核对，因此暂未关联已有健康档案、历史报告及长期健康记忆。\n\n'
                '### 重点指标分析\n\n'
                '1. **LDL-C**：4.10 mmol/L（参考范围 0–3.12 mmol/L）[REPORT-001]。\n'
                '2. **空腹血糖**：7.6 mmol/L（参考范围 3.9–6.1 mmol/L）[REPORT-001]。\n'
                '3. **谷丙转氨酶（ALT）**：88 IU/L（参考范围 9–50 IU/L）[REPORT-001]。\n'
                '4. **甘油三酯（TG）**：3.10 mmol/L（参考范围 0–1.70 mmol/L）[REPORT-001]。\n'
                '5. **谷氨酰转肽酶（GGT）**：92 IU/L（参考范围 10–60 IU/L）[REPORT-001]。\n'
                '6. **尿酸**：510 μmol/L（参考范围 208–428 μmol/L）[REPORT-001]。\n\n'
                '### 下一步建议\n\n'
                '1. 尽快携报告前往内科或内分泌科全面评估代谢与肝功能情况 [REPORT-001]。\n'
                '2. 就诊前确认是否严格空腹，由医生安排进一步复核。\n'
                '3. 近期清淡饮食、限酒并避免随意服用保健品。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '帮我解读这份报告', 'model_destination': DESTINATION,
                'report_ids': [report_id], 'include_health_context': False, 'include_report_history': False,
            })
        self.assertEqual(res.status_code, 200, res.text)
        visual = res.json()['messages'][1].get('report_visual')
        self.assertIsNotNone(visual)
        self.assertEqual(visual['abnormal_count'], 6)
        codes = [item['code'] for item in visual['abnormal']]
        # Top 3 clinically prioritized: ldl, fbg, alt
        self.assertEqual(codes[:3], ['ldl', 'fbg', 'alt'])
        self.assertEqual([item['priority'] for item in visual['abnormal'][:3]], ['primary', 'primary', 'primary'])
        self.assertEqual([item['priority'] for item in visual['abnormal'][3:]], ['secondary', 'secondary', 'secondary'])
        self.assertTrue(all(item['explanation'] for item in visual['abnormal']))

    # Case 3: All metrics normal (calm overview, no abnormal cards, no forced follow-up card)
    def test_case3_all_normal_report_concise_and_no_forced_followup(self):
        report_id = self.sample.report(
            self.member, 'all-normal-20260310', date='2026-03-10', text=ALL_NORMAL_OCR, subject_confirmed=False,
        )

        def fake_model(*_, **__):
            return (
                '这份 2026-03-10 的检查报告各项指标均在实验室参考范围内 [REPORT-001]，'
                '血糖、肝功能、血脂和心肌标志物（CK-MB 2.1 ng/mL，参考范围 0.1–5.0 ng/mL）均未见异常。\n\n'
                '当前报告尚未完成受检者身份核对，因此暂未关联已有健康档案、历史报告及长期健康记忆。\n\n'
                '### 下一步建议\n\n'
                '1. 继续保持均衡饮食和规律作息即可。\n'
                '2. 若平时有特定不适或基础慢病，仍建议按医生建议定期随访。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '分析一下这份报告', 'model_destination': DESTINATION,
                'report_ids': [report_id], 'include_health_context': False, 'include_report_history': False,
            })
        self.assertEqual(res.status_code, 200, res.text)
        msg = res.json()['messages'][1]
        visual = msg.get('report_visual')
        self.assertIsNotNone(visual)
        self.assertTrue(visual['all_normal'])
        self.assertEqual(visual['abnormal_count'], 0)
        self.assertEqual(visual['abnormal'], [])
        self.assertTrue(all(g['all_normal'] for g in visual['groups']))
        # Must NOT generate a follow-up questionnaire for an all-normal report
        self.assertIsNone(msg.get('followup_questions'))
        # Prompt explicitly forbids padding normal reports
        self.assertIn('无需展开长篇科普', report_interpretation_prompt())

    # Case 4: Historical report association + Date distinction + Member isolation + Mode 3
    def test_case4_verified_history_dates_isolation_and_mode3_longterm(self):
        other_member = self.sample.member('合成其他成员')
        # Historical 2025-12-08 verified report for own member
        hist_report_id = self.sample.report(
            self.member, 'hist-20251208', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=True,
        )
        # Current 2026-04-24 verified report for own member
        curr_report_id = self.sample.report(
            self.member, 'curr-20260424', date='2026-04-24', text=FOLLOWUP_2026_04_24_OCR, subject_confirmed=True,
        )
        # Add another family member's secret memory to verify strict isolation
        with health.Session(health.engine) as db:
            owner_id = db.get(health.Member, self.member).owner_id
            db.add(health.HealthMemory(
                member_id=other_member, category='history', content='OTHER_MEMBER_FORBIDDEN_SECRET',
                model_base=DESTINATION, created_by=owner_id, revision=1,
            ))
            db.commit()

        captured = {}

        def fake_model(*_, evidence=None, **__):
            captured['evidence'] = evidence
            return (
                '这份 2026-04-24 报告最值得关注的是 ALT 55 IU/L（参考范围 9–50 IU/L），'
                '较 2025-12-08 的 39 IU/L 上升了 16 IU/L [REPORT-002] [REPORT-001]；'
                '同时直接胆红素 7.8 μmol/L（参考范围 1.7–6.8 μmol/L）、球蛋白 19 g/L（参考范围 20–40 g/L）、'
                '白球比 2.6（参考范围 1.2–2.4）轻度偏离，而 LDL-C 已从 3.50 降至 3.00 mmol/L。\n\n'
                '### 下一步建议\n\n'
                '1. 携 2025-12-08 与 2026-04-24 两份报告就诊评估 ALT 上升原因 [REPORT-001] [REPORT-002]。\n'
                '2. 复查前注意避免饮酒与剧烈运动。'
            )

        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '分析一下', 'model_destination': DESTINATION,
                'report_ids': [curr_report_id], 'include_health_context': True, 'include_report_history': True,
            })
        self.assertEqual(res.status_code, 200, res.text)
        # Strict member isolation
        self.assertNotIn('OTHER_MEMBER_FORBIDDEN_SECRET', json.dumps(captured['evidence'], ensure_ascii=False))
        visual = res.json()['messages'][1].get('report_visual')
        self.assertIsNotNone(visual)
        self.assertEqual(visual['mode'], 'report')
        self.assertEqual(visual['date'], '2026-04-24')
        # ALT abnormal card carries verified historical comparison with explicit dates
        alt_card = next(item for item in visual['abnormal'] if item['code'] == 'alt')
        self.assertIsNotNone(alt_card['history'])
        self.assertEqual(alt_card['history']['prev_date'], '2025-12-08')
        self.assertEqual(alt_card['history']['curr_date'], '2026-04-24')
        self.assertEqual(alt_card['history']['prev_value'], '39')
        self.assertEqual(alt_card['history']['delta'], '+16')
        # LDL-C improvement appears in history_changes with explicit dates
        ldl_change = next((c for c in visual['history_changes'] if c['code'] == 'ldl'), None)
        self.assertIsNotNone(ldl_change)
        self.assertEqual(ldl_change['prev_date'], '2025-12-08')
        self.assertEqual(ldl_change['curr_date'], '2026-04-24')
        self.assertEqual(ldl_change['prev_value'], '3.50')
        self.assertEqual(ldl_change['curr_value'], '3.00')

        # Now test Mode 3 (Multi-report comparison & Long-term analysis)

        def fake_longterm_model(*_, **__):
            return (
                '对比 2025-12-08 与 2026-04-24 两份报告，您的血脂方向有所改善（LDL-C 从 3.50 降至 3.00 mmol/L），'
                '但肝功能中的 ALT 从 39 升至 55 IU/L，是现阶段更需要优先核查的变化 [REPORT-001] [REPORT-002]。\n\n'
                '### 下一步建议\n\n'
                '1. 携两份报告复核肝功能并排查脂肪肝、饮酒或药物影响。\n'
                '2. 继续维持当前有助于血脂改善的饮食与运动习惯。'
            )

        with patch('backend.main.model_reply', side_effect=fake_longterm_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            cmp_res = self.client.post(self.root + '/assistant/messages', json={
                'content': '对比这两份体检报告的指标变化', 'model_destination': DESTINATION,
                'report_ids': [hist_report_id, curr_report_id],
                'include_health_context': True, 'include_report_history': True,
            })
        self.assertEqual(cmp_res.status_code, 200, cmp_res.text)
        lt_visual = cmp_res.json()['messages'][1].get('report_visual')
        self.assertIsNotNone(lt_visual)
        self.assertEqual(lt_visual['mode'], 'longterm')
        self.assertEqual(lt_visual['date_span'], '2025-12-08 → 2026-04-24')
        self.assertEqual(lt_visual['latest_date'], '2026-04-24')
        trend_codes = {t['code'] for t in lt_visual['trends']}
        self.assertIn('alt', trend_codes)
        self.assertIn('ldl', trend_codes)

    # Mode 2: Daily Health Q&A must NEVER force report cards
    def test_mode2_daily_health_qa_has_no_forced_report_cards(self):
        captured_system = {}

        def fake_chat(system, *_, **__):
            captured_system['prompt'] = system
            return (
                '血脂偏高时并不是完全不能吃鸡蛋，关键在于控制整体饱和脂肪摄入并注意烹饪方式。\n\n'
                '一般来说，水煮蛋或蒸蛋比油煎更合适，平时更需要减少动物内脏、肥肉和含反式脂肪的点心。'
            )

        with patch('backend.main.model_reply', side_effect=fake_chat), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            res = self.client.post(self.root + '/assistant/messages', json={
                'content': '血脂偏高平时还能吃鸡蛋吗？', 'model_destination': DESTINATION,
                'include_health_context': False, 'include_report_history': False,
            })
        self.assertEqual(res.status_code, 200, res.text)
        msg = res.json()['messages'][1]
        self.assertIsNone(msg.get('report_visual'))
        self.assertIsNone(msg.get('followup_questions'))
        self.assertIn('日常健康问答', captured_system['prompt'])

    # Mode 3 direct builder check for grounded_chat_reply synthesis with authorized meds + trends
    def test_mode3_longterm_visual_builder_with_context_tags(self):
        rows = [
            {'id': 'obs:1', 'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'value': 3.5, 'unit': 'mmol/L',
             'date': '2025-12-08', 'finding': '高于报告参考范围', 'reference_low': 0.0, 'reference_high': 3.12},
            {'id': 'obs:2', 'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'value': 2.8, 'unit': 'mmol/L',
             'date': '2026-04-24', 'finding': '报告参考范围内', 'reference_low': 0.0, 'reference_high': 3.12},
        ]
        calcs = [{
            'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'unit': 'mmol/L',
            'from': 'obs:1', 'to': 'obs:2', 'delta': -0.7, 'percent_change': -20.0,
            'condition_limitation': True, 'method_limitation': True,
        }]
        bg = {
            '用药计划': [{'名称': '阿托伐他汀钙片'}],
            '结构化健康事实': [{'name': '高血压', 'subject': '本人', 'occurred_on': '2024-06'}],
            '复查事项': [{'名称': '复查血脂四项', '计划日期': '2027-01-07'}],
        }
        visual = build_longterm_visual(rows, calcs, bg, synthesis_request=True)
        self.assertIsNotNone(visual)
        self.assertEqual(visual['mode'], 'longterm')
        self.assertEqual(visual['date_span'], '2025-12-08 → 2026-04-24')
        self.assertEqual(len(visual['trends']), 1)
        self.assertEqual(visual['trends'][0]['delta'], '-0.70')
        self.assertEqual(visual['trends'][0]['tone'], 'ok')
        self.assertTrue(visual['has_condition_limitation'])
        tag_kinds = {t['kind'] for t in visual['context_tags']}
        self.assertEqual(tag_kinds, {'medication', 'risk', 'followup'})
        # Ordinary Q&A without trends or synthesis_request returns None
        self.assertIsNone(build_longterm_visual([], [], {}, synthesis_request=False))


if __name__ == '__main__':
    unittest.main()
