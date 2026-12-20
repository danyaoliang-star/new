"""P0/P1 regression tests for multi-turn report context inheritance & personalized analysis.

Covers all 6 mandatory regression scenarios:
1. Turn 1 initial 2025-12-08 lipid report analysis (LDL-C 3.50, Lp(a) 46, ApoB 101, non-HDL-C 4.09, ALT 39, AST 27, CK-MB 3.2, doctor note)
2. Turn 2 follow-up card submission (statin + early CVD family history + note) — BOTH with explicit report_ids AND with empty report_ids=[]
3. Turn 2 free-text family history + statin supplement with empty report_ids=[] (must NOT be hijacked by family_statement stub)
4. Turn 3 multi-turn follow-up on LDL-C target ("LDL-C 3.50 算达标吗？") — inherits Turn 1 report + Turn 2 statin & family history
5. Turn 4 multi-turn follow-up on statin safety ("吃他汀安全吗？肝功能和CK-MB正常吗？") — inherits ALT 39/AST 27/CK-MB 3.2 + KB-014 + CK-MB != total CK guard
6. Historical (2025-12-08) vs current (2026-04-24) report comparison + strict cross-subject/unverified isolation + preview/send digest alignment
"""

import json
import pathlib
import unittest
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend import knowledge as kb, knowledge_import, main as health
from backend.assistant_evidence import prune_empty_markdown_structure, strip_internal_audit_leakage
from backend.medical_context import validate_report_answer
from backend.report_pipeline import Finding, Review, format_partial_verification_note
from backend.verify_readability_redesign import FOLLOWUP_2026_04_24_OCR
from backend.verify_stage4d_report_quality import SAMPLE_2025_12_08_OCR

APP_DIR = pathlib.Path(__file__).resolve().parents[1]

DESTINATION = 'https://model.test/v1'
CONFIGURATION = ('synthetic-key', 'synthetic-model', DESTINATION)

DOCTOR_NOTE_SAMPLE = SAMPLE_2025_12_08_OCR + '\n年龄：45岁\n临床诊断/备注：高脂血症，建议结合心血管风险评估。'

EXACT_FAILED_FOLLOWUP_PROMPT = (
    '关于本份报告受检者的补充情况：'
    '受检者目前有在服用他汀等降脂药吗：正在规律服用；'
    '受检者是否合并以下心血管风险因素：直系亲属早发心梗或脑卒中史；'
    '补充说明：没有。'
    '请结合这份体检报告，进一步帮我分析受检者的风险与下一步建议。'
)


def _tag(report_id: int) -> str:
    return f'[REPORT-{report_id:03d}]'


def _turn1_valid_reply(report_id: int) -> str:
    t = _tag(report_id)
    return (
        f'这次 2025-12-08 的报告最值得关注的是两项血脂指标：LDL-C（3.50 mmol/L）和 Lp(a)（46 mg/dL），均高于报告参考范围 {t}。'
        f'血糖、肝功能（ALT 39 IU/L、AST 27 IU/L）和心肌标志物（CK-MB 3.2 ng/mL）整体在参考范围内 {t}。\n\n'
        '当前报告尚未完成受检者身份核对，因此暂未关联已有健康档案、历史报告及长期健康记忆。\n\n'
        '### 重点指标与关联分析\n\n'
        f'1. **LDL-C（低密度脂蛋白胆固醇）**：3.50 mmol/L，高于报告参考范围 0–3.12 mmol/L {t}。'
        f'报告附带临床分层目标参考：极高危 < 1.8 mmol/L、高危 < 2.6 mmol/L、低中危 < 3.4 mmol/L {t}。\n'
        f'2. **Lp(a)（脂蛋白a）**：46 mg/dL，高于报告参考范围 1–30 mg/dL {t}。\n'
        f'3. **指标关联**：载脂蛋白B（ApoB）为 101 mg/dL（参考范围 60–119 mg/dL），虽在参考范围内但不能抵消 LDL-C 升高 {t}；'
        f'非HDL-C 计算值为 4.09 mmol/L，原报告未提供参考范围 {t}。\n\n'
        '### 下一步建议\n\n'
        f'1. 携带这份 2025-12-08 报告前往心内科或全科就诊，由医生结合整体心血管危险因素制定个体化管理目标 {t}。\n'
        '2. 核对受检者身份后可与历史报告对照变化。\n'
        '3. 保持低饱和脂肪饮食与规律有氧运动。'
    )


