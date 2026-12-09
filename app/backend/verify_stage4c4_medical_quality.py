"""Stage 4C.4 deterministic regression tests for KB retrieval, review resilience, and citations."""

import json
import pathlib
import tempfile
import unittest
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend import assistant_evidence, knowledge as kb, knowledge_import, report_pipeline
from backend.report_pipeline import ReportFailure


APP_DIR = pathlib.Path(__file__).resolve().parents[1]


class Stage4C4MedicalQualityTests(unittest.TestCase):
    def test_kb_core_coverage_and_no_cross_domain_false_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / 'stage4c4_kb.db'
            engine = create_engine(f'sqlite:///{db_path}')
            try:
                from backend import main as _main  # noqa: F401
                kb.ensure_schema(engine)
                Session = sessionmaker(bind=engine)
                with Session() as db:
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

                    dm_hits = kb.retrieve(db, '空腹血糖和糖化血红蛋白升高代表什么？', facts={'adult'}, limit=4)
                    self.assertTrue(dm_hits)
                    self.assertTrue(all(any(k in h['title'] for k in ('血糖', '控糖', '糖化', '糖尿病')) for h in dm_hits))

                    kidney_hits = kb.retrieve(db, '血肌酐偏高、eGFR下降和尿酸升高有什么临床意义？', facts={'adult'}, limit=4)
                    titles = [h['title'] for h in kidney_hits]
                    self.assertTrue(any('肌酐' in t for t in titles))
                    self.assertTrue(any('尿酸' in t for t in titles))

                    statin_hits = kb.retrieve(db, '吃他汀类降脂药需要监测肝功能和肌酸激酶吗？', facts={'adult'}, limit=4)
                    self.assertTrue(any('他汀' in h['title'] for h in statin_hits))

                    none_hits = kb.retrieve(db, '感冒发烧自己应该吃哪种抗生素？', facts={'adult'}, limit=4)
                    self.assertEqual(none_hits, [])
            finally:
                engine.dispose()

    def test_parse_review_handles_prose_wrapper_missing_issues_and_1based_indices(self):
        wrapped = '核对结论如下：\n```json\n{"independent": [0]}\n```\n完成。'
        parsed = report_pipeline.parse_review(wrapped, 1)
        self.assertEqual(parsed.issues, [])
        self.assertEqual(parsed.independent, [0])

        one_based = '{"issues": [{"paragraph": 1, "kind": "source_check", "reason": "缺少依据"}], "independent": [2]}'
        parsed_1 = report_pipeline.parse_review(one_based, 2)
        self.assertEqual(parsed_1.issues[0].block, 0)
        self.assertEqual(parsed_1.independent, [1])

    def test_clean_block_not_silently_dropped_when_omitted_from_independent(self):
        blocks = ['核心结论：本次 ALT 轻度升高 [REPORT-001]。', '生活管理建议保持规律作息与限酒。']
        kept = assistant_evidence.reviewed_fragments(blocks, rejected={}, issue=lambda _: None, independent={0})
        self.assertEqual(len(kept), 2)

    def test_citation_normalization_and_paragraph_deduplication(self):
        raw = '父亲有糖尿病史【FACT-001】。建议评估总体风险 [KB-001, KB-002]。'
        norm = assistant_evidence.validated_model_text(raw)
        self.assertIn('[FACT-001]', norm)
        self.assertIn('[KB-001] [KB-002]', norm)
        self.assertFalse(assistant_evidence.invalid_source_marker(norm))

        dense = 'LDL-C 3.5 mmol/L [REPORT-001]。总胆固醇 5.2 mmol/L [REPORT-001]。\n\n复查参考 [REPORT-001]。'
        deduped = assistant_evidence.dedupe_paragraph_citations(dense)
        p1, p2 = deduped.split('\n\n')
        self.assertEqual(p1.count('[REPORT-001]'), 1)
        self.assertEqual(p2.count('[REPORT-001]'), 1)

    def test_analyze_bounded_retry_on_empty_output(self):
        generate = Mock(side_effect=[
            ReportFailure('empty_output'),
            '核心结论：本次已核对原报告记录，暂无超范围异常项 [REPORT-001]。',
        ])
        reviewer = Mock(return_value=report_pipeline.Review(issues=[], independent=[0]))
        context = {
            '当前报告': {
                '报告编号': 'REPORT-001',
                '报告日期': '2026-04-24',
                '报告日期说明': '已核对',
                '异常指标': [],
                '本报告已确认指标': [],
                'OCR指标候选': [],
            },
            '同一成员的相关历史指标': [],
            '本次分析未包含的历史指标': [],
            '同一成员的个体化背景': {'用药计划': []},
            '健康背景': {},
            '医学依据': [],
            '报告证据': {'REPORT-001': 1},
        }
        out = report_pipeline.analyze(context, '解读报告', [], generate, reviewer)
        self.assertIn('[REPORT-001]', out)
        self.assertEqual(generate.call_count, 2)

    def test_s03_task_classification_distinguishes_trend_synthesis_from_pure_lookup(self):
        from backend.chat_intent import classify_chat_task
        # Multi-report trend synthesis with varied natural phrasings -> comprehensive_synthesis
        for q in (
            '对比我2025年12月和2026年4月这两份体检报告，分析血脂和肝功能的变化趋势及健康意义',
            '把去年和今年两次体检的结果放到一起看看，LDL降了但ALT高了说明什么？',
            '结合我前几次化验记录，评估一下近期指标走势和后续管理方向',
        ):
            self.assertEqual(classify_chat_task(q), 'comprehensive_synthesis', q)
        # Pure numeric lookup -> deterministic_query (must NOT route to synthesis)
        for q in (
            '查一下我最近两次的血压数值',
            '列出我最近的血脂记录',
            '告诉我上次的肝功能结果',
        ):
            self.assertEqual(classify_chat_task(q), 'deterministic_query', q)

    def test_s05_long_term_memory_selection_and_strict_boundaries(self):
        from backend import health_memory_foundation as mf
        rows = [
            {'id': 1, 'kind': 'habit', 'record_type': 'barrier', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '夜班轮班', 'detail': '每周有2次夜班，白天补觉，晚间运动难固定。'}},
            {'id': 2, 'kind': 'family_history', 'record_type': 'family_condition', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '早发冠心病', 'relationship': '母亲', 'occurred_on': '2019'}},
            {'id': 3, 'kind': 'history', 'record_type': 'reported_history', 'effective_state': 'pending',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '未确认高血压', 'detail': '待核对'}},
        ]
        # Varied phrasings combining family history + lifestyle/shift work must recall BOTH confirmed facts, never pending
        for q in (
            '结合我的家族病史和夜班轮班情况，我平时心血管和生活方式管理最该注意什么？',
            '我平时要倒班作息乱，家里又有心脏病史，日常运动和生活习惯该怎么调整？',
            '按我档案里的情况，平时预防心血管风险和生活方式管理有哪些需要留意的？',
        ):
            picked = mf.model_context_rows(rows, q, member_relation='本人', self_profile=True, allow_implicit_family_risk=True)
            picked_ids = {r['id'] for r in picked}
            self.assertEqual(picked_ids, {1, 2}, f'Unexpected recall for {q}: {picked_ids}')
            self.assertNotIn(3, picked_ids)

        # Pure relative question must NOT inject unrelated shift-work habit
        pure_family = mf.model_context_rows(rows, '我妈妈以前得过什么病？', member_relation='本人', self_profile=True)
        self.assertEqual({r['id'] for r in pure_family}, {2})

        # Unrelated acute question must NOT force-inject either family history or shift-work barrier
        unrelated = mf.model_context_rows(rows, '我感冒流鼻涕发烧该注意什么？', member_relation='本人', self_profile=True, allow_implicit_family_risk=True)
        self.assertEqual(unrelated, [])

    def test_review_resilience_never_allows_unverified_or_flagged_content(self):
        # Empty object must still fail output_parse (never bypass review)
        with self.assertRaises(Exception):
            report_pipeline.parse_review('{}', 1)
        # Out-of-bounds block index (not valid 1-based) must fail
        with self.assertRaises(ValueError):
            report_pipeline.parse_review('{"issues": [], "independent": [5]}', 2)
        # Flagged error inside prose-wrapped 1-based JSON must still be blocked
        wrapped_err = '复核意见：\n```json\n{"issues": [{"block": 1, "kind": "medical_safety", "reason": "缺乏依据的停药建议", "quote": "可以先停掉阿托伐他汀。"}], "independent": [2]}\n```'
        parsed = report_pipeline.parse_review(wrapped_err, 2)
        self.assertEqual(len(parsed.issues), 1)
        self.assertEqual(parsed.issues[0].block, 0)
        kept = assistant_evidence.reviewed_fragments(
            ['可以先停掉阿托伐他汀。请与医生确认。', '日常注意低脂饮食。'],
            rejected={0: [parsed.issues[0].quote]},
            issue=lambda _: None,
            independent=set(parsed.independent),
        )
        self.assertFalse(any('停掉阿托伐他汀' in block for block in kept))
        self.assertTrue(any('低脂饮食' in block for block in kept))

    def test_prune_empty_markdown_structure_removes_orphan_headings_and_empty_bullets(self):
        broken = (
            '## 核心结论\n\n本次整体需关注肝功能变化 [REPORT-002]。\n\n'
            '### 血脂指标变化（改善）\n\n'
            '- \n'
            '- **低密度脂蛋白：**\n\n'
            '**无正文独立小节**\n\n'
            '### 肝功能变化\n\n'
            '- ALT 由 39 升至 55 IU/L [REPORT-001] [REPORT-002]。\n'
            '1. \n'
        )
        cleaned = assistant_evidence.prune_empty_markdown_structure(broken)
        self.assertNotIn('血脂指标变化（改善）', cleaned)
        self.assertNotIn('无正文独立小节', cleaned)
        self.assertNotIn('低密度脂蛋白', cleaned)
        self.assertIn('## 核心结论', cleaned)
        self.assertIn('### 肝功能变化', cleaned)
        self.assertIn('ALT 由 39 升至 55 IU/L', cleaned)

    def test_open_personal_health_consultation_synergy_and_no_forced_injection(self):
        from backend import health_memory_foundation as mf
        rows = [
            {'id': 1, 'kind': 'habit', 'record_type': 'barrier', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '夜班轮班', 'detail': '每周有2次夜班，白天补觉，晚间运动难固定。'}},
            {'id': 2, 'kind': 'family_history', 'record_type': 'family_condition', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '早发冠心病', 'relationship': '母亲', 'occurred_on': '2019'}},
            {'id': 3, 'kind': 'medication', 'record_type': 'actual_use', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '阿托伐他汀', 'dose': '20 mg', 'frequency': '每晚一次', 'status': 'active'}},
            {'id': 4, 'kind': 'medication', 'record_type': 'actual_use', 'effective_state': 'confirmed',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '已停旧药', 'status': 'stopped'}},
            {'id': 5, 'kind': 'history', 'record_type': 'reported_history', 'effective_state': 'pending',
             'source_available': True, 'conflicting_ids': [],
             'data': {'name': '未确认结节'}},
        ]
        # Open-ended cardiovascular risk and general personal health management MUST recall confirmed family + shift + active med
        for q in (
            '结合你对我的了解，我应该怎么降低心血管疾病风险？',
            '我平时应该注意些什么，才能更好地管理自己的健康？',
        ):
            picked = mf.model_context_rows(rows, q, member_relation='本人', self_profile=True, allow_implicit_family_risk=True)
            self.assertEqual({r['id'] for r in picked}, {1, 2, 3}, f'Failed for {q}: {picked}')

        # Ordinary acute or general-education questions MUST NOT force-inject personal archive
        for q in (
            '我感冒流鼻涕发烧该注意什么？',
            '低密度脂蛋白胆固醇是什么？',
        ):
            picked = mf.model_context_rows(rows, q, member_relation='本人', self_profile=True, allow_implicit_family_risk=True)
            self.assertEqual(picked, [], f'Unexpected forced injection for {q}: {picked}')


if __name__ == '__main__':
    unittest.main()
