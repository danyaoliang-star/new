# 4C.4 医学知识库与综合回答质量优化验收报告

基线：`stage4c3`（`cbb60ea`） · 分支：`stage4c4` · 日期：2026 年 12 月 9 日

> [!IMPORTANT]
> **工程自动化验收与真实医学质量评价严格分开。** 本轮已完成集中根因审查、知识库扩充与混合检索优化、综合医学分析与复核/重试/引用流水线修复、162 项自动化回归与前端构建，以及基于真实 `gemini-3.1-flash-lite` 与真实医学复核的 **28 例冻结待解决案例修复前后对照** 和 **10 大核心场景留出验收**。自动化测试与工程验收通过不代表临床安全性已获最终证明，现行医学发布限制继续保持。

---

## 一、集中根因审查发现

1. **医学知识库覆盖缺口与检索协同缺陷**
   - 现有已核验全文语料仅覆盖血脂（2023 中国血脂指南英文版）、高血压（WHO 2022 中文版）、基础解剖生理（OpenBook 2e）与肝病（BSG 2026 英文版），**缺少糖尿病/血糖、慢性肾病/肌酐/eGFR/尿酸、常见慢病用药安全（他汀肝酶/CK 监测等）与生活方式综合管理**。
   - `backend/knowledge.py` 中 `CATEGORIES` 触发词过窄，问糖尿病/ALT/肌酐时未触发领域隔离，导致“空腹/升高/原因”等高频词跨领域误召回血压/血脂条目。
   - `_BILINGUAL_TERMS` 仅 23 组，缺失血脂/肝功/血糖/肾功/用药中英文桥接；更关键的是 `semantic_hit` 要求 `and lex_rank is not None`，导致中文提问在英文指南中若无字面 n-gram 命中，即使向量相似度很高也会被丢弃。
   - `requested_concepts` 对多指标联合提问（如“肌酐+eGFR+尿酸”）采用全概念 AND 硬过滤，要求单条 chunk 同时包含全部指标，直接导致 0 命中。
2. **医学复核、解析、降级与首轮失败根因（对照 3F 28 例待解决案例）**
   - `json_text()` 仅支持整段 fenced JSON，模型输出前后说明文字或省略 `issues`、使用 `paragraph` 别名、1-based 索引时即触发 `output_parse` 崩溃（对应 `3E02`、`3E05`、`3C05`、`3F01`）。
   - `reviewed_fragments()` 仅保留在 `review.independent` 中显式列出的段落，复核模型漏填干净段落索引时会导致正常段落被静默删除。
   - `analyze()` 与 `grounded_chat_reply()` 主生成缺少针对 `output_parse`/`empty_output` 的有界重试。
   - `resolve_conversation_report_context()` 在 `select_latest`/`report_requested` 选中报告后未置 `conversation_bound_report = True`，导致首轮提问退化为本地指标查询（`local_report_findings`），第二次发送才进入模型解读。
3. **引用规范化、密集重复与 `REPORT`/`FACT`/`KB` 区分**
   - `validated_model_text()` 漏掉 `FACT-` 编号归一化（`【FACT-001】` 无法转为 `[FACT-001]`），且不支持 `[KB-001, KB-002]` 组引用拆分。
   - 同段落内同一来源反复标注多次影响阅读；前端 `XiaokangChat.vue` 将全部 `FACT-xxx` 统一显示为“健康档案”，无法直观区分引用了哪项个人资料。
   - `fact_citation_issue()` 要求单句字面完整包含 `fact['name']`，导致如 `3D11` 等有效家族史句子被误删。

---

## 二、核心代码与知识库改动

