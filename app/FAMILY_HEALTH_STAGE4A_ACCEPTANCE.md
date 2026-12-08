# 4A 报告、健康计划与随访整合验收

2026-12-07 · 本地隔离工程验收

## 交付范围

本轮以最新确认的 4A 业务范围实施。开发前核对了第四阶段实施方案、系统清册、第三阶段归档和剩余风险，并追踪了报告归档、确认、统一趋势、计划草稿、执行记录、随访与周复盘的入口和服务端校验。 [实施方案](FAMILY_HEALTH_STAGE4_INTEGRATION_PLAN.md) · [系统清册](FAMILY_HEALTH_SYSTEM_INVENTORY.md) · [第三阶段归档](FAMILY_HEALTH_STAGE3_FINAL_ARCHIVE.md) · [原发布风险清单](FAMILY_HEALTH_STAGE3_REMAINING_RISKS.md)

- 病历夹上传先保存原件。在详情中可以人工核对，配置可用时也可以单独确认发送给现有云端 OCR。OCR 未完成的人工录入复用报告确认接口，保留原件、档案成员、人工确认时间与版本，且不会把 OCR 状态改成成功。
- 已确认报告可直接进入计划草稿，并预选当前报告。默认初始目标为「健康记录」，可修改。服务端重新检查被选报告与可用指标，用户仍需确认草稿才能创建计划。选择报告和确认向模型发送数据分别处理。
- 已确认报告可作为复查来源。日期留空，日期依据与适用条件由用户填写。复查登记支持关联已有确认报告，复查所关联的来源和结果可回到原件。重复请求没有额外创建复查，重复运行提醒调度也没有生成第二条提醒。
- 复查登记复用已有指标。报告修订后沿用原指标 ID，趋势呈现最新记录，已登记结果显示待核对状态。周复盘继续读取现有执行反馈和可信趋势。确认调整后保留原计划、历史打卡及原报告关联。
- 固定医学解读及证据复核继续使用原路径。计划只接受服务端复验的结构化来源，复查只传报告标识及用户填写的安排。受限医学正文不会经此次联动进入计划、复查、提醒或档案。

## 代码与接口清单

| 类别 | 新增或修改 | 删除 |
| --- | --- | --- |
| 接口 | 修改现有 `POST /members/{id}/reports/{report_id}/confirm` 的人工核对资格，`GET /members/{id}/plan-wizard/sources` 的候选筛选，`GET /members/{id}/plans/{plan_id}/health-basis` 的报告关联及陈旧标记，`POST /members/{id}/care/followups` 的重复提交处理，以及复查读写共用的确认报告版本校验。病历夹通过原 `POST /members/{id}/reports` 归档。上述接口均使用原 `/api/v1` 前缀。新增响应字段为计划依据的 `report_ids`。 | 0 |
| 服务 | 修改共享的 `member_analysis_records`、报告确认、计划来源及复查逻辑。复用原报告指纹、确认快照、报告版本、计划草稿及调整事件。复查创建在已有成员记录上使用行锁，成员、提交者、状态、业务字段和来源全部一致时复用待处理复查。 | 0 |
| 数据库 | 本轮无表、字段、索引或迁移变更。复用报告、指标、计划草稿、计划调整及复查版本表。 | 0 |
| 前端 | `App.vue` 和 `MyAccount.vue` 将指定报告带到正确详情。`MedicalFolder`、`ReportReview`、`PlanCenter`、`PlanWizard`、`ChronicCare` 增加相互跳转、来源及操作反馈。成员或权限版本变更时清理与旧成员相关的入口状态。 | 0 |
| 测试 | 新增 4A Chrome 脚本。扩展第二阶段端到端和服务端回归。旧记忆外传测试显式带上背景同意，同时继续检查未同意时隔离。旧趋势复核测试改用实际上下文结构，并分别提供生成和既有复核的测试回执。 | 0 |

[后端入口](backend/main.py) · [前端导航](src/App.vue) · [浏览器主测试](scripts/verify-family-health-stage4a-ui.cjs) · [周复盘浏览器测试](scripts/verify-family-health-stage2-ui.cjs) · [服务端闭环回归](backend/verify_family_health_stage2.py)

## 端到端验收

环境为临时 SQLite 与独立附件根目录，通过回环地址运行 FastAPI 与真实 Chrome。桌面视口为 1200×930 和 1180×900，移动端为 390×844 的 Chrome 触屏仿真。浏览器夹具禁用外部模型。OCR 候选测试注入合成识别文本，再运行真实解析、校对、确认及入档流程。

