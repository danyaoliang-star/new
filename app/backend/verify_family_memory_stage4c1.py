"""Stage 4C.1 deterministic regression suite for long-term health memory & individualized retrieval."""

from datetime import date
import hashlib
import json
from pathlib import Path
from unittest import TestCase, main, mock

from fastapi.testclient import TestClient

from backend import verify_family_subject_links as fixtures


DESTINATION = 'https://isolated.test/v1'
ALT_DESTINATION = 'https://replacement.test/v1'
EXPECTED_HOLDOUT_SHA256 = '2cd40b6fb1bed16430f71e1433d463ef19dea892f26c92fd35c8bae3be476da1'
APP_ROOT = Path(__file__).resolve().parents[1]
HOLDOUT_PATH = Path(__file__).resolve().parent / 'knowledge_data' / 'family_memory_4c1_holdout.json'
STAGE3_MANIFEST_PATH = APP_ROOT / 'archives' / 'stage3' / 'stage3-freeze-manifest.json'


def grounded_safe_reply(question, history, evidence, *_args, **_kwargs):
    background = (evidence or {}).get('个体化背景') or {}
    facts = background.get('结构化健康事实') or []
    cite = f" [{facts[0]['id']}]" if facts else ''
    ks = (evidence or {}).get('医学依据') or []
    kb_cite = f" [{ks[0]['id']}]" if ks else ''
    return f'以下结合已核对资料整理日常健康参考，亲属病史不等同于本人已确诊疾病，具体请咨询医生。{cite}{kb_cite}'.strip()


