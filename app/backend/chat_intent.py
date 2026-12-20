"""Route direct conversation actions before loading health evidence."""
import re

from backend.report_chat import explicit_report_analysis_intent, report_followup_intent, report_upload_help_intent


_BOUNDARY = re.compile(r'[。！？!?；;，,\n]+')
_ASK = re.compile(r'怎么|怎样|如何|为什么|为何|怎么办|是否|能否|可以吗|是什么|有哪些|有什么|多少|请问|[？?]')
_NEGATED_ACTION = re.compile(r'(?:不用|无需|不要|别|不想|暂不|先不|不必|不需要)(?:帮我|给我|再|先)*')
_PLAN_CREATE = re.compile(
    r'(?:制定|制订|拟定|拟|规划|设计|做|生成|安排|订|定)(?:一个|一份|一项|个|份|下|一下)?'
    r'[^，。；！？]{0,20}(?:(?:运动|锻炼|活动|饮食|吃饭|作息|睡眠|生活|健康)[^，。；！？]{0,8}(?:计划|方案|安排|日程|表)|计划|锻炼日程|饮食安排)'
    r'|(?:给|帮)(?:我|本人)(?:先)?(?:来|出)(?:一个|一份|个|份)?(?:运动|锻炼|活动|饮食|作息|生活|健康)[^，。；！？]{0,8}(?:计划|方案|安排|日程|表)'
    r'|(?:想要|需要|给我)(?:一个|一份|个|份)[^，。；！？]{0,12}(?:运动|锻炼|活动|饮食|作息|生活|健康)[^，。；！？]{0,8}(?:计划|方案|安排|日程|表)'
)
_PLAN_EXISTING = re.compile(r'(?:已有|现有|已确认|当前|原来|生效).{0,10}(?:计划|安排)|(?:查看|查一下|列出).{0,10}(?:计划|打卡)')
_PLAN_READBACK = re.compile(
    r'(?:请|帮我|给我|麻烦)?(?:查看|查一下|看看|列出)(?:我|本人)?(?:已有|现有|已确认|当前|今天|的|生效)*'
    r'(?:运动|饮食|生活|健康|作息|用药)?(?:计划|安排|打卡记录)'
    r'|(?:我|本人)?(?:今天|现在|目前|已有|现有)(?:有|有哪些|有什么|还有哪些|的)'
    r'(?:生效的|已确认的)?(?:运动|饮食|生活|健康|作息|用药)?(?:计划|安排|打卡任务)(?:完成了吗|完成情况|吗|呢)?'
)
_HEALTH_PLAN = re.compile(r'运动|锻炼|活动|饮食|吃饭|作息|睡眠|生活|健康|走路|散步|跑步|健身')
_FIRST_PERSON = re.compile(r'^(?:我|本人|之前我|最近我|现在我|这周我|从前我)')
_LIFESTYLE_TOPICS = {
    '班次': re.compile(r'轮班|倒班|夜班|晚班|早班'),
    '睡眠作息': re.compile(r'作息|入睡|睡觉|睡眠|起床|晚睡|早睡|熬夜|(?:才|就|还没|准备)睡'),
    '饮食安排': re.compile(r'饮食|吃饭|用餐|早餐|晚餐'),
    '活动安排': re.compile(r'锻炼|运动|散步|走路'),
}
_OBSERVATION = re.compile(
    r'(?:通常|最近|平时|每天|每晚|每周|以前|现在|夜里|凌晨|上班|白天|长期|总是|经常|习惯|受限|不固定|没时间|抽不出|很少|困难|只能|开始|改成|不再|不.*了)'
    r'|(?:在|值|上|排)(?:轮班|倒班|夜班|晚班|早班)'
)
_CORRECTION = re.compile(
    r'更正|纠正|改成|改为|记错|说错|说反|弄错|换成|不再|之前.{0,10}(?:不对|有变)|(?:现在|如今).{0,18}不.{0,14}了'
    r'|(?<!没)(?:改了|变了|换了)|(?:发生|有了)(?:一些)?变化'
)
_ASSUMPTION = re.compile(r'如果|假如|假设|举例|比如说|据说')
_TECHNICAL = re.compile(r'\b(?:redis|sql|mysql|javascript|typescript|python|docker|kubernetes|git|vue|react|linux|http)\b|编译器|操作系统|数据库|排序算法|前端框架', re.I)
_OTHER_DOMAIN = re.compile(r'股票|汇率|航班|铁路|足球|世界杯|电影|诗词|小说|象棋|围棋|数学题')
_HEALTH_ANCHOR = re.compile(r'健康|医学|医疗|报告|病史|患病|用药|血压|血糖|血脂|过敏|癌症|心理|疾病|睡眠|饮食|运动|体检')


