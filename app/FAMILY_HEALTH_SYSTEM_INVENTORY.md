# 小康现有 API 与数据模型清册

2026 年 12 月 7 日通过隔离测试配置读取 FastAPI 路由及 SQLAlchemy 元数据。未启动应用生命周期、未连接生产数据库。清册列出注册的接口和声明的表。运行开关、权限和客户端入口另见第四阶段方案。

## 注册 API

| 方法 | 路径 | 入口 |
| --- | --- | --- |
| DELETE | `/api/v1/members/{member_id}/android-health` | `apple_health.disconnect` |
| DELETE | `/api/v1/members/{member_id}/apple-health` | `apple_health.disconnect` |
| DELETE | `/api/v1/members/{member_id}/grants/{grant_id}` | `main.revoke` |
| DELETE | `/api/v1/members/{member_id}/reports/{report_id}` | `main.trash_report` |
| DELETE | `/api/v1/members/{member_id}/reports/{report_id}/purge` | `main.purge_report` |
| DELETE | `/api/v1/sessions` | `main.logout` |
| GET | `/api/v1/assistant/status` | `main.assistant_status` |
| GET | `/api/v1/catalog` | `main.catalog` |
| GET | `/api/v1/health` | `main.service_health` |
| GET | `/api/v1/knowledge/documents/{document_id}/source` | `main.knowledge_source_file` |
| GET | `/api/v1/me` | `main.me` |
| GET | `/api/v1/members` | `main.members` |
| GET | `/api/v1/members/{member_id}/android-health` | `apple_health.overview` |
| GET | `/api/v1/members/{member_id}/apple-health` | `apple_health.overview` |
| GET | `/api/v1/members/{member_id}/assistant/conversations` | `main.list_conversations` |
| GET | `/api/v1/members/{member_id}/assistant/messages` | `main.messages` |
| GET | `/api/v1/members/{member_id}/care` | `main.care` |
| GET | `/api/v1/members/{member_id}/care/followups/{identifier}/history` | `main.followup_history` |
| GET | `/api/v1/members/{member_id}/grants` | `main.grants` |
| GET | `/api/v1/members/{member_id}/health-facts` | `main.list_health_facts` |
| GET | `/api/v1/members/{member_id}/health-facts/{fact_id}/history` | `main.health_fact_history` |
| GET | `/api/v1/members/{member_id}/health-memory/extraction` | `main.get_memory_extraction` |
| GET | `/api/v1/members/{member_id}/health-memory/extraction/messages` | `main.list_memory_extraction_messages` |
| GET | `/api/v1/members/{member_id}/lifestyle` | `main.lifestyle_context` |
| GET | `/api/v1/members/{member_id}/memories` | `main.list_memories` |
| GET | `/api/v1/members/{member_id}/observations` | `main.observations` |
| GET | `/api/v1/members/{member_id}/plan-calendar` | `main.plan_calendar` |
| GET | `/api/v1/members/{member_id}/plan-weekly` | `main.plan_weekly` |
| GET | `/api/v1/members/{member_id}/plan-wizard/sources` | `main.wizard_sources` |
| GET | `/api/v1/members/{member_id}/plans` | `main.plans` |
| GET | `/api/v1/members/{member_id}/plans/{plan_id}/health-basis` | `main.plan_health_basis` |
| GET | `/api/v1/members/{member_id}/plans/{plan_id}/logs/{day}/history` | `main.checkin_history` |
| GET | `/api/v1/members/{member_id}/reports` | `main.reports` |
| GET | `/api/v1/members/{member_id}/reports/{report_id}` | `main.report_detail` |
| GET | `/api/v1/members/{member_id}/reports/{report_id}/file` | `main.report_file` |
| GET | `/api/v1/members/{member_id}/reports/{report_id}/review` | `main.review_report` |
| GET | `/api/v1/members/{member_id}/reports/{report_id}/saved-analysis` | `main.saved_report_analysis` |
| GET | `/api/v1/members/{member_id}/reports/{report_id}/thumbnail` | `main.report_thumbnail` |
| GET | `/api/v1/members/{member_id}/visit.pdf` | `main.export_visit` |
| PATCH | `/api/v1/members/{member_id}/assistant/conversations/{conversation_id}` | `main.rename_conversation` |
| PATCH | `/api/v1/members/{member_id}/reports/{report_id}/date` | `main.correct_report_date` |
| PATCH | `/api/v1/members/{member_id}/reports/{report_id}/test-name` | `main.correct_report_name` |
| POST | `/api/v1/family/lpa/compare` | `main.compare_family_lpa` |
| POST | `/api/v1/login-challenges` | `main.login_challenge` |
| POST | `/api/v1/members` | `main.add_member` |
| POST | `/api/v1/members/{member_id}/android-health/sync` | `apple_health.sync` |
| POST | `/api/v1/members/{member_id}/apple-health/sync` | `apple_health.sync` |
| POST | `/api/v1/members/{member_id}/assistant/automatic-analysis/{message_id}` | `main.change_automatic_analysis` |
| POST | `/api/v1/members/{member_id}/assistant/conversations` | `main.create_conversation` |
| POST | `/api/v1/members/{member_id}/assistant/messages` | `main.ask_assistant` |
| POST | `/api/v1/members/{member_id}/assistant/rag-debug` | `main.debug_report_retrieval` |
| POST | `/api/v1/members/{member_id}/care/followups` | `main.create_followup` |
| POST | `/api/v1/members/{member_id}/care/goals` | `main.create_care_goal` |
| POST | `/api/v1/members/{member_id}/grants` | `main.grant` |
| POST | `/api/v1/members/{member_id}/health-context/preview` | `main.preview_health_context` |
| POST | `/api/v1/members/{member_id}/health-facts` | `main.create_health_fact` |
| POST | `/api/v1/members/{member_id}/health-facts/{fact_id}/revoke` | `main.revoke_health_fact` |
| POST | `/api/v1/members/{member_id}/health-facts/{fact_id}/state` | `main.activate_family_history` |
| POST | `/api/v1/members/{member_id}/health-memory/extraction/candidates` | `main.extract_memory_candidates` |
| POST | `/api/v1/members/{member_id}/health-memory/family-history/{fact_id}/target` | `main.confirm_family_history_target` |
| POST | `/api/v1/members/{member_id}/lifestyle` | `main.generate_lifestyle` |
| POST | `/api/v1/members/{member_id}/lifestyle/{draft_id}/confirm` | `main.confirm_lifestyle` |
| POST | `/api/v1/members/{member_id}/memories` | `main.create_memory` |
| POST | `/api/v1/members/{member_id}/observations` | `main.add_observation` |
| POST | `/api/v1/members/{member_id}/plan-weekly/ai` | `main.plan_weekly_ai` |
| POST | `/api/v1/members/{member_id}/plan-weekly/drafts` | `main.create_weekly_draft` |
| POST | `/api/v1/members/{member_id}/plan-weekly/drafts/{draft_id}/confirm` | `main.confirm_weekly_draft` |
| POST | `/api/v1/members/{member_id}/plan-weekly/drafts/{draft_id}/reject` | `main.reject_weekly_draft` |
| POST | `/api/v1/members/{member_id}/plan-wizard/drafts` | `main.generate_plan_wizard` |
| POST | `/api/v1/members/{member_id}/plan-wizard/drafts/{draft_id}/confirm` | `main.confirm_plan_wizard` |
| POST | `/api/v1/members/{member_id}/plans` | `main.add_plan` |
| POST | `/api/v1/members/{member_id}/plans/{plan_id}/lifecycle` | `main.change_plan_lifecycle` |
| POST | `/api/v1/members/{member_id}/plans/{plan_id}/logs/{day}/undo` | `main.undo_checkin` |
| POST | `/api/v1/members/{member_id}/reports` | `main.upload` |
| POST | `/api/v1/members/{member_id}/reports/{report_id}/confirm` | `main.confirm_report` |
| POST | `/api/v1/members/{member_id}/reports/{report_id}/restore` | `main.restore_report` |
| POST | `/api/v1/members/{member_id}/reports/{report_id}/retry` | `main.request_vision_ocr` |
| POST | `/api/v1/members/{member_id}/reports/{report_id}/vision-ocr` | `main.request_vision_ocr` |
| POST | `/api/v1/sessions` | `main.login` |
| PUT | `/api/v1/family/relationships/{first_id}/{second_id}` | `main.save_family_relationship` |
| PUT | `/api/v1/members/{member_id}` | `main.edit_member` |
| PUT | `/api/v1/members/{member_id}/android-health` | `apple_health.consent` |
| PUT | `/api/v1/members/{member_id}/apple-health` | `apple_health.consent` |
| PUT | `/api/v1/members/{member_id}/care/followups/{identifier}` | `main.update_followup` |
| PUT | `/api/v1/members/{member_id}/care/goals/{identifier}` | `main.update_care_goal` |
| PUT | `/api/v1/members/{member_id}/health-facts/{fact_id}` | `main.edit_health_fact` |
| PUT | `/api/v1/members/{member_id}/health-memory/extraction` | `main.update_memory_extraction` |
| PUT | `/api/v1/members/{member_id}/memories/{memory_id}` | `main.update_memory` |
| PUT | `/api/v1/members/{member_id}/plan-weekly/drafts/{draft_id}` | `main.save_weekly_draft` |
| PUT | `/api/v1/members/{member_id}/plans/{plan_id}` | `main.edit_plan` |
| PUT | `/api/v1/members/{member_id}/plans/{plan_id}/logs/{day}` | `main.checkin` |
| PUT | `/api/v1/members/{member_id}/reports/{report_id}/confirm` | `main.correct_report` |
| PUT | `/api/v1/members/{member_id}/reports/{report_id}/subject` | `main.check_report_subject` |