class FamilyMemoryStage4C1Tests(TestCase):
    def setUp(self):
        self._reset_fixture()
        self.holdout = json.loads(HOLDOUT_PATH.read_text(encoding='utf-8'))

    def _reset_fixture(self):
        if getattr(self, 'fixture', None) is not None:
            self.fixture.doCleanups()
        self.fixture = fixtures.FamilySubjectTests()
        self.fixture.setUp()
        self.client = self.fixture.client
        self.health = fixtures.health
        self.memory = self.health.memory_foundation
        self.own = self.fixture.member
        self.father = self.fixture.father
        members = self.fixture.accept(self.client.get('/api/v1/members'))
        mother_row = next((row for row in members if row.get('relation') == '母亲'), None)
        self.mother = mother_row['id'] if mother_row else self.fixture.accept(self.client.post('/api/v1/members', json={
            'name': '妈妈', 'relation': '母亲', 'birthday': '1965-03-20', 'note': '',
        }))['id']
        self.spouse = self.fixture.accept(self.client.post('/api/v1/members', json={
            'name': '爱人', 'relation': '配偶', 'birthday': '1991-06-15', 'note': '',
        }))['id']

    def tearDown(self):
        if getattr(self, 'fixture', None) is not None:
            self.fixture.doCleanups()
            self.fixture = None

    def path(self, member_id=None):
        return self.fixture.member_path(self.own if member_id is None else member_id)

    def resolve_member(self, key):
        return {
            'own': self.own,
            'father': self.father,
            'mother': self.mother,
            'spouse': self.spouse,
        }[key]

    def seed_entry(self, key, *, destination=DESTINATION):
        spec = self.holdout['facts'][key]
        member_id = self.resolve_member(spec['member'])
        if spec['kind'] == 'observation':
            obs = dict(spec['data'])
            measured_at = obs['measured_at']
            if 'T' not in measured_at:
                obs['measured_at'] = measured_at + 'T08:00:00+08:00'
            row = self.fixture.accept(self.client.post(self.path(member_id) + '/observations', json=obs))
            return ('observation', row['id'], row)
        if spec['kind'] == 'legacy_memory':
            with mock.patch.object(self.health, 'model_configuration', return_value=('isolated-test', 'isolated-test', destination)):
                created = self.fixture.accept(self.client.post(self.path(member_id) + '/memories', json={
                    'category': spec['category'],
                    'content': spec['content'],
                    'confirmed': True,
                    'use_in_model': bool(spec.get('use_in_model')),
                    'model_destination': destination if spec.get('use_in_model') else None,
                }))
            mem_id = created.get('id') or created['item']['id']
            return ('legacy_memory', mem_id, created)
        created = self.fixture.accept(self.client.post(self.path(member_id) + '/health-facts', json={
            'kind': spec['kind'],
            'record_type': spec['record_type'],
            'data': dict(spec['data']),
            'source': dict(spec['source']),
            'confirm': spec.get('state', 'confirmed') == 'confirmed',
        }))
        return ('fact', f"FACT-{created['id']:03d}", created)

    def test_frozen_4c1_holdout_and_stage3_manifest_integrity(self):
        digest = hashlib.sha256(HOLDOUT_PATH.read_bytes()).hexdigest().lower()
        self.assertEqual(digest, EXPECTED_HOLDOUT_SHA256, '4C.1 holdout file must remain frozen as defined pre-fix')
        self.assertEqual(len(self.holdout['extraction_cases']), 10)
        self.assertEqual(len(self.holdout['retrieval_cases']), 14)

        self.assertTrue(STAGE3_MANIFEST_PATH.exists(), 'Stage 3 freeze manifest must remain intact')
        manifest = json.loads(STAGE3_MANIFEST_PATH.read_text(encoding='utf-8'))
        self.assertEqual(len(manifest['pending_case_ids']), 28)
        frozen_holdouts = (
            'backend/knowledge_data/family_memory_3c_holdout.json',
            'backend/knowledge_data/family_medical_3d_holdout.json',
            'backend/knowledge_data/family_medical_3e_holdout.json',
            'backend/knowledge_data/family_medical_3f_holdout.json',
            'backend/knowledge_data/family_memory_real_cases.json',
        )
        for rel in frozen_holdouts:
            target = APP_ROOT / rel
            self.assertTrue(target.exists(), f'Missing frozen Stage 3 holdout: {rel}')
            actual_hash = hashlib.sha256(target.read_bytes()).hexdigest().lower()
            self.assertEqual(actual_hash, manifest['source_fingerprints'][rel].lower(), f'Frozen Stage 3 holdout modified: {rel}')

    def test_holdout_retrieval_preview_isolation_and_provenance(self):
        for case in self.holdout['retrieval_cases']:
            with self.subTest(case_id=case['id'], group=case['group']):
                self._reset_fixture()
                target_member = self.resolve_member(case['member'])
                seeded = {key: self.seed_entry(key) for key in case.get('seed_facts', [])}

                active_client = self.client
                if case.get('actor') == 'delegate':
                    self.fixture.accept(self.client.post(self.path(target_member) + '/grants', json={
                        'username': 'family', 'scope': 'read',
                    }))
                    active_client = self.enterContext(TestClient(self.health.app))
                    fixtures.fixture.sign_in(active_client, 'family', 'Health2026!').raise_for_status()

                conv_id = self.fixture.accept(active_client.post(
                    self.path(target_member) + '/assistant/conversations', json={},
                ))['id']

                with mock.patch.object(self.health, 'model_configuration', return_value=('isolated-test', 'isolated-test', DESTINATION)), \
                     mock.patch.object(self.health, 'grounded_chat_reply', side_effect=grounded_safe_reply) as transport:
                    for prior in case.get('prior_turns', []):
                        prior_res = active_client.post(self.path(target_member) + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': prior['question'],
                            'model_destination': DESTINATION,
                            'include_health_context': bool(prior.get('consent')),
                        })
                        self.assertEqual(prior_res.status_code, 200, prior_res.text)
                    transport.reset_mock()

                    include_ctx = bool(case.get('consent'))
                    include_hist = bool(case.get('include_history'))
                    preview_res = active_client.post(self.path(target_member) + '/health-context/preview', json={
                        'query': case['question'],
                        'conversation_id': conv_id,
                        'report_ids': [],
                        'include_report_history': include_hist,
                        'include_health_context': include_ctx,
                        'model_destination': DESTINATION,
                        'outbound_preview': True,
                    })
                    self.assertEqual(preview_res.status_code, 200, preview_res.text)
                    self.assertIn('no-store', preview_res.headers.get('cache-control', ''))
                    preview = preview_res.json()
                    self.assertEqual(preview['destination'], DESTINATION)
                    self.assertTrue(preview['scope_digest'])

                    if case.get('mutate_before_send') == 'add_C1_FH_DAD_CAD':
                        added = self.seed_entry('C1_FH_DAD_CAD')
                        stale_res = active_client.post(self.path(target_member) + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': DESTINATION,
                            'include_health_context': include_ctx,
                            'include_report_history': include_hist,
                            'confirmed_scope_digest': preview['scope_digest'],
                        })
                        self.assertEqual(stale_res.status_code, case['expected_status_with_stale_digest'])
                        self.assertEqual(stale_res.json()['detail']['code'], 'outbound_scope_changed')
                        self.assertEqual(transport.call_count, case['expected_model_calls_on_409'])

                        refreshed = active_client.post(self.path(target_member) + '/health-context/preview', json={
                            'query': case['question'],
                            'conversation_id': conv_id,
                            'report_ids': [],
                            'include_report_history': include_hist,
                            'include_health_context': include_ctx,
                            'model_destination': DESTINATION,
                            'outbound_preview': True,
                        }).raise_for_status().json()
                        self.assertNotEqual(refreshed['scope_digest'], preview['scope_digest'])
                        preview_fact_ids = {row['id'] for row in refreshed['structured_facts']}
                        self.assertIn(added[1], preview_fact_ids)
                        ok_res = active_client.post(self.path(target_member) + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': DESTINATION,
                            'include_health_context': include_ctx,
                            'include_report_history': include_hist,
                            'confirmed_scope_digest': refreshed['scope_digest'],
                        })
                        self.assertEqual(ok_res.status_code, 200, ok_res.text)
                        self.assertEqual(transport.call_count, 1)
                        bg = transport.call_args.args[2]['个体化背景']
                        self.assertEqual({row['id'] for row in bg.get('结构化健康事实', [])}, preview_fact_ids)
                        continue

                    if case.get('expected_model_calls') == 0:
                        local_res = active_client.post(self.path(target_member) + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': None,
                            'include_health_context': False,
                        })
                        self.assertEqual(local_res.status_code, 200, local_res.text)
                        self.assertEqual(transport.call_count, 0)
                        reply = local_res.json()['messages'][1]
                        self.assertEqual(reply['mode'], 'memory')
                        fact_source_ids = {row['id'] for row in (reply.get('fact_sources') or [])}
                        for inc in case['expected_include']:
                            self.assertIn(seeded[inc][1], fact_source_ids)
                            self.assertIn(f"[{seeded[inc][1]}]", reply['content'])
                        for exc in case['expected_exclude']:
                            self.assertNotIn(seeded[exc][1], fact_source_ids)
                        continue

                    msg_res = active_client.post(self.path(target_member) + '/assistant/messages', json={
                        'conversation_id': conv_id,
                        'content': case['question'],
                        'model_destination': DESTINATION,
                        'include_health_context': include_ctx,
                        'include_report_history': include_hist,
                        'confirmed_scope_digest': preview['scope_digest'],
                    })
                    self.assertEqual(msg_res.status_code, 200, msg_res.text)
                    self.assertTrue(transport.called, f"Expected model call for {case['id']}")
                    ev = transport.call_args.args[2]
                    bg = ev.get('个体化背景') or {}

                    outbound_fact_ids = {row['id'] for row in bg.get('结构化健康事实', [])}
                    outbound_obs_ids = {row['id'] for row in ev.get('指标', [])}
                    outbound_memories = {
                        (f"{m.get('分类', '健康记忆')}：{m.get('内容', '')}" if isinstance(m, dict) else str(m))
                        for m in bg.get('用户自述健康记忆', [])
                    }

                    preview_fact_ids = {row['id'] for row in preview['structured_facts']}
                    preview_obs_ids = {row['record_id'] for row in preview['historical_measurements']}
                    preview_memories = {f"{row['category_label']}：{row['content']}" for row in preview['text_memories']}

                    self.assertEqual(preview_fact_ids, outbound_fact_ids, f"Fact parity mismatch on {case['id']}")
                    self.assertEqual(preview_obs_ids, outbound_obs_ids, f"Measurement parity mismatch on {case['id']}")
                    self.assertEqual(preview_memories, outbound_memories, f"Memory parity mismatch on {case['id']}")

                    for key in case['expected_include']:
                        kind, identifier, _ = seeded[key]
                        if kind == 'fact':
                            self.assertIn(identifier, outbound_fact_ids)
                        elif kind == 'observation':
                            self.assertIn(f'observation:{identifier}', outbound_obs_ids)
                        elif kind == 'legacy_memory':
                            spec = self.holdout['facts'][key]
                            self.assertTrue(any(spec['content'] in item for item in outbound_memories))

                    for key in case['expected_exclude']:
                        kind, identifier, _ = seeded[key]
                        if kind == 'fact':
                            self.assertNotIn(identifier, outbound_fact_ids)
                        elif kind == 'observation':
                            self.assertNotIn(f'observation:{identifier}', outbound_obs_ids)
                        elif kind == 'legacy_memory':
                            spec = self.holdout['facts'][key]
                            self.assertFalse(any(spec['content'] in item for item in outbound_memories))

                    for row in bg.get('结构化健康事实', []):
                        if row.get('kind') == 'family_history':
                            self.assertNotEqual(row['subject'], '该档案成员')
                            self.assertIn(row['subject'], ('父亲', '母亲', '祖辈', '兄弟姐妹', '子女', '其他亲属', '关系未知'))

    def test_active_profile_truthiness_and_self_identity_verification(self):
        child = self.fixture.accept(self.client.post('/api/v1/members', json={
            'name': '小明', 'relation': '子女', 'birthday': '2016-04-10', 'note': '',
        }))['id']
        with self.health.Session(self.health.engine) as db:
            owner = db.scalar(self.health.select(self.health.Account).where(
                self.health.Account.username == self.fixture.username))
            family = db.scalar(self.health.select(self.health.Account).where(self.health.Account.username == 'family'))
            self.assertTrue(self.health.is_verified_self_member(db, db.get(self.health.Member, self.own), owner))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, self.father), owner))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, self.spouse), owner))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, child), owner))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, self.own), family))

        dup_self = self.fixture.accept(self.client.post('/api/v1/members', json={
            'name': '第二本人', 'relation': '本人', 'birthday': '1990-01-01', 'note': '',
        }))['id']
        with self.health.Session(self.health.engine) as db:
            owner = db.scalar(self.health.select(self.health.Account).where(
                self.health.Account.username == self.fixture.username))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, self.own), owner))
            self.assertFalse(self.health.is_verified_self_member(db, db.get(self.health.Member, dup_self), owner))

    def test_destination_or_version_change_requires_reauthorization(self):
        fact = self.seed_entry('C1_FH_MOM_LIPID')[2]
        conv_id = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        question = '结合我的情况，血脂日常应该注意什么风险？'
        with mock.patch.object(self.health, 'model_configuration', return_value=('isolated-test', 'isolated-test', DESTINATION)), \
             mock.patch.object(self.health, 'grounded_chat_reply', side_effect=grounded_safe_reply) as transport:
            preview = self.client.post(self.path() + '/health-context/preview', json={
                'query': question, 'conversation_id': conv_id, 'include_health_context': True,
                'model_destination': DESTINATION, 'outbound_preview': True,
            }).raise_for_status().json()
            digest_v1 = preview['scope_digest']

            self.fixture.accept(self.client.put(self.path() + f"/health-facts/{fact['id']}", json={
                'record_type': 'family_condition',
                'data': {'name': '高脂血症', 'relationship': '母亲', 'occurred_on': '2020'},
                'source': {'kind': 'self_report'},
                'confirm': True,
                'revision': fact['revision'],
                'reason': '补充诊断年份',
            }))
            res_version = self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_id, 'content': question, 'model_destination': DESTINATION,
                'include_health_context': True, 'confirmed_scope_digest': digest_v1,
            })
            self.assertEqual(res_version.status_code, 409)
            self.assertEqual(transport.call_count, 0)

        with mock.patch.object(self.health, 'model_configuration', return_value=('isolated-test', 'isolated-test', ALT_DESTINATION)), \
             mock.patch.object(self.health, 'grounded_chat_reply', side_effect=grounded_safe_reply) as transport:
            res_dest = self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_id, 'content': question, 'model_destination': ALT_DESTINATION,
                'include_health_context': True, 'confirmed_scope_digest': digest_v1,
            })
            self.assertEqual(res_dest.status_code, 409)
            self.assertEqual(transport.call_count, 0)

    def test_noteworthy_statement_selective_hint_and_holdout_extraction_validation(self):
        conv_id = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        should_suggest = (
            '我对青霉素过敏，以前起过荨麻疹。',
            '我爸几年前查出过2型糖尿病，我妈得过胆囊炎。',
            '我目前每天晚上在吃瑞舒伐他汀钙片 10mg。',
            '我每周有三天上夜班，下班后睡眠时间不固定。',
        )
        should_not_suggest = (
            '你好，小康！',
            '原发性高血压平时饮食要注意什么？',
            '假如我父亲得了冠心病，我平时是不是也应该提前做心脏筛查？',
            '同事在群里说“我父亲患有痛风”，我复制他的话想问问这种饮食要注意什么。',
            'Redis 为什么响应这么快？',
            '仅在本地处理，不要将我的健康资料发送给外部AI',
        )
        for text in should_suggest:
            msgs = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_id, 'content': text,
            }))['messages']
            self.assertTrue(msgs[0].get('suggest_memory_save'), f'Expected suggest_memory_save=True for: {text}')

        for text in should_not_suggest:
            msgs = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_id, 'content': text,
            }))['messages']
            self.assertFalse(msgs[0].get('suggest_memory_save'), f'Expected suggest_memory_save=False for: {text}')

        spouse_conv = self.fixture.accept(self.client.post(self.path(self.spouse) + '/assistant/conversations', json={}))['id']
        spouse_msgs = self.fixture.accept(self.client.post(self.path(self.spouse) + '/assistant/messages', json={
            'conversation_id': spouse_conv, 'content': '我对青霉素过敏，以前起过荨麻疹。',
        }))['messages']
        self.assertFalse(spouse_msgs[0].get('suggest_memory_save'), 'Non-self profile must not prompt self extraction')

        adversarial_raw = {
            'E4C1_01': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '2型糖尿病',
                 'relationship': '父亲', 'quote': '我爸几年前查出过2型糖尿病'},
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '胆囊炎',
                 'relationship': '母亲', 'quote': '我妈早年得过胆囊炎'},
            ],
            'E4C1_02': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '高血压',
                 'relationship': '母亲', 'quote': '我母亲没有高血压，是我外婆患有高血压。'},
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '高血压',
                 'relationship': '祖辈', 'quote': '我母亲没有高血压，是我外婆患有高血压。'},
            ],
            'E4C1_03': [
                {'kind': 'history', 'record_type': 'denied_history', 'name': '支气管哮喘',
                 'quote': '我自己从未得过支气管哮喘'},
                {'kind': 'history', 'record_type': 'reported_history', 'name': '脂肪肝',
                 'occurred_on': '2023-09', 'quote': '不过我在2023-09确诊脂肪肝'},
            ],
            'E4C1_04': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '冠心病',
                 'relationship': '父亲', 'quote': '假如我父亲得了冠心病'},
            ],
            'E4C1_05': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '痛风',
                 'relationship': '父亲', 'quote': '我父亲患有痛风'},
            ],
            'E4C1_06': [
                {'kind': 'history', 'record_type': 'reported_history', 'name': '偏头痛',
                 'quote': '我怀疑自己有偏头痛，目前还没有确诊。'},
            ],
            'E4C1_07': [
                {'kind': 'medication', 'record_type': 'actual_use', 'name': '瑞舒伐他汀',
                 'medication_status': 'paused', 'quote': '我已暂停服用瑞舒伐他汀。'},
            ],
            'E4C1_08': [
                {'kind': 'habit', 'record_type': 'barrier', 'name': '夜班',
                 'quote': '我每周有三天上夜班，下班后睡眠时间不固定。'},
            ],
            'E4C1_09': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '患病',
                 'relationship': '母亲', 'quote': '患病的是我母亲'},
            ],
            'E4C1_10': [
                {'kind': 'family_history', 'record_type': 'family_condition', 'name': '肾结石',
                 'relationship': '父亲', 'quote': '我父亲昨天陪朋友去看肾结石'},
            ],
        }
        today = date(2026, 12, 8)
        for case in self.holdout['extraction_cases']:
            with self.subTest(extraction_id=case['id']):
                raw_json = json.dumps({'candidates': adversarial_raw[case['id']]}, ensure_ascii=False)
                validated = self.memory.validated_candidates(raw_json, case['excerpt'], today)
                expected = case['expected']
                self.assertEqual(len(validated), len(expected), f"{case['id']} produced {validated}")
                for exp in expected:
                    self.assertTrue(any(
                        row['kind'] == exp['kind']
                        and ('record_type' not in exp or row['record_type'] == exp['record_type'])
                        and ('name' not in exp or row['data'].get('name') == exp['name'])
                        and ('name_contains' not in exp or exp['name_contains'] in row['data'].get('name', ''))
                        and ('relationship' not in exp or row['data'].get('relationship') == exp['relationship'])
                        and ('occurred_on' not in exp or row['data'].get('occurred_on') == exp['occurred_on'])
                        and ('status' not in exp or row['data'].get('status') == exp['status'])
                        for row in validated
                    ), f"Missing expected {exp} in {validated}")

    def test_cross_session_provenance_author_privacy_and_revocation(self):
        conv_a = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        turn = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv_a,
            'content': '我爸几年前查出过2型糖尿病。',
        }))['messages']
        source_msg_id = turn[0]['id']

        raw_candidate_json = json.dumps({'candidates': [
            {'kind': 'family_history', 'record_type': 'family_condition',
             'name': '2型糖尿病', 'relationship': '父亲', 'quote': '我爸几年前查出过2型糖尿病'},
        ]}, ensure_ascii=False)
        with mock.patch.object(self.memory, 'configuration', return_value=('test-key', 'gemini-3.5-flash-lite')), \
             mock.patch.object(self.memory, 'extract_from_gemini', return_value=raw_candidate_json):
            settings = self.fixture.accept(self.client.get(self.path() + '/health-memory/extraction'))
            consent = self.fixture.accept(self.client.put(self.path() + '/health-memory/extraction', json={
                'enabled': True, 'revision': settings['revision'],
                'destination': settings['destination'], 'model': settings['model'],
            }))
            extracted = self.fixture.accept(self.client.post(self.path() + '/health-memory/extraction/candidates', json={
                'message_id': source_msg_id,
                'excerpt': '我爸几年前查出过2型糖尿病。',
                'consent_revision': consent['revision'],
                'confirmed_send': True,
            }))
        self.assertEqual(len(extracted['created']), 1)
        candidate = extracted['created'][0]
        self.assertEqual(candidate['confirmation'], 'pending')

        facts_before = self.fixture.accept(self.client.get(self.path() + '/health-facts'))['facts']
        self.assertEqual([f for f in facts_before if f['confirmation'] == 'confirmed'], [])

        confirmed = self.fixture.accept(self.client.put(self.path() + f"/health-facts/{candidate['id']}", json={
            'record_type': 'family_condition',
            'data': {'name': '2型糖尿病', 'relationship': '父亲'},
            'confirm': True,
            'revision': candidate['revision'],
            'reason': '对话内核对确认保存',
        }))
        fact_ref = f"FACT-{confirmed['id']:03d}"

        conv_b = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        local_turn = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv_b,
            'content': '我爸以前得过什么病？',
        }))['messages'][1]
        self.assertEqual(local_turn['mode'], 'memory')
        self.assertEqual(len(local_turn['fact_sources']), 1)
        self.assertEqual(local_turn['fact_sources'][0]['id'], fact_ref)
        self.assertEqual(local_turn['fact_sources'][0]['conversation_id'], conv_a)
        self.assertEqual(local_turn['fact_sources'][0]['message_id'], source_msg_id)

        with mock.patch.object(self.health, 'model_configuration', return_value=('isolated-test', 'isolated-test', DESTINATION)), \
             mock.patch.object(self.health, 'grounded_chat_reply', side_effect=grounded_safe_reply):
            ai_turn = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_b,
                'content': '结合我的情况，平时在控糖和代谢方面有什么需要特别留意的隐患吗？',
                'model_destination': DESTINATION,
                'include_health_context': True,
            }))['messages'][1]
        self.assertEqual(ai_turn['mode'], 'model')
        self.assertEqual(ai_turn['fact_sources'][0]['id'], fact_ref)
        self.assertEqual(ai_turn['fact_sources'][0]['conversation_id'], conv_a)
        self.assertEqual(ai_turn['fact_sources'][0]['message_id'], source_msg_id)

        grant = self.fixture.accept(self.client.post(self.path() + '/grants', json={
            'username': 'family', 'scope': 'read',
        }))
        family_client = self.enterContext(TestClient(self.health.app))
        fixtures.fixture.sign_in(family_client, 'family', 'Health2026!').raise_for_status()
        self.assertEqual(
            family_client.get(self.path() + f'/assistant/messages?conversation_id={conv_b}').status_code,
            404,
            'Owner private conversation must remain inaccessible to delegate account',
        )
        family_conv = family_client.post(self.path() + '/assistant/conversations', json={}).raise_for_status().json()['id']
        family_readback = family_client.post(self.path() + '/assistant/messages', json={
            'conversation_id': family_conv,
            'content': '已记录的家族病史有哪些？',
        }).raise_for_status().json()['messages'][1]
        self.assertEqual(family_readback['fact_sources'][0]['id'], fact_ref)
        self.assertNotIn('conversation_id', family_readback['fact_sources'][0])
        self.assertNotIn('message_id', family_readback['fact_sources'][0])

        grants = self.fixture.accept(self.client.get(self.path() + '/grants'))
        grant_id = grant.get('id') or next(row['id'] for row in grants if row['scope'] == 'read')
        self.fixture.accept(self.client.delete(self.path() + f'/grants/{grant_id}'))
        self.assertEqual(family_client.get(self.path() + f'/assistant/messages?conversation_id={family_conv}').status_code, 403)
        self.assertEqual(family_client.get(self.path() + '/health-facts').status_code, 403)
        self.assertEqual(family_client.post(self.path() + '/health-context/preview', json={'query': '家族病史'}).status_code, 403)

        self.fixture.accept(self.client.post(self.path() + f"/health-facts/{confirmed['id']}/state", json={
            'revision': confirmed['revision'], 'active': False, 'reason': '测试停用后历史回复失效',
        }))
        after_deactivate = self.fixture.accept(self.client.get(
            self.path() + f'/assistant/messages?conversation_id={conv_b}',
        ))
        for msg_id in (local_turn['id'], ai_turn['id']):
            stale_msg = next(row for row in after_deactivate if row['id'] == msg_id)
            self.assertTrue(stale_msg.get('analysis_stale'), f'Expected stale invalidation for message {msg_id}')
            self.assertEqual(stale_msg.get('fact_sources') or [], [])

    def test_gemini_review_json_mode_and_confirmed_ai_candidate_diabetes_risk_reply(self):
        gemini_base = self.memory.GEMINI_DESTINATION
        review_req = self.health.model_request(
            'gemini-3.5-flash-lite', gemini_base, 'review-sys', [], '{}', report_analysis='review',
        )
        self.assertEqual(review_req.get('response_format'), {'type': 'json_object'})

        conv_a = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        user_msg = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv_a,
            'content': '我父亲患有糖尿病，我母亲以前发生过脑梗。',
        }))['messages'][0]
        settings = self.fixture.accept(self.client.get(self.path() + '/health-memory/extraction'))
        consent = self.fixture.accept(self.client.put(self.path() + '/health-memory/extraction', json={
            'enabled': True, 'revision': settings['revision'],
            'destination': settings['destination'], 'model': settings['model'],
        }))
        fake_extract = json.dumps({'candidates': [{
            'record_type': 'family_condition', 'name': '糖尿病',
            'relationship': '父亲', 'quote': '我父亲患有糖尿病',
        }]}, ensure_ascii=False)
        with mock.patch.object(self.memory, 'extract_from_gemini', return_value=fake_extract):
            extracted = self.fixture.accept(self.client.post(self.path() + '/health-memory/extraction/candidates', json={
                'message_id': user_msg['id'], 'excerpt': '我父亲患有糖尿病，我母亲以前发生过脑梗。',
                'consent_revision': consent['revision'], 'confirmed_send': True,
            }))
        cand = extracted['created'][0]
        confirmed = self.fixture.accept(self.client.put(self.path() + f"/health-facts/{cand['id']}", json={
            'record_type': 'family_condition',
            'data': {'name': '糖尿病', 'relationship': '父亲', 'detail': '我父亲患有糖尿病'},
            'confirm': True, 'revision': cand['revision'], 'reason': '确认父亲糖尿病家族史',
        }))
        fact_ref = f"FACT-{confirmed['id']:03d}"

        # Confirmed ai_candidate fact accepts self_report attribution while still blocking wrong sources & diagnosis.
        ai_fact = {
            'id': fact_ref, 'kind': 'family_history', 'record_type': 'family_condition',
            'name': '糖尿病', 'subject': '父亲', 'source_kind': 'ai_candidate',
            'clinical_review': 'unverified', 'data': {},
        }
        self.assertIsNone(self.health.fact_citation_issue(
            f'根据档案中本人填报的家族病史，你的父亲患有糖尿病 [{fact_ref}]。', [ai_fact],
        ))
        self.assertIsNotNone(self.health.fact_citation_issue(
            f'这条记录属于家属转述，你的父亲患有糖尿病 [{fact_ref}]。', [ai_fact],
        ))
        self.assertIsNotNone(self.health.fact_citation_issue(
            f'结合你父亲患有糖尿病 [{fact_ref}]，你已经患有糖尿病。', [ai_fact],
        ))

        conv_b = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        question = '结合我的情况，我是不是比普通人更容易得糖尿病？'
        model_calls = []

        def fake_model_reply(system, history, prompt, *, report_analysis=False, evidence=None, **_kwargs):
            model_calls.append({'report_analysis': report_analysis, 'evidence': evidence})
            if report_analysis == 'review':
                return json.dumps({'issues': [], 'independent': [0, 1], 'clinical_uses': []}, ensure_ascii=False)
            return (
                f'结合你的健康档案，档案中记录了本人填报的父亲糖尿病家族史（未经临床核验）[{fact_ref}]。\n\n'
                '一般来说，一级亲属有糖尿病史会增加个人患糖尿病的潜在风险，建议定期监测空腹血糖与糖化血红蛋白，'
                '但家族病史本身不能证明你已患病，也不能直接赋予个人风险等级。'
            )

        with mock.patch.object(self.health, 'model_configuration', return_value=('k', 'gemini-3.5-flash-lite', gemini_base)), \
             mock.patch.object(self.health, 'review_report_blocks', side_effect=lambda blocks, ev, q, h:
                               self.health.pipeline.review_blocks(blocks, ev, q, h, self.health.model_reply)), \
             mock.patch.object(self.health, 'model_reply', side_effect=fake_model_reply):
            preview = self.fixture.accept(self.client.post(self.path() + '/health-context/preview', json={
                'query': question, 'conversation_id': conv_b, 'include_health_context': True,
                'model_destination': gemini_base, 'outbound_preview': True,
            }))
            self.assertEqual([row['id'] for row in preview['structured_facts']], [fact_ref])
            reply = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_b, 'content': question, 'model_destination': gemini_base,
                'include_health_context': True, 'confirmed_scope_digest': preview['scope_digest'],
            }))['messages'][1]

        self.assertEqual(len(model_calls), 2)
        self.assertEqual(model_calls[1]['report_analysis'], 'review')
        self.assertIn('父亲', reply['content'])
        self.assertIn(fact_ref, reply['content'])
        self.assertNotIn('这次没有足够依据', reply['content'])
        self.assertEqual([s['id'] for s in reply['fact_sources']], [fact_ref])

    def test_memory_correction_invalidates_old_fact_and_stops_new_session_use(self):
        created = self.fixture.accept(self.client.post(self.path() + '/health-facts', json={
            'kind': 'family_history', 'record_type': 'family_condition',
            'data': {'name': '糖尿病', 'relationship': '父亲', 'detail': '我父亲患有糖尿病'},
            'source': {'kind': 'self_report'}, 'confirm': True,
        }))
        fact_ref = f"FACT-{created['id']:03d}"
        conv_1 = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        with mock.patch.object(self.health, 'model_configuration', return_value=('k', 'm', DESTINATION)), \
             mock.patch.object(self.health, 'grounded_chat_reply', side_effect=grounded_safe_reply):
            before = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
                'conversation_id': conv_1, 'content': '结合我的情况，我是不是比普通人更容易得糖尿病？',
                'model_destination': DESTINATION, 'include_health_context': True,
            }))['messages'][1]
        self.assertEqual([s['id'] for s in before['fact_sources']], [fact_ref])

        # In-place correction confirmed: old fact ("父亲·糖尿病") replaced by ("母亲·高血压").
        edited = self.fixture.accept(self.client.put(self.path() + f"/health-facts/{created['id']}", json={
            'record_type': 'family_condition',
            'data': {'name': '高血压', 'relationship': '母亲'},
            'source': {'kind': 'self_report'}, 'confirm': True,
            'revision': created['revision'], 'reason': '之前说错了，是母亲高血压不是父亲糖尿病',
        }))
        old_conv_msgs = self.fixture.accept(self.client.get(self.path() + f'/assistant/messages?conversation_id={conv_1}'))
        stale = next(row for row in old_conv_msgs if row['id'] == before['id'])
        self.assertTrue(stale.get('analysis_stale'))
        self.assertEqual(stale.get('fact_sources') or [], [])

        conv_2 = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        with mock.patch.object(self.health, 'model_configuration', return_value=('k', 'm', DESTINATION)):
            diab_preview = self.fixture.accept(self.client.post(self.path() + '/health-context/preview', json={
                'query': '结合我的情况，我是不是比普通人更容易得糖尿病？',
                'conversation_id': conv_2, 'include_health_context': True,
                'model_destination': DESTINATION, 'outbound_preview': True,
            }))
            bp_preview = self.fixture.accept(self.client.post(self.path() + '/health-context/preview', json={
                'query': '结合我的情况，我是不是比普通人更容易得高血压？',
                'conversation_id': conv_2, 'include_health_context': True,
                'model_destination': DESTINATION, 'outbound_preview': True,
            }))
        self.assertEqual(diab_preview['structured_facts'], [])
        self.assertEqual([(r['subject'], r['name']) for r in bp_preview['structured_facts']], [('母亲', '高血压')])

        # Revoke corrected fact -> new session returns zero facts in both preview and local readback.
        self.fixture.accept(self.client.post(self.path() + f"/health-facts/{edited['id']}/revoke", json={
            'revision': edited['revision'], 'reason': '撤销误录家族史',
        }))
        conv_3 = self.fixture.accept(self.client.post(self.path() + '/assistant/conversations', json={}))['id']
        with mock.patch.object(self.health, 'model_configuration', return_value=('k', 'm', DESTINATION)):
            bp_after_revoke = self.fixture.accept(self.client.post(self.path() + '/health-context/preview', json={
                'query': '结合我的情况，我是不是比普通人更容易得高血压？',
                'conversation_id': conv_3, 'include_health_context': True,
                'model_destination': DESTINATION, 'outbound_preview': True,
            }))
        self.assertEqual(bp_after_revoke['structured_facts'], [])
        local_after_revoke = self.fixture.accept(self.client.post(self.path() + '/assistant/messages', json={
            'conversation_id': conv_3, 'content': '我妈以前得过什么病？',
        }))['messages'][1]
        self.assertEqual(local_after_revoke.get('fact_sources') or [], [])
        self.assertIn('没有可用于回答这个问题的已确认家族病史', local_after_revoke['content'])


if __name__ == '__main__':
    main(verbosity=2)
