# 4D 产品体验与统一视觉交互规范（Stage 4D Design Spec）

日期：2026-12-09 · 分支：`stage4d` · 基线：`stage4c4` (`63444a6`)

---

## 一、现状审查核心问题

通过对前端主要页面（聊天、健康总览、病历夹/报告、生活计划与日历、健康档案/我的、家庭成员切换）及 Android WebView 宿主（`WebApp.kt`）的全面代码审查，识别出以下核心体验瓶颈：

1. **聊天界面按钮与卡片堆叠过重**：
   - 每条用户消息下方固定展示 `提取健康事实`、`用这条需求制定计划` 等文本操作，高频重复。
   - 输入框下方平铺 `比较两份报告`、`准备复查` 等辅助入口，顶部额外挂着可展开的 `健康任务` 栏，削弱自然语言主入口。
   - 桌面端被 `mobile.css` 强行限制在 `max-width: 520px`，大屏阅读体检解读与计划卡片显得局促。
2. **Markdown 与医学排版渲染缺陷**：
   - `markdown.ts` 未支持分隔线（`---` / `***`）、Markdown 表格，以及常见医学 LaTeX 表达（如 `$\le 1.8$`、`\ge`、`\times`、`10^9`、`HbA_{1c}`、`\text{mmol/L}`），导致原始符号直接裸露在回答正文中。
3. **医学回答依据分散、重复展开占用视线**：
   - 单条回答下方可能同时并列 4–5 个独立 `<details>`（报告读数与计算、引用的健康档案、历史读数、医学文献、逐份报告明细），信息层级松散。
4. **授权弹窗信息层级与连续对话重复确认**：
   - 同会话连续追问在同一外发范围内每轮均弹窗确认，中断对话流；弹窗内的勾选框、接收服务与外发明细层次偏平。
5. **健康计划草稿表单过重**：
   - `ChatPlanDraft.vue` 默认对每项任务展开标题输入框、开始/结束日期、提醒时间、周一至周日按钮及多行备注文本框，阅读负担过重，未能优先呈现“做什么、频率、时长、注意事项”。
6. **全局视觉不统一与 Android WebView 隐患**：
   - 存在多套混杂配色（灰蓝 `#2e4a6c`、亮蓝 `#205ce8`、靛紫 `#5365f5`、Tailwind 蓝 `#2563eb` 及偏重薰衣草底色 `#eeeefa`）。
   - `style.css` 顶部通过 `@import url('https://fonts.googleapis.com/...')` 加载外链字体，在 Android WebView（`shouldInterceptRequest` 拦截第三方外链）与离线环境下会产生无效请求与字体抖动。
   - 输入框依赖 `field-sizing: content`，在旧版 Android WebView 中不生效。

---

## 二、4D 统一视觉设计规范（Design Tokens）

新增 `src/design-tokens.css` 作为全局唯一视觉变量源：

| 维度 | 规范定义 |
| --- | --- |
| **色彩体系** | 画布 `--bg-canvas: #f6f8fb`；纯白卡片 `--bg-surface: #ffffff`；次级底色 `--bg-subtle: #eff3f8`；细描边 `--border-subtle: #e3e8f0`；主品牌蓝 `--accent-primary: #2563eb`（悬停 `#1d4ed8`，浅底 `#eef4ff`）；主文字 `--text-primary: #141824`，次级文字 `#4e5969`，弱化文字 `#7b8496`；语义色（成功 `#047857/#ecfdf5`、警示 `#b45309/#fffbeb`、异常 `#b91c1c/#fef2f2`）。 |
| **字体栈** | 移除外链 Google Fonts，统一使用系统无衬线字体栈：`-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Microsoft YaHei", "Noto Sans SC", system-ui, sans-serif`。 |
| **排版层级** | 页面标题 `20–22px / 600`；区块标题 `16px / 600`；聊天正文 `15px / line-height 1.72`；辅助元信息 `12px`。 |
| **圆角与间距** | 小组件 `8px`、控件/输入框 `12px`、卡片 `16px`、底部弹窗 `22px`、胶囊 `999px`；移动端触控目标不低于 `40–44px`。 |
| **响应式与 WebView** | 移动端（`< 768px`）与 Android WebView（`data-native="android"`）保持满屏单手操作布局与安全区适配；桌面端（`>= 768px`）容器扩展至 `max-width: 920px`，聊天正文与输入框居中 `max-width: 740px`，对齐 ChatGPT 阅读节奏。 |