def lifestyle_topics(question):
    return [label for label, pattern in _LIFESTYLE_TOPICS.items() if pattern.search(question)]


def conversation_action(question, *, family_statement=False, family_reference=False):
    if explicit_report_analysis_intent(question) or report_followup_intent(question) or report_upload_help_intent(question):
        return None
    clauses = [clause.strip() for clause in _BOUNDARY.split(question) if clause.strip()]
    for clause in clauses:
        action = _PLAN_CREATE.search(clause)
        if (action and _HEALTH_PLAN.search(question) and not _NEGATED_ACTION.search(clause[:action.start()])
                and not clause[:action.start()].endswith(('不', '没', '未'))
                and not _ASSUMPTION.search(clause[:action.start()])
                and not _PLAN_EXISTING.search(clause[:action.end()]) and '用药' not in clause
                and not re.search(r'(?:已经|曾经|昨天|自己)(?:给自己|给我|帮我)?$', clause[:action.start()])
                and not re.search(r'^(?:了没有|了吗|了么|过吗|过没有)', clause[action.end():])):
            return 'plan_create'
    if len(clauses) == 1 and _PLAN_READBACK.fullmatch(clauses[0]):
        return 'plan_lookup'
    if (_TECHNICAL.search(question) or _OTHER_DOMAIN.search(question)) and not _HEALTH_ANCHOR.search(question):
        return 'out_of_scope'
    if family_statement:
        return 'health_correction' if _CORRECTION.search(question) else 'health_statement'
    if family_reference and _CORRECTION.search(question) and not _ASSUMPTION.search(question):
        return 'health_correction'
    if family_reference and re.search(r'(?:我|本人)?(?:不确定|不清楚|还不知道).{0,20}(?:确诊|诊断|患病)', question):
        return 'health_uncertainty'
    lifestyle = lifestyle_topics(question)
    if _FIRST_PERSON.search(question) and lifestyle and not _ASSUMPTION.search(question):
        if _CORRECTION.search(question) and not any(_ASK.search(clause) for clause in clauses):
            return 'health_correction'
        if _OBSERVATION.search(question) and not _ASK.search(question):
            return 'health_statement'
    return None


def family_statement_clauses(question):
    """Keep complete spans for candidate validation and leave their provenance intact."""
    return [part.strip() for part in _BOUNDARY.split(question) if part.strip()]


_GENERIC_REPORT_INTERPRETATION = re.compile(
    r'^(?:请|能不能|可以|麻烦)?(?:再|重新)?(?:帮我|给我|帮忙)?(?:再|重新|继续|接着)?'
    r'(?:(?:综合|全面)?(?:分析|解读|解释|解一下|看一看|看看|看)(?:一下|下)?'
    r'(?:这|那|所选|最新|最近|刚才|上面|本次)?(?:一份|一张|份|张|个|次|两份|几份)?'
    r'(?:体检|检查|检验|化验)?(?:报告|单|结果)?'
    r'(?:并?说明(?:关键|主要|重点)?(?:发现|异常|问题|结论|建议)|并?给出(?:管理|健康|复查)?(?:建议|方向)|吧|吗|呢)?'
    r'|(?:这|那|上面)(?:份|张|个|次)(?:体检|检查|检验|化验)?(?:报告|单)?(?:呢|怎么样|如何))$'
)
_REPORT_COMPARISON = re.compile(r'比较|对比|两次|两份|这俩|这两份|差值|差异|哪项.*变')
_SYNTHESIS_SOURCE = re.compile(
    r'(?:之前|以前|历史|历次|过往|近[几两三]次|前[几两三]次|多次|两次|两份|这两份|上次和这次|去年和今年).{0,14}(?:报告|体检|化验|检查|记录|指标|结果)'
    r'|\d{4}\s*年.{0,12}(?:和|与|对比|比).{0,12}\d{4}\s*年.{0,14}(?:报告|体检|化验|检查|结果)'
    r'|(?:结合|综合|对照|联系).{0,24}(?:报告|体检|用药|服药|病史|家族史|记忆|档案|记录)'
    r'|(?:血脂|肝功能|血糖|血压|肾功能|血常规|甲状腺|指标).{0,10}(?:变化|趋势|走势|波动|控制得|怎么样)'
)
_SYNTHESIS_ACTION = re.compile(r'分析|解读|对比|比较|变化|趋势|评估|看看|总结|结合|综合|解释|判断|建议|说明什么|意味着|健康意义|怎么样|如何|为什么')
_PURE_METRIC_LOOKUP = re.compile(
    r'^(?:请|帮我|给我|麻烦)?(?:查|查一下|查看|查询|列出|看看|告诉我|显示)'
    r'(?:我|本人|当前)?(?:最近|近期|历史|上次|最新|所有|全部)?'
    r'(?:一次|几次|\d+次)?(?:的)?'
    r'(?:血压|血糖|血脂|肝功能|肾功能|血常规|指标|测量|读数|数值|记录)(?:是多少|有哪些|记录|数据|结果)?[？?。!！]?$'
)


