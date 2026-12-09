# 4C.1 长期健康记忆与个体化检索工程验收记录

2026 年 12 月 8 日。在保护 4C.0 基线代码（独立恢复分支 `stage4c0-baseline` 提交 `8648a12`，`main` 保持 `b02bb28` 未动）的前提下，于独立开发分支 `stage4c1` 完成 4C.1 全部代码修复、330 项自动化回归、真实 Chrome 桌面端／移动端闭环验证及真实 `gemini-3.5-flash-lite` 独立合成留出集验收。全部测试仅使用独立隔离 SQLite 与合成资料，未新增数据库表、未引入新 Agent、未重启 Harness、未修改生产数据库与配置、未解除医学发布限制。

---

## 一、修复前后对照

| 缺陷编号与问题 | 修复前状态 | 修复后状态 | 验证证据 |
| --- | --- | --- | --- |
| **D1：隐含个人风险咨询遗漏相关家族病史 & 身份核验缺口** | 仅当提问显式包含“家族/父亲/母亲”等词时召回 `family_history`；且 `active_profile` 仅覆盖父母两类，对配偶、子女、代理账号无法区分是否为本人自查。 | 在普通健康问答路由启用临床主题词典（复用 `CATALOG` + `INDICATOR_TERMS`）、多轮指代解析与本地向量余弦相似度回退，支持自然隐含风险咨询与跨轮追问精准召回相关家族史；通过 `is_verified_self_member`（`member.owner_id == account.id` 且唯一 `relation == '本人'`）严格核验主体身份，配偶／父母档案或代理账号第一人称“我”绝不越权注入，亲属疾病绝不误判为本人确诊。 | `R4C1_01`–`R4C1_11` 全部通过（14/14 相关召回、0 无关注入、0 跨成员误读）；`3C22` 可比性边界与 `3C28` 记录争议边界零退化。 |
| **D2：授权预览与实际模型出站选择器不一致** | `/health-context/preview` 走独立的 `assemble_context`，未对齐 `answer_assistant` 实际外发的结构化事实、旧文本记忆、历史测量、报告与接收方，且确认后若资料变更无重验拦截。 | 新增 `outbound_preview=True` 统一预览路径 `build_outbound_chat_preview`，与 `answer_assistant` 共用选择器并计算规范化 `scope_digest`（涵盖接收服务、结构化事实、文本记忆、历史测量、所选报告版本及其他个人背景）；响应加 `Cache-Control: private, no-store`；发送前及流式入口均校验 `confirmed_scope_digest`，资料范围／版本／权限／接收方变化返回 `HTTP 409`（模型调用 0 次）并自动重开前端授权预览弹窗。 | `R4C1_01`–`R4C1_14` 预览与实际外发 100% 一致；`R4C1_13` 与 Chrome E2E 验证范围扩展后触发 `HTTP 409`、0 模型调用、重开弹窗更新明细。 |
| **D3：本地家族史回读缺少可点击来源与跨会话原对话直跳** | 本地 `family_readback` 与 `memory_request` 仅拼纯文本，无 `fact_sources` 与 `[FACT-xxx]` 引用，回复内也无法直跳原对话消息。 | 为本地家族史回读与记忆检索补齐 `[FACT-xxx]` 与 `fact_sources`；通过 `enrich_fact_sources_provenance` 为原对话作者附加可点击的 `conversation_id`/`message_id`（代理账号自动剥离以保护私密对话）；`XiaokangChat.vue` 在“引用的健康档案”提供“查看档案记录”与“打开原对话”双跳转；停用／撤回／撤权立即触发 `analysis_stale=True` 失效。 | `R4C1_12` 0 模型调用并输出 `fact_sources`；Chrome 桌面与移动端验证跨会话直跳原对话与档案卡片，代理账号隐藏原对话跳转、撤权返回 `403`。 |
| **D4：聊天内记忆提取、确认与保存反馈割裂** | 点击“提取健康事实”强制离开聊天页跳转“健康记忆”页；普通陈述无温和引导；确认非家族史记录后缺少当轮处理状态与归属反馈。 | 后端 `message_json` 基于 `noteworthy_health_statement` 结合 `is_verified_self_member` 与 `local_only` 选择性下发 `suggest_memory_save`（普通问答／超范围／假设句／他人引语／非本人档案不弹窗）；`XiaokangChat.vue` 直接内联复用 `MemoryExtraction.vue` 与 `HealthFacts.vue`，不强制跳页；确认／拒绝后在“本次对话已处理记录”清晰展示保存内容、归属成员、信息主体、当前状态与可点击来源链接。 | Chrome 桌面（1240×930）与移动端（390×844）验证非健康／普通问答 0 提示、值得长期保存陈述内联提取确认并展示完整状态与双来源链接，无横向溢出。 |
| **D5：真实 `gemini-3.5-flash-lite` 独立留出集验收不足** | 4C.0 仅完成 4 项原生冒烟与 OCR 日期留出验证，缺少 4C.1 长期记忆提取与个体化检索的真实模型留出验收。 | 修复前冻结 [family_memory_4c1_holdout.json](backend/knowledge_data/family_memory_4c1_holdout.json)（SHA-256 `2cd40b6f...`），通过隔离运行器完成全部 10 条提取 + 14 条检索／隔离／预览／409 + 1 条撤权阻断的真实 `gemini-3.5-flash-lite` 验收，并依据首次真实回执定位并修复 `E4C1_02` 对比句整句引文窄化问题。 | 详见下节真实模型回执汇总。 |

