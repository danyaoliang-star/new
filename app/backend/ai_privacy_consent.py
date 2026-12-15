"""Per-(account, member) categorized standing AI authorization and server-side outbound verification.

Persists inside the existing `lifestyle_draft` table via a reserved `source_hash` namespace
(`ai_privacy_consent:v1:<account_id>`, `state='ai_privacy'`) so zero database tables or columns are added.
"""

from __future__ import annotations

import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

AI_PRIVACY_CATEGORIES = (
    'vision_ocr',
    'report_analysis',
    'report_history',
    'health_context',
    'long_term_memory',
)

AIPrivacyMode = Literal['standing', 'confirm_each', 'local_only']
AIPrivacyCategory = Literal['vision_ocr', 'report_analysis', 'report_history', 'health_context', 'long_term_memory']

MODEL_BOUND_CATEGORIES = ('report_analysis', 'report_history', 'health_context', 'long_term_memory')


def consent_source_hash(account_id: int) -> str:
    return f'ai_privacy_consent:v1:{int(account_id)}'


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class AIPrivacyCategoriesInput(StrictModel):
    vision_ocr: bool = False
    report_analysis: bool = False
    report_history: bool = False
    health_context: bool = False
    long_term_memory: bool = False


class AIPrivacyUpdateInput(StrictModel):
    mode: AIPrivacyMode
    revision: int = Field(ge=0, strict=True)
    categories: AIPrivacyCategoriesInput = Field(default_factory=AIPrivacyCategoriesInput)
    model_destination: str = Field(default='', max_length=500)
    ocr_destination: str = Field(default='', max_length=500)
    authorize_existing_memories: bool = False


class AIPrivacyRevokeInput(StrictModel):
    clear_memory_destinations: bool = False


def _default_stored_payload() -> dict:
    return {
        'version': 1,
        'mode': 'confirm_each',
        'revision': 0,
        'updated_at': None,
        'revoked_at': None,
        'categories': {
            name: {'granted': False, 'destination': '', 'granted_at': None}
            for name in AI_PRIVACY_CATEGORIES
        },
    }