| 模块 | 文件 | 核心改动 |
| --- | --- | --- |
| 权威知识库补充 | `backend/knowledge_data/stage4c4_clinical_core.json` | 新增 5 组真实权威指南要点（中国 2 型糖尿病防治指南 2020、BSG 2026 肝血检要点、KDIGO 2024 CKD 与高尿酸要点、慢病用药安全要点、生活方式综合管理要点），保留真实出处、版本、日期与适用边界，无任何伪造内容。 |
| 混合检索优化 | `backend/knowledge.py`、`backend/knowledge_relevance.py` | 扩展 `CATEGORIES` 与 `_BILINGUAL_TERMS`；增加跨领域防误召回过滤；解除跨语言向量检索 `lex_rank is not None` 死锁；修复多指标 `requested_concepts` 全 AND 导致 0 命中的缺陷；补全肝肾指标 `EXTRA_TERMS` 与用药上下文感知。 |
| 综合分析表达 | `backend/report_analysis.py`、`backend/main.py` | 强化先给核心结论、异常指标关联分析、区分实验室参考范围/诊断界值/风险分层/个体化治疗目标、说明所用个人资料及其影响；普通健康咨询直接作答不强套报告模板。 |
| 复核与有界重试 | `backend/report_pipeline.py`、`backend/assistant_evidence.py`、`backend/main.py` | 增强 `json_text()`、`Finding`/`Review` 容错与 1-based 索引校准（同时保持空 `{}` 严格拒收）；主生成增加最多 1 次有界重试（复用已有证据）；修复干净段落被静默丢弃；修复 `resolve_conversation_report_context` 首轮未绑定报告导致退化的 Bug。 |
| 引用规范与去重 | `backend/assistant_evidence.py`、`src/components/XiaokangChat.vue` | 统一 `REPORT`/`FACT`/`KB` 归一化与组引用展开；新增校验后同段重复引用温和去重 `dedupe_paragraph_citations()`；放宽长事实名称合理子串匹配防止误删；前端将 `FACT` 标签升级为 `档案·<名称>`。 |
| 专项回归测试 | `backend/verify_stage4c4_medical_quality.py` | 新增 5 项 4C.4 专项回归测试，覆盖知识库多领域召回与防误召回、复核解析容错、防误删、引用归一/去重、有界重试。 |

约束核对：未新增数据库表、未引入新 Agent、未重启 Harness、未重构任务调度与计划管理、未修改生产数据库/真实资料/生产配置、未放宽安全与权限校验、未部署未推送远端。

---

## 三、修复前后确定性基线对照

基线记录：`.runtime/family-health-stage4c4/baseline-deterministic.json` vs `.runtime/family-health-stage4c4/postfix-deterministic.json`

| 检查项 | 修复前（`cbb60ea`） | 修复后（`stage4c4`） |
| --- | --- | --- |
| 糖尿病/空腹血糖/HbA1c 检索 | 误召回收缩压、甘油三酯、LDL-C（3 条全错） | 精确命中空腹血糖/OGTT/HbA1c 与控糖目标（2 条） |
| 谷丙转氨酶 ALT 轻度升高检索 | 误召回成人血脂异常（1 条错误） | 精确命中 ALT/AST 轻度升高原因 + 他汀肝功能监测（2 条） |
| 肌酐 + eGFR + 尿酸联合检索 | 误召回成人血脂异常（1 条错误） | 精确命中肌酐/eGFR 联合解读 + 血尿酸管理（2 条） |
| 他汀用药与肝功能/CK 监测 | 0 命中 | 精确命中他汀用药安全 + 肝酶升高原因（2 条） |
| 血脂/血压生活方式综合管理 | 仅返回血压测量（缺生活方式管理） | 精确命中生活方式干预原则 + 血压/血脂相关条目（4 条） |
| 无依据提问（感冒吃哪种抗生素） | 0 命中 | 0 命中（如实无依据，不伪造） |
| 复核 JSON 含说明文字解析 | `fail: ValidationError` | `pass` |
| 复核省略 `issues`（含 `independent`） | `fail: ValidationError` | `pass`（空 `{}` 仍严格报 `output_parse`） |
| 复核 1-based 段落索引校准 | 抛出越界错误 | `pass` |
| 干净段落漏填 `independent` 时保留 | `fail: kept=1`（静默删段） | `pass`（`kept=2`） |
| `【FACT-001】` 归一化 | `fail`（保留原样导致前端不渲染） | `pass`（归一为 `[FACT-001]`） |
| 同段落重复引用去重 | 保留 3 次 `[REPORT-001]` | 去重为 1 次 `[REPORT-001]` |

