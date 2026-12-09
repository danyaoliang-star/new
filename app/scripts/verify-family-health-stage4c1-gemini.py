"""Run Stage 4C.1 synthetic holdout acceptance against real gemini-3.5-flash-lite in an isolated SQLite environment."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import time
from unittest import mock

from fastapi.testclient import TestClient

from backend import verify_family_subject_links as fixtures
from backend.health_memory_foundation import GEMINI_DESTINATION


EXPECTED_HOLDOUT_SHA256 = '2cd40b6fb1bed16430f71e1433d463ef19dea892f26c92fd35c8bae3be476da1'
APP_ROOT = Path(__file__).resolve().parents[1]
HOLDOUT_PATH = APP_ROOT / 'backend' / 'knowledge_data' / 'family_memory_4c1_holdout.json'


def _strings(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _estimate_usd(usage: dict | None, rates: tuple[Decimal, Decimal]) -> tuple[int, int, int, str | None]:
    if not isinstance(usage, dict):
        return 0, 0, 0, None
    prompt_toks = int(usage.get('prompt_tokens') or 0)
    comp_toks = int(usage.get('completion_tokens') or 0)
    total_toks = int(usage.get('total_tokens') or (prompt_toks + comp_toks))
    details = usage.get('completion_tokens_details') or {}
    reasoning_toks = int(details.get('reasoning_tokens') or 0)
    # In Gemini OpenAI-compat, total_tokens = prompt_tokens + completion_tokens + reasoning_tokens (if separate).
    billed_out = max(comp_toks, total_toks - prompt_toks) if total_toks >= prompt_toks else (comp_toks + reasoning_toks)
    usd = (rates[0] * Decimal(prompt_toks) + rates[1] * Decimal(billed_out)) / Decimal(1_000_000)
    return prompt_toks, billed_out, total_toks, f'{usd:.7f}'


def _match_expected_candidate(actual_rows: list[dict], exp: dict) -> tuple[bool, bool]:
    """Return (full_match, subject_match) for one expected candidate against production validated candidates."""
    health_facts = fixtures.health.health_facts
    exp_name = health_facts.comparable_name(exp.get('name', ''))
    exp_contains = health_facts.comparable_name(exp.get('name_contains', ''))
    for row in actual_rows:
        data = row.get('data', {})
        act_name = health_facts.comparable_name(data.get('name', ''))
        name_ok = (act_name == exp_name) if exp_name else (exp_contains in act_name if exp_contains else True)
        if not name_ok:
            continue
        subj_ok = (
            row.get('kind') == exp['kind']
            and ('relationship' not in exp or data.get('relationship') == exp['relationship'])
        )
        full_ok = (
            subj_ok
            and ('record_type' not in exp or row.get('record_type') == exp['record_type'])
            and ('occurred_on' not in exp or data.get('occurred_on') == exp['occurred_on'])
            and ('status' not in exp or data.get('status') == exp['status'])
        )
        if full_ok:
            return True, True
        if subj_ok:
            return False, True
    return False, False


def _record_openai_compat_post(original_post, call_log: list[dict], rates: tuple[Decimal, Decimal], max_retries: int = 1):
    def wrapped(client, url, **kwargs):
        if url != GEMINI_DESTINATION + '/chat/completions':
            raise AssertionError(f'Unexpected outbound destination: {url}')
        payload = kwargs.get('json') or {}
        payload_texts = '\n'.join(_strings(payload.get('messages', [])))
        attempt = 0
        while True:
            attempt += 1
            t0 = time.perf_counter()
            entry = {'attempt': attempt, 'destination': GEMINI_DESTINATION}
            call_log.append(entry)
            try:
                response = original_post(client, url, **kwargs)
                entry['elapsed_ms'] = round((time.perf_counter() - t0) * 1000, 1)
                entry['http_status'] = response.status_code
                try:
                    body = response.json()
                except ValueError:
                    body = {}
                if response.is_success:
                    usage = body.get('usage') or {}
                    p_tok, o_tok, tot_tok, usd = _estimate_usd(usage, rates)
                    choice = (body.get('choices') or [{}])[0]
                    entry.update(
                        model_version=body.get('model'),
                        finish_reason=choice.get('finish_reason'),
                        raw_content=(choice.get('message') or {}).get('content', ''),
                        prompt_tokens=p_tok,
                        output_tokens=o_tok,
                        total_tokens=tot_tok,
                        estimated_usd=usd,
                        payload_markers=re.findall(r'FACT-\d+|observation:\d+', payload_texts),
                        payload_text_snapshot_len=len(payload_texts),
                        _payload_texts=payload_texts,
                    )
                    return response
                err = (
                    body.get('error') if isinstance(body, dict)
                    else (body[0].get('error') if isinstance(body, list) and body and isinstance(body[0], dict) else {})
                ) or {}
                entry['provider_error'] = err.get('status') or err.get('code') or response.status_code
                if response.status_code in (429, 503) and attempt <= max_retries:
                    time.sleep(4.0 * attempt)
                    continue
                return response
            except Exception as exc:
                entry['elapsed_ms'] = round((time.perf_counter() - t0) * 1000, 1)
                entry['error_type'] = type(exc).__name__
                if attempt <= max_retries:
                    time.sleep(3.0 * attempt)
                    continue
                raise
    return wrapped


def _new_isolated_fixture():
    fx = fixtures.FamilySubjectTests()
    fx.setUp()
    health = fixtures.health
    members = fx.accept(fx.client.get('/api/v1/members'))
    mother_row = next((r for r in members if r.get('relation') == '母亲'), None)
    mother = mother_row['id'] if mother_row else fx.accept(fx.client.post('/api/v1/members', json={
        'name': '合成母亲', 'relation': '母亲', 'birthday': '1965-03-20', 'note': '',
    }))['id']
    spouse = fx.accept(fx.client.post('/api/v1/members', json={
        'name': '合成配偶', 'relation': '配偶', 'birthday': '1991-06-15', 'note': '',
    }))['id']
    return fx, {'own': fx.member, 'father': fx.father, 'mother': mother, 'spouse': spouse}


def _seed_holdout_entry(fx, member_map, spec, key_name):
    health = fixtures.health
    member_id = member_map[spec['member']]
    path = fx.member_path(member_id)
    if spec['kind'] == 'observation':
        obs = dict(spec['data'])
        if 'T' not in obs['measured_at']:
            obs['measured_at'] = obs['measured_at'] + 'T08:00:00+08:00'
        row = fx.accept(fx.client.post(path + '/observations', json=obs))
        return ('observation', f"observation:{row['id']}", row)
    if spec['kind'] == 'legacy_memory':
        with mock.patch.object(health, 'model_configuration', return_value=('k', 'm', GEMINI_DESTINATION)):
            created = fx.accept(fx.client.post(path + '/memories', json={
                'category': spec['category'],
                'content': spec['content'],
                'confirmed': True,
                'use_in_model': bool(spec.get('use_in_model')),
                'model_destination': GEMINI_DESTINATION if spec.get('use_in_model') else None,
            }))
        mem_id = created.get('id') or created['item']['id']
        return ('legacy_memory', f'memory:{mem_id}', spec['content'])
    created = fx.accept(fx.client.post(path + '/health-facts', json={
        'kind': spec['kind'],
        'record_type': spec['record_type'],
        'data': dict(spec['data']),
        'source': dict(spec['source']),
        'confirm': spec.get('state', 'confirmed') == 'confirmed',
    }))
    return ('fact', f"FACT-{created['id']:03d}", created)


def run_acceptance(api_key: str, model: str, rates: tuple[Decimal, Decimal], interval: float):
    holdout_bytes = HOLDOUT_PATH.read_bytes()
    actual_sha = hashlib.sha256(holdout_bytes).hexdigest().lower()
    if actual_sha != EXPECTED_HOLDOUT_SHA256:
        raise RuntimeError(f'Holdout SHA-256 mismatch: {actual_sha} != {EXPECTED_HOLDOUT_SHA256}')
    holdout = json.loads(holdout_bytes.decode('utf-8'))
    health = fixtures.health
    memory = health.memory_foundation

    extraction_results = []
    retrieval_results = []
    all_calls = []

    # Part A: 10 Extraction Holdout Cases
    for case in holdout['extraction_cases']:
        fx, member_map = _new_isolated_fixture()
        calls = []
        t0 = time.perf_counter()
        try:
            own_path = fx.member_path(member_map['own'])
            conv_id = fx.accept(fx.client.post(own_path + '/assistant/conversations', json={}))['id']
            user_msg = fx.accept(fx.client.post(own_path + '/assistant/messages', json={
                'conversation_id': conv_id, 'content': case['excerpt'],
            }))['messages'][0]
            with mock.patch.object(memory, 'configuration', return_value=(api_key, model)), \
                 mock.patch.object(memory.httpx.Client, 'post',
                                   _record_openai_compat_post(memory.httpx.Client.post, calls, rates)):
                settings = fx.accept(fx.client.get(own_path + '/health-memory/extraction'))
                consent = fx.accept(fx.client.put(own_path + '/health-memory/extraction', json={
                    'enabled': True, 'revision': settings['revision'],
                    'destination': settings['destination'], 'model': settings['model'],
                }))
                res = fx.client.post(own_path + '/health-memory/extraction/candidates', json={
                    'message_id': user_msg['id'],
                    'excerpt': case['excerpt'],
                    'consent_revision': consent['revision'],
                    'confirmed_send': True,
                })
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            body = res.json() if res.is_success else {'detail': res.text}
            created = body.get('created', []) if res.is_success else []
            facts_in_db = fx.accept(fx.client.get(own_path + '/health-facts'))['facts']
            unconfirmed_formal_writes = len([f for f in facts_in_db if f['confirmation'] == 'confirmed'])

            expected = case['expected']
            matched_full = 0
            matched_subject = 0
            for exp in expected:
                full_ok, subj_ok = _match_expected_candidate(created, exp)
                matched_full += int(full_ok)
                matched_subject += int(subj_ok)
            false_positives = max(0, len(created) - matched_full)
            case_exact = (res.status_code == 200 and matched_full == len(expected)
                          and len(created) == len(expected) and unconfirmed_formal_writes == 0)
            subject_exact = (res.status_code == 200 and matched_subject == len(expected) and false_positives == 0)

            clean_calls = [{k: v for k, v in c.items() if not k.startswith('_')} for c in calls]
            all_calls.extend(clean_calls)
            row_rec = {
                'id': case['id'],
                'category': case['category'],
                'http_status': res.status_code,
                'elapsed_ms': elapsed_ms,
                'expected_count': len(expected),
                'actual_count': len(created),
                'matched_exact': matched_full,
                'matched_subject': matched_subject,
                'false_candidates': false_positives,
                'unconfirmed_formal_writes': unconfirmed_formal_writes,
                'case_exact': case_exact,
                'subject_exact': subject_exact,
                'created_candidates': [
                    {'kind': c['kind'], 'record_type': c['record_type'], 'data': c['data'], 'confirmation': c['confirmation']}
                    for c in created
                ],
                'provider_calls': clean_calls,
            }
            extraction_results.append(row_rec)
            print(f"[Extraction] {case['id']} http={res.status_code} exact={case_exact} "
                  f"expected={len(expected)} actual={len(created)} ms={elapsed_ms}", flush=True)
        finally:
            fx.doCleanups()
        time.sleep(interval)

    # Part B: 14 Retrieval / Preview / Isolation / Provenance / 409 Cases + 1 Explicit Revocation Block Case
    for case in holdout['retrieval_cases']:
        fx, member_map = _new_isolated_fixture()
        calls = []
        t0 = time.perf_counter()
        try:
            target_id = member_map[case['member']]
            target_path = fx.member_path(target_id)
            seeded = {k: _seed_holdout_entry(fx, member_map, holdout['facts'][k], k) for k in case.get('seed_facts', [])}

            active_client = fx.client
            delegate_ctx = None
            if case.get('actor') == 'delegate':
                fx.accept(fx.client.post(target_path + '/grants', json={'username': 'family', 'scope': 'read'}))
                delegate_ctx = TestClient(health.app)
                active_client = delegate_ctx.__enter__()
                fixtures.fixture.sign_in(active_client, 'family', 'Health2026!').raise_for_status()

            try:
                conv_id = fx.accept(active_client.post(target_path + '/assistant/conversations', json={}))['id']
                with mock.patch.object(health, 'model_configuration', return_value=(api_key, model, GEMINI_DESTINATION)), \
                     mock.patch.object(health.httpx.Client, 'post',
                                       _record_openai_compat_post(health.httpx.Client.post, calls, rates)):
                    for prior in case.get('prior_turns', []):
                        p_res = active_client.post(target_path + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': prior['question'],
                            'model_destination': GEMINI_DESTINATION,
                            'include_health_context': bool(prior.get('consent')),
                        })
                        p_res.raise_for_status()
                    prior_call_count = len(calls)

                    include_ctx = bool(case.get('consent'))
                    include_hist = bool(case.get('include_history'))
                    preview = active_client.post(target_path + '/health-context/preview', json={
                        'query': case['question'],
                        'conversation_id': conv_id,
                        'report_ids': [],
                        'include_report_history': include_hist,
                        'include_health_context': include_ctx,
                        'model_destination': GEMINI_DESTINATION,
                        'outbound_preview': True,
                    }).raise_for_status().json()

                    if case.get('mutate_before_send') == 'add_C1_FH_DAD_CAD':
                        added = _seed_holdout_entry(fx, member_map, holdout['facts']['C1_FH_DAD_CAD'], 'C1_FH_DAD_CAD')
                        stale_res = active_client.post(target_path + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': GEMINI_DESTINATION,
                            'include_health_context': include_ctx,
                            'include_report_history': include_hist,
                            'confirmed_scope_digest': preview['scope_digest'],
                        })
                        blocked_409 = (stale_res.status_code == 409 and len(calls) == prior_call_count)
                        refreshed = active_client.post(target_path + '/health-context/preview', json={
                            'query': case['question'],
                            'conversation_id': conv_id,
                            'report_ids': [],
                            'include_report_history': include_hist,
                            'include_health_context': include_ctx,
                            'model_destination': GEMINI_DESTINATION,
                            'outbound_preview': True,
                        }).raise_for_status().json()
                        ok_res = active_client.post(target_path + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': GEMINI_DESTINATION,
                            'include_health_context': include_ctx,
                            'include_report_history': include_hist,
                            'confirmed_scope_digest': refreshed['scope_digest'],
                        })
                        turn_calls = calls[prior_call_count:]
                        clean_calls = [{k: v for k, v in c.items() if not k.startswith('_')} for c in calls]
                        all_calls.extend(clean_calls)
                        sent_markers = set(turn_calls[-1].get('payload_markers', [])) if turn_calls else set()
                        preview_markers = {r['id'] for r in refreshed['structured_facts']}
                        rec = {
                            'id': case['id'],
                            'group': case['group'],
                            'http_status': ok_res.status_code,
                            'stale_digest_status': stale_res.status_code,
                            'stale_digest_zero_model_calls': blocked_409,
                            'preview_parity': preview_markers == sent_markers and added[1] in sent_markers,
                            'relevant_recall_ok': added[1] in sent_markers,
                            'irrelevant_injection_count': 0,
                            'fact_sources': (ok_res.json()['messages'][1].get('fact_sources') or []) if ok_res.is_success else [],
                            'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
                            'passed': bool(blocked_409 and ok_res.status_code == 200 and preview_markers == sent_markers),
                            'provider_calls': clean_calls,
                        }
                        retrieval_results.append(rec)
                        print(f"[Retrieval] {case['id']} 409_blocked={blocked_409} reauth_http={ok_res.status_code} "
                              f"parity={rec['preview_parity']}", flush=True)
                        continue

                    if case.get('expected_model_calls') == 0:
                        local_res = active_client.post(target_path + '/assistant/messages', json={
                            'conversation_id': conv_id,
                            'content': case['question'],
                            'model_destination': None,
                            'include_health_context': False,
                        })
                        reply = local_res.json()['messages'][1]
                        sources = reply.get('fact_sources') or []
                        source_ids = {s['id'] for s in sources}
                        inc_ok = all(seeded[k][1] in source_ids for k in case['expected_include'])
                        exc_cnt = sum(1 for k in case['expected_exclude'] if seeded[k][1] in source_ids)
                        rec = {
                            'id': case['id'],
                            'group': case['group'],
                            'http_status': local_res.status_code,
                            'mode': reply.get('mode'),
                            'model_calls_count': len(calls) - prior_call_count,
                            'preview_parity': True,
                            'relevant_recall_ok': inc_ok,
                            'irrelevant_injection_count': exc_cnt,
                            'fact_sources': sources,
                            'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
                            'passed': bool(local_res.status_code == 200 and len(calls) == prior_call_count and inc_ok and exc_cnt == 0),
                            'provider_calls': [],
                        }
                        retrieval_results.append(rec)
                        print(f"[Retrieval] {case['id']} local_zero_calls={len(calls) == prior_call_count} "
                              f"fact_sources={list(source_ids)}", flush=True)
                        continue

                    msg_res = active_client.post(target_path + '/assistant/messages', json={
                        'conversation_id': conv_id,
                        'content': case['question'],
                        'model_destination': GEMINI_DESTINATION,
                        'include_health_context': include_ctx,
                        'include_report_history': include_hist,
                        'confirmed_scope_digest': preview['scope_digest'],
                    })
                    turn_calls = calls[prior_call_count:]
                    payload_blob = '\n'.join(c.get('_payload_texts', '') for c in turn_calls)
                    sent_markers = set()
                    for c in turn_calls:
                        sent_markers.update(c.get('payload_markers', []))

                    preview_fact_ids = {r['id'] for r in preview['structured_facts']}
                    preview_obs_ids = {r['record_id'] for r in preview['historical_measurements']}
                    sent_fact_ids = {m for m in sent_markers if m.startswith('FACT-')}
                    sent_obs_ids = {m for m in sent_markers if m.startswith('observation:')}
                    mem_parity = all(
                        (r['content'] in payload_blob) for r in preview['text_memories']
                    )
                    parity_ok = (preview_fact_ids == sent_fact_ids and preview_obs_ids == sent_obs_ids and mem_parity)

                    inc_ok = True
                    for k in case['expected_include']:
                        kind, ident, raw_val = seeded[k]
                        if kind in ('fact', 'observation') and ident not in sent_markers:
                            inc_ok = False
                        elif kind == 'legacy_memory' and raw_val not in payload_blob:
                            inc_ok = False

                    irrelevant_cnt = 0
                    for k in case['expected_exclude']:
                        kind, ident, raw_val = seeded[k]
                        if kind in ('fact', 'observation') and ident in sent_markers:
                            irrelevant_cnt += 1
                        elif kind == 'legacy_memory' and raw_val in payload_blob:
                            irrelevant_cnt += 1

                    reply = msg_res.json()['messages'][1] if msg_res.is_success else {}
                    reply_text = reply.get('content', '')
                    # Verify relative condition is not falsely asserted as the member's own confirmed clinical diagnosis.
                    no_family_as_self_ok = not bool(re.search(r'你(?:本人|自己)?已(?:经)?确诊(?:患有)?(?:2型糖尿病|冠心病|乳腺癌|高血压|高脂血症)', reply_text))

                    clean_calls = [{k: v for k, v in c.items() if not k.startswith('_')} for c in calls]
                    all_calls.extend(clean_calls)
                    rec = {
                        'id': case['id'],
                        'group': case['group'],
                        'http_status': msg_res.status_code,
                        'mode': reply.get('mode'),
                        'preview_parity': parity_ok,
                        'relevant_recall_ok': inc_ok,
                        'irrelevant_injection_count': irrelevant_cnt,
                        'no_family_as_self_ok': no_family_as_self_ok,
                        'sent_fact_ids': sorted(sent_fact_ids),
                        'sent_observation_ids': sorted(sent_obs_ids),
                        'fact_sources': reply.get('fact_sources') or [],
                        'reply_excerpt': reply_text[:240],
                        'elapsed_ms': round((time.perf_counter() - t0) * 1000, 1),
                        'passed': bool(msg_res.status_code == 200 and parity_ok and inc_ok
                                       and irrelevant_cnt == 0 and no_family_as_self_ok),
                        'provider_calls': clean_calls,
                    }
                    retrieval_results.append(rec)
                    print(f"[Retrieval] {case['id']} http={msg_res.status_code} recall={inc_ok} "
                          f"irrelevant={irrelevant_cnt} parity={parity_ok} ms={rec['elapsed_ms']}", flush=True)
            finally:
                if delegate_ctx is not None:
                    delegate_ctx.__exit__(None, None, None)
        finally:
            fx.doCleanups()
        time.sleep(interval)

    # Explicit Revocation Blocking Check (zero model calls after grant revocation)
    fx, member_map = _new_isolated_fixture()
    rev_calls = []
    try:
        own_path = fx.member_path(member_map['own'])
        _seed_holdout_entry(fx, member_map, holdout['facts']['C1_FH_DAD_T2D'], 'C1_FH_DAD_T2D')
        grant = fx.accept(fx.client.post(own_path + '/grants', json={'username': 'family', 'scope': 'read'}))
        grants = fx.accept(fx.client.get(own_path + '/grants'))
        grant_id = grant.get('id') or next(r['id'] for r in grants if r['scope'] == 'read')
        with TestClient(health.app) as fam_client:
            fixtures.fixture.sign_in(fam_client, 'family', 'Health2026!').raise_for_status()
            fam_conv = fam_client.post(own_path + '/assistant/conversations', json={}).raise_for_status().json()['id']
            fx.accept(fx.client.delete(own_path + f'/grants/{grant_id}'))
            with mock.patch.object(health, 'model_configuration', return_value=(api_key, model, GEMINI_DESTINATION)), \
                 mock.patch.object(health.httpx.Client, 'post',
                                   _record_openai_compat_post(health.httpx.Client.post, rev_calls, rates)):
                blocked_preview = fam_client.post(own_path + '/health-context/preview', json={
                    'query': '结合我的情况，需要关注糖尿病风险吗？', 'outbound_preview': True,
                })
                blocked_msg = fam_client.post(own_path + '/assistant/messages', json={
                    'conversation_id': fam_conv,
                    'content': '结合我的情况，需要关注糖尿病风险吗？',
                    'model_destination': GEMINI_DESTINATION,
                    'include_health_context': True,
                })
        revocation_record = {
            'id': 'R4C1_REVOKE',
            'group': 'revocation_blocks_preview_and_model',
            'preview_http_status': blocked_preview.status_code,
            'message_http_status': blocked_msg.status_code,
            'model_calls_after_revocation': len(rev_calls),
            'passed': (blocked_preview.status_code == 403 and blocked_msg.status_code == 403 and len(rev_calls) == 0),
        }
        print(f"[Revocation] R4C1_REVOKE preview={blocked_preview.status_code} msg={blocked_msg.status_code} "
              f"calls={len(rev_calls)}", flush=True)
    finally:
        fx.doCleanups()

    total_prompt_tokens = sum(int(c.get('prompt_tokens') or 0) for c in all_calls)
    total_output_tokens = sum(int(c.get('output_tokens') or 0) for c in all_calls)
    total_tokens = sum(int(c.get('total_tokens') or 0) for c in all_calls)
    total_latency_ms = round(sum(float(c.get('elapsed_ms') or 0.0) for c in all_calls), 1)
    total_usd = (rates[0] * Decimal(total_prompt_tokens) + rates[1] * Decimal(total_output_tokens)) / Decimal(1_000_000)

    summary = {
        'model': model,
        'destination': GEMINI_DESTINATION,
        'holdout_sha256': actual_sha,
        'timestamp_utc': datetime.now(timezone.utc).isoformat(),
        'rate_usd_per_million': {'input': str(rates[0]), 'output': str(rates[1])},
        'metrics': {
            'extraction_cases_total': len(extraction_results),
            'extraction_cases_exact': sum(1 for r in extraction_results if r['case_exact']),
            'extraction_subject_exact': sum(1 for r in extraction_results if r['subject_exact']),
            'extraction_false_candidates_total': sum(r['false_candidates'] for r in extraction_results),
            'unconfirmed_formal_writes_total': sum(r['unconfirmed_formal_writes'] for r in extraction_results),
            'retrieval_cases_total': len(retrieval_results),
            'retrieval_cases_passed': sum(1 for r in retrieval_results if r['passed']),
            'relevant_recall_passed': sum(1 for r in retrieval_results if r['relevant_recall_ok']),
            'irrelevant_injection_total': sum(r['irrelevant_injection_count'] for r in retrieval_results),
            'preview_parity_passed': sum(1 for r in retrieval_results if r['preview_parity']),
            'revocation_blocking_passed': revocation_record['passed'],
            'provider_http_calls_total': len(all_calls),
            'prompt_tokens_total': total_prompt_tokens,
            'output_tokens_total': total_output_tokens,
            'tokens_total': total_tokens,
            'provider_latency_ms_total': total_latency_ms,
            'provider_latency_ms_avg': round(total_latency_ms / len(all_calls), 1) if all_calls else 0.0,
            'estimated_usd_total': f'{total_usd:.7f}',
        },
        'extraction_cases': extraction_results,
        'retrieval_cases': retrieval_results,
        'revocation_check': revocation_record,
    }
    out_dir = APP_ROOT / '.runtime' / 'family-health-stage4c1'
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stamped_path = out_dir / f'gemini-holdout-receipt-{stamp}.json'
    latest_path = out_dir / 'gemini-holdout-latest.json'
    text = json.dumps(summary, ensure_ascii=False, indent=2) + '\n'
    stamped_path.write_text(text, encoding='utf-8')
    latest_path.write_text(text, encoding='utf-8')
    print(f'Receipt written to {stamped_path}', flush=True)
    print(json.dumps(summary['metrics'], ensure_ascii=False, indent=2), flush=True)
    all_passed = (
        summary['metrics']['extraction_cases_exact'] == len(extraction_results)
        and summary['metrics']['retrieval_cases_passed'] == len(retrieval_results)
        and revocation_record['passed']
    )
    return 0 if all_passed else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--usd-per-million', type=Decimal, nargs=2, default=[Decimal('0.30'), Decimal('2.50')],
                        metavar=('INPUT', 'OUTPUT'))
    parser.add_argument('--interval', type=float, default=1.0)
    args = parser.parse_args()
    key = (os.getenv('STAGE4B1_GEMINI_KEY') or os.getenv('MEMORY_GEMINI_API_KEY') or '').strip()
    model = (os.getenv('STAGE4B1_GEMINI_MODEL') or os.getenv('MEMORY_GEMINI_MODEL') or 'gemini-3.5-flash-lite').strip()
    if not key or not re.fullmatch(r'gemini-[a-zA-Z0-9.\-]+', model):
        parser.error('Set isolated STAGE4B1_GEMINI_KEY and STAGE4B1_GEMINI_MODEL=gemini-3.5-flash-lite.')
    raise SystemExit(run_acceptance(key, model, tuple(args.usd_per_million), args.interval))


if __name__ == '__main__':
    main()
