"""Stage 4D regression suite for categorized persistent AI authorization & outbound verification."""

from __future__ import annotations

import io
import json
from unittest import TestCase, main, mock

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend import verify_family_subject_links as fixtures
from backend import migrate_family_health
from backend.verification_login import sign_in


DESTINATION = 'https://isolated.test/v1'
ALT_DESTINATION = 'https://replacement.test/v1'
OCR_DESTINATION = fixtures.health.GEMINI_VISION_DESTINATION

# Minimal valid 1x1 PNG bytes
TINY_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0'
    b'\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82'
)


def safe_stub_reply(question, history, evidence, *_args, **_kwargs):
    background = (evidence or {}).get('个体化背景') or {}
    facts = background.get('结构化健康事实') or []
    cite = f" [{facts[0]['id']}]" if facts else ''
    ks = (evidence or {}).get('医学依据') or []
    kb_cite = f" [{ks[0]['id']}]" if ks else ''
    return f'已结合当前授权范围内的资料整理健康参考建议，具体诊疗请遵医嘱。{cite}{kb_cite}'.strip()


class Stage4DAIPrivacyTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.FamilySubjectTests()
        self.fixture.setUp()
        self.client = self.fixture.client
        self.health = fixtures.health
        self.own = self.fixture.member
        self.father = self.fixture.father

        self.model_patch = mock.patch.object(
            self.health, 'model_configuration',
            return_value=('isolated-key', 'deepseek-chat', DESTINATION),
        )
        self.ocr_opts_patch = mock.patch.object(
            self.health, 'vision_ocr_options',
            return_value=[{'destination': OCR_DESTINATION, 'label': 'Gemini 视觉识别'}],
        )
        self.call_patch = mock.patch.object(
            self.health, 'grounded_chat_reply', side_effect=safe_stub_reply,
        )
        self.report_call_patch = mock.patch.object(
            self.health, 'validated_report_reply',
            return_value='### 核心结论\n指标整体平稳，建议结合日常饮食与复查跟踪。',
        )
        self.model_patch.start()
        self.ocr_opts_patch.start()
        self.call_patch.start()
        self.report_call_patch.start()

    def tearDown(self):
        self.report_call_patch.stop()
        self.call_patch.stop()
        self.ocr_opts_patch.stop()
        self.model_patch.stop()
        if getattr(self, 'fixture', None) is not None:
            self.fixture.doCleanups()
            self.fixture = None

    def path(self, member_id=None):
        return self.fixture.member_path(self.own if member_id is None else member_id)

    def create_chat(self, member_id=None):
        return self.fixture.accept(
            self.client.post(self.path(member_id) + '/assistant/conversations', json={})
        )['id']

    def seed_confirmed_report(self, member_id=None, *, date_str='2026-03-10', ldl_val='3.58'):
        target = self.own if member_id is None else member_id
        with self.health.Session(self.health.engine) as db:
            member = db.get(self.health.Member, target)
            rep = self.health.Report(
                member_id=target, name=f'体检报告-{date_str}.png', mime='image/png',
                file_key=f'test-{target}-{date_str}', status='已确认入档',
                created_at=self.health.message_time(),
            )
            db.add(rep)
            db.flush()
            indicators = [{
                'code': 'ldl', 'name': '低密度脂蛋白胆固醇', 'value': ldl_val,
                'unit': 'mmol/L', 'reference': '0-3.4', 'flag': '偏高',
            }]
            arch = self.health.ReportArchive(
                report_id=rep.id, report_date=date_str, date_source='confirmed',
                ocr_status='done', ocr_text=json.dumps({'indicators': indicators}, ensure_ascii=False),
                revision=2,
            )
            db.add(arch)
            digest = self.health.subject_profile_digest(member)
            db.add(self.health.ReportSubjectCheck(
                report_id=rep.id, state='confirmed', profile_digest=digest,
                checked_by=self.fixture.actor, checked_at=self.health.message_time(),
            ))
            db.commit()
            return rep.id

    def test_01_default_disabled_and_optimistic_revision(self):
        policy = self.fixture.accept(self.client.get(self.path() + '/ai-privacy'))
        self.assertEqual(policy['mode'], 'confirm_each')
        self.assertFalse(policy['has_configured'])
        self.assertEqual(policy['revision'], 0)
        for cat_key in ('vision_ocr', 'report_analysis', 'report_history', 'health_context', 'long_term_memory'):
            self.assertFalse(policy['categories'][cat_key]['granted'])
            self.assertFalse(policy['categories'][cat_key]['active'])

        # Secondary categories cannot be enabled without report_analysis
        bad_dep = self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {
                'vision_ocr': False,
                'report_analysis': False,
                'report_history': True,
                'health_context': False,
                'long_term_memory': False,
            },
            'model_destination': DESTINATION,
        })
        self.assertEqual(bad_dep.status_code, 422)

        # Stale revision rejected with 409
        stale = self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 99,
            'categories': {'report_analysis': True},
            'model_destination': DESTINATION,
        })
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()['detail']['code'], 'ai_consent_changed')

    def test_02_standing_reuse_across_conversations_and_new_data(self):
        rep1 = self.seed_confirmed_report(date_str='2026-02-01', ldl_val='3.45')
        updated = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {
                'vision_ocr': True,
                'report_analysis': True,
                'report_history': True,
                'health_context': False,
                'long_term_memory': False,
            },
            'model_destination': DESTINATION,
            'ocr_destination': OCR_DESTINATION,
        }))
        self.assertEqual(updated['mode'], 'standing')
        self.assertEqual(updated['revision'], 1)
        self.assertTrue(updated['categories']['report_analysis']['active'])
        self.assertTrue(updated['categories']['report_history']['active'])
        self.assertFalse(updated['categories']['health_context']['active'])

        # Conversation 1: direct send with standing_consent_revision (no confirmed_scope_digest needed)
        conv1 = self.create_chat()
        res1 = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv1,
            'content': '请帮我看看这份报告的血脂情况',
            'report_ids': [rep1],
            'model_destination': DESTINATION,
            'include_report_history': True,
            'include_health_context': False,
            'include_long_term_memory': False,
            'standing_consent_revision': 1,
        }))
        ans1 = next(m for m in res1['messages'] if m['role'] == 'assistant')
        self.assertIn('outbound_manifest', ans1)
        self.assertEqual(ans1['outbound_manifest']['authorization_mode'], 'standing')
        self.assertEqual(ans1['outbound_manifest']['destination'], DESTINATION)

        # Add a brand new indicator observation and a brand new report
        self.fixture.accept(self.client.post(self.path() + '/observations', json={
            'code': 'ldl', 'value': 3.72, 'measured_at': '2026-03-15T08:30',
            'condition': '空腹', 'note': '复查',
        }))
        rep2 = self.seed_confirmed_report(date_str='2026-03-20', ldl_val='3.68')

        # Conversation 2 (new conversation!): reuses standing authorization directly without re-prompting
        conv2 = self.create_chat()
        res2 = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv2,
            'content': '结合历次指标看看最新这份报告的低密度脂蛋白变化',
            'report_ids': [rep2],
            'model_destination': DESTINATION,
            'include_report_history': True,
            'include_health_context': False,
            'include_long_term_memory': False,
            'standing_consent_revision': 1,
        }))
        ans2 = next(m for m in res2['messages'] if m['role'] == 'assistant')
        self.assertEqual(ans2['outbound_manifest']['authorization_mode'], 'standing')
        self.assertTrue(any(r['id'] == rep2 for r in ans2['outbound_manifest']['reports']))

    def test_03_exceeding_category_blocked_and_memory_separated_from_facts(self):
        # Seed both a confirmed structured HealthFact and a legacy HealthMemory
        self.fixture.accept(self.client.post(self.path() + '/health-facts', json={
            'kind': 'history',
            'record_type': 'reported_history',
            'data': {'name': '原发性高胆固醇血症'},
            'source': {'kind': 'self_report'},
            'confirm': True,
        }))
        self.fixture.accept(self.client.post(self.path() + '/memories', json={
            'category': 'preference',
            'content': '平时晚餐习惯少油清淡饮食',
            'confirmed': True,
            'use_in_model': False,
        }))

        # Grant ONLY report_analysis (no history, no health_context, no long_term_memory)
        policy = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {
                'vision_ocr': False,
                'report_analysis': True,
                'report_history': False,
                'health_context': False,
                'long_term_memory': False,
            },
            'model_destination': DESTINATION,
        }))
        rev = policy['revision']
        conv = self.create_chat()

        for extra_field in ('include_report_history', 'include_health_context', 'include_long_term_memory'):
            payload = {
                'conversation_id': conv,
                'content': '日常饮食需要注意什么？',
                'report_ids': [],
                'model_destination': DESTINATION,
                'include_report_history': False,
                'include_health_context': False,
                'include_long_term_memory': False,
                'standing_consent_revision': rev,
            }
            payload[extra_field] = True
            blocked = self.client.post(self.path() + '/assistant/messages', json=payload)
            self.assertEqual(blocked.status_code, 409, extra_field)
            self.assertEqual(blocked.json()['detail']['code'], 'ai_scope_unconsented')

        # Now grant health_context=True, keeping long_term_memory=False
        policy2 = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': rev,
            'categories': {
                'vision_ocr': False,
                'report_analysis': True,
                'report_history': False,
                'health_context': True,
                'long_term_memory': False,
            },
            'model_destination': DESTINATION,
        }))
        res_ctx = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv,
            'content': '结合我的高胆固醇血症档案，平时饮食要注意什么？',
            'report_ids': [],
            'model_destination': DESTINATION,
            'include_report_history': False,
            'include_health_context': True,
            'include_long_term_memory': False,
            'standing_consent_revision': policy2['revision'],
        }))
        ans_ctx = next(m for m in res_ctx['messages'] if m['role'] == 'assistant')
        self.assertTrue(ans_ctx['outbound_manifest']['structured_facts'])
        self.assertEqual(ans_ctx['outbound_manifest']['text_memories'], [])

        # Finally enable long_term_memory=True with authorize_existing_memories=True
        policy3 = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': policy2['revision'],
            'categories': {
                'vision_ocr': False,
                'report_analysis': True,
                'report_history': False,
                'health_context': True,
                'long_term_memory': True,
            },
            'model_destination': DESTINATION,
            'authorize_existing_memories': True,
        }))
        self.assertEqual(policy3['memory_stats']['model_consented'], 1)
        res_mem = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv,
            'content': '结合我的饮食偏好记忆和高胆固醇血症档案给个晚餐建议',
            'report_ids': [],
            'model_destination': DESTINATION,
            'include_report_history': False,
            'include_health_context': True,
            'include_long_term_memory': True,
            'standing_consent_revision': policy3['revision'],
        }))
        ans_mem = next(m for m in res_mem['messages'] if m['role'] == 'assistant')
        self.assertTrue(any('少油清淡' in item for item in ans_mem['outbound_manifest']['text_memories']))

    def test_04_member_subject_isolation_and_cross_family_protection(self):
        # Authorize self.own only; self.father remains unconfigured
        own_policy = self.fixture.accept(self.client.put(self.path(self.own) + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {'report_analysis': True},
            'model_destination': DESTINATION,
        }))
        father_conv = self.create_chat(self.father)
        father_res = self.client.post(self.path(self.father) + '/assistant/messages', json={
            'conversation_id': father_conv,
            'content': '血脂偏高平时怎么运动？',
            'report_ids': [],
            'model_destination': DESTINATION,
            'standing_consent_revision': own_policy['revision'],
        })
        self.assertEqual(father_res.status_code, 409)
        self.assertEqual(father_res.json()['detail']['code'], 'ai_consent_changed')

        # Cross-family account cannot read, modify, or revoke self.own's AI privacy settings
        _, stranger_user = self.fixture.new_account()
        stranger_client = TestClient(self.health.app)
        self.addCleanup(stranger_client.close)
        self.fixture.accept(sign_in(stranger_client, stranger_user, 'Health2026!'))

        for resp in (
            stranger_client.get(self.path(self.own) + '/ai-privacy'),
            stranger_client.put(self.path(self.own) + '/ai-privacy', json={
                'mode': 'standing', 'revision': 0, 'categories': {'report_analysis': True},
                'model_destination': DESTINATION,
            }),
            stranger_client.post(self.path(self.own) + '/ai-privacy/revoke', json={}),
        ):
            self.assertIn(resp.status_code, (403, 404), resp.text)

    def test_05_service_destination_change_and_revocation(self):
        policy = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {'report_analysis': True, 'long_term_memory': True},
            'model_destination': DESTINATION,
        }))
        conv = self.create_chat()

        # Simulate receiving service change -> active becomes False and standing request returns 409
        with mock.patch.object(
            self.health, 'model_configuration',
            return_value=('isolated-key', 'deepseek-chat', ALT_DESTINATION),
        ):
            changed_view = self.fixture.accept(self.client.get(self.path() + '/ai-privacy'))
            self.assertTrue(changed_view['categories']['report_analysis']['destination_changed'])
            self.assertFalse(changed_view['categories']['report_analysis']['active'])

            changed_send = self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv,
                'content': '血压正常范围是多少？',
                'report_ids': [],
                'model_destination': ALT_DESTINATION,
                'standing_consent_revision': policy['revision'],
            })
            self.assertEqual(changed_send.status_code, 409)
            self.assertEqual(changed_send.json()['detail']['code'], 'model_destination_changed')

        # Explicit revocation immediately invalidates standing revision
        revoked = self.fixture.accept(self.client.post(self.path() + '/ai-privacy/revoke', json={
            'clear_memory_destinations': True,
        }))
        self.assertEqual(revoked['mode'], 'confirm_each')
        self.assertTrue(revoked['revoked_at'])
        self.assertFalse(revoked['categories']['report_analysis']['active'])

        after_revoke = self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv,
            'content': '血压正常范围是多少？',
            'report_ids': [],
            'model_destination': DESTINATION,
            'standing_consent_revision': policy['revision'],
        })
        self.assertEqual(after_revoke.status_code, 409)
        self.assertEqual(after_revoke.json()['detail']['code'], 'ai_consent_changed')

    def test_06_standing_upload_ocr_and_auto_analysis(self):
        conv = self.create_chat()

        # 1. Without standing consent, passing standing_consent_revision=1 is rejected with 409
        unauth_upload = self.client.post(
            f'{self.path()}/reports?source=chat&batch=true&conversation_id={conv}&analysis=auto',
            files=[('file', ('report-a.png', io.BytesIO(TINY_PNG), 'image/png'))],
            data={
                'content': '请解读这份报告',
                'upload_token': 'a' * 36,
                'ocr_destination': OCR_DESTINATION,
                'standing_consent_revision': '1',
            },
        )
        self.assertEqual(unauth_upload.status_code, 409)

        # 2. Grant vision_ocr ONLY (report_analysis=False) -> OCR alone succeeds, analysis=auto rejected with 409
        ocr_only = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': 0,
            'categories': {'vision_ocr': True, 'report_analysis': False},
            'ocr_destination': OCR_DESTINATION,
        }))
        exceed_purpose = self.client.post(
            f'{self.path()}/reports?source=chat&batch=true&conversation_id={conv}&analysis=auto',
            files=[('file', ('report-b.png', io.BytesIO(TINY_PNG), 'image/png'))],
            data={
                'content': '请解读这份报告',
                'upload_token': 'b' * 36,
                'ocr_destination': OCR_DESTINATION,
                'standing_consent_revision': str(ocr_only['revision']),
            },
        )
        self.assertEqual(exceed_purpose.status_code, 409)
        self.assertEqual(exceed_purpose.json()['detail']['code'], 'ai_scope_unconsented')

        # 3. Grant vision_ocr + report_analysis -> direct upload + OCR + auto analysis succeeds!
        both = self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'standing',
            'revision': ocr_only['revision'],
            'categories': {'vision_ocr': True, 'report_analysis': True},
            'model_destination': DESTINATION,
            'ocr_destination': OCR_DESTINATION,
        }))
        ok_upload = self.fixture.accept(self.client.post(
            f'{self.path()}/reports?source=chat&batch=true&conversation_id={conv}&analysis=auto',
            files=[('file', ('report-c.png', io.BytesIO(TINY_PNG), 'image/png'))],
            data={
                'content': '请解读这份报告的主要发现',
                'upload_token': 'c' * 36,
                'ocr_destination': OCR_DESTINATION,
                'standing_consent_revision': str(both['revision']),
            },
        ))
        self.assertEqual(len(ok_upload['reports']), 1)
        msgs = self.fixture.accept(
            self.client.get(f'{self.path()}/assistant/messages?conversation_id={conv}')
        )
        self.assertTrue(any(m.get('mode') == 'report_auto_upload' for m in msgs))
        self.assertTrue(any(m.get('auto_analysis') in ('recognizing', 'queued', 'processing') for m in msgs))

    def test_07_confirm_each_scope_digest_and_zero_schema_drift(self):
        conv = self.create_chat()
        preview = self.fixture.accept(self.client.post(self.path() + '/health-context/preview', json={
            'query': '日常运动建议有哪些？',
            'conversation_id': conv,
            'report_ids': [],
            'include_report_history': False,
            'include_health_context': False,
            'model_destination': DESTINATION,
            'outbound_preview': True,
        }))
        self.assertTrue(preview['scope_digest'])

        # Tampered scope_digest in confirm_each mode still triggers 409 outbound_scope_changed
        tampered = self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv,
            'content': '日常运动建议有哪些？',
            'report_ids': [],
            'model_destination': DESTINATION,
            'confirmed_scope_digest': '0' * 64,
        })
        self.assertEqual(tampered.status_code, 409)
        self.assertEqual(tampered.json()['detail']['code'], 'outbound_scope_changed')

        # Matching scope_digest succeeds with authorization_mode == 'confirmed_once'
        ok = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv,
            'content': '日常运动建议有哪些？',
            'report_ids': [],
            'model_destination': DESTINATION,
            'confirmed_scope_digest': preview['scope_digest'],
        }))
        ans = next(m for m in ok['messages'] if m['role'] == 'assistant')
        self.assertEqual(ans['outbound_manifest']['authorization_mode'], 'confirmed_once')
        self.assertEqual(ans['outbound_manifest']['scope_digest'], preview['scope_digest'])

        # Persist AI privacy row and verify it cannot be misused as a lifestyle draft & 0 schema drift
        self.fixture.accept(self.client.put(self.path() + '/ai-privacy', json={
            'mode': 'local_only',
            'revision': 0,
            'categories': {},
        }))
        with self.health.Session(self.health.engine) as db:
            consent_row = db.scalar(select(self.health.LifestyleDraft).where(
                self.health.LifestyleDraft.member_id == self.own,
                self.health.LifestyleDraft.state == 'ai_privacy',
            ))
            self.assertIsNotNone(consent_row)
            draft_id = consent_row.id

        misuse = self.client.post(f'{self.path()}/lifestyle/{draft_id}/confirm', json={
            'action_ids': ['act-1'],
            'start': '2026-12-10',
        })
        self.assertEqual(misuse.status_code, 404)

        plan = migrate_family_health.schema_plan(
            self.health.engine, version=migrate_family_health.STAGE_THREE_B,
        )
        self.assertEqual(plan['additive_tables'], [])
        self.assertEqual(plan['unplanned_missing'], [])
        self.assertEqual(plan['unmodeled_tables'], [])
        self.assertEqual(plan['column_differences'], {})


if __name__ == '__main__':
    main()
