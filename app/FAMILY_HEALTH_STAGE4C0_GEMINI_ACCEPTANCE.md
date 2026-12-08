# 4C.0 隔离 Gemini 接入记录

2026 年 12 月 8 日。凭据注入隔离进程后，通过真实 Gemini 模型目录鉴权。8773 已启动，验收状态返回 `test=true`、`model_mode=gemini`。测试全部使用合成资料。

## 真实原生能力回执

首次及同模型一次重试使用 `gemini-3.1-flash-lite`，文本请求均得到 503，第二次记录供应商状态 `UNAVAILABLE`。耗时分别为 1,015 和 1,278 毫秒，均无服务端 Token 回执。随后换用独立显式模型 ID `gemini-3.5-flash-lite`，以下四项均为该模型首次结果。 [首次 503](.runtime/family-health-stage4c/gemini-smoke-20261208T054638147547Z.json) · [重试 503](.runtime/family-health-stage4c/gemini-smoke-20261208T054655949800Z.json) · [四项通过回执](.runtime/family-health-stage4c/gemini-smoke-20261208T054750889350Z.json)

| 真实输入 | 校验结果 | 耗时 | 输入／输出 Token |
| --- | --- | ---: | ---: |
| 普通文本 | 按请求返回指定单词 | 6,782 ms | 8／2 |
| 合成 JPEG | 读出图内指定编码 | 12,019 ms | 1,084／5 |
| 单页 PDF | 读出扫描页内指定编码 | 10,317 ms | 553／5 |
| 结构化 JSON | 返回期望字段且类型为整数 | 10,540 ms | 11／11 |

四项合计 1,679 Token。按标准付费单价估算为 **0.0005543 美元**，实际费用以测试项目账单为准。该估算仅覆盖四项原生能力测试。 [Gemini 3.5 Flash-Lite 计费表](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite)

## 8773 应用链路

| 实际操作 | 首次结果 | 复核结果 |
| --- | --- | --- |
| 普通聊天 | HTTP 200，`mode=model`，9,687 ms | 真实模型调用 1 次。 |
| 复合家族病史提取 | HTTP 200，1,852 ms | 同一条合成陈述生成两条待确认候选，分别为父亲糖尿病、母亲脑梗。本次未确认候选，外传同意已撤回。 |
| 授权 OCR | 排队 HTTP 200，60,640 ms 时仍在处理，随后终态为识别超时 | 同一原件重新授权重试，3,057 ms 后返回两项正确的指标、数值、单位及参考范围，但漏掉原件中明确印出的英文报告日期。原件校验一致，当前受检者仍待核对，可信指标写入为 0。 |

本次报告编号为 4，合成原件名为 `4c0-synthetic-lipids.png`。原件包含 `Report date: 2025-08-14`，接口返回 `report_date=null`、`date_candidates=[]`。OCR 适配器当前只保留含指定中文业务标签的日期字符串，存在丢弃英文日期标签的确定性路径。现有回执未保存模型原始日期字段，本次漏项究竟发生在模型输出还是服务端过滤尚需核对。普通聊天、提取和 OCR 的项目级账单用量未从现有适配器取得。

模型鉴权、原生能力和实际接入已证实。报告识别的首次超时与日期漏项是专项修复前记录。8773 保持运行以复查原件、待确认候选与任务回执。 [应用首次回执](.runtime/family-health-stage4c/gemini-app-20261208T054837Z.json) · [OCR 超时终态](.runtime/family-health-stage4c/gemini-ocr-final-20261208T055005Z.json) · [OCR 重试回执](.runtime/family-health-stage4c/gemini-ocr-retry-20261208T055027Z.json)

## OCR 日期专项与最终验收

真实 Gemini 使用同一合成原件复现了故障。HTTP 200 的原始结构化回执包含 `"dates": ["Report date: 2025-08-14"]`，JSON 和 `ReportPage.dates` 均接受该字符串。第一处丢失发生在识别适配器的中文业务标签过滤。公共日期解析当时也只按中文标签评分，并且只支持年在首位的格式。旧的最终结果为日期空值和空候选；持久化及前端忠实呈现了空值。 [真实原文](archives/stage4c0/ocr-date-receipts/baseline-actual.json)

本次保留实际使用的 OCR 提示、`json_object` 响应格式和 `ReportPage` 结构校验。在现有识别适配器和日期解析器中支持常见中英文业务标签、年首数字与紧凑格式、英文月份及无歧义的年尾数字日期。筛选只使用结构化日期字段。采样、检验、报告日期保留各自标签与候选页，按已有优先级预填。相同优先级的冲突、不能判断的月日顺序、缺失日期和未完数字保持待确认。生日和上传日期不参与识别日期候选。数据库仍用现有字段保存日期、候选和版本，已人工确认的日期继续受保护。现有前端日期输入和候选卡保留人工核对。

