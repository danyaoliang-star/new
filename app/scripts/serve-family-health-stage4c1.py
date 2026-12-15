"""Start Stage 4C.1 isolated loopback server with synthetic data for Chrome E2E & manual acceptance."""
import argparse
from contextlib import asynccontextmanager
from datetime import date, timedelta
from functools import wraps
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile

from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw
import uvicorn

from backend.database_config import configure_test_database


def synthetic_report(day, ldl, liver=None):
    with Image.new('RGB', (800, 460 if liver else 380), 'white') as image:
        pen = ImageDraw.Draw(image)
        lines = [
            'SYNTHETIC LAB REPORT - NOT PATIENT DATA',
            f'Report date: {day}',
            'Analyte                           Result           Unit               Reference',
            f'LDL-C                              {ldl:.2f}             mmol/L         0.00-3.40',
            'HDL-C                              1.32             mmol/L         1.00-2.00',
        ]
        if liver:
            alt, ast, dbil = liver
            lines.extend([
                f'ALT                                {alt:.0f}               IU/L           9-50',
                f'AST                                {ast:.0f}               IU/L           15-40',
                f'DBIL                               {dbil:.1f}             μmol/L         1.7-6.8',
            ])
        for idx, line in enumerate(lines):
            pen.text((34, 36 + idx * 48), line, fill='black', font_size=19)
        pen.line((34, 170, 763, 170), fill='#567', width=2)
        buffer = io.BytesIO()
        image.save(buffer, 'PNG')
        return buffer.getvalue()


def seed_manual_data(health, destination):
    with health.Session(health.engine) as db:
        account = db.get(health.Account, 1)
        for kind, record_type, values in (
            ('habit', 'barrier', {'name': '轮班', 'detail': '每周有不固定的夜班，白天休息，不适合固定打卡时段。'}),
            ('history', 'reported_history', {'name': '合成膝部旧伤', 'detail': '合成示例，仅本人自述。'}),
            ('family_history', 'family_condition', {'name': '早发冠心病', 'relationship': '母亲', 'occurred_on': '2019'}),
            ('medication', 'actual_use', {'name': '阿托伐他汀', 'dose': '20 mg', 'frequency': '每晚一次', 'status': 'active', 'start_date': '2025-05-15'}),
        ):
            health.create_health_fact(
                3,
                health.health_facts.FactCreate(
                    kind=kind, record_type=record_type, data=values,
                    source={'kind': 'self_report'}, confirm=True,
                ),
                db,
                account,
            )
        health.create_memory(
            3,
            health.MemoryInput(
                category='preference',
                content='日常饮食偏好少油清淡（合成记忆）',
                confirmed=True,
                use_in_model=bool(destination),
                model_destination=destination or None,
            ),
            db,
            account,
        )
        spouse = health.Member(owner_id=account.id, name='爱人（合成）', relation='配偶', birthday='1991-06-15', note='合成配偶档案')
        db.add(spouse)
        today = health.weekly_today()
        db.add(health.Plan(
            member_id=3, title='观察上班日的作息（合成计划）', kind='作息',
            start=str(today - timedelta(days=1)), end=str(today + timedelta(days=6)),
            note='记录一次上下班或入睡时间。',
        ))
        db.commit()
        health.create_health_fact(
            spouse.id,
            health.health_facts.FactCreate(
                kind='family_history', record_type='family_condition',
                data={'name': '高血压', 'relationship': '父亲'},
                source={'kind': 'caregiver_report'}, confirm=True,
            ),
            db,
            account,
        )
        for member_id, day, ldl, condition, liver in (
            (3, date(2025, 5, 11), 3.10, '空腹', (42.0, 26.0, 5.2)),
            (3, date(2025, 6, 11), 3.68, '空腹', (55.0, 30.0, 7.8)),
            (1, date(2025, 7, 11), 2.90, '空腹', None),
        ):
            original = synthetic_report(day, ldl, liver=liver)
            label_prefix = '合成血脂肝功' if liver else '合成血脂'
            item = (hashlib.sha256(original).hexdigest(), f'{label_prefix}-{day}.png', 'image/png', original)
            report, _ = health.store_report_upload(db, member_id, item, [])
            archive = db.get(health.ReportArchive, report.id)
            archive.ocr_status = 'done'
            ocr_lines = [
                f'报告日期：{day}',
                f'LDL-C | {ldl:.2f} | mmol/L | 0.00-3.40',
                'HDL-C | 1.32 | mmol/L | 1.00-2.00',
            ]
            items = [
                {'code': 'ldl', 'value': ldl, 'unit': 'mmol/L', 'condition': condition, 'ref_low': 0, 'ref_high': 3.4, 'source_index': 0},
                {'code': 'hdl', 'value': 1.32, 'unit': 'mmol/L', 'condition': condition, 'ref_low': 1, 'ref_high': 2, 'source_index': 1},
            ]
            if liver:
                alt, ast, dbil = liver
                ocr_lines.extend([
                    f'谷丙转氨酶 | {alt:.0f} | IU/L | 9-50',
                    f'谷草转氨酶 | {ast:.0f} | IU/L | 15-40',
                    f'直接胆红素 | {dbil:.1f} | μmol/L | 1.7-6.8',
                ])
                items.extend([
                    {'code': 'alt', 'value': alt, 'unit': 'IU/L', 'condition': condition, 'ref_low': 9, 'ref_high': 50, 'source_index': 2},
                    {'code': 'ast', 'value': ast, 'unit': 'IU/L', 'condition': condition, 'ref_low': 15, 'ref_high': 40, 'source_index': 3},
                    {'code': 'dbil', 'value': dbil, 'unit': 'μmol/L', 'condition': condition, 'ref_low': 1.7, 'ref_high': 6.8, 'source_index': 4},
                ])
            archive.ocr_text = '\n'.join(ocr_lines)
            db.flush()
            health.save_report_confirmation(
                member_id, report.id,
                health.ReportConfirmationInput(
                    revision=archive.revision, report_date=day, confirmed=True,
                    items=items,
                ),
                db, account,
            )