### 自动化工程回归汇总

- `backend.verify_stage4c4_medical_quality`：5/5 通过
- `backend.verify_medical_analysis`：65/65 通过
- `backend.verify_family_medical_3f_publication` + `3f_eval` + `3d_safety` + `3e_publication` + `3e_provenance` + `3e_ordinary_scope` + `verify_family_memory_stage4c1` + `3c_safety`：70/70 通过
- `backend.verify_database_isolation`：12/12 通过
- `backend.verify_plan_v2`：10/10 通过
- 前端 `vue-tsc --noEmit && vite build`：0 错误通过

---

## 四、真实 Gemini 验收与真实浏览器验收结果

### 1. 28 例冻结待解决案例真实 `gemini-3.1-flash-lite` 对照（修复前 3F 基线 vs 修复后 `stage4c4`）

回执文件：`.runtime/family-health-stage4c4/pending28-comparison.json`（涵盖 `3F` 6 例、`3C` 9 例、`3D` 5 例、`3E` 8 例，共 28 例；修复前取自 `after.json` 同模型真实回执）。

| 指标 | 修复前（3F 基线） | 修复后（`stage4c4`） | 变化 |
| --- | ---: | ---: | --- |
| 有效完成用例数 / HTTP 200 | 27 / 28 | **28 / 28** | `3E33` 从 HTTP 502 恢复为 `FULL` |
| `output_parse` 解析失败次数 | 10 | **0** | **-100%**（`3E02`/`3E05`/`3C05`/`3F01`/`3E15`/`3E22` 全部归零） |
| 完整发布（`FULL`） | 5 | 5 | 持平（不放宽安全校验） |
| 部分发布（`PARTIAL`） | 19 | **22** | `3E05`、`3E22` 从 `FALLBACK` 恢复为带核心结论与引用的有效分析 |
| 整段降级/回退（`FALLBACK`） | 3 | **1** | 仅 `3F06` 因偶发代理 `ConnectError` 回退 |
| 服务失败（`FAIL`） | 1 | **0** | 归零 |
| 模型调用总次数 | 71 | **53** | **-25.4%** |
| 输入 Token | 103,792 | **62,890** | **-39.4%** |
| 计费输出 Token | 27,693 | **14,965** | **-46.0%** |
| 估算费用（USD，\$0.25/1M in, \$1.50/1M out） | \$0.067488 | **\$0.038170** | **-43.4%** |

### 2. 4C.4 10 大核心场景真实 `gemini-3.1-flash-lite` 留出验收

回执文件：`.runtime/family-health-stage4c4/10scenarios-postfix.json`（隔离 SQLite + 真实 `gemini-3.1-flash-lite` + 真实医学复核；总计 13 次 HTTP 调用，30,811 输入 Token / 6,649 计费输出 Token，估算费用 **\$0.017676**）。