def load_stored_policy(db, table_cls, member_id: int, account_id: int, *, for_update: bool = False):
    stmt = select(table_cls).where(
        table_cls.member_id == member_id,
        table_cls.source_hash == consent_source_hash(account_id),
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if not row:
        return None, _default_stored_payload()
    try:
        parsed = json.loads(row.result_json or '{}')
    except (ValueError, TypeError):
        parsed = {}
    base = _default_stored_payload()
    if parsed.get('mode') in ('standing', 'confirm_each', 'local_only'):
        base['mode'] = parsed['mode']
    if isinstance(parsed.get('revision'), int) and parsed['revision'] >= 0:
        base['revision'] = parsed['revision']
    base['updated_at'] = parsed.get('updated_at')
    base['revoked_at'] = parsed.get('revoked_at')
    raw_cats = parsed.get('categories') if isinstance(parsed.get('categories'), dict) else {}
    for name in AI_PRIVACY_CATEGORIES:
        entry = raw_cats.get(name) if isinstance(raw_cats.get(name), dict) else {}
        base['categories'][name] = {
            'granted': bool(entry.get('granted')),
            'destination': str(entry.get('destination') or ''),
            'granted_at': entry.get('granted_at'),
        }
    return row, base


def evaluate_policy(stored: dict, *, can_read: bool, can_write: bool,
                    model_configured: bool, model_name: str | None, model_destination: str,
                    ocr_options: list[dict], extra_info: dict | None = None) -> dict:
    mode: AIPrivacyMode = stored['mode']
    available_ocr = {opt['destination']: opt['label'] for opt in (ocr_options or []) if opt.get('destination')}
    categories_out = {}
    for name in AI_PRIVACY_CATEGORIES:
        cat = stored['categories'][name]
        granted = bool(cat.get('granted'))
        bound_dest = str(cat.get('destination') or '')
        if name == 'vision_ocr':
            perm_ok = can_read and can_write
            service_ok = bool(bound_dest and bound_dest in available_ocr)
            live_dest = bound_dest if bound_dest in available_ocr else (ocr_options[0]['destination'] if ocr_options else '')
            dest_changed = bool(granted and bound_dest and bound_dest not in available_ocr)
        else:
            perm_ok = can_read
            service_ok = bool(model_configured and model_destination and bound_dest == model_destination)
            live_dest = model_destination if model_configured else ''
            dest_changed = bool(granted and bound_dest and bound_dest != live_dest)
        active = bool(mode == 'standing' and granted and perm_ok and service_ok)
        categories_out[name] = {
            'granted': granted,
            'active': active,
            'destination': bound_dest,
            'live_destination': live_dest,
            'destination_changed': dest_changed,
            'granted_at': cat.get('granted_at'),
        }
    # Secondary model categories require report_analysis to be active as base outbound channel
    if not categories_out['report_analysis']['active']:
        for dep in ('report_history', 'health_context', 'long_term_memory'):
            categories_out[dep]['active'] = False

    return {
        'mode': mode,
        'has_configured': stored['revision'] > 0,
        'revision': stored['revision'],
        'updated_at': stored['updated_at'],
        'revoked_at': stored['revoked_at'],
        'categories': categories_out,
        'services': {
            'model_configured': model_configured,
            'model_name': model_name or '',
            'model_destination': model_destination if model_configured else '',
            'vision_ocr_options': ocr_options or [],
        },
        **(extra_info or {}),
    }


def standing_revoked_after(db, table_cls, member_id: int, account_id: int, since: str | None) -> bool:
    if not since:
        return False
    _, stored = load_stored_policy(db, table_cls, member_id, account_id)
    revoked_at = stored.get('revoked_at')
    return bool(revoked_at and revoked_at >= since)


def save_policy_update(db, table_cls, *, member_id: int, account_id: int, now_str: str,
                       body: AIPrivacyUpdateInput, can_read: bool, can_write: bool,
                       model_configured: bool, model_destination: str, ocr_options: list[dict]) -> dict:
    if not can_read:
        raise HTTPException(403, '当前账号没有此操作权限')
    row, stored = load_stored_policy(db, table_cls, member_id, account_id, for_update=True)
    if stored['revision'] != body.revision:
        raise HTTPException(409, {'code': 'ai_consent_changed', 'message': 'AI 授权设置已有更新，请刷新后重新确认。'})

    req_cats = body.categories.model_dump()
    if body.mode == 'local_only':
        req_cats = {k: False for k in AI_PRIVACY_CATEGORIES}

    if any(req_cats[k] for k in ('report_history', 'health_context', 'long_term_memory')) and not req_cats['report_analysis']:
        raise HTTPException(422, '开启历史指标、健康档案或长期记忆外发前，请先开启「报告解读与健康问答」授权。')

    available_ocr = {opt['destination'] for opt in (ocr_options or []) if opt.get('destination')}
    if req_cats['vision_ocr']:
        if not can_write:
            raise HTTPException(403, '报告云端识别需要当前成员档案的维护权限。')
        if not body.ocr_destination or body.ocr_destination not in available_ocr:
            raise HTTPException(409, {'code': 'ocr_destination_changed', 'message': '所选云端识别服务当前不可用或已变更，请重新核对。'})

    if any(req_cats[k] for k in MODEL_BOUND_CATEGORIES):
        if not model_configured or not model_destination:
            raise HTTPException(409, {'code': 'model_destination_changed', 'message': '当前未配置 AI 解读服务，无法开启云端解读授权。'})
        if body.model_destination != model_destination:
            raise HTTPException(409, {'code': 'model_destination_changed', 'message': 'AI 服务接收地址已变化，请重新核对后再开启授权。'})

    any_revoked = False
    if stored['mode'] == 'standing' and body.mode != 'standing':
        any_revoked = True
    next_categories = {}
    for name in AI_PRIVACY_CATEGORIES:
        prev = stored['categories'][name]
        want = bool(req_cats[name])
        if prev.get('granted') and not want:
            any_revoked = True
        if want:
            dest = body.ocr_destination if name == 'vision_ocr' else model_destination
            granted_at = prev.get('granted_at') if (prev.get('granted') and prev.get('destination') == dest) else now_str
            next_categories[name] = {'granted': True, 'destination': dest, 'granted_at': granted_at}
        else:
            next_categories[name] = {'granted': False, 'destination': '', 'granted_at': None}

    next_payload = {
        'version': 1,
        'mode': body.mode,
        'revision': stored['revision'] + 1,
        'updated_at': now_str,
        'revoked_at': now_str if any_revoked else stored.get('revoked_at'),
        'categories': next_categories,
    }
    serialized = json.dumps(next_payload, ensure_ascii=False)
    if row is None:
        row = table_cls(
            member_id=member_id,
            source_hash=consent_source_hash(account_id),
            request_json='{"kind":"ai_privacy_consent"}',
            result_json=serialized,
            created_at=now_str,
            state='ai_privacy',
            plan_ids='[]',
            confirmed_by=account_id,
        )
        db.add(row)
    else:
        row.result_json = serialized
        row.state = 'ai_privacy'
        row.confirmed_by = account_id
    db.flush()
    return next_payload


def revoke_all_policy(db, table_cls, *, member_id: int, account_id: int, now_str: str) -> dict:
    row, stored = load_stored_policy(db, table_cls, member_id, account_id, for_update=True)
    next_payload = {
        'version': 1,
        'mode': 'confirm_each',
        'revision': stored['revision'] + 1,
        'updated_at': now_str,
        'revoked_at': now_str,
        'categories': {
            name: {'granted': False, 'destination': '', 'granted_at': None}
            for name in AI_PRIVACY_CATEGORIES
        },
    }
    serialized = json.dumps(next_payload, ensure_ascii=False)
    if row is None:
        row = table_cls(
            member_id=member_id,
            source_hash=consent_source_hash(account_id),
            request_json='{"kind":"ai_privacy_consent"}',
            result_json=serialized,
            created_at=now_str,
            state='ai_privacy',
            plan_ids='[]',
            confirmed_by=account_id,
        )
        db.add(row)
    else:
        row.result_json = serialized
        row.state = 'ai_privacy'
        row.confirmed_by = account_id
    db.flush()
    return next_payload


def verify_standing_chat_request(evaluated: dict, *, standing_revision: int,
                                 requested_destination: str | None, live_destination: str,
                                 include_history: bool, include_health_context: bool,
                                 include_long_term_memory: bool) -> None:
    if evaluated['mode'] != 'standing' or evaluated['revision'] != standing_revision:
        raise HTTPException(409, {
            'code': 'ai_consent_changed',
            'message': 'AI 资料授权状态已变更或已撤回，请重新核对授权设置。',
        })
    if not live_destination or requested_destination != live_destination:
        raise HTTPException(409, {
            'code': 'model_destination_changed',
            'message': '模型服务配置已变化，请重新核对发送对象。',
        })
    cats = evaluated['categories']
    if cats['report_analysis']['destination_changed']:
        raise HTTPException(409, {
            'code': 'model_destination_changed',
            'message': 'AI 接收服务已变化，请重新确认分类授权。',
        })
    if not cats['report_analysis']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '当前成员尚未开启「报告解读与健康问答」授权，请先确认发送范围。',
        })
    if include_history and not cats['report_history']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '本次请求涉及历史指标对照，超出已授权类别，请重新确认授权范围。',
        })
    if include_health_context and not cats['health_context']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '本次请求涉及健康档案背景，超出已授权类别，请重新确认授权范围。',
        })
    if include_long_term_memory and not cats['long_term_memory']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '本次请求涉及长期健康记忆，超出已授权类别，请重新确认授权范围。',
        })


