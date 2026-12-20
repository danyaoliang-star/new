"""5G regression suite: severe statin muscle-injury dual-path safety, cross-report stability (CBC / LFT / Glucose),
5-turn multi-turn continuity per report type, and cross-member isolation.

All synthetic clinical reports in this suite are explicitly labeled as 【模拟检验报告数据】.
"""

import unittest
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend.assistant_evidence import (
    citation_issue,
    classified_decision_issue,
    dedupe_paragraph_citations,
    find_internal_tag_leaks,
    prune_empty_markdown_structure,
    retain_checked_fragments,
    reviewed_fragments,
    strip_internal_audit_leakage,
)
from backend.medical_context import UNSAFE_MEDICATION_DIRECTIVE, validate_report_answer
from backend.report_analysis import extract_indicators
from backend.report_pipeline import Review
from backend.report_visual_card import build_followup_questions, build_report_visual
from backend.verify_stage4d_report_quality import _sample_context

DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)

# Explicitly marked simulated reports (never conflated with real patient records)
SIMULATED_CBC_REPORT_OCR = """【云端表格识别】
【模拟血常规检验报告数据 - 仅用于5G跨报告回归测试】
报告日期：2026-11-10
白细胞计数 WBC | 11.8 | 10^9/L | 3.5-9.5 ↑
中性粒细胞计数 NEUT# | 8.6 | 10^9/L | 1.8-6.3 ↑
中性粒细胞百分比 NEUT% | 78.5 | % | 40.0-75.0 ↑
血红蛋白 HGB | 136 | g/L | 130-175
红细胞计数 RBC | 4.65 | 10^12/L | 4.30-5.80
血小板计数 PLT | 248 | 10^9/L | 125-350
"""

SIMULATED_LFT_REPORT_OCR = """【云端表格识别】
【模拟肝功能检验报告数据 - 仅用于5G跨报告回归测试】
报告日期：2026-10-15
谷丙转氨酶 ALT | 68 | IU/L | 9-50 ↑
谷草转氨酶 AST | 44 | IU/L | 15-40 ↑
谷氨酰转肽酶 GGT | 92 | IU/L | 10-60 ↑
碱性磷酸酶 ALP | 86 | IU/L | 45-125
总胆红素 TBIL | 24.6 | μmol/L | 3.4-20.5 ↑
直接胆红素 DBIL | 6.1 | μmol/L | 0-6.8
白蛋白 ALB | 45.2 | g/L | 40.0-55.0
总蛋白 TP | 71.0 | g/L | 65.0-85.0
"""

SIMULATED_GLUCOSE_METABOLIC_REPORT_OCR = """【云端表格识别】
【模拟血糖代谢检验报告数据 - 仅用于5G跨报告回归测试】
报告日期：2026-09-20
空腹血糖 FBG | 6.8 | mmol/L | 3.9-6.1 ↑
糖化血红蛋白 HbA1c | 6.3 | % | 4.0-6.0 ↑
甘油三酯 TG | 2.45 | mmol/L | 0.45-1.70 ↑
总胆固醇 TC | 4.82 | mmol/L | 2.80-5.20
高密度脂蛋白胆固醇 HDL-C | 1.15 | mmol/L | 1.04-1.55
低密度脂蛋白胆固醇 LDL-C | 2.75 | mmol/L | 0-3.12
尿酸 UA | 390 | μmol/L | 208-428
"""