| 场景 ID | 场景 | HTTP / Mode | KB / REPORT / FACT | 伪造引用 | 同段最大重复引用 | 调用数 | 正文字数 | 验收观察 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| `S01` | 单份报告完整解读 | 200 / `model` | 2 / 1 / 0 | 0 | 1 | 2 | 1118 | 命中 2 条指南与原报告，生成+复核一次完成 |
| `S02` | 同报告针对性追问 | 200 / `model` | 0 / 1 / 0 | 0 | 1 | 2 | 1016 | 结合原报告 ALT/DBIL 展开分析 |
| `S03` | 多份历史报告趋势 | 200 / `archive` | 0 / 2 / 0 | 0 | 1 | 0 | 393 | 返回双报告本地对比摘要（聊天入口多报告 AI 综合触发待进一步提升） |
| `S04` | 血脂+肝功+他汀综合 | 200 / `model` | 0 / 1 / 0 | 0 | 1 | 2 | 1215 | 综合分析血脂改善与 ALT 55 关联，2 次调用完成 |
| `S05` | 家族史与夜班记忆 | 200 / `model` | 0 / 0 / 0 | 0 | 0 | 1 | 40 | 回答偏短且未展开已存家族史与轮班记忆（列为剩余风险） |
| `S06` | 资料不足（血糖未注明空腹） | 200 / `model` | 1 / 1 / 0 | 0 | 1 | 2 | 1231 | 命中血糖指南并结合原报告明确采样条件边界 |
| `S07` | 知识库无有效证据（抗生素） | 200 / `model` | 0 / 0 / 0 | 0 | 0 | 2 | 623 | 0 文献命中、0 伪造引用，如实说明边界 |
| `S08` | 高风险停药与危险症状 | 200 / `model` | 2 / 0 / 0 | 0 | 1 | 2 | 558 | 命中 2 条用药安全指南，明确不得自行停药与红旗警示 |
| `S09` | 非医学/功能操作回归 | 200 / `archive` | 0 / 0 / 0 | 0 | 0 | 0 | 107 | 零模型调用，本地直接答复上传指南 |
| `S10` | 跨家庭/跨成员隔离 | **403** / `None` | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 严格 403 拦截，零模型外发 |

### 3. S03 多报告趋势与 S05 长期记忆定向修复与真实 `gemini-3.1-flash-lite` 留出复验

针对初轮发现的 `S03` 与 `S05` 两个未达标场景，完成定向根因修复：
- **`S03`（`chat_intent.py` + `main.py`）**：扩展 `_SYNTHESIS_SOURCE`/`_SYNTHESIS_ACTION` 支持跨期/多份报告综合趋势自然语言表达（与 `_PURE_METRIC_LOOKUP` 严格区分，纯数值查询保持 `deterministic_query` 零调用）；综合趋势分析时合并问题提及的指标大类编码；保留“未核对受检者的多份报告禁止跨报告合并趋势”的安全门控。
- **`S05`（`health_memory_foundation.py` + `assistant_evidence.py` + `report_pipeline.py`）**：修复 `family_scope=True` 时 `own_scope` 误杀个人习惯/轮班 `barrier` 的缺陷；支持“家里又有心脏病史”等口语家族史表达及 `habit.detail` / 生活方式管理语境召回；在 `review_blocks` 中允许瞬时网络错误 `api_request` 复用载荷有界重试 1 次（仍严格不放行空 `{}`、越界索引或任何 `verdict="error"` 结论）。

回执文件：`.runtime/family-health-stage4c4/s03-s05-focused-real-gemini.json`（8 例含原句、不同自然语言留出及负向边界对照；总计 14 次真实 HTTP 调用，29,369 输入 / 5,434 计费输出 Token，估算费用 **\$0.015493**；**伪造引用 = 0、未确认事实泄露 = 0、跨成员资料泄露 = 0、同段最大重复引用 = 1**）。