def verify_standing_outbound_payload(evaluated: dict, *, member_id: int, live_destination: str,
                                     report_context, pasted_report, history_rows, background: dict) -> None:
    """Re-verify the ACTUAL assembled outbound data items before any LLM invocation."""
    cats = evaluated['categories']
    if not cats['report_analysis']['active'] or cats['report_analysis']['destination'] != live_destination:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '报告解读与健康问答授权未生效或接收服务不匹配。',
        })
    for rep, _ in (report_context or ()):
        if rep.member_id != member_id:
            raise HTTPException(403, '跨成员报告资料禁止外发。')
    if history_rows:
        if not cats['report_history']['active']:
            raise HTTPException(409, {
                'code': 'ai_scope_unconsented',
                'message': '实际出站资料包含历史指标，但当前未授权「历史指标」外发。',
            })
        for row in history_rows:
            if row.get('member_id') is not None and row.get('member_id') != member_id:
                raise HTTPException(403, '跨成员历史指标禁止外发。')
    bg = background or {}
    structured_keys = ('结构化健康事实', '健康档案', '护理目标', '复查事项', '用药计划', '健康计划及执行')
    if any(bg.get(k) for k in structured_keys) and not cats['health_context']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '实际出站资料包含健康档案背景，但当前未授权「健康档案」外发。',
        })
    if bg.get('用户自述健康记忆') and not cats['long_term_memory']['active']:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '实际出站资料包含长期记忆条目，但当前未授权「长期记忆」外发。',
        })