---

## 三、五大核心改造方案

### 1. 聊天界面（`XiaokangChat.vue`、`markdown.ts`、`MarkdownMessage.vue`、`chat-layout.css`）
- **精简消息操作**：用户消息仅在命中实际意图（如健康陈述/记忆建议、计划制定诉求）时直接展示对应快捷动作，其余操作收拢至轻量 `更多` 菜单；助手消息底部仅保留简洁元信息、`复制` 与按需出现的 `更多` 菜单。
- **修复 Markdown 与医学符号渲染**：支持分隔线 `<hr>`、响应式 Markdown 表格、安全 LaTeX 数学/医学表达式（`≤ ≥ ± × ÷ ≈ ≠ μ`、上下标、分数、`\text{}`，纯 Vue VNode 渲染零 `v-html`）、有序/无序及嵌套列表，优化行内引用徽章样式。
- **极简输入与文件上传**：支持文本域 JS 自动增高（兼容全部 Android WebView）、拖拽与剪贴板粘贴图片/PDF，优化预览缩略条与 OCR 选项；辅助工具收拢至 `+` 菜单，输入区底部仅保留简洁的 `AI / 本地档案` 模式切换与会话授权状态。
- **状态与中断反馈**：清晰的阶段式思考/核对状态条、可一键重试的中断卡片与清晰的停止生成按钮。

### 2. 医学回答展示（`XiaokangChat.vue`、`ReportAnalysisDetails.vue`）
- 正文与核心结论绝对优先；
- 将原本分散的报告明细、历史读数、健康档案事实、医学文献与 `ReportAnalysisDetails` 收拢为**单一可展开的「参考依据」区域**（默认折叠，摘要一目了然显示各来源数量，如 `参考依据 · 报告 2 · 档案 3 · 文献 2`）；
- 点击正文任意引用标签自动展开该依据区域及内部对应子项并定位高亮，100% 保留原件链接、PDF 原页预览与档案/原对话溯源。

### 3. 授权交互（`XiaokangChat.vue`）
- 重排授权确认弹窗：清晰分层展示成员、提问摘要、外发选项（默认保持最小化不扩大）、实时外发明细摘要与可展开的完整明细/接收服务信息；
- 在**严格保留知情同意、授权撤回、`scope_digest` 与服务端 409 校验**的前提下，支持用户**主动勾选**“本会话同范围内免重复弹窗”；若勾选，后续同会话请求仍实时调用 `/health-context/preview` 校验实际外发条目集合，仅当范围未扩大且无新增未确认个人资料条目时静默携带新 `scope_digest` 发送；一旦范围扩大、成员/会话切换或服务端返回 409，立即重新弹窗核对；底部常驻一键「撤回免确认」入口。

### 4. 健康计划（`ChatPlanDraft.vue`、`ChatPlanChange.vue`、`PlanCenter.vue`）
- **草稿卡片**：默认优先展示清晰的计划名称、执行内容、频率、周期/时长和注意事项；将日期、提醒、执行日多选与详细编辑字段折叠进每项任务的「编辑详情」入口；保留人工确认生效机制。
- **变更对照卡片**：强化 `变更前 → 变更后` 视觉对照，明示保留历史打卡与健康限制。
- **计划与日历页**：统一视觉，增强日历触控与状态层次，不改动任何打卡/复盘/撤销业务接口。

### 5. 全局视觉与移动端（`App.vue`、`HealthOverview.vue`、`MedicalFolder.vue`、`MyAccount.vue`、`MemberSwitcher.vue`）
- 统一全站按钮、卡片、标签页、成员切换底窗与底部导航样式，削减冗余装饰与多层卡片套娃；
- 保障单手拇指热区可达性与 Android WebView 返回键（`window.jiaheHandleBack`）对新增菜单的收起支持。

---

## 四、严格冻结边界确认

- 不新增数据库表；不引入 Agent；不重启 Harness；不重构已验收通过的核心 AI 架构；不修改生产环境与真实数据。
- 用药计划与实际服药事实混淆问题已单独登记于 [FAMILY_HEALTH_PRE_RELEASE_SAFETY_REVIEW.md](FAMILY_HEALTH_PRE_RELEASE_SAFETY_REVIEW.md)。