class _nullctx:
    def __enter__(self):
        return None
    def __exit__(self, *args):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('port', type=int)
    parser.add_argument('--dist', type=Path, required=True)
    parser.add_argument('--mode', choices=('local', 'controlled', 'gemini'), default='local')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='xiaokang-stage4c1-') as root:
        configure_test_database(root, 'synthetic-stage4c1.db')
        os.environ.update(
            REPORT_INVESTIGATION_ENABLED='0',
            MEMORY_GEMINI_API_KEY='',
            MEMORY_GEMINI_MODEL='',
            REPORT_OCR_GEMINI_API_KEY='',
            REPORT_OCR_GEMINI_MODEL='',
        )
        destination = ''
        if args.mode == 'controlled':
            destination = f'http://127.0.0.1:{args.port}/stage4c1-fixture/model'
            os.environ.update(
                ASSISTANT_API_KEY='stage4c1-controlled-key',
                ASSISTANT_MODEL='stage4c1-controlled-model',
                ASSISTANT_API_BASE=destination,
                REPORT_OCR_GEMINI_API_KEY='stage4c1-controlled-ocr-key',
                REPORT_OCR_GEMINI_MODEL='gemini-controlled-ocr',
                OCR_WORKER='1',
                NO_PROXY='127.0.0.1,localhost',
            )
        elif args.mode == 'gemini':
            key = os.getenv('STAGE4B1_GEMINI_KEY', '').strip()
            model = os.getenv('STAGE4B1_GEMINI_MODEL', '').strip()
            if not key or not model.startswith('gemini-'):
                parser.error('Gemini mode requires isolated STAGE4B1_GEMINI_KEY and STAGE4B1_GEMINI_MODEL.')
            destination = 'https://generativelanguage.googleapis.com/v1beta/openai'
            os.environ.update(
                ASSISTANT_API_KEY=key,
                ASSISTANT_MODEL=model,
                ASSISTANT_API_BASE=destination,
                MEMORY_GEMINI_API_KEY=key,
                MEMORY_GEMINI_MODEL=model,
                REPORT_OCR_GEMINI_API_KEY=key,
                REPORT_OCR_GEMINI_MODEL=model,
                OCR_WORKER='1',
            )

        from backend import login_challenges, main as health
        login_challenges._new_code = lambda: 'ACD23'
        counts = {'model': 0, 'extraction': 0, 'last_outbound_fact_ids': [], 'last_outbound_memories': []}

        def count_calls(owner, fn_name, metric):
            original = getattr(owner, fn_name)
            @wraps(original)
            def wrapped(*a, **kw):
                counts[metric] += 1
                return original(*a, **kw)
            setattr(owner, fn_name, wrapped)

        if args.mode == 'controlled':
            health.memory_foundation.configuration = lambda: ('controlled-fixture', 'gemini-controlled-fixture')

            def controlled_extraction(key, model, excerpt):
                candidates = []
                if '我爸几年前查出过2型糖尿病' in excerpt:
                    candidates.append({
                        'kind': 'family_history', 'record_type': 'family_condition',
                        'name': '2型糖尿病', 'relationship': '父亲', 'quote': '我爸几年前查出过2型糖尿病',
                    })
                if '我妈早年得过胆囊炎' in excerpt:
                    candidates.append({
                        'kind': 'family_history', 'record_type': 'family_condition',
                        'name': '胆囊炎', 'relationship': '母亲', 'quote': '我妈早年得过胆囊炎',
                    })
                if '我对花生过敏' in excerpt:
                    candidates.append({
                        'kind': 'allergy', 'record_type': 'suspected',
                        'name': '花生', 'quote': '我对花生过敏',
                    })
                return json.dumps({'candidates': candidates}, ensure_ascii=False)

            def controlled_grounded_reply(question, history, evidence, **_kwargs):
                bg = (evidence or {}).get('个体化背景') or {}
                facts = bg.get('结构化健康事实') or []
                memories = bg.get('用户自述健康记忆') or []
                counts['last_outbound_fact_ids'] = [row['id'] for row in facts]
                counts['last_outbound_memories'] = [
                    (m.get('内容', '') if isinstance(m, dict) else str(m)) for m in memories
                ]
                cites = ' '.join(f"[{row['id']}]" for row in facts)
                ks = (evidence or {}).get('医学依据') or []
                kb_cite = f" [{ks[0]['id']}]" if ks else ''
                return (
                    f'结合已授权资料整理日常参考：亲属病史属于家族背景而非本人已确诊疾病，建议结合饮食作息规律监测并咨询医生。'
                    f'{(" " + cites) if cites else ""}{kb_cite}'
                ).strip()

            def controlled_vision_ocr(path, mime, key, authorize=None, **_kw):
                if authorize:
                    authorize()
                return {
                    'report_date': '2025-08-15',
                    'date_candidates': [{'date': '2025-08-15', 'label': '报告日期', 'page': 1, 'snippet': '报告日期：2025-08-15'}],
                    'ocr_text': '报告日期：2025-08-15\nLDL-C | 3.45 | mmol/L | 0.00-3.40\nHDL-C | 1.35 | mmol/L | 1.00-2.00\n谷丙转氨酶 | 46 | IU/L | 9-50',
                }

            def controlled_report_analysis(db, account, member, reports, prepared, *, destination=None, **_kw):
                rep_ids = [rep.id for rep, _ in reports]
                cites = ' '.join(f'[REPORT-{rid:03d}]' for rid in rep_ids) if rep_ids else ''
                text = (
                    '## 核心结论\n\n'
                    f'报告已完成识别与综合解读：低密度脂蛋白胆固醇（LDL-C）略高于参考范围上限，肝酶处于参考区间内 {cites}。\n\n'
                    '1. **血脂观察**：建议保持低脂清淡饮食与规律温和活动，结合既往记录持续观察变化。\n'
                    '2. **后续建议**：具体风险分层与用药评估请携带报告原件咨询医生。'
                ).strip()
                versions = health.report_stream_snapshot(db, member.id, rep_ids) if rep_ids else {}
                return health.pipeline.Result(text, 'model', report_sources=tuple(rep_ids), report_versions=versions)

            health.recognize_report_with_vision = controlled_vision_ocr
            health.run_report_analysis = controlled_report_analysis
            health.memory_foundation.extract_from_gemini = controlled_extraction
            health.grounded_chat_reply = controlled_grounded_reply
            count_calls(health, 'grounded_chat_reply', 'model')
            count_calls(health.memory_foundation, 'extract_from_gemini', 'extraction')
        else:
            count_calls(health, 'model_reply', 'model')
            count_calls(health.memory_foundation, 'extract_from_gemini', 'extraction')

        app = health.app
        lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def seeded_lifespan(application):
            async with lifespan(application):
                seed_manual_data(health, destination)
                yield

        app.router.lifespan_context = seeded_lifespan
        dist = args.dist.resolve()
        if not dist.is_relative_to((health.ROOT / '.runtime').resolve()) or not (dist / 'index.html').is_file():
            parser.error('Serve an isolated frontend build under .runtime.')
        frontend = next(route for route in app.router.routes if getattr(route, 'name', None) == 'frontend')
        app.router.routes.remove(frontend)

        @app.get('/stage4c1-fixture/ready')
        def ready():
            return {
                'database': health.engine.url.database and Path(health.engine.url.database).name,
                'test': health.database_settings().mode == 'test',
                'model_mode': args.mode,
                'harness_enabled': health.enabled_agent_feature('report-investigation'),
            }

        @app.get('/stage4c1-fixture/counts')
        def trace_counts():
            return dict(counts)

        @app.middleware('http')
        async def no_store_html(request, call_next):
            response = await call_next(request)
            if request.url.path in ('/', '/index.html'):
                response.headers['Cache-Control'] = 'no-store'
            return response

        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
        try:
            uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False)
        finally:
            health.engine.dispose()


if __name__ == '__main__':
    main()