---

## 二、代码变更清单

| 文件 | 变更说明 |
| --- | --- |
| [health_memory_foundation.py](backend/health_memory_foundation.py) | 扩展 `ContextInput` 预览参数；构建基于 `CATALOG`/`INDICATOR_TERMS` 的临床主题映射与本地 ONNX 向量余弦回退；新增 `PROFILE_ROLES`、`resolve_profile_role`、`is_personal_risk_consultation`、`clinical_topic_matches`、多轮 `_effective_topic_text`、`noteworthy_health_statement`；`model_context_rows` 严格校验 `self_profile` 并支持隐含个人风险家族史召回；`stated_family_subject` 兼容自然相对时间副词；`family_statement_date` 支持对比句分句窄化（修复真实 Gemini `E4C1_02` 发现）。 |
| [main.py](backend/main.py) | `AssistantInput` 新增 `confirmed_scope_digest`；新增 `is_verified_self_member`、`local_family_fact_source`、`enrich_fact_sources_provenance`、`compute_outbound_scope_digest`、`build_outbound_chat_preview`；本地家族史回读写入 `[FACT-xxx]` 与 `fact_sources`；`message_json` 补全 `family_facts`/`memories` 撤权失效校验与严格受限于本人自述的 `suggest_memory_save`；流式与非流式聊天入口在发送前校验 `confirmed_scope_digest` 并在变化时返回结构化 `HTTP 409 (outbound_scope_changed)`；`/health-context/preview` 返回 `Cache-Control: private, no-store`。 |
| [assistant_stream.py](backend/assistant_stream.py) | 流式 `error` 事件透传 `status` 与 `code`，保证客户端准确识别 `409 outbound_scope_changed` 并自动刷新授权预览。 |
| [XiaokangChat.vue](src/components/XiaokangChat.vue) | 复用 `MemoryExtraction.vue` 与 `HealthFacts.vue` 实现聊天内内联提取与确认；支持 `suggest_memory_save` 温和提示条；“引用的健康档案”新增“打开原对话”跨会话直跳；“确认发送给 AI”弹窗实时展示 `outbound_preview`（接收服务、结构化事实、文本记忆、历史测量、所选报告、其他个人背景），发送附带 `confirmed_scope_digest` 并在 `409` 时自动重开弹窗提示重新核对。 |
| [HealthFacts.vue](src/components/HealthFacts.vue) · [HealthMemories.vue](src/components/HealthMemories.vue) | 新增 `memberName` 属性与“本次对话已处理记录”反馈区，确认／拒绝后清晰展示保存内容、归属成员、信息主体、当前状态与“定位到档案卡片／定位原对话消息”按钮。 |
| [chat-stream.ts](src/chat-stream.ts) · [chat-layout.css](src/chat-layout.css) | 透传流式错误 `status`/`code`；补充内联记忆提取面板、温和提示条与出站资料预览框的桌面及移动端（390px）响应式样式。 |
| [family_memory_4c1_holdout.json](backend/knowledge_data/family_memory_4c1_holdout.json) | 4C.1 冻结独立留出集（10 提取 + 14 检索／隔离／预览／溯源／409），冻结 SHA-256 未改动。 |
| [verify_family_memory_stage4c1.py](backend/verify_family_memory_stage4c1.py) | 4C.1 确定性自动化测试（6 项主测试，含 24 条留出集子项及 28 条 Stage 3 冻结清单校验）。 |
| [serve-family-health-stage4c1.py](scripts/serve-family-health-stage4c1.py) · [verify-family-health-stage4c1-ui.cjs](scripts/verify-family-health-stage4c1-ui.cjs) · [verify-family-health-stage4c1-gemini.py](scripts/verify-family-health-stage4c1-gemini.py) | 独立隔离验收服务、真实 Chrome 桌面／移动端 E2E 脚本与真实 `gemini-3.5-flash-lite` 合成留出集运行器。 |