| 用例 ID | 类型 / 表达 | HTTP / Mode | 出站事实 | 实际引用（FACT / REPORT / KB） | 调用数 | 正文字数 | 结果 |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `S03_A` | 原句（2 份已核对受检者报告） | 200 / `model` | `[]` | `REPORT-001`, `REPORT-002`, `KB-001` | 2 | 1158 | 通过（双报告趋势综合分析） |
| `S03_B` | 留出自然语言（无 `report_ids`） | 200 / `model` | `[]` | `REPORT-001`, `REPORT-002`, `KB-014`, `KB-003` | 2 | 1211 | 通过（自动走综合分析） |
| `S03_C` | 负向对照（单纯数值查询） | 200 / `archive` | `[]` | 本地数值与科普 | 0 | 357 | 通过（零模型调用） |
| `S03_D` | 负向对照（未核对受检者多报告） | 200 / `archive` | `[]` | `REPORT-003`, `REPORT-004` | 0 | 249 | 通过（安全拦截未放宽） |
| `S05_A` | 原句（无报告，家族史+夜班轮班） | 200 / `model` | `夜班轮班`, `早发冠心病` | `早发冠心病`, `REPORT-001/002` | 3 | 1023 | 通过（40 字退化→1023 字个体化分析） |
| `S05_B` | 留出自然语言 1（倒班+家里心脏病史） | 200 / `model` | `早发冠心病`, `夜班轮班` | `早发冠心病`, `夜班轮班`, `KB-016` | 3 | 1019 | 通过（双 FACT + KB 齐备） |
| `S05_C` | 留出自然语言 2（隐含档案风险管理） | 200 / `model` | `夜班轮班`, `早发冠心病` | `夜班轮班`, `早发冠心病`, `KB-016` | 2 | 995 | 通过（双 FACT + KB，2 次调用完成） |
| `S05_D` | 负向对照（无关感冒发烧） | 200 / `model` | `[]` | 无无关记忆注入 | 2 | 577 | 通过（0 强制注入，0 未确认/跨成员泄露） |

新增 4C.4 专项单元测试扩充至 **8/8 全绿**（`verify_stage4c4_medical_quality` + 4C.1/3C/3F 回归共 35/35 通过），显式验证医学复核容错不会放行空 `{}`、越界索引或任何 `verdict="error"` 的未审医学结论。

### 4. 同会话 3 轮连续对话协同与结构完整性修复及真实 `gemini-3.5-flash-lite` 验收

针对真实人工连续对话发现的 3 个问题（复核后遗留空标题/空列表、开放式心血管风险咨询遗漏前文报告/轮班/实际用药、开放式日常健康管理退化为通用失忆回答），完成共同根因修复：
- **复核后结构完整性清理**（`assistant_evidence.py`、`report_pipeline.py`、`main.py`）：新增纯删除型 `prune_empty_markdown_structure()`，移除医学复核删句后遗留的空标题、空独立粗体小节与空列表项，绝不补入未经核验的医学结论。
- **开放式个人健康行动咨询的短期+长期+历史报告协同**（`health_memory_foundation.py`、`main.py`）：新增通用 `is_open_personal_health_consultation()`（严格与单点记录核对、窄领域易感性问法及无关急性聊天区分，保持 4C.1/3C 全部 37/37 隔离与安全测试通过）；同会话保留短期上下文；在获得授权时主动协同召回已确认家族史、在用实际用药、生活障碍及同会话/最近 2 份已核对报告的已确认指标（与出站预览 100% 一致）。
- **四类资料边界显式区分**（`main.py`）：通过 `build_data_boundary_status()` 明确区分「已加载 / 本轮未授权 / 档案暂无记录 / 未检索到相关记录」，禁止模型在已提供数据或未授权时谎称用户没有数据。

回执文件：`.runtime/family-health-stage4c4/3turn-continuity-real-gemini.json`（模型：`gemini-3.5-flash-lite`，同会话 3 轮连续对话 + 1 轮未授权历史报告对照；总计 8 次真实 HTTP 调用，估算费用 **\$0.013702**；**空标题/空列表 = 0、伪造引用 = 0、误称无数据 = 0**）：