| 场景 | 观察结果 | 证据 |
| --- | --- | --- |
| 无模型上传与人工入档 | 上传后原件可看。人工校对后才创建指标。同成员同文件返回原报告 ID。 | [归档状态](archives/stage4a/desktop-mobile/00-archived-without-ocr.png) · [人工确认](archives/stage4a/desktop-mobile/01-confirmed-report.png) |
| OCR 候选到人工确认 | 浏览器打开合成候选，确认测量条件后保存。外部 OCR 未调用。 | [候选确认](archives/stage4a/weekly/00-seeded-ocr-confirmed.png) |
| 报告到计划 | 从报告出发时已选中该报告。本地草稿预览不创建计划，人工确认后生效。 | [报告预选](archives/stage4a/desktop-mobile/02-report-in-plan.png) · [计划草稿](archives/stage4a/weekly/01-plan-draft.png) |
| 打卡、周复盘、计划调整 | 保存部分完成和执行原因，周复盘同时显示新增合成指标与自述原因。调整确认后，新计划保留原报告来源，旧执行记录仍可读取。 | [周复盘](archives/stage4a/weekly/02a-weekly-sources.png) |
| 复查创建、网络中断、重复调度 | 从报告进入后来源已选择，日期留空。在服务端保存成功后主动中断响应，再提交一个完全相同的请求，仅有一条复查。重复运行调度仅有一条提醒。 | [登记结果](archives/stage4a/desktop-mobile/03-followup-result.png) |
| 复查结果、报告修订、趋势 | 登记结果引用现有报告。报告修订后复用指标 ID，复查关联标记陈旧，趋势使用修订值。异常复查按报告参考范围进入周复盘的待核对信息。 | [修订后的趋势](archives/stage4a/desktop-mobile/05-revised-trend.png) · [带结果的周复盘](archives/stage4a/weekly/03a-followup-weekly-review.png) |
| 本人档案与成员隔离 | 在本人档案打开个人报告。同文件进入不同成员档案生成不同报告 ID，用错误成员路径读取返回 404。 | [本人档案](archives/stage4a/desktop-mobile/06-personal-archive.png) |
| 家庭授权和撤回 | 移动视口下只读授权可看报告，无法创建计划。撤权后原件请求返回 403，刷新后不再显示。另在桌面验证复查页面重新获得焦点后清除已撤权内容。 | [移动授权](archives/stage4a/desktop-mobile/04-mobile-authorized-report.png) · [撤权](archives/stage4a/weekly/04-revoked.png) |

## 自动化结果

| 套件 | 通过 |
| --- | ---: |
| 报告、API、成员权限与 OCR 任务回归 | 57 |
| 健康计划与随访闭环 | 16 |
| 计划 V2 与周复盘 | 18 |
| 可信趋势与授权 | 10 |
| 慢病目标和随访 | 4 |
| 健康收件箱 | 4 |
| 医学证据复核、报告发布、3C/3F 安全与既有发布阻塞项回归 | 117 |
| **合计** | **226** |

`vue-tsc --noEmit`、Vite 构建和 `git diff --check` 通过。Vite 仍提示健康图表产物约 502 kB。浏览器和模型适配层测试所用合成数据、受控失败及模型替身只支持工程验收。

## 剩余风险与发布边界

1. 现有外部 OCR 仍走 DeepSeek。未验证真实服务识别、供应商超时与返回数据的实际质量。没有 OCR 的报告可人工入档并用于趋势、计划与复查，独立的单报告云端解读按钮仍沿用原 OCR 就绪条件。Gemini 的 28 条冻结复跑独立保留。
2. 没有针对生产 MySQL 的跨会话并发压测。已验证 SQLite 上同内容重试，以及原提醒调度去重。MySQL 行锁并发路径和不同账号同时安排同一事项尚未实地验证。不同内容、不同提交账号按独立安排处理。
3. 已测试桌面 Chrome 和移动视口仿真。原生 iOS、实体 Android 与 WebView 文件交互未验收。本轮记录了关键跳转和状态，未进行跨版本加载延迟和 P95 测量。
4. 当前业务数据的独立联合备份、固定报告个体医学结论、模型降级信息完整性及历史医学结论人工复核继续构成发布限制。受污染 SQLite 保持隔离。 [第三阶段剩余风险](FAMILY_HEALTH_STAGE3_REMAINING_RISKS.md)

4A 交付止于本地工程验收。原业务数据库、生产配置、医学发布范围和 Harness 默认关闭配置均遵循本轮边界。4B 待确认。