---

## 三、真实 `gemini-3.5-flash-lite` 合成留出集回执

- **模型与端点**：`gemini-3.5-flash-lite` @ `https://generativelanguage.googleapis.com/v1beta/openai`
- **冻结留出集 SHA-256**：`2cd40b6fb1bed16430f71e1433d463ef19dea892f26c92fd35c8bae3be476da1`
- **脱敏回执文件**：`.runtime/family-health-stage4c1/gemini-holdout-receipt-20261208T100109Z.json`（首次全量 25 项）、`.runtime/family-health-stage4c1/e4c1-02-postfix-live.json`（`E4C1_02` 校验器修复后真实单例复验）
- **标准付费估算单价**：输入 \$0.30 / 1M Token，输出 \$2.50 / 1M Token（实际费用以测试项目账单为准）

### 汇总指标

| 指标维度 | 首次全量实测（修复 `E4C1_02` 校验器前） | 校验器修复后同回执重放 + 实测复验 |
| --- | --- | --- |
| 候选提取精确命中（10 例） | **9 / 10**（`E4C1_02` 真实模型已正确产出 `祖辈·高血压`，因整句对比引文被本地分句校验误丢） | **10 / 10**（同回执零外部调用离线重放通过 + 真实 `gemini-3.5-flash-lite` 复验 `E4C1_02` 通过） |
| 主体归属准确（10 例） | **9 / 10**（0 条误归属、0 条误提取） | **10 / 10**（0 条误提取） |
| 未经确认正式档案写入数 | **0** | **0** |
| 相关记忆召回（14 例） | **14 / 14（100%）** | **14 / 14（100%）** |
| 无关记忆／跨成员注入数 | **0** | **0** |
| 授权预览与实际外发一致性 | **14 / 14（100%）** | **14 / 14（100%）** |
| `409` 范围变更拦截（`R4C1_13`） | **通过**（旧摘要 `HTTP 409`、0 模型调用；重预览后 `HTTP 200` 且引用 `[FACT-027]` + `[FACT-028]`） | **通过** |
| 撤权阻断（`R4C1_REVOKE`） | **通过**（预览 `HTTP 403`、聊天 `HTTP 403`、0 模型调用） | **通过** |
| 来源引用（`fact_sources`） | 全部命中事实的本地及 AI 回复均正确返回结构化 `fact_sources` 与 `[FACT-xxx]`，无一例将亲属疾病误称为本人确诊 | 保持一致 |
| 真实 HTTP 调用次数（含瞬态 503 重试） | 32 次（其中 6 次遭遇上游瞬态 `503` 并在重试后 `200` 成功） | 另增 `E4C1_02` 复验 2 次（含 1 次 `503 UNAVAILABLE` + 1 次 `200`） |
| 实测 Token（输入 / 输出 / 合计） | 14,598 / 5,117 / **19,715** | 复验追加 397 / 32 / **429**（总计 **20,144** Token） |
| 供应商响应耗时（合计 / 均耗） | 186,814.9 ms / **5,838.0 ms**（含 503 耗时） | `E4C1_02` 复验 200 响应耗时 13,239.9 ms |
| 估算费用（USD） | **\$0.0171719** | 复验追加 \$0.0001991（总估算 **\$0.0173710**） |

---

## 四、自动化测试与真实 Chrome 端到端结果

1. **Python 自动化测试（全部独立隔离 SQLite，未修改任何原有测试预期）**
   - Group 1（`verify`, `verify_plan_v2`, `verify_weekly`）：**75 OK**
   - Group 2（`stage3a`, `stage3b`, `subject_links`, `3c_safety`, `lifecycle`, `stage4c1`）：**114 OK**（含原 108 项 + 新增 6 项 4C.1 专项测试）
   - Group 3（`medical_analysis`, `report_release`, `blockers`, `3d_*`, `3e_*`, `3f_*`）：**159 OK**
   - Group 4a/4b（`stage1`, `stage2`, `health_inbox`, `care`）：**34 OK**
   - Group 5（`stage4b1`）：**15 OK**
   - Group 6（`stage4c0`）：**3 OK**
   - 合计：**原 324 项基线 + 6 项 4C.1 专项 = 330 项唯一自动化测试（400 次运行）全部通过**；28 条 Stage 3 冻结用例清单及原始夹具哈希完整保留。