同一真实回执离线重放，修复前为 `report_date=null`，修复后为 `2025-08-14`，候选标签 `Report date`、来源第 1 页。前后检测名称均为「血脂检测」，两项指标的名称、数值、单位、参考范围和行对应一致。重放增加零外部调用。 [同回复前后对照](archives/stage4c0/ocr-date-receipts/baseline-same-response-after.json) · [日期解析](backend/report_ocr.py#L70) · [页转录](backend/report_vision_ocr.py#L154) · [写入](backend/main.py#L317) · [前端核对](src/components/MedicalFolder.vue#L317)

| 独立合成报告 | 最终日期 | 页请求 | 耗时 | Gemini 回执 Token |
| --- | --- | ---: | ---: | ---: |
| 中文日期 | 2025-11-18 | 1 | 2,457 ms | 1,476 |
| 英文月份及日年顺序 | 2025-11-19 | 1 | 12,346 ms | 1,522 |
| 多日期与数字排列 | 报告 2025-11-20，采样与检验保留为候选 | 1 | 9,247 ms | 1,560 |
| 数字月日顺序有歧义 | 未知 | 1 | 7,490 ms | 1,508 |
| 原件无日期 | 未知 | 2 | 首次 16,727 ms，单次重试 13,507 ms | 首次 503 未返回用量，重试 1,502 |
| 倾斜、低清晰度 | 2025-11-24 | 1 | 9,142 ms | 1,527 |
| 双页扫描 PDF | 2025-11-25，报告日期在第 2 页 | 2 | 11,623 ms | 2,908 |

独立集首次 6/7 完成，保留无日期样本的首次 503 回执。该样本单次重试后，7/7 均符合预期日期或未知状态，报告名称均为「血脂检测」，两条指标所有测试字段一致。基线复现加留出批次共 10 次外部页请求，其中 9 次返回用量，合计 13,515 Token。按已回执用量估算 **0.0067825 美元**。真实浏览器另有 1 次项目内 OCR 调用，耗时 8,254 ms；该应用接口未暴露服务端 Token，未计入估算。首次 503 无用量回执，费用以实际账单为准。 [逐例原始回执与用量](archives/stage4c0/ocr-date-receipts/usage-summary.json) · [官方计费表](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.5-flash-lite)

真实 Chromium 在新建的 [8774 隔离环境](http://127.0.0.1:8774/) 完成聊天上传、原件校验、明确同意 Gemini OCR、状态回读及日期候选显示。日期栏从空值变为 `2025-08-14`，来源显示 `Report date · 第 1 页`。原件字节一致，可信指标写入数为 0。8773 保留原环境及其测试数据，本轮未向外发送该环境里用户上传的原件。 [浏览器回执](archives/stage4c0/browser-result.json) · [实际截图](archives/stage4c0/browser-english-date.png)

原 321 项回归和新增 3 项均通过。故障测试按 503、读超时、成功三个回执运行真实应用队列和持久化路径，重复排队返回 409，重新提交相同原件复用报告 ID。合计 1 份原件、1 条报告、3 个经授权的识别尝试、0 条未经确认的指标；服务端仍按现有显式授权和版本执行重试。真实 503 和前一轮实际超时也单独保留。 [自动化测试](backend/verify_ocr_dates_stage4c0.py) · [真实留出运行器](scripts/verify-family-health-stage4c0-ocr-dates.py)

4C.0 专项工程验收完成。样本为合成报告，只评价可读日期、页面来源、表格字段及失败恢复。低清晰度验证覆盖一张倾斜样本，其他布局和更差画质仍需在报告阶段评估。生产配置、数据库、医学发布限制和 Harness 状态保持原样。28 条冻结用例及预期保留。停在 4C.0 等待人工确认。

## 本机配置及执行

在项目的 `app` 目录打开独立 PowerShell。以下命令使用本机已验证的 Codex Python 和现有 `.runtime` 项目依赖。密钥通过隐藏输入读入当前进程。模型 ID 填写该测试项目实际开通的多模态型号。冒烟通过后才启动隔离服务。 [Gemini 模型目录](https://ai.google.dev/gemini-api/docs/models)

```powershell
$stage4cPython = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
if (!(Test-Path -LiteralPath $stage4cPython)) { throw 'Select a Python interpreter with the project dependencies.' }
$stage4cKey = Read-Host 'Gemini test API key' -AsSecureString
$env:STAGE4B1_GEMINI_KEY = [pscredential]::new('gemini-test', $stage4cKey).GetNetworkCredential().Password
$stage4cKey.Dispose()
$env:STAGE4B1_GEMINI_MODEL = Read-Host 'Exact enabled Gemini model ID'
$env:PYTHONPATH = "$(Get-Location);$(Get-Location)/.runtime"
try {
    & $stage4cPython scripts/verify-family-health-stage4c0-gemini.py
    if ($LASTEXITCODE -eq 0) {
        & $stage4cPython scripts/serve-family-health-stage4b1.py 8773 --mode gemini --dist .runtime/family-health-stage4c/ui-dist
    }
}
finally {
    Remove-Item Env:STAGE4B1_GEMINI_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:STAGE4B1_GEMINI_MODEL -ErrorAction SilentlyContinue
}
```

四项冒烟依次发送合成文本、自生成 JPEG、单页合成 PDF 和带 JSON Schema 的请求。脚本在首次失败时停止，并独立落盘已完成的请求状态、模型版本、响应耗时和服务端用量。它不保存认证信息、请求正文或响应正文。若已核对测试项目的计费档位，可在首次运行冒烟时附加 `--usd-per-million <输入单价> <输出单价>`；保存的是按 Token 和给定单价计算的估算值，实际费用以测试项目账单为准。缺少单价时保留用量，费用标记待核。 [Gemini 生成 API](https://ai.google.dev/api/generate-content) · [官方计费表](https://ai.google.dev/gemini-api/docs/pricing)

原生端点四项通过后，在 [8773](http://127.0.0.1:8773/) 核对真实模式、合成数据和 Gemini 接收方，再验证一条合成聊天、一条选句提取和一次报告识别。原生能力冒烟和应用接入分别记录。

8771 原本地环境、业务数据库、生产配置、医学发布限制和 Harness 默认状态保持原状。321 项回归和 28 条冻结用例及其预期保持原样。