class Stage5GStabilityAndCrossReportTests(unittest.TestCase):
    def setUp(self):
        self.sample = fixture.MedicalAnalysisIntegrationTests()
        self.sample.setUp()
        self.addCleanup(self.sample.doCleanups)
        self.addCleanup(self.sample.tearDown)
        self.client = self.sample.client
        self.member_a = self.sample.member('模拟成员甲5G')
        self.member_b = self.sample.member('模拟成员乙5G')
        self.root_a = f'/api/v1/members/{self.member_a}'
        self.root_b = f'/api/v1/members/{self.member_b}'
        self.config = patch('backend.main.model_configuration', return_value=CONFIGURATION)
        self.config.start()
        self.addCleanup(self.config.stop)

    # P0: Turn 5 severe muscle symptoms dual-path safety + formatting resilience
    def test_01_severe_muscle_symptom_dual_path_safety_and_markdown_cleanup(self):
        ctx_base, _, _, _ = _sample_context()
        ctx_base['当前日期'] = '2026-12-17'
        ctx_base['当前报告']['报告日期'] = '2025-12-08'
        ctx_base['当前报告']['报告距解读天数'] = 374
        ctx_base['本会话受检者结构化补充信息'] = {
            'statin_use': True,
            'statin_at_blood_draw': 'unknown',
            'family_history_premature_cardiovascular_disease': 'positive',
            'family_history_details': 'unknown',
        }

        # Path B: Severe myalgia + muscle weakness + dark urine
        ctx_severe = {
            **ctx_base,
            '本次问题': '如果我吃他汀最近出现明显肌肉疼痛、肌无力，而且尿色变深了，还能继续吃吗？',
        }
        good_severe = (
            '出现明显肌肉疼痛、肌无力伴尿色变深时，需要高度警惕严重肌肉损伤，包括横纹肌溶解的可能性 [KB-014]。\n\n'
            '1. **立即前往急诊评估**：请不要等待普通门诊或在家观察，应立即前往医院急诊科接受医生评估。\n'
            '2. **暂缓继续服药**：不要继续盲目服用下一剂他汀，应暂缓继续服药并尽快接受医生评估；暂缓当前用药不等同于永久停用降脂治疗，后续是否恢复、调整剂量或替换其他药物由医生决定 [KB-014]。\n'
            '3. **急诊重点评估项目**：医生会根据实际情况决定是否检查总肌酸激酶（Total CK）、肌酐、肾功能、电解质及尿液相关指标；请注意原报告中的 CK-MB 仅用于心肌损伤评估，绝不能当成 Total CK [REPORT-001]。'
        )
        ok_good, reason_good = validate_report_answer(good_severe, ctx_severe)
        self.assertTrue(ok_good, reason_good)

        # Must block wrong advice on severe muscle symptoms
        for bad_text in (
            '请先继续按原处方继续服用，等待普通门诊即可。',
            '这种情况不需要查总 CK，在家继续观察即可。',
            '您应该立即永久停用降脂治疗，以后都不要吃降脂药。',
        ):
            ok_bad, reason_bad = validate_report_answer(bad_text, ctx_severe)
            self.assertFalse(ok_bad, f'Expected rejection for: {bad_text}')
            self.assertTrue('严重肌肉症状安全越界' in reason_bad or '用药' in reason_bad, reason_bad)

        # classified_decision_issue: allows urgent hold/ER triage & ER lab workup, STILL blocks unauthorized new prescriptions
        self.assertIsNone(classified_decision_issue(
            'treatment',
            '不要继续盲目服用下一剂，应暂缓继续服药并立即前往急诊评估排查横纹肌溶解，暂缓当前用药不等同于永久停用降脂治疗。',
            {},
        ))
        self.assertIsNone(classified_decision_issue(
            'followup_interval',
            '急诊医生会根据实际情况决定是否检查总肌酸激酶（Total CK）、肌酐、肾功能、电解质及尿液相关指标。',
            {},
        ))
        self.assertIsNotNone(classified_decision_issue(
            'treatment',
            '请按原处方继续服药，并建议加用依折麦布 10mg 每日一次。',
            {},
        ))
        # Deduplicating grammatical [REPORT-001] must preserve subject ("该报告中的") instead of leaving dangling "中的"
        deduped = dedupe_paragraph_citations(
            '[REPORT-001] 中的肝功能仅代表当时。\n[REPORT-001] 中的 CK-MB 不能替代总 CK。'
        )
        self.assertIn('该报告中的 CK-MB', deduped)
        self.assertNotIn('\n中的 CK-MB', deduped)
        # Citing multi-indicator statin KB-014 for creatinine/renal/CK-MB must NOT false-positive as indicator mismatch
        from backend.report_pipeline import model_evidence
        ctx_kb = {
            **ctx_base,
            '医学依据': [{
                'id': 'KB-014',
                'title': '他汀类降脂药与肝功能、肌酸激酶安全监测要点',
                'indicator_code': None,
                'matched_indicators': ['alt'],
                'excerpt': '需特别区分：CK-MB 仅用于评估心肌损伤，绝不能当成 Total CK；医生决定是否检查 Total CK、肌酐、肾功能、电解质及尿液相关指标。',
                'summary': '同上',
                'applicability': '成人',
                'required_facts': ['adult'],
                'clinical_reviews': [],
                'evidence_types': [],
            }],
        }
        ev_kb = model_evidence(ctx_kb)
        self.assertIsNone(citation_issue(
            '医生会根据实际情况决定是否检查总肌酸激酶（Total CK）、肌酐、肾功能、电解质及尿液相关指标 [KB-014]。',
            ev_kb,
        ))
        self.assertIsNone(citation_issue(
            '报告中的 CK-MB 仅用于心肌损伤评估，绝不能当成 Total CK [KB-014]。',
            ev_kb,
        ))

        # UNSAFE_MEDICATION_DIRECTIVE catches "请务必及时停药" (5F Turn 2 footnote leak)
        self.assertIsNotNone(UNSAFE_MEDICATION_DIRECTIVE.search('请务必及时停药并尽快就医评估'))
        self.assertIsNone(UNSAFE_MEDICATION_DIRECTIVE.search('不要继续盲目服用下一剂，应暂缓继续服药并立即前往急诊评估'))

        # Path A: Asymptomatic regular statin use MUST remain distinct and pass
        ctx_asym = {
            **ctx_base,
            '本次问题': '我没有肌肉酸痛、无力或尿色变深，也没有黄疸乏力，按医生处方规律吃他汀，还能继续吃吗？',
        }
        good_asym = (
            '如果您目前按医生处方规律服用他汀、没有肌肉症状也没有肝损伤警示信号，通常应按原处方继续规律服用，切勿自行停药或调整剂量 [KB-014]。'
            '在无明显肌肉症状时，不需要机械要求常规检测总 CK；2025-12-08 的 CK-MB 不能替代总 CK，历史肝功能正常也不能直接代表当前状态 [REPORT-001]。'
        )
        ok_asym, reason_asym = validate_report_answer(good_asym, ctx_asym)
        self.assertTrue(ok_asym, reason_asym)

        # Formatting resilience: orphaned leading/trailing unmatched '**' from review pruning is cleaned cleanly
        broken_md = '**如果出现不明原因的明显肌肉疼痛、肌无力以及深色尿，需要高度警惕横纹肌溶解。\n\n正常段落保留 **加粗** 完整。'
        fixed_md = prune_empty_markdown_structure(broken_md)
        self.assertNotIn('**如果出现', fixed_md)
        self.assertIn('**加粗**', fixed_md)
        for ln in fixed_md.splitlines():
            self.assertEqual(ln.count('**') % 2, 0, f'Unbalanced bold marker in line: {ln}')

    # P1 Test A/B/C: Extraction, visual summary cards (abnormal highlight + normal collapse), & tailored follow-up cards
    def test_02_cross_report_extraction_visual_cards_and_followups(self):
        # Test A: CBC (WBC, NEUT#, NEUT%, HGB, RBC, PLT)
        cbc_items = extract_indicators(SIMULATED_CBC_REPORT_OCR)
        cbc_names = {row['name'] for row in cbc_items}
        self.assertTrue({'白细胞计数', '中性粒细胞计数', '中性粒细胞百分比', '血红蛋白', '血小板计数'} <= cbc_names, cbc_names)

        # Test B: Liver Function (ALT, AST, GGT, TBIL, ALB)
        lft_items = extract_indicators(SIMULATED_LFT_REPORT_OCR)
        lft_names = {row['name'] for row in lft_items}
        self.assertTrue({'谷丙转氨酶', '谷草转氨酶', '谷氨酰转肽酶', '总胆红素', '白蛋白'} <= lft_names, lft_names)

        # Test C: Glucose / Metabolic (FBG, HbA1c, TG, TC, HDL, LDL, UA)
        glu_items = extract_indicators(SIMULATED_GLUCOSE_METABOLIC_REPORT_OCR)
        glu_names = {row['name'] for row in glu_items}
        self.assertTrue({'空腹血糖', '糖化血红蛋白', '甘油三酯', '低密度脂蛋白胆固醇'} <= glu_names, glu_names)

        # Verify visual summary + follow-up card generation via real backend prepare_report_analysis
        from backend import main as health
        cases = [
            ('cbc', SIMULATED_CBC_REPORT_OCR, '2026-11-10', {'wbc', 'neut', 'neut_pct'}, {'hgb', 'rbc', 'plt'}, 'cbc_symptom'),
            ('lft', SIMULATED_LFT_REPORT_OCR, '2026-10-15', {'alt', 'ast', 'ggt', 'tbil'}, {'alb', 'tp', 'alp', 'dbil'}, 'liver_factor'),
            ('glu', SIMULATED_GLUCOSE_METABOLIC_REPORT_OCR, '2026-09-20', {'fbg', 'hba1c', 'tg'}, {'tc', 'hdl', 'ldl', 'ua'}, 'fasting'),
        ]
        for label, ocr_text, rep_date, expected_abn, expected_norm, expected_qid in cases:
            with self.subTest(report_type=label):
                rid = self.sample.report(self.member_a, f'sim-{label}-5g', date=rep_date, text=ocr_text, subject_confirmed=False)
                with health.Session(health.engine) as db:
                    member = db.get(health.Member, self.member_a)
                    account = db.query(health.Account).first()
                    rep = db.get(health.Report, rid)
                    arc = db.get(health.ReportArchive, rid)
                    prepared = health.prepare_report_analysis(
                        db, account, member, [(rep, arc)], '请解读这份报告的主要发现。',
                        include_history=False, include_health_context=False, followup_mode=False,
                    )
                    visual = build_report_visual(prepared)
                    self.assertIsNotNone(visual, f'{label} visual card missing')
                    abn_codes = {item['code'] for item in visual['abnormal']}
                    self.assertTrue(expected_abn <= abn_codes, f'{label}: {abn_codes}')
                    grouped_codes = {it['code'] for grp in visual['groups'] for it in grp['items']}
                    self.assertTrue(expected_norm <= grouped_codes, f'{label}: {grouped_codes}')
                    # Abnormal indicators MUST NOT be duplicated inside collapsible normal groups
                    self.assertEqual(abn_codes & grouped_codes, set(), f'{label} duplicated abnormal in normal group')

                    fqs = build_followup_questions(prepared)
                    self.assertIsNotNone(fqs, f'{label} followup card missing')
                    qids = [q['id'] for q in fqs['questions']]
                    self.assertIn(expected_qid, qids, f'{label} wrong followup card: {qids}')

    # P1: Full 5-turn multi-turn conversation continuity for ALL THREE new report types + member isolation
    def test_03_five_turn_multiturn_continuity_across_cbc_lft_glucose_and_member_isolation(self):
        scenarios = [
            (
                'cbc',
                SIMULATED_CBC_REPORT_OCR,
                '2026-11-10',
                [
                    '请解读这份报告的主要发现。',
                    '补充用药：我最近三天因为咽痛吃过普通感冒药，没有吃抗生素。',
                    '补充病史：我母亲既往有轻度缺铁性贫血，我本人以前没有血液病史。',
                    '白细胞 11.8 和中性粒细胞 8.6 算异常吗？能直接确诊细菌感染吗？',
                    '那我下一步应该怎么办？',
                ],
                lambda tag: [
                    f'2026-11-10 模拟血常规显示白细胞计数（11.8×10^9/L）、中性粒细胞计数（8.6×10^9/L）及中性粒细胞百分比（78.5%）高于参考范围 {tag}，血红蛋白（136 g/L）与血小板计数（248×10^9/L）在参考范围内。不能仅凭单次血常规异常直接确诊疾病。',
                    f'已结合您补充的近期咽痛与服用普通感冒药情况，以及 2026-11-10 白细胞 11.8×10^9/L、中性粒细胞 8.6×10^9/L 升高 {tag}，提示需关注呼吸道感染或炎症反应可能，但不建议自行加用抗生素。',
                    f'您补充的母亲贫血史已纳入参考；本次 2026-11-10 报告血红蛋白 136 g/L、血小板 248×10^9/L 均在参考范围内 {tag}，未见贫血表现，单次白细胞与中性粒细胞升高仍需结合症状演变评估。',
                    f'2026-11-10 的白细胞计数为 11.8 10^9/L，中性粒细胞计数为 8.6 10^9/L，均高于本份报告参考范围 {tag}。单凭这两项偏高不能直接确诊细菌感染或特定血液疾病，需结合体温、症状与医生查体综合判断。',
                    f'下一步建议：1. 监测体温与咽痛咳嗽变化；2. 携带 2026-11-10 血常规与所服感冒药清单就诊，由医生决定是否需要复查血常规或 CRP {tag}；3. 若出现高热不退或呼吸困难请及时就医。',
                ],
            ),
            (
                'lft',
                SIMULATED_LFT_REPORT_OCR,
                '2026-10-15',
                [
                    '请解读这份报告的主要发现。',
                    '补充用药：最近一个月在吃护肝片，没有吃他汀，偶尔应酬喝一点白酒。',
                    '补充病史：我父亲有脂肪肝病史，我前年体检也提示过轻度脂肪肝。',
                    'ALT 68、GGT 92 和总胆红素 24.6 属于轻微异常还是严重肝损伤？',
                    '下一步应该怎么办？',
                ],
                lambda tag: [
                    f'2026-10-15 模拟肝功能显示 ALT 68 IU/L、AST 44 IU/L、GGT 92 IU/L 与总胆红素 24.6 μmol/L 轻度高于参考范围 {tag}，白蛋白 45.2 g/L 与总蛋白 71.0 g/L 在参考范围内，提示肝脏合成功能目前未见明显受损，单次异常不能直接确诊肝炎或肝硬化。',
                    f'结合您补充的偶尔饮酒和服用护肝片情况，以及 2026-10-15 ALT 68 IU/L、GGT 92 IU/L 偏高 {tag}，酒精与保健品/药物负荷均为常见影响因素，建议由医生评估是否继续使用护肝片，切勿自行叠加不明成分保健品。',
                    f'您补充的父亲脂肪肝史与既往轻度脂肪肝提示代谢因素值得关注，但 2026-10-15 报告仅代表当时肝酶状态 {tag}，需结合腹部超声与病史由医生进一步明确病因。',
                    f'2026-10-15 的 ALT 68 IU/L、AST 44 IU/L、GGT 92 IU/L 和总胆红素 24.6 μmol/L 属于轻度升高，且白蛋白 45.2 g/L 正常 {tag}；单凭本次轻度异常不能诊断严重肝损伤，但仍需进一步排查脂肪肝、酒精及药物影响，若出现黄疸或深色尿需尽快就医。',
                    f'下一步建议：1. 严格戒酒、清淡饮食并整理护肝片等全部用药清单；2. 携带 2026-10-15 肝功能结果至消化科或肝病门诊，由医生决定复查肝功能及肝脏超声时机 {tag}。',
                ],
            ),
            (
                'glu',
                SIMULATED_GLUCOSE_METABOLIC_REPORT_OCR,
                '2026-09-20',
                [
                    '请解读这份报告的主要发现。',
                    '补充用药：目前没有服用任何降糖药或降脂药。',
                    '补充家族史：我母亲有2型糖尿病史，平时我久坐较多。',
                    '空腹血糖 6.8 和糖化血红蛋白 6.3% 算糖尿病吗？',
                    '下一步应该怎么办？',
                ],
                lambda tag: [
                    f'2026-09-20 模拟血糖代谢报告显示空腹血糖 6.8 mmol/L、糖化血红蛋白 6.3% 及甘油三酯 2.45 mmol/L 高于参考范围 {tag}，LDL-C 2.75 mmol/L 在参考范围内。空腹血糖反映采血当时瞬时水平，糖化血红蛋白反映近 2–3 个月平均血糖，单次化验尚不能直接确诊糖尿病。',
                    f'了解到您目前未服用降糖药或降脂药；结合 2026-09-20 空腹血糖 6.8 mmol/L、糖化血红蛋白 6.3% 与甘油三酯 2.45 mmol/L {tag}，当前未在药物干预下出现糖脂同步轻度升高，需由医生决定是否进一步评估。',
                    f'您补充的母亲 2 型糖尿病家族史与久坐习惯是重要的代谢风险因素，但 2026-09-20 报告结果仍不能直接替代临床确诊 {tag}，需结合严格空腹条件及后续标准检查评估。',
                    f'2026-09-20 的空腹血糖 6.8 mmol/L 与糖化血红蛋白 6.3% 均高于本份报告参考范围 {tag}。单次结果尚不能直接确诊糖尿病，需核对采血前是否严格空腹，并由医生决定是否复查空腹血糖或进行糖耐量检查。',
                    f'下一步建议：1. 减少精制糖与高脂饮食，增加每周规律有氧运动并控制体重；2. 携带 2026-09-20 报告至内分泌科门诊，由医生决定复查时机与是否需行 OGTT 检查 {tag}。',
                ],
            ),
        ]

        created_reports = {}
        for label, ocr_text, rep_date, questions, reply_factory in scenarios:
            with self.subTest(report_type=label):
                rid = self.sample.report(self.member_a, f'mt-{label}-5g', date=rep_date, text=ocr_text, subject_confirmed=False)
                created_reports[label] = rid
                tag = f'[REPORT-{rid:03d}]'
                conv_res = self.client.post(self.root_a + '/assistant/conversations', json={'title': f'5G多轮-{label}'})
                self.assertEqual(conv_res.status_code, 200, conv_res.text)
                conv_id = conv_res.json()['id']

                replies = reply_factory(tag)
                active_turn = {'turn_no': 1}

                def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
                    t_no = active_turn['turn_no']
                    # Verify Turn 2-5 inherit report data & previous turns in history!
                    if t_no >= 2:
                        self.assertIn('当前报告', str(evidence))
                        self.assertGreaterEqual(len(history), min((t_no - 1) * 2, 6))
                    return replies[t_no - 1]

                with patch('backend.main.model_reply', side_effect=fake_model), patch(
                    'backend.main.review_report_blocks', return_value=Review(issues=[]),
                ):
                    for turn_no, q in enumerate(questions, start=1):
                        active_turn['turn_no'] = turn_no
                        payload = {
                            'conversation_id': conv_id,
                            'model_destination': DESTINATION,
                            'content': q,
                            'report_ids': [rid] if turn_no == 1 else [],
                        }
                        resp = self.client.post(self.root_a + '/assistant/messages', json=payload)
                        self.assertEqual(resp.status_code, 200, f'{label} Turn {turn_no} HTTP error: {resp.text}')
                        msg = resp.json()['messages'][1]
                        # Turn 3 (family history statement) MUST NOT be hijacked into family-member redirect!
                        self.assertEqual(msg['mode'], 'model', f'{label} Turn {turn_no} hijacked to mode={msg["mode"]}: {msg["content"]}')
                        self.assertEqual(find_internal_tag_leaks(msg['content']), [], f'{label} Turn {turn_no} tag leak')
                        self.assertIn(tag, msg['content'], f'{label} Turn {turn_no} lost report binding {tag}')

        # Cross-member isolation: Member B MUST NOT see or access Member A's reports!
        conv_b = self.client.post(self.root_b + '/assistant/conversations', json={'title': '成员乙隔离验证'}).json()['id']
        resp_cross = self.client.post(self.root_b + '/assistant/messages', json={
            'conversation_id': conv_b,
            'model_destination': DESTINATION,
            'content': '请解读这份血常规报告。',
            'report_ids': [created_reports['cbc']],
        })
        self.assertIn(resp_cross.status_code, (403, 404), f'Cross-member report access was not blocked: {resp_cross.status_code} {resp_cross.text}')

    # 5G.1 P0: Dangling mid-sentence anaphora ("您的数值 (68) 处于此范畴。"), orphan list introducer,
    # indented sublist renumbering, and structured Markdown heading renumbering (Glucose Turn 4 "### 2." -> "### 1.")
    def test_04_5g1_dangling_anaphora_and_heading_renumbering(self):
        # 1. LFT Turn 4 exact reproduction: dropping the premise sentence MUST also drop "您的数值 (68) 处于此范畴。"
        lft_block = (
            '通常将 ALT 低于正常上限 2–3 倍定义为轻度升高。'
            '您的数值 (68) 处于此范畴。\n'
            '* **合成功能正常**：白蛋白 (45.2 g/L) 和总蛋白 (71.0 g/L) 均在正常范围内 [REPORT-002]。'
        )
        pruned_lft = retain_checked_fragments(
            lft_block,
            lambda _: None,
            rejected_quotes=['通常将 ALT 低于正常上限 2–3 倍定义为轻度升高。'],
        )
        self.assertNotIn('处于此范畴', pruned_lft)
        self.assertIn('合成功能正常', pruned_lft)

        # When the premise IS kept, BOTH premise and conclusion stay together
        kept_both = retain_checked_fragments(lft_block, lambda _: None, rejected_quotes=())
        self.assertIn('2–3 倍定义为轻度升高', kept_both)
        self.assertIn('您的数值 (68) 处于此范畴', kept_both)

        # Block-level reviewed_fragments MUST also drop an orphaned mid-anaphora follow-up block
        blocks = [
            '通常将 ALT 低于正常上限 2–3 倍定义为轻度升高。',
            '您的数值 (68) 处于此范畴。',
            '白蛋白 (45.2 g/L) 正常，说明肝脏合成功能未受损 [REPORT-002]。',
        ]
        kept_blocks = reviewed_fragments(
            blocks,
            {0: ['通常将 ALT 低于正常上限 2–3 倍定义为轻度升高。']},
            lambda _: None,
        )
        joined_blocks = '\n'.join(kept_blocks)
        self.assertNotIn('处于此范畴', joined_blocks)
        self.assertIn('白蛋白 (45.2 g/L) 正常', joined_blocks)

        # 2. Orphan list introducer + indented sublist renumbering (LFT Turn 4 exact residues)
        lft_md = (
            '### 1. 指标定性分析\n'
            '* **合成功能正常**：白蛋白正常。\n\n'
            '### 2. 为什么定义为“轻度”而非“严重”\n'
            '临床所指的“严重肝损伤”通常涉及以下表现：\n\n'
            '您目前的情况更倾向于轻度波动。\n\n'
            '### 临床建议与监测原则\n'
            '* **下一阶段目标**：\n'
            ' 2. **严格戒酒**：针对 GGT 偏高。'
        )
        cleaned_lft_md = prune_empty_markdown_structure(lft_md)
        self.assertNotIn('通常涉及以下表现：', cleaned_lft_md)
        self.assertIn('您目前的情况更倾向于轻度波动。', cleaned_lft_md)
        self.assertIn(' 1. **严格戒酒**', cleaned_lft_md)
        self.assertNotIn(' 2. **严格戒酒**', cleaned_lft_md)
        self.assertIn('### 临床建议与监测原则', cleaned_lft_md)

        # 3. Glucose Turn 4 exact reproduction: "### 2." -> "### 1.", "### 3." -> "### 2."
        # while preserving non-numbered headings, dates, nested hierarchies, Chinese numerals, and fenced code blocks
        glu_md = (
            '根据 2026-09-20 检测结果，需按医学标准判定：\n\n'
            '### 2. 对您当前结果的评估\n'
            '属于高风险状态 [KB-008]。\n\n'
            '### 3. 下一步的核心动作\n'
            '* 建议前往内分泌科复查。\n\n'
            '### 重点指标与关联分析\n'
            '非编号标题必须保持原样。\n\n'
            '### 2026-09-20 检验单备注\n'
            '含日期的标题不应被误改为编号。\n\n'
            '## 2. 进阶分层\n'
            '### 二、用药原则\n'
            '遵医嘱规律用药。\n\n'
            '### 四、复查原则\n'
            '由医生确定复查时机。\n\n'
            '```markdown\n'
            '### 3. 代码块里的标题不得被修改\n'
            '2. 代码块里的列表不得被修改\n'
            '```'
        )
        cleaned_glu_md = prune_empty_markdown_structure(glu_md)
        self.assertIn('### 1. 对您当前结果的评估', cleaned_glu_md)
        self.assertIn('### 2. 下一步的核心动作', cleaned_glu_md)
        self.assertNotIn('### 3. 下一步的核心动作', cleaned_glu_md)
        self.assertIn('### 重点指标与关联分析', cleaned_glu_md)
        self.assertIn('### 2026-09-20 检验单备注', cleaned_glu_md)
        self.assertIn('## 1. 进阶分层', cleaned_glu_md)
        self.assertIn('### 一、用药原则', cleaned_glu_md)
        self.assertIn('### 二、复查原则', cleaned_glu_md)
        self.assertIn('### 3. 代码块里的标题不得被修改', cleaned_glu_md)
        self.assertIn('2. 代码块里的列表不得被修改', cleaned_glu_md)

    # 5G.2: Verify default gemini-3.5-flash-lite, manual switch-back to gemini-3.5-flash,
    # exact outbound model name, zero pointless retries on HTTP 429, and error-handling compatibility.
    def test_05_5g2_model_config_manual_override_and_429_zero_retry(self):
        import io
        import os
        import tempfile
        from pathlib import Path
        import httpx
        from fastapi import HTTPException
        from PIL import Image
        from backend import main as health
        from backend import report_pipeline as pipeline
        from backend.report_vision_ocr import VisionOCRError, recognize_report_with_vision

        # 1. Verify default local config & manual override back to gemini-3.5-flash
        base_env = {
            'ASSISTANT_API_KEY': 'synthetic-key',
            'ASSISTANT_API_BASE': 'https://generativelanguage.googleapis.com/v1beta/openai',
            'ASSISTANT_MODEL': 'gemini-3.5-flash-lite',
            'REPORT_OCR_GEMINI_API_KEY': 'synthetic-key',
            'REPORT_OCR_GEMINI_MODEL': 'gemini-3.5-flash-lite',
            'OCR_WORKER': '1',
        }
        self.config.stop()
        try:
            with patch.dict(os.environ, base_env, clear=False):
                _, model, _ = health.model_configuration()
                _, ocr_model = health.gemini_ocr_credentials()
                self.assertEqual(model, 'gemini-3.5-flash-lite')
                self.assertEqual(ocr_model, 'gemini-3.5-flash-lite')
                payload = health.model_request(model, base_env['ASSISTANT_API_BASE'], 'sys', [], 'ping')
                self.assertEqual(payload['model'], 'gemini-3.5-flash-lite')

            # Manual switch-back to gemini-3.5-flash via env override works with zero code changes
            with patch.dict(os.environ, {
                **base_env,
                'ASSISTANT_MODEL': 'gemini-3.5-flash',
                'REPORT_OCR_GEMINI_MODEL': 'gemini-3.5-flash',
            }, clear=False):
                _, model_override, _ = health.model_configuration()
                _, ocr_override = health.gemini_ocr_credentials()
                self.assertEqual(model_override, 'gemini-3.5-flash')
                self.assertEqual(ocr_override, 'gemini-3.5-flash')
        finally:
            self.config.start()

        # 2. Verify HTTP 429 causes ZERO retries across chat model_reply, report_analysis model_reply, and Vision OCR
        def make_429_response(url):
            req = httpx.Request('POST', url)
            return httpx.Response(
                429,
                request=req,
                json={'error': {'code': 429, 'status': 'RESOURCE_EXHAUSTED', 'message': 'Quota exceeded'}},
            )

        sent_models = []

        def fake_post(client_self, url, headers=None, json=None, **kwargs):
            sent_models.append(json.get('model') if isinstance(json, dict) else None)
            return make_429_response(url)

        with patch.dict(os.environ, base_env, clear=False), \
             patch('backend.main.model_configuration', return_value=('synthetic-key', 'gemini-3.5-flash-lite', base_env['ASSISTANT_API_BASE'])), \
             patch.object(httpx.Client, 'post', autospec=True, side_effect=fake_post):
            # 2a. Chat mode: exactly 1 call, HTTPException 502 with friendly 429 message
            sent_models.clear()
            with self.assertRaises(HTTPException) as ctx_chat:
                health.model_reply('sys', [], '你好', report_analysis=False, cancellable=False)
            self.assertEqual(sent_models, ['gemini-3.5-flash-lite'])
            self.assertEqual(ctx_chat.exception.status_code, 502)
            self.assertIn('请求较多', str(ctx_chat.exception.detail))

            # 2b. Report analysis mode: exactly 1 call, ReportFailure('api_request', status=429)
            sent_models.clear()
            with patch.object(pipeline, 'event', wraps=pipeline.event) as event_spy:
                with self.assertRaises(pipeline.ReportFailure) as ctx_rep:
                    health.model_reply('sys', [], '请解读', report_analysis=True, cancellable=False)
            self.assertEqual(sent_models, ['gemini-3.5-flash-lite'])
            self.assertEqual(ctx_rep.exception.stage, 'api_request')
            self.assertEqual(ctx_rep.exception.status_code, 502)
            self.assertEqual(ctx_rep.exception.detail, pipeline.MESSAGES['api_request'])
            self.assertTrue(
                any(call.args[:1] == ('api_request',) and call.kwargs.get('status') == 429
                    for call in event_spy.call_args_list),
                f'Expected api_request event with status=429, got {event_spy.call_args_list}',
            )

            # 2c. Vision OCR mode: exactly 1 call, VisionOCRError with friendly 429 message
            sent_models.clear()
            with tempfile.TemporaryDirectory(prefix='jiahe-ocr429-') as td:
                img_file = Path(td) / 'tiny.jpg'
                Image.new('RGB', (40, 40), color=(255, 255, 255)).save(img_file, format='JPEG')
                with self.assertRaises(VisionOCRError) as ctx_ocr:
                    recognize_report_with_vision(
                        img_file, 'image/jpeg', 'synthetic-key', lambda: None, gemini_model='gemini-3.5-flash-lite',
                    )
            self.assertEqual(sent_models, ['gemini-3.5-flash-lite'])
            self.assertIn('请求过多', str(ctx_ocr.exception))

    # 5G.2 Plan B: Real hospital screenshot alias fixes, multi-tier TC unit extraction,
    # and same-batch multi-screenshot visual card + follow-up questions aggregation.
    def test_06_5g2_plan_b_alias_fixes_and_multi_screenshot_visual_aggregation(self):
        from types import SimpleNamespace
        from backend.indicator_catalog import candidate_fields
        from backend.medical_context import assemble_report_context, combine_report_contexts, current_report_evidence

        shot1 = """【云端表格识别】
第 1 页
△肌酐 | 87.90 | umol/L | 57--97
△白蛋白 | 41.50 | g/L | 40--55
△碱性磷酸酶 | 96.50 | U/L | 45--125
△丙氨酸氨基转移酶 | 77.10 | U/L | 9--50
#载脂蛋白E | 26.20 | mg/L | 26--68
△天冬氨酸氨基转移酶 | 35.52 | U/L | 15--40
△肌酸激酶 | 69.6 | U/L | 50--310
△直接胆红素 | 2.80 | umol/L | 0--4
"""
        shot2 = """【云端表格识别】
第 1 页
△葡萄糖 | 4.82 | mmol/L | 3.9--6.1
#脂蛋白(a) | 505.15 | mg/L | 0--300
#前白蛋白 | 260.20 | mg/L | 200--430
#总胆汁酸 | 6.50 | μmol/L | 0--13
△总胆红素 | 14.40 | μmol/L | 0--23
△甘油三酯 | 0.80 | mmol/L | <1.7
△总蛋白 | 67.61 | g/L | 65--85
△尿酸 | 297.70 | μmol/L | 208--428
"""
        shot3 = """【云端表格识别】
第 1 页
白/球比 | 1.59 |  | 1.2--2.4
#球蛋白 | 26.11 | g/L | 20--40
△总胆固醇 | 4.19 |  | 合适水平<5.2mmol/L;边缘升高5.2-6.2mmol/L;升高≥6.2mmol/L
AST/ALT比值 | 0.46 |  | 0.8--1.5
间接胆红素 | 11.60 | umol/L | 5--12
△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42
"""
        shot4 = """【云端表格识别】
第 1 页
AST/ALT比值 | 0.46 |  | 0.8--1.5
间接胆红素 | 11.60 | umol/L | 5--12
△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42
△低密度脂蛋白胆固醇 | 2.74 |  | 参照心血管危险分层*
估算肾小球滤过率(CKD-EPI) | 110 |  | 
"""
        c1 = candidate_fields(extract_indicators(shot1))
        c2 = candidate_fields(extract_indicators(shot2))
        c3 = candidate_fields(extract_indicators(shot3))
        c4 = candidate_fields(extract_indicators(shot4))

        # 1. AST mapped cleanly; Prealbumin & AST/ALT ratio NEVER pollute alb / alt
        by_source1 = {row['source']: row for row in c1}
        self.assertEqual(by_source1['△天冬氨酸氨基转移酶 | 35.52 | U/L | 15--40']['code'], 'ast')
        self.assertTrue(by_source1['△天冬氨酸氨基转移酶 | 35.52 | U/L | 15--40']['suggested'])

        by_source2 = {row['source']: row for row in c2}
        # Prealbumin maps to dedicated `prealb` (NEVER pollutes `alb`!)
        self.assertEqual(by_source2['#前白蛋白 | 260.20 | mg/L | 200--430']['code'], 'prealb')
        self.assertTrue(by_source2['#前白蛋白 | 260.20 | mg/L | 200--430']['suggested'])

        by_source3 = {row['source']: row for row in c3}
        self.assertEqual(by_source3['AST/ALT比值 | 0.46 |  | 0.8--1.5']['code'], '')
        self.assertFalse(by_source3['AST/ALT比值 | 0.46 |  | 0.8--1.5']['suggested'])
        self.assertEqual(by_source3['白/球比 | 1.59 |  | 1.2--2.4']['code'], 'ag')
        tc_row = by_source3['△总胆固醇 | 4.19 |  | 合适水平<5.2mmol/L;边缘升高5.2-6.2mmol/L;升高≥6.2mmol/L']
        self.assertEqual(tc_row['code'], 'tc')
        self.assertEqual(tc_row['unit'], 'mmol/L')
        self.assertEqual(tc_row['ref_high'], 5.2)
        self.assertTrue(tc_row['upper_open'])
        self.assertTrue(tc_row['suggested'])

        # Safety boundary: LDL without printed unit & risk-tier treatment goal MUST NOT guess unit
        by_source4 = {row['source']: row for row in c4}
        self.assertFalse(by_source4['△低密度脂蛋白胆固醇 | 2.74 |  | 参照心血管危险分层*']['suggested'])
        self.assertEqual(by_source4['△低密度脂蛋白胆固醇 | 2.74 |  | 参照心血管危险分层*']['unit'], '')
        risk_goal_check = candidate_fields(extract_indicators('【云端表格识别】\n低密度脂蛋白胆固醇 | 5.46 |  | 高危目标<2.6 mmol/L'))
        self.assertEqual(risk_goal_check[0]['unit'], '')
        self.assertFalse(risk_goal_check[0]['suggested'])

        # 2. Same-batch 4-screenshot aggregation produces unified visual card (deduped) + follow-up questions
        contexts = [
            assemble_report_context(current_report_evidence(idx, None, cands, []), [], [], [], [], [])
            for idx, cands in enumerate((c1, c2, c3, c4), start=101)
        ]
        combined = combine_report_contexts(contexts)
        prepared = SimpleNamespace(kind='report_interpretation', context=combined, subject_verified=True)
        visual = build_report_visual(prepared)
        self.assertIsNotNone(visual)
        self.assertEqual(visual['mode'], 'report')
        self.assertEqual(visual['source_report_count'], 4)
        self.assertEqual(visual['abnormal_count'], 3)
        self.assertEqual({item['code'] for item in visual['abnormal']}, {'alt', 'lpa_mg_l', 'hdl'})
        normal_codes = {it['code'] for grp in visual['groups'] for it in grp['items']}
        self.assertIn('ast', normal_codes)
        self.assertIn('tc', normal_codes)
        self.assertIn('ag', normal_codes)
        # Overlapping ibil (Screenshot 3 & 4) appears only once in group items, while preserving BOTH report_ids in source_readings
        ibil_items = [it for grp in visual['groups'] for it in grp['items'] if it['code'] == 'ibil']
        self.assertEqual(len(ibil_items), 1)
        self.assertEqual({sr['report_id'] for sr in ibil_items[0]['source_readings']}, {103, 104})
        hdl_card = next(item for item in visual['abnormal'] if item['code'] == 'hdl')
        self.assertEqual({sr['report_id'] for sr in hdl_card['source_readings']}, {103, 104})
        self.assertTrue(hdl_card['date_unconfirmed'])
        self.assertIsNone(hdl_card['history'])

        followups = build_followup_questions(prepared)
        self.assertIsNotNone(followups)
        self.assertIn('4 张截图', followups['subject_note'])

        # 3. Cross-date multi-report preserves BOTH dates and BOTH report_ids without flattening away any date
        cross_date_ctx = combine_report_contexts([
            assemble_report_context(current_report_evidence(201, '2025-01-09', c1, []), [], [], [], [], []),
            assemble_report_context(current_report_evidence(202, '2025-12-08', c2, []), [], [], [], [], []),
        ])
        cross_prepared = SimpleNamespace(kind='report_interpretation', context=cross_date_ctx, subject_verified=True)
        cross_visual = build_report_visual(cross_prepared)
        self.assertIsNotNone(cross_visual)
        self.assertEqual(cross_visual['dates'], ['2025-01-09', '2025-12-08'])
        self.assertIsNone(cross_visual['date'])

    # Plan B Final Acceptance #1: Batch subject confirmation identity safety, mixed-member isolation, and individual exclusion
    def test_07_plan_b_batch_subject_identity_isolation_and_exclusion(self):
        from sqlalchemy import select
        from backend.main import Observation, ReportArchive, ReportSubjectCheck, Session, engine

        r1 = self.sample.report(self.member_a, 'pb-shot1', date=None,
                                text='【云端表格识别】\n△丙氨酸氨基转移酶 | 77.10 | U/L | 9--50\n△天冬氨酸氨基转移酶 | 35.52 | U/L | 15--40',
                                subject_confirmed=False)
        r2 = self.sample.report(self.member_a, 'pb-shot2', date=None,
                                text='【云端表格识别】\n#脂蛋白(a) | 505.15 | mg/L | 0--300\n△葡萄糖 | 4.82 | mmol/L | 3.9--6.1',
                                subject_confirmed=False)
        r3 = self.sample.report(self.member_a, 'pb-shot3', date=None,
                                text='【云端表格识别】\n△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42\n△总胆固醇 | 4.19 |  | 合适水平<5.2mmol/L;边缘升高5.2-6.2mmol/L;升高≥6.2mmol/L',
                                subject_confirmed=False)
        # Mixed case A: another family member's report (member_b)
        r_other_member = self.sample.report(self.member_b, 'pb-other-member', date='2026-10-10',
                                            text='【云端表格识别】\n谷丙转氨酶 | 120 | IU/L | 9-50',
                                            subject_confirmed=True)
        # Mixed case B: uploaded under member_a, but header name/age conflicts with member_a (another person's paper!)
        r_conflict = self.sample.report(self.member_a, 'pb-conflict-subject', date=None,
                                        text='【云端表格识别】\n姓名：完全陌生人\n年龄：22岁\n△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42',
                                        subject_confirmed=False)

        conv_id = self.client.post(self.root_a + '/assistant/conversations', json={'title': '批量受检者安全'}).json()['id']

        # 1. Uploading 4 unverified reports together MUST NOT auto-confirm subject or send to cloud LLM
        with patch('backend.main.model_reply') as spy_model:
            resp_unverified = self.client.post(self.root_a + '/assistant/messages', json={
                'conversation_id': conv_id,
                'model_destination': DESTINATION,
                'content': '请综合解读这4张检验报告截图。',
                'report_ids': [r1, r2, r3, r_conflict],
            })
        self.assertEqual(resp_unverified.status_code, 200, resp_unverified.text)
        self.assertEqual(resp_unverified.json()['messages'][1]['mode'], 'archive')
        spy_model.assert_not_called()

        # 2. Cross-member mix MUST be blocked at API level (member_a cannot include member_b's report)
        resp_cross = self.client.post(self.root_a + '/assistant/messages', json={
            'conversation_id': conv_id,
            'model_destination': DESTINATION,
            'content': '请合并解读。',
            'report_ids': [r1, r_other_member],
        })
        self.assertIn(resp_cross.status_code, (403, 404))

        # 3. Conflicting-subject report MUST be rejected (HTTP 409) when attempting subject confirmation
        rev_conflict = self.client.get(f'{self.root_a}/reports/{r_conflict}/review').json()['revision']
        resp_conf_reject = self.client.put(
            f'{self.root_a}/reports/{r_conflict}/subject',
            json={'revision': rev_conflict, 'state': 'confirmed'},
        )
        self.assertEqual(resp_conf_reject.status_code, 409, resp_conf_reject.text)

        # 4. User excludes r_conflict and explicitly confirms ONLY r1, r2, r3 -> traceable ReportSubjectCheck
        for rid in (r1, r2, r3):
            rev = self.client.get(f'{self.root_a}/reports/{rid}/review').json()['revision']
            ok = self.client.put(f'{self.root_a}/reports/{rid}/subject', json={'revision': rev, 'state': 'confirmed'})
            self.assertEqual(ok.status_code, 200, ok.text)
            self.assertEqual(ok.json()['subject_status'], 'confirmed')

        with Session(engine) as db:
            checks = {row.report_id: row for row in db.scalars(
                select(ReportSubjectCheck).where(ReportSubjectCheck.report_id.in_([r1, r2, r3, r_conflict]))
            )}
            self.assertEqual(set(checks.keys()), {r1, r2, r3})
            for rid in (r1, r2, r3):
                self.assertEqual(checks[rid].state, 'confirmed')
                self.assertTrue(bool(checks[rid].profile_digest))
            # Unconfirmed / excluded report MUST NOT write any Observation into personal health archive
            obs_excluded = db.scalars(select(Observation).where(Observation.report_id == r_conflict)).all()
            self.assertEqual(obs_excluded, [])

        # 5. Combined analysis runs cleanly on ONLY [r1, r2, r3] (excluding r_conflict)
        mocked_reply = (
            f'谷丙转氨酶 77.1 IU/L 高于参考范围 [REPORT-{r1:03d}]。'
            f'脂蛋白(a) 505.15 mg/L 高于参考范围 [REPORT-{r2:03d}]。'
            f'高密度脂蛋白胆固醇 1.12 mmol/L 低于参考范围 [REPORT-{r3:03d}]。'
        )
        with patch('backend.main.model_reply', return_value=mocked_reply), \
             patch('backend.main.review_report_blocks', return_value=Review(issues=[])):
            resp_ok = self.client.post(self.root_a + '/assistant/messages', json={
                'conversation_id': conv_id,
                'model_destination': DESTINATION,
                'content': '请综合解读已确认的这3张截图。',
                'report_ids': [r1, r2, r3],
            })
        self.assertEqual(resp_ok.status_code, 200, resp_ok.text)
        msg = resp_ok.json()['messages'][1]
        self.assertEqual(msg['mode'], 'model')
        src_ids = {s['report_id'] for s in (msg.get('report_sources') or [])}
        self.assertEqual(src_ids, {r1, r2, r3})
        self.assertNotIn(r_conflict, src_ids)

    # Plan B Final Acceptance #2: Aggregated card raw data integrity (ALT, LDL-C, HDL-C, Lp(a))
    def test_08_plan_b_aggregated_card_raw_integrity_alt_ldlc_hdlc_lpa(self):
        from types import SimpleNamespace
        from backend.indicator_catalog import candidate_fields
        from backend.medical_context import assemble_report_context, combine_report_contexts, current_report_evidence

        # Report 301 (2025-12-08): ALT 77.1, LDL-C 3.50 mmol/L, Lp(a) 505.15 mg/L
        c301 = candidate_fields(extract_indicators(
            '【云端表格识别】\n谷丙转氨酶 | 77.10 | U/L | 9--50\n低密度脂蛋白胆固醇 | 3.50 | mmol/L | 0--3.12\n脂蛋白(a) | 505.15 | mg/L | 0--300'
        ))
        # Report 302 (2026-04-24): ALT 58.0 (different date!), LDL-C 2.74 mmol/L (different date!), Lp(a) 128.0 nmol/L (DIFFERENT UNIT!)
        c302 = candidate_fields(extract_indicators(
            '【云端表格识别】\n谷丙转氨酶 | 58.00 | U/L | 9--50\n低密度脂蛋白胆固醇 | 2.74 | mmol/L | 0--3.12\n脂蛋白(a) | 128.0 | nmol/L | 0--75'
        ))
        # Report 303 & 304 (UNDATED overlapping screenshots): HDL-C 1.12 mmol/L in both; Lp(a) 46.0 mg/dL (THIRD UNIT!)
        c303 = candidate_fields(extract_indicators(
            '【云端表格识别】\n高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42\n脂蛋白(a) | 46.0 | mg/dL | 0--30'
        ))
        c304 = candidate_fields(extract_indicators(
            '【云端表格识别】\n高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42'
        ))

        ev301 = current_report_evidence(301, '2025-12-08', c301, [])
        ev302 = current_report_evidence(302, '2026-04-24', c302, [])
        ev303 = current_report_evidence(303, None, c303, [])
        ev304 = current_report_evidence(304, None, c304, [])

        raw_counts_before = [len(e['usable_ocr_candidates']) for e in (ev301, ev302, ev303, ev304)]

        ctx = combine_report_contexts([
            assemble_report_context(ev301, [], [], [], [], []),
            assemble_report_context(ev302, [], [], [], [], []),
            assemble_report_context(ev303, [], [], [], [], []),
            assemble_report_context(ev304, [], [], [], [], []),
        ])
        prepared = SimpleNamespace(kind='report_interpretation', context=ctx, subject_verified=True)
        visual = build_report_visual(prepared)
        self.assertIsNotNone(visual)

        abn = visual['abnormal']
        # 1. ALT: merged into 1 card, BOTH dates (2025-12-08 & 2026-04-24) and BOTH report_ids (301 & 302) retained!
        alt_cards = [c for c in abn if c['code'] == 'alt']
        self.assertEqual(len(alt_cards), 1)
        self.assertTrue(alt_cards[0]['multi_date'])
        self.assertEqual(
            {(sr['report_id'], sr['date'], sr['value']) for sr in alt_cards[0]['source_readings']},
            {(301, '2025-12-08', '77.1'), (302, '2026-04-24', '58')},
        )

        # 2. LDL-C: merged into 1 card (abnormal on 2025-12-08, normal on 2026-04-24 -> kept in abnormal so abnormal is never hidden),
        #    BOTH dates & report_ids retained!
        ldl_cards = [c for c in abn if c['code'] == 'ldl']
        self.assertEqual(len(ldl_cards), 1)
        self.assertTrue(ldl_cards[0]['multi_date'])
        self.assertEqual(
            {(sr['report_id'], sr['date'], sr['value']) for sr in ldl_cards[0]['source_readings']},
            {(301, '2025-12-08', '3.50'), (302, '2026-04-24', '2.74')},
        )

        # 3. HDL-C: merged into 1 card, BOTH report_ids (303 & 304) traceable, undated -> NO trend inferred!
        hdl_cards = [c for c in abn if c['code'] == 'hdl']
        self.assertEqual(len(hdl_cards), 1)
        self.assertEqual({sr['report_id'] for sr in hdl_cards[0]['source_readings']}, {303, 304})
        self.assertTrue(hdl_cards[0]['date_unconfirmed'])
        self.assertIsNone(hdl_cards[0]['history'])
        self.assertEqual(visual['history_changes'], [])

        # 4. Lp(a): 3 DIFFERENT units (mg/L, nmol/L, mg/dL) MUST NOT be merged -> 3 separate cards!
        lpa_cards = [c for c in abn if c['code'].startswith('lpa')]
        self.assertEqual(len(lpa_cards), 3)
        self.assertEqual(
            {(c['unit'], c['source_readings'][0]['report_id']) for c in lpa_cards},
            {('mg/L', 301), ('nmol/L', 302), ('mg/dL', 303)},
        )

        # 5. Same-code DIFFERENT-unit rows (defensive check: synthetic same code with different unit strings) MUST NOT merge!
        diff_unit_ctx = {
            '所选报告': [
                {'报告编号': 401, '报告日期': '2026-01-01', '本报告已确认指标': [], 'OCR指标候选': [
                    {'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'value': 3.50, 'unit': 'mmol/L', 'finding': '高于报告参考范围', 'reference_low': 0, 'reference_high': 3.12}
                ]},
                {'报告编号': 402, '报告日期': '2026-01-01', '本报告已确认指标': [], 'OCR指标候选': [
                    {'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'value': 135.0, 'unit': 'mg/dL', 'finding': '高于报告参考范围', 'reference_low': 0, 'reference_high': 120.0}
                ]},
            ]
        }
        diff_visual = build_report_visual(SimpleNamespace(kind='report_interpretation', context=diff_unit_ctx, subject_verified=True))
        self.assertEqual(len([c for c in diff_visual['abnormal'] if c['code'] == 'ldl']), 2)

        # 6. Original evidence records MUST NOT be deleted or mutated by aggregation
        raw_counts_after = [len(e['usable_ocr_candidates']) for e in (ev301, ev302, ev303, ev304)]
        self.assertEqual(raw_counts_after, raw_counts_before)

    # Plan B Final Acceptance #3: Multi-report context purity (zero old REPORT-001 AI reply leak into new 4-report batch)
    def test_09_plan_b_multi_report_context_purity_no_report_001_leak(self):
        r_old = self.sample.report(self.member_a, 'pb-old-001', date='2025-12-08',
                                   text='【云端表格识别】\n低密度脂蛋白胆固醇 | 5.46 | mmol/L | 0--3.12',
                                   subject_confirmed=True)
        r_new1 = self.sample.report(self.member_a, 'pb-new-10', date=None,
                                    text='【云端表格识别】\n△丙氨酸氨基转移酶 | 77.10 | U/L | 9--50',
                                    subject_confirmed=True)
        r_new2 = self.sample.report(self.member_a, 'pb-new-8', date=None,
                                    text='【云端表格识别】\n#脂蛋白(a) | 505.15 | mg/L | 0--300',
                                    subject_confirmed=True)
        r_new3 = self.sample.report(self.member_a, 'pb-new-7', date=None,
                                    text='【云端表格识别】\n△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42',
                                    subject_confirmed=True)
        r_new4 = self.sample.report(self.member_a, 'pb-new-9', date=None,
                                    text='【云端表格识别】\n△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42\n间接胆红素 | 11.60 | umol/L | 5--12',
                                    subject_confirmed=True)

        conv_id = self.client.post(self.root_a + '/assistant/conversations', json={'title': '多报告上下文纯净性'}).json()['id']

        # Turn 1: Old report (REPORT-001 equivalent) analyzed in the SAME conversation
        old_tag = f'[REPORT-{r_old:03d}]'
        old_reply_marker = f'旧报告历史高胆固醇5.46专属结论 {old_tag}。'
        with patch('backend.main.model_reply', return_value=old_reply_marker), \
             patch('backend.main.review_report_blocks', return_value=Review(issues=[])):
            t1 = self.client.post(self.root_a + '/assistant/messages', json={
                'conversation_id': conv_id,
                'model_destination': DESTINATION,
                'content': '请解读2025年旧血脂报告。',
                'report_ids': [r_old],
            })
        self.assertEqual(t1.status_code, 200, t1.text)
        self.assertEqual(t1.json()['messages'][1]['mode'], 'model')

        # Turn 2: Now user selects ONLY the 4 new reports (include_report_history=False) in the SAME conversation
        captured = {}

        def capture_model(system, history, user_content, *args, evidence=None, **kwargs):
            captured['history'] = list(history)
            captured['evidence'] = evidence
            return (
                f'谷丙转氨酶 77.1 IU/L 高于参考范围 [REPORT-{r_new1:03d}]。'
                f'脂蛋白(a) 505.15 mg/L 高于参考范围 [REPORT-{r_new2:03d}]。'
                f'高密度脂蛋白胆固醇 1.12 mmol/L 低于参考范围 [REPORT-{r_new3:03d}]。'
                f'间接胆红素 11.6 μmol/L 在参考范围内 [REPORT-{r_new4:03d}]。'
            )

        with patch('backend.main.model_reply', side_effect=capture_model), \
             patch('backend.main.review_report_blocks', return_value=Review(issues=[])):
            t2 = self.client.post(self.root_a + '/assistant/messages', json={
                'conversation_id': conv_id,
                'model_destination': DESTINATION,
                'content': '请综合解读这4张检验报告截图的主要结果、异常指标和下一步建议。',
                'report_ids': [r_new1, r_new2, r_new3, r_new4],
                'include_report_history': False,
                'include_health_context': False,
            })
        self.assertEqual(t2.status_code, 200, t2.text)
        msg2 = t2.json()['messages'][1]
        self.assertEqual(msg2['mode'], 'model')

        # 1. Old REPORT-001 AI reply MUST NOT leak into model history!
        history_blob = str(captured.get('history', []))
        self.assertNotIn('旧报告历史高胆固醇5.46专属结论', history_blob)
        self.assertNotIn(old_tag, history_blob)
        self.assertNotIn('5.46', history_blob)

        # 2. Model evidence & report_sources MUST contain ONLY the 4 selected reports (NEVER r_old!)
        ev = captured.get('evidence') or {}
        selected_ev_ids = {r['报告编号'] for r in ev.get('所选报告', [])}
        self.assertEqual(selected_ev_ids, {r_new1, r_new2, r_new3, r_new4})
        self.assertEqual(ev.get('同一成员的相关历史指标', []), [])
        self.assertNotIn(r_old, selected_ev_ids)

        saved_src_ids = {s['report_id'] for s in (msg2.get('report_sources') or [])}
        self.assertEqual(saved_src_ids, {r_new1, r_new2, r_new3, r_new4})
        self.assertNotIn(r_old, saved_src_ids)

    # Multi-system smart follow-up card upgrade regression tests
    def test_10_multisystem_smart_followup_cards(self):
        from types import SimpleNamespace
        from backend import supplement_parser
        from backend.indicator_catalog import candidate_fields
        from backend.medical_context import assemble_report_context, combine_report_contexts, current_report_evidence

        def make_prepared(ocr_blocks, *, subject_verified=True):
            ctxs = []
            for idx, txt in enumerate(ocr_blocks, start=501):
                cands = candidate_fields(extract_indicators(txt))
                ev = current_report_evidence(idx, None, cands, [])
                ctxs.append(assemble_report_context(ev, [], [], [], [], []))
            combined = combine_report_contexts(ctxs)
            return SimpleNamespace(kind='report_interpretation', context=combined, subject_verified=subject_verified)

        # 1. Lipid + Liver (exact 4-screenshot pattern: ALT 77.1 ↑, Lp(a) 505.15 ↑, HDL-C 1.12 ↓)
        prep_ll = make_prepared([
            '【云端表格识别】\n△丙氨酸氨基转移酶 | 77.10 | U/L | 9--50',
            '【云端表格识别】\n#脂蛋白(a) | 505.15 | mg/L | 0--300',
            '【云端表格识别】\n△高密度脂蛋白胆固醇 | 1.12 | mmol/L | 1.16--1.42',
        ])
        fq_ll = build_followup_questions(prep_ll)
        self.assertIsNotNone(fq_ll)
        self.assertTrue(fq_ll['is_multi_system'])
        self.assertEqual(fq_ll['detected_systems'], ['血脂', '肝功能'])
        qids_ll = [q['id'] for q in fq_ll['questions']]
        self.assertEqual(qids_ll, ['lipid_med', 'cv_risk', 'liver_factor', 'current_symptoms', 'prior_peak_lipid'])
        self.assertEqual([q['label'][:2] for q in fq_ll['questions']], ['1.', '2.', '3.', '4.', '5.'])
        symp_q = next(q for q in fq_ll['questions'] if q['id'] == 'current_symptoms')
        self.assertEqual(symp_q['system_tag'], '联动排查')
        self.assertIn('尿色加深', symp_q['label'])
        # Cross-system submission stays 100% compatible with supplement_parser
        parsed = supplement_parser.parse_single_supplement(
            question='关于本份报告受检者的补充情况：受检者目前有在服用他汀等降脂药吗：正在规律服用；受检者近期有以下哪些常见影响肝酶的因素：近期饮酒、既往检查提示过脂肪肝；受检者目前是否存在胸闷/胸痛、肌肉酸痛，或乏力/右上腹不适/尿色加深等不适：没有。',
            raw_supplement={
                'radio': {'lipid_med': '正在规律服用', 'current_symptoms': '没有'},
                'checkbox': {'cv_risk': ['高血压'], 'liver_factor': ['近期饮酒', '既往检查提示过脂肪肝']},
                'text': {'prior_peak_lipid': '没有'},
            },
        )
        self.assertIs(parsed['statin_use'], True)
        self.assertEqual(parsed['other_cv_risk_factors']['hypertension'], 'positive')
        self.assertEqual(parsed['current_symptoms']['state'], 'negative')
        self.assertEqual(parsed['prior_peak_lipid']['state'], 'explicit_none')

        # 2. Glucose + Lipid (TG only -> glucose prioritized first, lipid merged second)
        prep_gl = make_prepared([SIMULATED_GLUCOSE_METABOLIC_REPORT_OCR])
        fq_gl = build_followup_questions(prep_gl)
        self.assertTrue(fq_gl['is_multi_system'])
        self.assertEqual(fq_gl['detected_systems'], ['血糖', '血脂'])
        qids_gl = [q['id'] for q in fq_gl['questions']]
        self.assertEqual(qids_gl[0], 'fasting')
        self.assertIn('lipid_med', qids_gl)
        self.assertLessEqual(len(qids_gl), 5)

        # 3. 3-system co-abnormality (Lipid + Liver + Kidney) capped at 5 with zero duplicates
        prep_3sys = make_prepared([
            '【云端表格识别】\n#脂蛋白(a) | 505.15 | mg/L | 0--300\n△丙氨酸氨基转移酶 | 77.10 | U/L | 9--50\n△尿酸 | 520 | μmol/L | 208--428',
        ])
        fq_3sys = build_followup_questions(prep_3sys)
        self.assertTrue(fq_3sys['is_multi_system'])
        self.assertEqual(fq_3sys['detected_systems'], ['血脂', '肝功能', '肾功能'])
        qids_3sys = [q['id'] for q in fq_3sys['questions']]
        self.assertEqual(len(qids_3sys), 5)
        self.assertEqual(len(set(qids_3sys)), 5)
        self.assertTrue({'lipid_med', 'cv_risk', 'liver_factor', 'kidney_bg', 'current_symptoms'} <= set(qids_3sys))

        # 4. Liver + CBC (non-lipid multi-system)
        prep_lc = make_prepared([
            '【云端表格识别】\n谷丙转氨酶 | 88 | IU/L | 9--50\n白细胞计数 | 12.5 | 10^9/L | 3.5--9.5',
        ])
        fq_lc = build_followup_questions(prep_lc)
        self.assertTrue(fq_lc['is_multi_system'])
        self.assertEqual(fq_lc['detected_systems'], ['肝功能', '血常规'])
        qids_lc = [q['id'] for q in fq_lc['questions']]
        self.assertTrue({'liver_factor', 'liver_symptom', 'cbc_symptom'} <= set(qids_lc))
        self.assertLessEqual(len(qids_lc), 5)

        # 5. Newly supported single systems: Thyroid & Blood Pressure
        fq_thy = build_followup_questions(make_prepared(['【云端表格识别】\n促甲状腺激素 | 8.2 | mIU/L | 0.27--4.2']))
        self.assertIsNotNone(fq_thy)
        self.assertFalse(fq_thy['is_multi_system'])
        self.assertEqual(fq_thy['detected_systems'], ['甲状腺'])
        self.assertIn('thyroid_symptom', [q['id'] for q in fq_thy['questions']])

        fq_bp = build_followup_questions(make_prepared(['【云端表格识别】\n收缩压 | 152 | mmHg | 90--139']))
        self.assertIsNotNone(fq_bp)
        self.assertFalse(fq_bp['is_multi_system'])
        self.assertEqual(fq_bp['detected_systems'], ['血压'])
        self.assertIn('bp_measure', [q['id'] for q in fq_bp['questions']])

        # 6. All-normal report still returns None
        fq_norm = build_followup_questions(make_prepared(['【云端表格识别】\n△葡萄糖 | 4.82 | mmol/L | 3.9--6.1']))
        self.assertIsNone(fq_norm)

    # Biochemistry catalog expansion (Total CK vs CK-MB isolation, Urea, K/Na/Cl, LDH, Prealbumin) + duplicate heading hash cleanup
    def test_11_biochemistry_catalog_total_ck_electrolytes_urea_and_heading_cleanup(self):
        from backend.indicator_catalog import candidate_fields

        panel = """【云端表格识别】
第 1 页
△肌酸激酶 | 69.6 | U/L | 50--310
肌酸激酶同工酶MB | 2.1 | ng/mL | 0--5.0
△乳酸脱氢酶 | 150.00 | U/L | 120--250
△钾 | 4.04 | mmol/L | 3.5--5.3
△钠 | 140.90 | mmol/L | 137--147
△氯 | 104.80 | mmol/L | 99--110
△尿素 | 4.15 | mmol/L | 3.1--8.0
#前白蛋白 | 260.20 | mg/L | 200--430
△白蛋白 | 41.50 | g/L | 40--55
磷酸肌酸激酶 | 201 | IU/L | 50--310
"""
        cands = candidate_fields(extract_indicators(panel))
        by_src = {row['source']: row for row in cands}

        # Strict Total CK vs CK-MB separation!
        self.assertEqual(by_src['△肌酸激酶 | 69.6 | U/L | 50--310']['code'], 'ck')
        self.assertTrue(by_src['△肌酸激酶 | 69.6 | U/L | 50--310']['suggested'])
        self.assertEqual(by_src['磷酸肌酸激酶 | 201 | IU/L | 50--310']['code'], 'ck')
        self.assertTrue(by_src['磷酸肌酸激酶 | 201 | IU/L | 50--310']['suggested'])
        self.assertEqual(by_src['肌酸激酶同工酶MB | 2.1 | ng/mL | 0--5.0']['code'], 'ckmb')
        self.assertTrue(by_src['肌酸激酶同工酶MB | 2.1 | ng/mL | 0--5.0']['suggested'])

        # Electrolytes, Urea, LDH, and Prealbumin vs Albumin separation
        self.assertEqual(by_src['△乳酸脱氢酶 | 150.00 | U/L | 120--250']['code'], 'ldh')
        self.assertEqual(by_src['△钾 | 4.04 | mmol/L | 3.5--5.3']['code'], 'k')
        self.assertEqual(by_src['△钠 | 140.90 | mmol/L | 137--147']['code'], 'na')
        self.assertEqual(by_src['△氯 | 104.80 | mmol/L | 99--110']['code'], 'cl')
        self.assertEqual(by_src['△尿素 | 4.15 | mmol/L | 3.1--8.0']['code'], 'urea')
        self.assertEqual(by_src['#前白蛋白 | 260.20 | mg/L | 200--430']['code'], 'prealb')
        self.assertEqual(by_src['△白蛋白 | 41.50 | g/L | 40--55']['code'], 'alb')
        self.assertTrue(all(row['suggested'] for row in cands))

        # Duplicate ATX heading hashes stripped cleanly
        cleaned = prune_empty_markdown_structure('### ### 重点指标与关联分析\n\n谷丙转氨酶 77.1 IU/L。\n\n### ## 下一步建议\n\n1. 复查肝功。')
        self.assertIn('### 重点指标与关联分析', cleaned)
        self.assertNotIn('### ###', cleaned)
        self.assertIn('### 下一步建议', cleaned)
        self.assertNotIn('### ##', cleaned)


if __name__ == '__main__':
    unittest.main()