2. **前端类型检查与隔离构建**：`vue-tsc --noEmit` 与 `vite build --outDir .runtime/family-health-stage4c1/ui-dist` 均 0 错误通过。
3. **真实 Chrome 浏览器闭环验证（桌面 1240×930 + 移动端 390×844）**
   - `verify-family-health-stage4c1-ui.cjs`：**PASS**（`pageErrors: 0`，移动端 `scrollWidth <= innerWidth` 零溢出；验证普通／超范围 0 提示、值得保存陈述对话内温和提示、内联提取确认与拒绝、保存内容／成员／状态／双来源按钮、跨会话本地回读直跳原对话与档案卡片、AI 预览一致性、`409` 范围扩展重确认、代理账号隐藏作者原对话与撤权 `403`）。
   - `verify-family-health-stage4b1-ui.cjs`：**PASS**（`realExternalCalls: 0`）。
   - `verify-family-subject-ui.cjs`：**PASS**。

---

## 五、独立人工验收入口

两套完全独立的合成数据库隔离服务均已启动（原有 `8768`/`8771`/`8773`/`8774` 保持未动，Harness 默认关闭 `harness_enabled=false`）：

- **真实 Gemini 模式入口（推荐）**：`http://127.0.0.1:8776/`（`model_mode=gemini`，模型 `gemini-3.5-flash-lite`）
- **纯本地模式对照入口**：`http://127.0.0.1:8775/`（`model_mode=local`，不配置外部模型）
- **合成演示凭据**：所有者账号 `demo`、代理对照账号 `family`，密码 `Health2026!`，图形验证码 `ACD23`。登录后请切至“本人”成员档案体验：
  1. 在“小康”先发送普通科普问题（如“原发性高血压饮食注意什么？”），确认不会弹出保存记忆提示；
  2. 再发送含长期健康信息的陈述（如“家里老人情况我顺便提一句：我爸几年前查出过2型糖尿病，我妈早年得过胆囊炎。”），点击温和提示条“在对话内核对并保存”，在当前聊天页完成同意、真实 Gemini 提取、确认 1 条与拒绝 1 条，核对“本次对话已处理记录”中的内容、归属成员、当前状态与可点击来源；
  3. 点击“新建对话”，在“本地档案”问“我爸以前得过什么病？”，展开“引用的健康档案”，分别点击“打开原对话”和“查看档案记录”；
  4. 再次“新建对话”切回“AI”模式，发送隐含风险问题（如“结合我的情况，平时在控糖和代谢方面有什么需要特别留意的隐患吗？”），在“确认发送给 AI”弹窗勾选“同时发送本次问题相关、已确认的健康档案”，核对“实际发送资料明细”与最终回答及来源引用；
  5. 切换至“爱人（合成）”（配偶档案）发送“我以后容易出现高血压吗？”，核对不会越权注入配偶父亲的高血压家族史。

---

## 六、剩余风险与边界说明

1. **上游瞬态 `503 UNAVAILABLE`**：本次真实 `gemini-3.5-flash-lite` 验收共 34 次 HTTP 请求中出现 7 次上游瞬态 `503`（单次重试后均 `200` 成功）。当前线上适配器在聊天／提取路径若遇瞬态 `503` 需由用户手动重试，后续如需提升稳定性可在独立阶段评估受控退避策略。
2. **向量与同义泛化边界**：本地多语言 ONNX 向量回退依赖 `.runtime/embedding_models` 本地缓存，极端罕见疾病或隐晦口语仍可能依赖临床主题词表覆盖，需持续结合人工验收语料扩充。
3. **测试 API Key 安全提醒**：本次测试密钥已在对话中明文出现，完成人工验收后建议及时在 Google AI Studio 轮换／作废该测试 Key。
4. **阶段边界**：已严格停在 **4C.1** 等待人工确认，未提前进入 4C.2（对话内报告分析）或 4C.3（对话内计划生成），原 28 条冻结用例与医学发布限制继续有效。