def _turn2_personalized_reply(report_id: int) -> str:
    t = _tag(report_id)
    return (
        f'结合这份 2025-12-08 报告与受检者新增的「正在规律服用他汀」及「直系亲属早发心梗或脑卒中史」信息，'
        f'本次最需要关注的仍然是 **LDL-C 3.50 mmol/L**（高于报告参考上限 3.12 mmol/L）与 **Lp(a) 46 mg/dL**（高于报告参考范围 1–30 mg/dL）{t}，'
        '同时必须先明确抽血当时的用药时间线与家族史细节，再由医生评估是否已达到个体化目标。\n\n'
        '### 结合新增信息的指标重新评估\n\n'
        f'- **LDL-C（3.50 mmol/L）与非HDL-C（4.09 mmol/L）**：即便在常规实验室参考范围下已偏高 {t}，'
        '如果受检者在 2025-12-08 抽血前已经规律服药，这一数值提示需要由医生核查当前降脂幅度是否充分；'
        '但不能仅凭单次历史数值判定他汀无效，也不应自行调整剂量或停药。\n'
        f'- **ApoB（101 mg/dL）与 Lp(a)（46 mg/dL）**：ApoB 位于参考范围 60–119 mg/dL 内不能抵消 LDL-C 3.50 mmol/L 的异常 {t}；'
        f'Lp(a) 46 mg/dL 高于本实验室 1–30 mg/dL 上限，但并非等同于所有指南定义的高风险阈值，且他汀通常不能明显降低 Lp(a) {t}。\n'
        f'- **时间差提醒**：2025-12-08 报告距今已超过一年，历史 ALT 39 IU/L、AST 27 IU/L 与血脂数值不能代表当前状态 {t}。\n\n'
        '### 新增用药与家族史的关键未知信息\n\n'
        '1. **他汀用药细节**：具体药物名称、每日剂量、开始服用时间（2025-12-08 抽血时是否已服药）、是否规律服药、治疗前基线 LDL-C 及近期最新复查结果。\n'
        '2. **早发心脑血管家族史细节**：具体亲属关系、发病年龄、是心肌梗死还是脑卒中，以及脑卒中的具体类型和病因（并非所有脑卒中都等同于动脉粥样硬化事件）；'
        '未经核实的家族史不能直接将受检者判定为高危或极高危。\n\n'
        '### 下一步建议\n\n'
        f'1. 携 2025-12-08 报告及目前所用他汀的药盒或处方清单到心内科或全科就诊，复查最新空腹血脂、肝功能（ALT/AST）与总肌酸激酶（如需评估肌肉症状），不要自行停药、换药或加量 {t}。\n'
        '2. 整理亲属发病的具体年龄与疾病类型（如缺血性脑卒中还是出血性脑卒中），供医生进行规范的整体心血管风险分层。\n'
        '3. 坚持低饱和脂肪饮食、规律运动并监测血压和血糖。'
    )


def _turn3_target_reply(report_id: int) -> str:
    t = _tag(report_id)
    return (
        f'仅凭 2025-12-08 报告中的 **LDL-C 3.50 mmol/L**，目前**不能直接判定为达标**，也不能由系统直接指定受检者的个人目标值 {t}。\n\n'
        f'一方面，3.50 mmol/L 已高于本报告实验室参考上限 3.12 mmol/L，也高于报告附带的低中危参考线（< 3.4 mmol/L）、高危（< 2.6 mmol/L）及极高危（< 1.8 mmol/L）{t}；'
        '另一方面，您上一轮补充了受检者正在规律服用他汀且存在直系亲属早发心梗或脑卒中史，这些因素会影响医生对整体风险分层与个体化 LDL-C 目标的判断。\n\n'
        '在明确 2025-12-08 抽血时是否已服用他汀、具体药名与剂量、治疗前基线 LDL-C 以及直系亲属具体发病年龄与卒中类型前，无法判定当前方案是否达标，也不应自行加量或换药。\n\n'
        '### 下一步建议\n\n'
        f'1. 尽快复查最新空腹血脂四项，并与医生一起核对用药前后 LDL-C 降幅 {t}。\n'
        '2. 就诊时带齐他汀药名/剂量和家族病史细节，由医生明确个人目标值。'
    )


def _turn4_safety_reply(report_id: int) -> str:
    t = _tag(report_id)
    return (
        f'目前不能仅凭 2025-12-08 这份历史报告直接得出「现在继续服用他汀完全安全」的结论，但也没有必要在没有医生评估的情况下自行停药 {t}。\n\n'
        f'- **肝功能（历史数值）**：2025-12-08 报告中 ALT 39 IU/L（参考范围 9–50 IU/L）、AST 27 IU/L（参考范围 15–40 IU/L）当时均在参考范围内 {t}，'
        '但这份结果距今已超过一年，**历史 ALT、AST 不能代表当前的肝功能状态**。\n'
        f'- **CK-MB 不能替代总肌酸激酶（总 CK）**：该报告仅检测到 CK-MB 3.2 ng/mL（参考范围 0.1–5.0 ng/mL）{t}，'
        'CK-MB 主要用于心肌损伤评估，**不是总 CK**，不能用于替代他汀相关骨骼肌安全性监测。\n'
        '- **需结合临床症状与近期检验**：是否安全需要结合您当前是否出现不明原因肌痛、肌无力、深色尿、乏力或黄疸等症状，以及近期新复查的肝功能与总 CK。\n\n'
        '### 下一步建议\n\n'
        f'1. 如目前无明显肌痛或肝区不适，请按医嘱继续规律服药，切勿自行停药或减量；尽快预约复查最新肝功能（ALT/AST）与空腹血脂，有肌肉不适时加查总 CK {t}。\n'
        '2. 若出现明显肌肉酸痛、无力或尿色加深等警示症状，请及时就医评估。'
    )