def verify_standing_ocr_request(evaluated: dict, *, standing_revision: int,
                                ocr_destination: str, require_analysis: bool = False,
                                include_history: bool = False, include_health_context: bool = False,
                                live_model_destination: str = '') -> None:
    if evaluated['mode'] != 'standing' or evaluated['revision'] != standing_revision:
        raise HTTPException(409, {
            'code': 'ai_consent_changed',
            'message': 'AI 资料授权状态已变更或已撤回，请重新核对授权设置。',
        })
    cats = evaluated['categories']
    if not cats['vision_ocr']['active'] or cats['vision_ocr']['destination'] != ocr_destination:
        raise HTTPException(409, {
            'code': 'ai_scope_unconsented',
            'message': '当前成员尚未开启对应服务的「报告云端识别」授权，请先确认授权。',
        })
    if require_analysis:
        verify_standing_chat_request(
            evaluated,
            standing_revision=standing_revision,
            requested_destination=live_model_destination,
            live_destination=live_model_destination,
            include_history=include_history,
            include_health_context=include_health_context,
            include_long_term_memory=False,
        )


def build_outbound_manifest(*, destination: str, scope_digest: str | None, authorization_mode: str,
                            reports: list[dict], structured_facts: list[dict], memories: list,
                            measurements: list[dict], background: dict, followup_count: int) -> dict:
    fact_labels = [
        f"{item.get('subject') or '档案'} · {item.get('name')}"
        for item in (structured_facts or []) if item.get('name')
    ][:12]
    mem_labels = []
    for entry in (memories or [])[:8]:
        if isinstance(entry, dict):
            mem_labels.append(f"{entry.get('分类') or '健康记忆'}：{entry.get('内容') or ''}"[:80])
        else:
            mem_labels.append(str(entry)[:80])
    meas_labels = [
        f"{row.get('date') or ''} {row.get('name') or ''} {row.get('value')} {row.get('unit') or ''}".strip()
        for row in (measurements or [])[:10]
    ]
    other_labels = []
    for key_name, label_text in (
        ('健康档案', '基础档案'),
        ('护理目标', '医生目标'),
        ('复查事项', '复查安排'),
        ('用药计划', '用药计划'),
        ('健康计划及执行', '近期生活计划'),
    ):
        val = (background or {}).get(key_name)
        if val:
            summary = f'{len(val)} 项' if isinstance(val, list) else (
                '、'.join(f'{k}：{v}' for k, v in val.items() if v) if isinstance(val, dict) else str(val)
            )
            other_labels.append(f'{label_text}（{summary[:60]}）')
    return {
        'destination': destination,
        'scope_digest': scope_digest,
        'authorization_mode': authorization_mode,
        'followup_turns': followup_count,
        'reports': [{'id': r.get('id') or r.get('report_id'), 'name': r.get('name') or '', 'date': r.get('report_date') or r.get('date')} for r in (reports or [])],
        'structured_facts': fact_labels,
        'text_memories': mem_labels,
        'historical_measurements': meas_labels,
        'historical_count': len(measurements or []),
        'other_background': other_labels,
    }