def is_full_report_interpretation(question, *, report_count=1, default_question=''):
    """Distinguish full-report interpretation/comparison from targeted follow-up Q&A."""
    text = (question or '').strip()
    if not text or (default_question and text == default_question):
        return True
    compact = re.sub(r'[\s，。！？、；,.!?]+', '', text)
    if _GENERIC_REPORT_INTERPRETATION.fullmatch(compact):
        return True
    if report_count > 1 and _REPORT_COMPARISON.search(text):
        return True
    return False


_CURRENT_REPORT_FOLLOWUP_REF = re.compile(
    r'(?:结合|根据|对照|围绕)(?:这|本|刚才|上面|该)(?:份|张|次)?(?:体检|检查|检验|化验)?报告'
    r'|关于本份报告受检者的补充情况'
)
_MULTI_DATE_SYNTHESIS = re.compile(
    r'(?:之前|以前|历史|历次|过往|近[几两三]次|前[几两三]次|多次|两次|两份|这两份|上次和这次|去年和今年).{0,14}(?:报告|体检|化验|检查|记录|指标|结果)'
    r'|\d{4}\s*年.{0,12}(?:和|与|对比|比).{0,12}\d{4}\s*年'
    r'|(?:血脂|肝功能|血糖|血压|肾功能|血常规|甲状腺|指标).{0,10}(?:变化|趋势|走势|波动)'
)


def is_comprehensive_synthesis_intent(question, *, has_explicit_reports=False, has_bound_report=False,
                                      upload_help=False, pasted_report=False, memory_request=False):
    """Detect multi-source personalized synthesis requests (reports + history + meds + memory).

    When the conversation already has a bound single report (or the user explicitly refers to
    "这份/本份体检报告" without asking for multi-date/historical trends), keep it in the
    report follow-up pipeline so the current report's metrics and evidence are inherited.
    """
    if has_explicit_reports or upload_help or pasted_report or memory_request:
        return False
    text = (question or '').strip()
    if not text or _PURE_METRIC_LOOKUP.fullmatch(text):
        return False
    if _CURRENT_REPORT_FOLLOWUP_REF.search(text) and not _MULTI_DATE_SYNTHESIS.search(text):
        return False
    if has_bound_report and not _MULTI_DATE_SYNTHESIS.search(text):
        return False
    return bool(_SYNTHESIS_SOURCE.search(text) and _SYNTHESIS_ACTION.search(text))


def classify_chat_task(question, *, has_explicit_reports=False, has_bound_report=False, report_count=0,
                       pasted_report=False, memory_request=False, upload_help=False,
                       followup_intent=None, knowledge_only=False, default_question='',
                       report_already_interpreted=False):
    """Classify the chat turn into one explicit routing category."""
    if upload_help:
        return 'upload_help'
    if memory_request:
        return 'memory'
    if pasted_report:
        return 'pasted_report'
    if followup_intent == 'review':
        return 'report_review'
    if is_comprehensive_synthesis_intent(question, has_explicit_reports=has_explicit_reports,
                                         upload_help=upload_help, pasted_report=pasted_report,
                                         memory_request=memory_request):
        return 'comprehensive_synthesis'
    if has_explicit_reports or has_bound_report:
        if is_full_report_interpretation(
                question, report_count=max(report_count, 1), default_question=default_question):
            return 'report_interpretation'
        if (has_explicit_reports or followup_intent == 'analysis') and not report_already_interpreted:
            return 'report_interpretation'
        return 'report_followup'
    if knowledge_only:
        return 'knowledge_only'
    return 'deterministic_query'