## ORM 表

| 表 | 关联字段声明 |
| --- | --- |
| `account` | 未声明外键 |
| `agent_attempt_metric` | 未声明外键 |
| `agent_skill_publication` | `name → agent_skill_release.name`, `version → agent_skill_release.version` |
| `agent_skill_release` | 未声明外键 |
| `android_health_connection` | `account_id → account.id`, `member_id → member.id` |
| `android_health_daily` | `account_id → account.id`, `member_id → member.id` |
| `apple_health_connection` | `account_id → account.id`, `member_id → member.id` |
| `apple_health_daily` | `account_id → account.id`, `member_id → member.id` |
| `assistant_message` | `account_id → account.id`, `member_id → member.id` |
| `care_goal` | `created_by → account.id`, `member_id → member.id`, `updated_by → account.id` |
| `checkin` | `plan_id → plan.id`, `updated_by → account.id` |
| `checkin_revision` | `checkin_id → checkin.id` |
| `conversation` | `account_id → account.id`, `member_id → member.id` |
| `conversation_message` | `conversation_id → conversation.id`, `message_id → assistant_message.id` |
| `family_relationship` | `confirmed_by → account.id`, `first_member_id → member.id`, `second_member_id → member.id` |
| `followup` | `created_by → account.id`, `member_id → member.id`, `updated_by → account.id` |
| `followup_revision` | `followup_id → followup.id` |
| `health_fact` | `member_id → member.id` |
| `health_fact_revision` | `actor_id → account.id`, `fact_id → health_fact.id` |
| `health_inbox_card` | `account_id → account.id`, `event_id → health_outbox.id`, `member_id → member.id` |
| `health_memory` | `created_by → account.id`, `member_id → member.id`, `source_message_id → assistant_message.id`, `updated_by → account.id` |
| `health_memory_extraction_consent` | `actor_id → account.id`, `member_id → member.id` |
| `health_outbox` | `account_id → account.id`, `member_id → member.id` |
| `health_preference_proposal` | `card_id → health_inbox_card.id`, `memory_id → health_memory.id` |
| `health_subscription` | `account_id → account.id`, `member_id → member.id` |
| `knowledge_aliases` | `chunk_id → knowledge_chunks.id` |
| `knowledge_chapters` | `document_id → knowledge_documents.id`, `parent_id → knowledge_chapters.id` |
| `knowledge_chunks` | `chapter_id → knowledge_chapters.id`, `document_id → knowledge_documents.id` |
| `knowledge_clinical_reviews` | 未声明外键 |
| `knowledge_document_pages` | `document_id → knowledge_documents.id` |
| `knowledge_documents` | 未声明外键 |
| `knowledge_entry` | 未声明外键 |
| `knowledge_retrieval_logs` | 未声明外键 |
| `lifestyle_draft` | `member_id → member.id` |
| `login_session` | `account_id → account.id` |
| `member` | `owner_id → account.id` |
| `member_grant` | `account_id → account.id`, `member_id → member.id` |
| `member_grant_revocation` | `account_id → account.id`, `member_id → member.id` |
| `message_knowledge` | `message_id → assistant_message.id` |
| `message_metadata` | `message_id → assistant_message.id`, `report_id → report.id` |
| `message_report` | `message_id → assistant_message.id`, `report_id → report.id` |
| `observation` | `member_id → member.id`, `recorder_id → account.id`, `report_id → report.id` |
| `observation_session` | `observation_id → observation.id` |
| `plan` | `member_id → member.id`, `wizard_draft_id → plan_wizard_draft.id` |
| `plan_adjustment_event` | `adjusted_plan_id → plan.id`, `draft_id → plan_week_draft.id`, `resumed_plan_id → plan.id`, `source_plan_id → plan.id` |
| `plan_create_receipt` | `account_id → account.id`, `member_id → member.id`, `plan_id → plan.id` |
| `plan_week_draft` | `confirmed_by → account.id`, `member_id → member.id` |
| `plan_weekly_reflection` | `member_id → member.id` |
| `plan_wizard_draft` | `confirmed_by → account.id`, `created_by → account.id`, `member_id → member.id` |
| `report` | `member_id → member.id` |
| `report_agent_task` | `account_id → account.id`, `member_id → member.id`, `message_id → assistant_message.id`, `question_id → assistant_message.id` |
| `report_agent_task_skill` | `followup_id → followup.id`, `message_id → report_agent_task.message_id` |
| `report_analysis_attempt` | `message_id → report_auto_analysis.message_id` |
| `report_analysis_failure` | `message_id → assistant_message.id` |
| `report_archive` | `report_id → report.id` |
| `report_auto_analysis` | `message_id → assistant_message.id`, `upload_message_id → assistant_message.id` |
| `report_chat_upload` | `conversation_id → conversation.id`, `message_id → assistant_message.id` |
| `report_confirmation` | `account_id → account.id`, `report_id → report.id` |
| `report_confirmation_event` | `account_id → account.id`, `report_id → report.id` |
| `report_file_cleanup` | `report_id → report.id` |
| `report_fingerprint` | `report_id → report.id` |
| `report_identity` | `member_id → member.id`, `report_id → report.id` |
| `report_import_claim` | `member_id → member.id`, `report_id → report.id` |
| `report_indicator` | `observation_id → observation.id`, `report_id → report.id` |
| `report_investigation_scope` | `message_id → report_agent_task.message_id`, `reply_id → assistant_message.id` |
| `report_label` | `report_id → report.id` |
| `report_receipt` | `message_id → assistant_message.id`, `report_id → report.id` |
| `report_subject_check` | `checked_by → account.id`, `report_id → report.id` |
| `report_trash` | `deleted_by → account.id`, `report_id → report.id` |
| `report_vision_ocr` | `report_id → report.id`, `requested_by → account.id` |