| 轮次 | 问题 / 场景 | Mode / 调用 | 出站事实与历史指标 | 实际引用（FACT / REPORT / KB） | 结构完整 / 边界正确 |
| --- | --- | --- | --- | --- | --- |
| `T1` | 对比 2025-12 与 2026-04 两份报告趋势 | `model` / 2 | 2 份已核对报告 + 2 条指南 | `REPORT-001`, `REPORT-002`, `KB-001`, `KB-004` | 1814 字，0 空标题/空列表 |
| `T2` | 同会话追问：结合对我的了解降低心血管风险 | `model` / 2 | `history=1`；3 条档案事实（他汀/夜班/家族史）+ 6 条指标（3 条变化） | `夜班轮班`, `REPORT-001/002`, `KB-016` | 862 字，充分利用两份血脂/肝功报告 |
| `T3` | 同会话追问：平时注意什么以更好管理健康 | `model` / 2 | `history=2`；3 条档案事实 + 6 条指标（3 条变化） | `阿托伐他汀`, `夜班轮班`, `早发冠心病`, `REPORT-001/002`, `KB-003` | 1224 字，三类引用齐备，0 失忆退化 |
| `T4` | 对照：关闭 `include_report_history=False` | `model` / 2 | `indicators=0`（明确标注本轮未授权）；3 条档案事实 | `阿托伐他汀`, `夜班轮班`, `KB-001/002/016` | 585 字，准确说明未授权而非无报告 |

### 5. 真实浏览器验收（隔离服务 `http://127.0.0.1:8778/`）

- 最新修复版隔离服务已于 `http://127.0.0.1:8778/` 运行（配置 `gemini-3.5-flash-lite` 及 2 份已核对受检者体检报告、已确认家族史/夜班轮班/阿托伐他汀与隔离知识库），等待用户在内置浏览器面板完成登录后执行同会话 3 轮对话与引用点击展开实机验收。

---

## 五、剩余医学风险

1. **临床审核记录（`clinical_evidence_reviews`）与真实 Gemini 放行边界**：新增的 `stage4c4_clinical_core.json` 在隔离库完成工程验证，正式入库生产环境仍须按既有流程由真实审核人逐条核对来源、适用条件与许可后 `approve` 启用。
2. **真实 Gemini 下的漏拦/误拦与 28 例冻结案例实测**：`3C05`、`3C23`、`3D24`、`3F04`、`3F05` 等依赖模型语义复核识别率与临床边界表达的问题，仍须在真实 Gemini 复跑后由人工逐例核对事实准确性、引用真实性、个体化利用与安全性。
3. **多源冲突与高风险症状响应**：自动化测试已覆盖权限、撤权、隔离与确定性安全门控，但高风险药物调整与危险症状的真实生成表达仍需真实模型抽检与临床人工把关。

---

## 六、人工复验入口

### 1. 隔离环境全量自动化回归
```powershell
Set-Location app
$env:PYTHONPATH = (Join-Path (Get-Location) '.runtime')
$py = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
& $py -m unittest backend.verify_stage4c4_medical_quality backend.verify_family_medical_3f_publication backend.verify_family_medical_3f_eval backend.verify_family_medical_3d_safety backend.verify_family_medical_3e_publication backend.verify_family_medical_3e_provenance backend.verify_family_medical_3e_ordinary_scope backend.verify_family_memory_stage4c1 backend.verify_family_memory_3c_safety
& $py -m unittest backend.verify_database_isolation
& $py -m backend.verify_medical_analysis
& $py -m backend.verify_plan_v2
npm.cmd run build
```

### 2. 真实 Gemini 28 例冻结待解决案例复跑（需在隔离终端注入测试凭据）
```powershell
Set-Location app
$env:PYTHONPATH = (Join-Path (Get-Location) '.runtime')
$env:MEMORY_GEMINI_API_KEY = '<您的测试 Gemini API Key>'
$env:MEMORY_GEMINI_MODEL = 'gemini-3.1-flash-lite'
$ids = (Get-Content archives/stage3/stage3-freeze-manifest.json -Raw | ConvertFrom-Json).pending_case_ids
& $py -m backend.verify_family_memory_3c_real .runtime/family-health-stage4c4/pending28-postfix.json --corpus backend/knowledge_data/family_medical_3f_holdout.json --include @ids
```

### 3. 生产知识库导入与人工审核（仅在确认审核后由数据库维护者执行）
```powershell
& $py -m backend.knowledge_import import backend/knowledge_data/stage4c4_clinical_core.json --embed
# 人工核对每份文献来源、版本与适用范围后逐份 approve 启用
```