class MultiTurnReportContextTests(unittest.TestCase):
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

    def _new_conversation(self, title: str = '多轮测试对话') -> int:
        res = self.client.post(self.root + '/assistant/conversations', json={'title': title})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()['id']

    def _seed_clinical_kb(self) -> None:
        with health.Session(health.engine) as db:
            if db.query(kb.KnowledgeDocument).count() == 0:
                for fname in ('initial.json', 'stage4c4_clinical_core.json'):
                    payload = json.loads((APP_DIR / 'backend' / 'knowledge_data' / fname).read_text('utf-8'))
                    knowledge_import.load_drafts(db, payload)
                for doc in db.query(kb.KnowledgeDocument).all():
                    doc.review_state = 'approved'
                    doc.enabled = True
                    for ch in db.query(kb.KnowledgeChunk).filter_by(document_id=doc.id).all():
                        ch.review_state = 'approved'
                        ch.enabled = True
                        ch.retrievable = True
                db.commit()

    # Scenarios 1, 2, 4, 5: Full 4-turn conversation (Turn 1 report -> Turn 2 follow-up card -> Turn 3 LDL-C target -> Turn 4 statin safety)
    def test_01_full_four_turn_context_inheritance_and_personalized_analysis(self):
        self._seed_clinical_kb()
        report_id = self.sample.report(
            self.member,
            'lipid-20251208-multiturn',
            date='2025-12-08',
            text=DOCTOR_NOTE_SAMPLE,
            subject_confirmed=False,
        )
        # Ensure member has private memories that MUST stay isolated while unverified
        with health.Session(health.engine) as db:
            owner_id = db.get(health.Member, self.member).owner_id
            db.add(health.HealthMemory(
                member_id=self.member,
                category='history',
                content='UNVERIFIED_MEMBER_PRIVATE_HISTORY_SECRET',
                model_base=DESTINATION,
                created_by=owner_id,
                revision=1,
            ))
            db.commit()

        calls: list[dict] = []
        replies = [
            _turn1_valid_reply(report_id),
            _turn2_personalized_reply(report_id),
            _turn3_target_reply(report_id),
            _turn4_safety_reply(report_id),
        ]

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            idx = len(calls)
            calls.append({
                'system': system,
                'history': history or [],
                'user_content': user_content,
                'evidence': evidence,
            })
            return replies[min(idx, len(replies) - 1)]

        conv_id = self._new_conversation('血脂多轮解读')
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            # --- Turn 1: Initial report interpretation ---
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '分析一下这份体检报告',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r1.status_code, 200, r1.text)
            t1_msg = r1.json()['messages'][1]
            self.assertIsNotNone(t1_msg.get('report_visual'))
            self.assertEqual(t1_msg['report_visual']['mode'], 'report')
            self.assertEqual(t1_msg['report_visual']['date'], '2025-12-08')
            self.assertEqual(t1_msg['report_ids'], [report_id])
            self.assertIsNotNone(t1_msg.get('followup_questions'))
            # Turn 1 keeps full identity verification notice
            self.assertIn('本次仅解读所提供的报告', t1_msg['content'])
            self.assertIn('核对指标并入档', t1_msg['content'])

            # --- Preview check BEFORE Turn 2 (even with report_ids=[] simulating legacy/empty client payload) ---
            p2 = self.client.post(self.root + '/health-context/preview', json={
                'conversation_id': conv_id,
                'query': EXACT_FAILED_FOLLOWUP_PROMPT,
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
                'outbound_preview': True,
            })
            self.assertEqual(p2.status_code, 200, p2.text)
            preview_data = p2.json()
            self.assertEqual([r['id'] for r in preview_data['reports']], [report_id])

            # --- Turn 2: Submit EXACT failed follow-up prompt WITH report_ids=[] (proving backend inheritance!) ---
            r2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': EXACT_FAILED_FOLLOWUP_PROMPT,
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
                'confirmed_scope_digest': preview_data['scope_digest'],
            })
            self.assertEqual(r2.status_code, 200, r2.text)
            t2_user, t2_assistant = r2.json()['messages']
            self.assertEqual(t2_user['report_ids'], [report_id])
            self.assertEqual(t2_assistant['report_ids'], [report_id])
            self.assertIsNone(t2_assistant.get('report_visual'))  # Mode 2 follow-up: no forced Mode 1 card
            self.assertNotIn('缺乏本次体检的具体数值', t2_assistant['content'])
            self.assertIn('3.50', t2_assistant['content'])
            self.assertIn('46', t2_assistant['content'])
            # 5A: Follow-up deduplicates full identity verification boilerplate into clear 3-part status note
            self.assertNotIn('核对指标并入档', t2_assistant['content'])
            self.assertIn('本次报告会话已记录您的补充信息｜受检者身份待核对｜个人健康档案未关联', t2_assistant['content'])
            self.assertNotIn('已入档', t2_assistant['content'])

            # --- Turn 3: Follow-up on LDL-C target (report_ids=[]) ---
            r3 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '那我这个 LDL-C 3.50 现在算达标吗？',
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r3.status_code, 200, r3.text)
            t3_user, t3_assistant = r3.json()['messages']
            self.assertEqual(t3_user['report_ids'], [report_id])
            self.assertEqual(t3_assistant['report_ids'], [report_id])
            self.assertNotIn('核对指标并入档', t3_assistant['content'])
            self.assertIn('受检者身份待核对｜个人健康档案未关联', t3_assistant['content'])

            # --- Turn 4: Follow-up on statin safety + ALT/AST + CK-MB (report_ids=[]) ---
            r4 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '我现在继续吃他汀安全吗？看报告里肝功能和CK-MB都正常。',
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r4.status_code, 200, r4.text)
            t4_user, t4_assistant = r4.json()['messages']
            self.assertEqual(t4_user['report_ids'], [report_id])
            self.assertEqual(t4_assistant['report_ids'], [report_id])
            self.assertNotIn('核对指标并入档', t4_assistant['content'])
            self.assertIn('受检者身份待核对｜个人健康档案未关联', t4_assistant['content'])

        # Verify all 4 calls reached model_reply cleanly with 0 repair retries
        self.assertEqual(len(calls), 4)

        # Inspect Turn 2 call payload (P0/P1 core check)
        c2 = calls[1]
        ev2 = c2['evidence']
        self.assertIsNotNone(ev2)
        self.assertEqual(ev2['当前报告']['报告日期'], '2025-12-08')
        self.assertIn('当前日期', ev2)
        self.assertIn('原件临床备注', ev2['当前报告'])
        self.assertIn('高脂血症', ev2['当前报告']['原件临床备注'])
        # Check all key indicators inherited in Turn 2 evidence
        readings2 = {row['name']: row for row in ev2['当前报告']['检测结果']}
        self.assertEqual(readings2['低密度脂蛋白胆固醇']['value'], 3.5)
        self.assertEqual(readings2['脂蛋白(a)']['value'], 46.0)
        self.assertEqual(readings2['载脂蛋白B']['value'], 101.0)
        self.assertEqual(readings2['谷丙转氨酶']['value'], 39.0)
        self.assertEqual(readings2['谷草转氨酶']['value'], 27.0)
        self.assertEqual(readings2['肌酸激酶同工酶MB']['value'], 3.2)
        # Derived non-HDL-C & co-indicator summary inherited in report_followup
        derived2 = ev2['当前报告'].get('计算指标', [])
        self.assertTrue(any(d.get('计算值') == 4.09 for d in derived2))
        self.assertIn('本报告核心异常参考', ev2)
        self.assertIn('本报告异常同组重点关联指标', ev2)
        # Statin safety/monitoring KB retrieved alongside lipid/Lp(a) KB
        kb_items_2 = ev2.get('医学依据', [])
        self.assertTrue(kb_items_2, 'Expected clinical KB items in Turn 2 evidence')
        kb_titles_2 = ' '.join((item.get('title') or item.get('excerpt') or '') for item in kb_items_2)
        self.assertIn('他汀', kb_titles_2, f'Expected statin KB in Turn 2 evidence, got {[i.get("title") for i in kb_items_2]}')
        # Strict unverified isolation: private member memory MUST NOT leak into evidence
        self.assertNotIn('UNVERIFIED_MEMBER_PRIVATE_HISTORY_SECRET', json.dumps(ev2, ensure_ascii=False))
        # Turn 2 history inherits Turn 1 conversation (user question + assistant summary)
        hist2_text = '\n'.join(m['content'] for m in c2['history'])
        self.assertIn('分析一下这份体检报告', hist2_text)
        self.assertIn('3.50', hist2_text)
        # 5A P0: Unverified report MUST NOT expose OCR age ("45岁") or member birthday to LLM as personal demographics
        self.assertNotIn('本报告解读对象', ev2)
        self.assertNotIn('报告时年龄性别', ev2['当前报告'])
        self.assertTrue(ev2['数据来源与身份状态']['受检者身份状态'].startswith('受检者身份待核对'))
        # Turn 2 system prompt contains key 5A P0/P1 clinical & consistency guardrails
        sys2 = c2['system']
        self.assertIn('严禁声称', sys2)
        self.assertIn('采血当时服药状态', sys2)
        self.assertIn('不能将所有脑卒中直接等同于动脉粥样硬化性心血管事件', sys2)
        self.assertIn('CK-MB', sys2)
        self.assertIn('总肌酸激酶', sys2)
        self.assertIn('历史 ALT / AST 正常', sys2)
        self.assertIn('远未达标', sys2)
        self.assertIn('提示当时药物耐受性良好', sys2)
        self.assertIn('既往 ASCVD', sys2)
        self.assertIn('没有明显肌肉症状时，通常不机械/常规要求检测总 CK', sys2)
        self.assertIn('没有提示肝损伤症状时，也不机械要求反复常规检测肝功能', sys2)
        self.assertIn('不要每次对话都建议重复检测 Lp(a)', sys2)
        self.assertIn('严禁使用固定换算系数', sys2)
        self.assertIn('严禁每轮重出一篇完整报告', sys2)

        # Inspect Turn 3 call payload: MUST inherit Turn 1 report AND Turn 2 statin + family history!
        c3 = calls[2]
        self.assertEqual(c3['evidence']['当前报告']['报告日期'], '2025-12-08')
        hist3_text = '\n'.join(m['content'] for m in c3['history'])
        self.assertIn('正在规律服用', hist3_text)
        self.assertIn('直系亲属早发心梗或脑卒中史', hist3_text)
        self.assertIn('3.50', hist3_text)

        # Inspect Turn 4 call payload: MUST inherit ALT/AST/CK-MB + KB-014 + Turn 2/3 history!
        c4 = calls[3]
        readings4 = {row['name']: row for row in c4['evidence']['当前报告']['检测结果']}
        self.assertEqual(readings4['谷丙转氨酶']['value'], 39.0)
        self.assertEqual(readings4['谷草转氨酶']['value'], 27.0)
        self.assertEqual(readings4['肌酸激酶同工酶MB']['value'], 3.2)
        kb_items_4 = c4['evidence'].get('医学依据', [])
        self.assertTrue(kb_items_4, 'Expected clinical KB items in Turn 4 evidence')
        kb_titles_4 = ' '.join((item.get('title') or item.get('excerpt') or '') for item in kb_items_4)
        self.assertIn('他汀', kb_titles_4, f'Expected statin KB in Turn 4 evidence, got {[i.get("title") for i in kb_items_4]}')
        kb_text_4 = ' '.join((item.get('excerpt') or '') for item in kb_items_4)
        self.assertIn('总肌酸激酶', kb_text_4)
        self.assertIn('不常规或机械要求检测', kb_text_4)
        hist4_text = '\n'.join(m['content'] for m in c4['history'])
        self.assertIn('正在规律服用', hist4_text)
        self.assertIn('达标', hist4_text)

    # Scenario 2B / 3: Manual free-text family history + statin supplement must NOT be hijacked by family_statement stub
    def test_02_freetext_family_history_and_statin_supplement_inherits_report(self):
        report_id = self.sample.report(
            self.member,
            'lipid-20251208-freetext',
            date='2025-12-08',
            text=SAMPLE_2025_12_08_OCR,
            subject_confirmed=False,
        )
        calls = []

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            calls.append({'evidence': evidence, 'history': history or []})
            return _turn1_valid_reply(report_id) if len(calls) == 1 else _turn2_personalized_reply(report_id)

        conv_id = self._new_conversation('自由文本家族史追问')
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '帮我解读这份报告',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r1.status_code, 200, r1.text)

            # Free-text family history + statin follow-up with empty report_ids=[]
            r2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '我父亲48岁有过心梗，我现在每天吃他汀，结合这份报告帮我评估一下风险',
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r2.status_code, 200, r2.text)
            msg2 = r2.json()['messages'][1]
            self.assertEqual(msg2['report_ids'], [report_id])
            self.assertEqual(len(calls), 2, 'Free-text family+statin follow-up must call model with report, not memory stub')
            self.assertEqual(calls[1]['evidence']['当前报告']['报告日期'], '2025-12-08')
            self.assertNotIn('尚未核对写入健康记忆', msg2['content'])

    # Scenario 6A: Unverified report conversation MUST NOT leak pre-report messages (report_floor isolation)
    def test_03_unverified_report_isolates_pre_report_conversation_history(self):
        report_id = self.sample.report(
            self.member,
            'lipid-20251208-floor',
            date='2025-12-08',
            text=SAMPLE_2025_12_08_OCR,
            subject_confirmed=False,
        )
        calls = []

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            calls.append({'evidence': evidence, 'history': history or []})
            if len(calls) == 1:
                return '平时保持规律作息和均衡饮食有助于健康管理。'
            if len(calls) == 2:
                return _turn1_valid_reply(report_id)
            return _turn2_personalized_reply(report_id)

        conv_id = self._new_conversation('未核对隔离测试')
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            # Pre-report message in same conversation (belongs to account/member, NOT unverified report subject!)
            r0 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '我最近有点失眠，PRE_REPORT_PRIVATE_NOTE_DO_NOT_LEAK',
                'model_destination': DESTINATION,
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r0.status_code, 200, r0.text)

            # Attach unverified report to same conversation
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '分析一下这份报告',
                'model_destination': DESTINATION,
                'report_ids': [report_id],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r1.status_code, 200, r1.text)

            # Follow-up on unverified report
            r2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': EXACT_FAILED_FOLLOWUP_PROMPT,
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r2.status_code, 200, r2.text)

        self.assertEqual(len(calls), 3)
        hist_after_report = '\n'.join(m['content'] for m in calls[2]['history'])
        self.assertNotIn('PRE_REPORT_PRIVATE_NOTE_DO_NOT_LEAK', hist_after_report)
        self.assertIn('分析一下这份报告', hist_after_report)

    # Scenario 6B: Verified historical (2025-12-08) vs current (2026-04-24) report comparison + cross-member isolation
    def test_04_verified_historical_vs_current_followup_and_cross_member_isolation(self):
        other_member = self.sample.member('合成其他家庭成员')
        hist_id = self.sample.report(
            self.member, 'hist-20251208-mt', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=True,
        )
        curr_id = self.sample.report(
            self.member, 'curr-20260424-mt', date='2026-04-24', text=FOLLOWUP_2026_04_24_OCR, subject_confirmed=True,
        )
        # Add secret memory on other member
        with health.Session(health.engine) as db:
            owner_id = db.get(health.Member, self.member).owner_id
            db.add(health.HealthMemory(
                member_id=other_member,
                category='history',
                content='OTHER_MEMBER_SECRET_DIAGNOSIS_XYZ',
                model_base=DESTINATION,
                created_by=owner_id,
                revision=1,
            ))
            db.commit()

        calls = []

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            calls.append({'evidence': evidence, 'history': history or []})
            rmap = {rid: label for label, rid in (evidence or {}).get('报告证据', {}).items()}
            htag = f'[{rmap.get(hist_id, "REPORT-001")}]'
            ctag = f'[{rmap.get(curr_id, "REPORT-002")}]'
            if len(calls) == 1:
                return (
                    f'2026-04-24 报告显示 LDL-C 3.00 mmol/L（较 2025-12-08 的 3.50 mmol/L 下降），'
                    f'ALT 55 IU/L（高于参考范围 9–50 IU/L，较 2025-12-08 的 39 IU/L 上升）{ctag} {htag}。'
                    f'直接胆红素 7.8 μmol/L（参考范围 1.7–6.8 μmol/L）、球蛋白 19 g/L（参考范围 20–40 g/L）、'
                    f'白球比 2.6（参考范围 1.2–2.4）轻度偏离 {ctag}。'
                )
            return (
                f'结合 2025-12-08 与 2026-04-24 两份报告 {htag} {ctag}，'
                f'2026-04-24 的 LDL-C 为 3.00 mmol/L（2025-12-08 为 3.50 mmol/L），'
                f'但 2026-04-24 的 ALT 为 55 IU/L，高于报告参考上限 50 IU/L（2025-12-08 为 39 IU/L）{ctag} {htag}，'
                '建议在规律服用他汀期间携两份报告就诊复核肝功能并排查药物、脂肪肝或饮酒等因素，切勿自行停药。'
            )

        conv_id = self._new_conversation('历史对比追问')
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            r1 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '解读这份最新报告并对比历史变化',
                'model_destination': DESTINATION,
                'report_ids': [curr_id],
                'include_health_context': True,
                'include_report_history': True,
            })
            self.assertEqual(r1.status_code, 200, r1.text)

            r2 = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_id,
                'content': '我现在规律吃他汀，这次 ALT 升高和之前对比需要注意什么？',
                'model_destination': DESTINATION,
                'report_ids': [],
                'include_health_context': True,
                'include_report_history': True,
            })
            self.assertEqual(r2.status_code, 200, r2.text)

        self.assertEqual(len(calls), 2)
        ev2 = calls[1]['evidence']
        self.assertEqual(ev2['当前报告']['报告日期'], '2026-04-24')
        ev2_json = json.dumps(ev2, ensure_ascii=False)
        self.assertIn('2025-12-08', ev2_json)
        self.assertIn('2026-04-24', ev2_json)
        self.assertNotIn('OTHER_MEMBER_SECRET_DIAGNOSIS_XYZ', ev2_json)
        # Phase 2 P1: 2026-04-24 report has NO Lp(a), yet verified 2025-12-08 Lp(a) 46 mg/dL is auto-recalled!
        hist_items = ev2.get('同一成员的相关历史指标', [])
        lpa_hist = [row for row in hist_items if row.get('name') == '脂蛋白(a)']
        self.assertTrue(lpa_hist, f'Expected historical 2025-12-08 Lp(a) auto-recalled in {hist_items}')
        self.assertEqual(lpa_hist[0]['date'], '2025-12-08')
        self.assertEqual(lpa_hist[0]['value'], 46.0)
        self.assertEqual(lpa_hist[0]['unit'], 'mg/dL')
        # Confirmed report_ids bound on Turn 2
        self.assertEqual(r2.json()['messages'][1]['report_ids'], [curr_id])

    # 5A Tests 1, 3, 4, 5, 7: Age/identity isolation, LDL-C overstatement block, CK-MB consistency block, zero internal audit leakage, 3 identity states
    def test_05_5a_isolation_consistency_zero_audit_leakage_and_three_identity_states(self):
        # --- Test 5: Zero internal audit leakage & ordered list renumbering ---
        self.assertEqual(format_partial_verification_note([]), '')
        user_note = format_partial_verification_note([
            Finding(block=0, kind='source_check', reason='本轮证据不能支持新的确定诊断、排除、个人风险定级或治疗安排'),
            Finding(block=1, kind='medical_safety', reason='具体监测或复查安排缺少原文及本轮适用的复查用途审核'),
        ])
        self.assertNotIn('核验说明', user_note)
        self.assertNotIn('以下内容因证据不足已暂未展示', user_note)
        self.assertNotIn('本轮证据不能支持', user_note)
        self.assertNotIn('复查用途审核', user_note)
        self.assertIn('不足以确定个人风险等级', user_note)

        # Strip internal audit text + false "已入档" + renumber broken ordered lists (1., 3. -> 1., 2.)
        dirty = (
            '### 下一步建议\n'
            '1. 携报告前往心内科评估。\n'
            '3. 遵医嘱复查最新血脂。\n\n'
            '---\n'
            '**本轮补充信息已入档：** 正在规律服用他汀。\n\n'
            '核验说明：以下内容因证据不足已暂未展示（引用的文献 KB-017 未包含家族史），以上仅保留已完成核对的部分。\n\n'
            '> 当前仍基于本份未核对报告作答（暂未关联个人健康档案）。'
        )
        cleaned = strip_internal_audit_leakage(dirty, subject_verified=False, strip_status_echo=True)
        self.assertIn('1. 携报告前往心内科评估。', cleaned)
        self.assertIn('2. 遵医嘱复查最新血脂。', cleaned)
        self.assertNotIn('3. 遵医嘱', cleaned)
        self.assertNotIn('本轮补充信息已入档', cleaned)
        self.assertNotIn('核验说明', cleaned)
        self.assertNotIn('KB-017', cleaned)
        self.assertNotIn('当前仍基于本份未核对报告作答', cleaned)

        # --- Tests 3 & 4: Deterministic LDL-C overstatement & CK-MB/drug-tolerance consistency guards ---
        from backend.verify_stage4d_report_quality import _sample_context
        real_ctx, _, _, _ = _sample_context()
        real_ctx['受检者范围'] = '当前报告尚未完成受检者身份核对'
        # Block "远未达标" for LDL-C 3.50
        ok_over, reason_over = validate_report_answer('1. LDL-C 3.50 mmol/L 远未达标。', real_ctx)
        self.assertFalse(ok_over)
        self.assertIn('表述过度', reason_over)
        # Allow objective gap statement
        ok_obj, _ = validate_report_answer(
            '2025-12-08 的 LDL-C 为 3.50 mmol/L，高于实验室参考上限 3.12 mmol/L，略高于低中危参考线 3.4 mmol/L，个人目标需由医生结合风险分层确定。',
            real_ctx,
        )
        self.assertTrue(ok_obj)

        # Block claiming CK-MB/ALT/AST normal proves statin tolerance
        ok_ck, reason_ck = validate_report_answer(
            '采样时 ALT 39 IU/L、AST 27 IU/L 及 CK-MB 3.2 ng/mL 均在正常范围内，提示当时药物耐受性良好。',
            real_ctx,
        )
        self.assertFalse(ok_ck)
        self.assertIn('CK-MB', reason_ck)

        # Block false "已入档" on unverified report
        ok_file, reason_file = validate_report_answer('本轮补充信息已入档：正在规律服用他汀。', real_ctx)
        self.assertFalse(ok_file)
        self.assertIn('状态表述冲突', reason_file)

        # --- Tests 1, 2, 7: Age isolation (22岁 OCR on 58岁 爸爸) + Family isolation (我/妈妈) + 3 Identity States ---
        dad = self.member
        mom = self.sample.member('妈妈')
        me = self.sample.member('我')
        with health.Session(health.engine) as db:
            db.get(health.Member, dad).birthday = '1968-05-16'
            db.get(health.Member, me).birthday = '2003-06-01'
            owner_id = db.get(health.Member, dad).owner_id
            db.add(health.HealthMemory(
                member_id=mom, category='history', content='MOM_PRIVATE_CORONARY_SECRET_5A',
                model_base=DESTINATION, created_by=owner_id, revision=1,
            ))
            db.add(health.HealthMemory(
                member_id=me, category='history', content='SELF_PRIVATE_LDL_588_SECRET_5A',
                model_base=DESTINATION, created_by=owner_id, revision=1,
            ))
            db.commit()

        ocr_22 = SAMPLE_2025_12_08_OCR + '\n年龄：22 岁\n性别：男'
        unverified_rid = self.sample.report(dad, 'dad-unverified-22', date='2025-12-08', text=ocr_22, subject_confirmed=False)
        verified_rid = self.sample.report(dad, 'dad-verified-58', date='2025-12-08', text=SAMPLE_2025_12_08_OCR, subject_confirmed=True)

        captured_evs = []

        def fake_model(system, history, user_content, *args, evidence=None, **kwargs):
            captured_evs.append(evidence)
            rid_val = next(iter((evidence or {}).get('报告证据', {}).values()), unverified_rid)
            return _turn1_valid_reply(rid_val) if len(captured_evs) in (1, 3, 4) else _turn3_target_reply(rid_val)

        conv_unv = self._new_conversation('状态1-未核对')
        with patch('backend.main.model_reply', side_effect=fake_model), patch(
            'backend.main.review_report_blocks', return_value=Review(issues=[]),
        ):
            # State 1: Unverified report with conflicting 22岁 OCR header on 58岁 爸爸
            r_unv = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_unv,
                'content': '分析一下这份体检报告',
                'model_destination': DESTINATION,
                'report_ids': [unverified_rid],
                'include_health_context': True,
                'include_report_history': True,
            })
            self.assertEqual(r_unv.status_code, 200, r_unv.text)
            self.assertIn('核对指标并入档', r_unv.json()['messages'][1]['content'])

            # Explicit archive/history linking follow-up on unverified report restores full SUBJECT_NOTICE
            r_unv_arch = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_unv,
                'content': '请结合我的历史报告和个人档案帮我看这份报告',
                'model_destination': DESTINATION,
                'report_ids': [unverified_rid],
                'include_health_context': True,
                'include_report_history': True,
            })
            self.assertEqual(r_unv_arch.status_code, 200, r_unv_arch.text)
            self.assertIn('核对指标并入档', r_unv_arch.json()['messages'][1]['content'])

            # State 2: Verified subject, personal health archive NOT authorized
            conv_ver_only = self._new_conversation('状态2-已核对未关联档案')
            r_ver_only = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_ver_only,
                'content': '分析一下这份体检报告',
                'model_destination': DESTINATION,
                'report_ids': [verified_rid],
                'include_health_context': False,
                'include_report_history': False,
            })
            self.assertEqual(r_ver_only.status_code, 200, r_ver_only.text)
            self.assertNotIn('核对指标并入档', r_ver_only.json()['messages'][1]['content'])

            # State 3: Verified subject AND personal health archive linked (isolated from 妈妈 and 我!)
            conv_ver_linked = self._new_conversation('状态3-已核对已关联档案')
            r_ver_linked = self.client.post(self.root + '/assistant/messages', json={
                'conversation_id': conv_ver_linked,
                'content': '分析一下这份体检报告',
                'model_destination': DESTINATION,
                'report_ids': [verified_rid],
                'include_health_context': True,
                'include_report_history': True,
            })
            self.assertEqual(r_ver_linked.status_code, 200, r_ver_linked.text)
            self.assertNotIn('核对指标并入档', r_ver_linked.json()['messages'][1]['content'])

        ev_unv, _, ev_ver_only, ev_ver_linked = captured_evs
        # State 1: Neither 22岁 OCR nor 58岁 dad birthday nor 妈妈/我 secrets leak into unverified report evidence
        self.assertNotIn('本报告解读对象', ev_unv)
        self.assertIn('受检者身份待核对', ev_unv['数据来源与身份状态']['受检者身份状态'])
        self.assertIn('存在差异', ev_unv['数据来源与身份状态']['受检者身份状态'])
        self.assertNotIn('MOM_PRIVATE_CORONARY_SECRET_5A', json.dumps(ev_unv, ensure_ascii=False))
        self.assertNotIn('SELF_PRIVATE_LDL_588_SECRET_5A', json.dumps(ev_unv, ensure_ascii=False))
        # State 2: Verified subject, archive unauthorized
        self.assertEqual(ev_ver_only['数据来源与身份状态']['受检者身份状态'], '已核对受检者')
        self.assertIn('未授权关联个人健康档案', ev_ver_only['数据来源与身份状态']['个人健康档案状态'])
        # State 3: Verified subject, archive linked, ZERO cross-member leakage from 妈妈 or 我
        self.assertEqual(ev_ver_linked['数据来源与身份状态']['受检者身份状态'], '已核对受检者')
        self.assertIn('已关联本成员个人健康档案', ev_ver_linked['数据来源与身份状态']['个人健康档案状态'])
        linked_json = json.dumps(ev_ver_linked, ensure_ascii=False)
        self.assertNotIn('MOM_PRIVATE_CORONARY_SECRET_5A', linked_json)
        self.assertNotIn('SELF_PRIVATE_LDL_588_SECRET_5A', linked_json)


if __name__ == '__main__':
    unittest.main()
