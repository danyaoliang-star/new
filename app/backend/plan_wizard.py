"""Constrain model choices to server-owned low-risk activities."""
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Literal
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field

from backend.plan_execution import PlanSchedule


class WizardRequest(BaseModel):
    request_key: str = Field(min_length=16, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    goal: Literal["饮食习惯", "日常活动", "健康记录", "作息规律"]
    use_archive: bool = False
    use_existing: bool = False
    use_context: bool = False
    context_focus: str = Field(default='', max_length=200)
    source_message_id: int | None = Field(default=None, gt=0)
    report_ids: list[int] = Field(default_factory=list, max_length=3)
    ability: Literal["unsure", "comfortable", "limited"]
    restricted: bool
    preference: Literal["morning", "evening", "flexible"]
    cycle_days: Literal[7, 14, 28] | None = None
    weekly_days: int = Field(default=7, ge=1, le=7)
    daily_minutes: int | None = Field(default=None, ge=1, le=180)
    intensity: Literal["light", "usual"] = "light"
    destination: str = Field(default="", max_length=500)
    use_model: bool = True


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    days: int = Field(strict=True, ge=1, le=7)
    sessions: int | None = Field(default=None, strict=True, ge=1, le=7)
    focus: Literal['routine', 'goal', 'feedback', 'measurement'] = 'routine'
    fact_ids: list[str] = Field(default_factory=list, max_length=3)


class ModelDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[Candidate] = Field(min_length=1, max_length=4)


class TaskDates(PlanSchedule):
    id: str = Field(max_length=64)
    target_amount: float | None = Field(default=None, gt=0, le=1000000, allow_inf_nan=False)
    custom_kind: Literal["饮食", "运动", "健康记录", "作息"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)
    start: date
    end: date


class WizardConfirm(BaseModel):
    items: list[TaskDates] = Field(min_length=1, max_length=8)


_COUNT = r'(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百]+)'
_DURATION = re.compile(rf'(?<![\d.负-])(?:(?P<count>{_COUNT})\s*(?:分钟|min\b)|(?P<half>半小时))')
_WEEKLY = re.compile(rf'(?:每周|每(?:个)?星期|一周)\s*(?P<cap>最多|至多|不超过)?\s*只?(?:安排|能安排|记录|做|有)?\s*(?P<count>{_COUNT})\s*(?:天|次|回)')
_WEEKDAY = re.compile(r'(?P<repeat>每(?:个)?)?(?:周|星期)(?P<day>[一二三四五六日天])(?!次|回|天|遍)')
_WEEKDAY_INDEX = {name: index for index, name in enumerate('一二三四五六日')} | {'天': 6}
_AVAILABILITY = re.compile(r'(?:最多|至多|不超过|控制在|限制为|预留|留出|花|用|有|抽出?|划出|拿出|能投入|空出|记录|整理|每次|单次|一次)\s*$')
_EVENT = re.compile(r'(?P<event>早餐|午餐|晚餐|早饭|午饭|晚饭|吃饭|饭|起床|下班|上班|午睡醒|醒来|交接|交班|睡觉|就寝|睡)\s*(?P<relation>之后|之前|以后|以前|后|前|时)')
_NOT_SELECTED = re.compile(r'(?:不想|不要|不需要|不选|避免在|不能在|不在)\s*$')
_SHIFT = re.compile(r'轮班|倒班|换班|[夜晚]班|班次不固定')
_NO_CLOCK = re.compile(r'(?:不能|不要|不想|不宜|避免)[^，。；]{0,10}固定[^，。；]{0,8}(?:时间|钟点|时刻|时段)')
_RECORD_ONLY = re.compile(r'(?:只|仅)(?:做|进行)?记录|(?:医生|医师)(?:要求|建议|提醒)?(?:暂)?(?:不要|不能|禁止|限制|不让)\w{0,10}(?:运动|训练|活动)|(?:不新增|不安排|不开始)(?:新的)?(?:运动|训练)')
_MEDICAL_TIMING = re.compile(r'服药|吃药|服用|注射|用药间隔|测(?:血压|血糖|量)|抽血|采血|化验|(?<!准备)复查')
_RECORD_ACTION = re.compile(r'核对|整理|准备|回顾|记录')
_AVOID_LOAD = re.compile(r'(?:不做|避免|别安排|不要安排)负重')
_ONE_OFF = re.compile(r'(?:一次|一回)(?:[^，。；次回]{0,16})?(?:记录|清单|准备)')
_CHINESE_DIGITS = {digit: index for index, digit in enumerate('零一二三四五六七八九')} | {'两': 2, '〇': 0}


def _whole_number(value):
    if value.isascii():
        return int(value) if value.isdecimal() and len(value) <= 3 else None
    if value in _CHINESE_DIGITS:
        return _CHINESE_DIGITS[value]
    match = re.fullmatch(r'(?:(?P<hundred>[一二两])百)?(?:(?P<ten>[一二两三四五六七八九]?)十)?(?P<unit>[零一二两三四五六七八九]?)', value)
    if match is None or not value:
        return None
    return (_CHINESE_DIGITS.get(match['hundred'], 0) * 100
            + _CHINESE_DIGITS.get(match['ten'], 1) * 10 * (match['ten'] is not None)
            + _CHINESE_DIGITS.get(match['unit'], 0))


@dataclass(frozen=True)
class PlanTiming:
    daily_minutes: int | None
    weekly_days: int
    relative_windows: tuple[str, ...] = ()
    shift_based: bool = False
    record_only: bool = False
    flexible_clock: bool = False
    minutes_from_text: bool = False
    weekly_from_text: bool = False
    exact_weekly_frequency: bool = False
    weekdays: int | None = None
    one_off: bool = False
    event_based: bool = False
    workdays_only: bool = False
    avoid_load: bool = False
    calendar_pending: bool = False
    needs_confirmation: tuple[str, ...] = ()

    def context(self):
        return asdict(self) if (self.relative_windows or self.shift_based or self.record_only
                               or self.flexible_clock or self.minutes_from_text or self.weekly_from_text
                               or self.weekdays or self.one_off or self.event_based or self.workdays_only
                               or self.calendar_pending or self.needs_confirmation) else {}

    def reminder(self, preference):
        if self.flexible_clock or self.workdays_only or self.event_based or self.calendar_pending:
            return None
        return {'morning': '08:00', 'evening': '19:00', 'flexible': None}[preference]

    def instruction(self, preference):
        if preference != 'flexible' and self.reminder(preference):
            return ''
        instructions = []
        if self.relative_windows:
            instructions.append('在' + '或'.join(self.relative_windows) + '执行记录，按实际发生的时间安排。')
        elif self.shift_based:
            instructions.append('随实际班次选择方便的时段记录。')
        if self.workdays_only:
            instructions.append('仅在实际当班时记录，休息日不做。')
        return ''.join(instructions)

    def schedule(self, today, cycle_days, candidate, *, single=False):
        # The calendar works by dates. Do not invent dates for a changing shift or event.
        once = (single or self.one_off or self.workdays_only or self.calendar_pending
                or (self.event_based and self.weekdays is None))
        weekly = cycle_days or self.weekly_from_text or self.weekdays is not None
        window = 1 if once else 7 if weekly else candidate.days
        weekdays = None if once else self.weekdays
        if not once and weekdays is None:
            preferred = self.weekly_days if self.exact_weekly_frequency else candidate.sessions or candidate.days
            sessions = min(preferred, self.weekly_days, window)
            if sessions < window:
                offsets = (index * window // sessions for index in range(sessions))
                weekdays = sum(1 << ((today.weekday() + offset) % 7) for offset in offsets)
        duration = 1 if once else cycle_days or window
        if self.one_off and self.weekdays and not (self.workdays_only or self.calendar_pending):
            today += timedelta(days=next(offset for offset in range(7)
                                         if self.weekdays & (1 << ((today.weekday() + offset) % 7))))
        return {'start': str(today), 'end': str(today + timedelta(days=duration - 1)),
                'weekdays': weekdays, 'once': once}


def plan_timing(body):
    """Extract explicit, non-clinical scheduling constraints from the user's own request."""
    focus = normalize('NFKC', body.context_focus)
    minutes, weekly, windows, named_days = [], [], [], set()
    once = event_based = workdays_only = recurring_weekday = False
    ambiguous_windows, flexible_clock = False, bool(_NO_CLOCK.search(focus))
    unrelated_timing = False
    for clause in re.split(r'[，,。；;：:！？!?\n]', focus):
        action, medical = _RECORD_ACTION.search(clause), _MEDICAL_TIMING.search(clause)
        if medical and (not action or action.start() > medical.start()):
            continue
        events = [item for item in _EVENT.finditer(clause) if not _NOT_SELECTED.search(clause[:item.start()])]
        event_based |= any(clause[:item.start()].rstrip().endswith('每次') for item in events)
        workdays_only |= bool(re.search(r'(?:每个|仅在|只在)(?:当班|[夜晚]班)|休息日不做', clause))
        weekdays = [item for item in _WEEKDAY.finditer(clause) if not _NOT_SELECTED.search(clause[:item.start()])]
        if any(re.search(r'至|到', clause[first.end():second.start()]) for first, second in zip(weekdays, weekdays[1:])):
            unrelated_timing = True
        else:
            named_days.update(_WEEKDAY_INDEX[item['day']] for item in weekdays)
            recurring_weekday |= any(item['repeat'] for item in weekdays)
        once |= not (weekly or recurring_weekday or _WEEKLY.search(clause)) and bool(_ONE_OFF.search(clause))
        offsets = set()
        options = []
        for item in events:
            relation = {'之后': '后', '之前': '前', '以后': '后', '以前': '前'}.get(item['relation'], item['relation'])
            label = item['event'] + relation
            tail = clause[item.end():]
            if (amount := _DURATION.match(tail.lstrip())) and re.match(r'\s*(?:再|开始|后再|时)', tail.lstrip()[amount.end():]):
                offset = 30 if amount['half'] else _whole_number(amount['count'])
                if offset is not None and 1 <= offset <= 180:
                    label += f'{offset} 分钟'
                    offsets.add(item.end() + len(tail) - len(tail.lstrip()))
            options.append(label)
        if len(options) == 1 or (len(options) == 2 and re.search(r'或|任选|任一', clause[events[0].end():events[1].start()])):
            windows.append(tuple(dict.fromkeys(options)))
        elif options:
            ambiguous_windows = True
        for amount in _DURATION.finditer(clause):
            before, after = clause[:amount.start()], clause[amount.end():]
            if amount.start() not in offsets and (_AVAILABILITY.search(before) or not before.strip()
                    or re.match(r'\s*(?:空[档挡]|时间|以内|上限|可用|就够)', after)):
                minutes.append(30 if amount['half'] else _whole_number(amount['count']))
        weekly.extend((_whole_number(item['count']), bool(item['cap'])) for item in _WEEKLY.finditer(clause)
                      if not _NOT_SELECTED.search(clause[:item.start()]))
        if re.match(r'^\s*(?:希望|计划|可以)?\s*(?:每天|每日)\s*(?:记录|整理|核对|散步|步行|打卡)', clause):
            weekly.append((7, False))
        if not _SHIFT.search(clause):
            unrelated_timing |= bool(re.search(r'隔天|隔日|每隔.{1,6}(?:天|周)|每天.{0,3}[两二三四五六七八九2-9]次', clause))
    notes = []
    minute_values = set(minutes)
    daily = body.daily_minutes
    text_minutes = minutes[0] if len(minute_values) == 1 and minutes[0] and 1 <= minutes[0] <= 180 else None
    minutes_from_text = text_minutes is not None and (daily is None or text_minutes <= daily)
    if text_minutes is not None:
        if daily is not None and daily != text_minutes:
            notes.append('文字与表单填写的分钟数不同，草稿采用较短的时长。')
        daily = min(daily, text_minutes) if daily is not None else text_minutes
    elif daily is None and minutes:
        notes.append('请核对每日可投入的分钟数，草稿暂不填写时长。')
    elif daily is not None and minute_values and minute_values != {daily}:
        notes.append('每日时长采用表单所填分钟数，请核对文字与表单。')
    weekly_days = body.weekly_days
    weekly_values = {value for value, cap in weekly}
    explicit_week = 'weekly_days' in body.model_fields_set
    weekly_from_text = (not explicit_week and len(weekly_values) == 1 and not unrelated_timing
                        and all(value is not None and 1 <= value <= 7 for value in weekly_values))
    calendar_pending = False
    if weekly_from_text:
        weekly_days = weekly[0][0]
    elif explicit_week and weekly_values and weekly_values != {weekly_days}:
        notes.append('执行频率采用表单所填天数，请核对文字与表单。')
    elif not explicit_week and (weekly or unrelated_timing):
        weekly_days = 1
        calendar_pending = True
        notes.append('请确认可安排的执行日，草稿暂列一天。')
    weekday_mask = sum(1 << day for day in named_days) if named_days else None
    if weekday_mask and (unrelated_timing or ((weekly_from_text or explicit_week) and len(named_days) > weekly_days)):
        weekday_mask = None
        calendar_pending = True
        notes.append('文字中的执行日与填写频率需要核对，请在确认前调整。')
    elif weekday_mask and not (weekly_from_text or explicit_week):
        weekly_days = len(named_days)
    relative_windows = windows[0] if windows and len(set(windows)) == 1 and not ambiguous_windows else ()
    if ambiguous_windows or len(set(windows)) > 1:
        notes.append('请在执行说明核对适合的相对时段。')
    if (workdays_only or (event_based and weekday_mask is None)) and not once:
        notes.append('这一任务随实际事件或班次执行，草稿暂列一个可调整的日期，请在确认前核对。')
    if body.preference != 'flexible' and (relative_windows or flexible_clock):
        notes.append('请核对表单时段与文字所述安排。')
    avoid_load = bool(_AVOID_LOAD.search(focus))
    return PlanTiming(daily_minutes=daily, weekly_days=weekly_days, relative_windows=relative_windows,
                      shift_based=bool(_SHIFT.search(focus)), record_only=avoid_load or bool(_RECORD_ONLY.search(focus)),
                      flexible_clock=flexible_clock, minutes_from_text=minutes_from_text,
                      weekly_from_text=weekly_from_text,
                      exact_weekly_frequency=weekly_from_text and not any(cap for _, cap in weekly),
                      weekdays=weekday_mask, one_off=once and not (weekly_from_text or recurring_weekday),
                      event_based=event_based, workdays_only=workdays_only, avoid_load=avoid_load,
                      calendar_pending=calendar_pending,
                      needs_confirmation=tuple(notes))


def contextual_task(body, facts, timing):
    if not body.context_focus:
        return None
    facts = facts if body.use_context else ()

    def task(identifier, title, kind, note, basis, sources, *, once=False):
        return {"id": identifier, "title": title, "kind": kind, "note": note, "basis": basis,
                "input_mode": "record", "target_unit": None, "evidence": [], "once": once,
                "fact_ids": [row['id'] for row in sources][:3]}

    visits = [row for row in facts if row['kind'] == 'event' and row['record_type'] == 'visit']
    medication = [row for row in facts if row['kind'] == 'medication' and row['record_type'] in ('actual_use', 'prescribed')]
    habits = [row for row in facts if row['kind'] == 'habit']
    barriers = [row for row in habits if row['record_type'] == 'barrier']
    preparing_visit = re.search(r'复诊|就诊|看诊|就医|出院|门诊|咨询医生', body.context_focus)

    medication_review = re.search(r'核对[^。；]{0,32}(?:用药|服药|药物)|(?:用药|服药|药物)[^。；]{0,16}清单', body.context_focus)
    if body.goal in ('健康记录', '日常活动') and (medication_review or medication and preparing_visit):
        return task('medication_reconciliation', '整理一份用药核对清单', '健康记录',
                    '找出原处方、药盒或本人记录。分栏写下已有方案、实际使用与仍待核对的差异，注明每栏来源。准备就诊时可把清单交给医生。',
                    '以已授权的用药档案作为核对线索。' if medication else '按本次要求整理用药核对清单。',
                    [*medication, *visits], once=not (timing.weekly_from_text or timing.weekdays))
    if body.goal in ('健康记录', '日常活动') and preparing_visit and (visits or timing.one_off):
        return task('visit_preparation', '整理一次就诊沟通清单', '健康记录',
                    '先找出上次就诊材料，记录现在的症状、已有活动限制和想问医生的问题。不清楚的结果留空，活动安排待核对。',
                    '已有就诊背景适合用来准备沟通。' if visits else '按本次要求准备就诊沟通。', visits, once=True)

    if body.goal == '饮食习惯':
        drinking_barriers = [row for row in barriers if re.search(r'饮水|喝水|取水|水源|限液', row['name'])]
        if drinking_barriers:
            return task('hydration_access_log', '记录取水与饮水障碍', '饮食',
                        '在一次方便的用餐或休息时段，记下是否有水可取、饮水是否受限以及原因。有既定饮水限制时按原安排执行。',
                        '先找出日常补水安排中的实际困难。', drinking_barriers)
    if body.goal == '日常活动':
        shifts = [row for row in habits if re.search(r'轮班|倒班|夜班|班次', row['name'])]
        walking = [row for row in habits if row['record_type'] == 'preference' and re.search(r'步行|走路|散步', row['name'])]
        wants_exercise = _wants_concrete_activity(body.context_focus) and not timing.record_only
        if wants_exercise:
            joint_restricted = body.restricted or timing.avoid_load or bool(re.search(r'旧伤|膝盖|膝部|关节|腰|痛', body.context_focus))
            sources = [*shifts, *barriers, *walking]
            if joint_restricted:
                note = ('安排低冲击、避开膝盖负重的温和运动（如坐姿或站姿上肢拉伸、肩颈放松、轻度核心激活或平地缓步），'
                        '避免深蹲、跑跳、爬楼等膝关节负重动作。感到关节或身体不适立即停止，并以医生评估为准。')
                if shifts or timing.shift_based:
                    note += '按实际班次在休息间隙或下班后灵活完成，不固定打卡钟点。'
                return {"id": "low_impact_joint_safe_exercise", "title": "低冲击舒缓运动（避开膝盖负重）", "kind": "运动",
                        "note": note, "basis": "结合你的运动目标与关节保护/班次限制，生成低冲击、避开负重的日常运动安排。",
                        "input_mode": "completion", "target_unit": None, "evidence": [], "once": False,
                        "fact_ids": [row['id'] for row in sources][:3]}
            if shifts or timing.shift_based:
                note = '按实际班次在休息间隙或下班后安排轻缓步行、全身拉伸等低强度运动，感到不适即停。'
                return {"id": "shift_gentle_exercise", "title": "随班次安排低强度运动", "kind": "运动",
                        "note": note, "basis": "结合班次节奏安排低强度日常运动，不固定打卡钟点。",
                        "input_mode": "completion", "target_unit": None, "evidence": [], "once": False,
                        "fact_ids": [row['id'] for row in sources][:3]}
        if shifts:
            note = '按当班安排，选择休息间隙或下班后方便记录的时段。如果当天做了自己已能舒适完成的活动，写下时段和感受；没有做就记录原因。'
            if walking:
                note += '原本就有散步时，可记录那一次。'
            return task('shift_activity_log', '按班次记录已有活动', '运动', note,
                        '执行时段随班次调整。', [*shifts, *walking])
        if barriers:
            note = '记录一次自己已能舒适完成的日常活动，或写下当天遇到的障碍。无需靠不舒服的动作完成记录。'
            if walking:
                note += '已有舒适的散步时，可以记录那一次。'
            return task('adapt_activity_log', '记录舒适活动或执行障碍', '运动', note,
                        '按已记录的执行困难调整记录内容。', [*barriers, *walking])
    return None


def _wants_concrete_activity(text):
    """True when the user asks for an actual exercise/movement arrangement rather than a logging-only task."""
    focus = (text or '').strip()
    if not focus:
        return False
    if re.search(r'(?:不是|不要|别只|不想只|别做|不要只).{0,6}记录', focus):
        return True
    if re.search(r'只(?:做)?记录|记录(?:一下|每天|已有|当前|日常)?(?:活动|运动|步数)', focus):
        return False
    return bool(re.search(r'(?:运动|锻炼|健身|活动)(?:计划|方案|安排|日程)|具体.{0,8}(?:运动|锻炼|活动)|散步|步行|拉伸|瑜伽|有氧', focus))


def task_options(body, adult, indicators, *, facts=(), timing=None):
    def option(identifier, title, kind, note, basis, codes=(), mode="record", unit=None):
        return {"id": identifier, "title": title, "kind": kind, "note": note,
                "basis": basis, "input_mode": mode, "target_unit": unit, "evidence": [row["id"] for row in indicators if row["code"] in codes][:5]}

    rows = {
        "饮食习惯": [
            option("meal_log", "记录一餐的搭配", "饮食", "简单记录主食、蔬菜和蛋白质来源。",
                   "从可回顾的一餐记录开始。", ("ldl", "tg", "fbg")),
            option("vegetable_check", "记录今天是否吃了蔬菜", "饮食", "记录实际情况，按已有饮食要求选择。",
                   "关注日常饮食是否有蔬菜。", mode="yes_no"),
            option("nutrition_label", "记录一份食品的营养标签", "饮食", "记录包装标注的份量和感兴趣的营养成分。",
                   "用可核对的标签帮助回顾饮食选择。", ("ldl", "tg", "fbg")),
        ],
        "日常活动": [
            option("activity_log", "记录一次日常活动", "运动", "记录当天已有的活动及感受，按已有活动限制执行。",
                   "用现有活动记录建立执行基线。", mode="number", unit="分钟"),
        ],
        "健康记录": [
            option("record_review", "核对当天健康记录", "健康记录", "查看已经测量的数据和测量条件，补齐遗漏。",
                   "便于回顾实际记录。", tuple(row["code"] for row in indicators)),
        ],
        "作息规律": [
            option("sleep_log", "记录起床和就寝时间", "作息", "记录实际时间，观察自己的作息规律。",
                   "从连续几天的记录了解当前作息。"),
            option("evening_routine", "记录睡前做了什么", "作息", "简单记录你睡前做过的一项活动和大致时间。",
                   "识别哪些日常安排可能影响你的入睡时间。"),
        ],
    }[body.goal]
    timing = timing or plan_timing(body)
    if body.goal == "作息规律" and (not body.use_model or timing.event_based):
        rows = rows[:1]
    if body.goal == "日常活动" and adult and not timing.record_only:
        if body.ability == "comfortable" and not body.restricted:
            rows.append(option("easy_walk", "按平时节奏轻松步行", "运动",
                               "在自己已熟悉且舒适的活动范围内安排，感到不适就停下。",
                               "你选择了可舒适进行日常活动，并确认没有活动限制。", mode="completion"))
        elif _wants_concrete_activity(body.context_focus):
            rows = [option("low_impact_joint_safe_exercise", "低冲击舒缓运动（避开膝盖负重）", "运动",
                           "安排低冲击、避开膝盖负重的温和运动（如坐姿或站姿上肢拉伸、肩颈放松、轻度核心激活或平地缓步），避免深蹲、跑跳、爬楼等负重动作，不适即停并遵医嘱。",
                           "结合你的运动目标与安全限制，生成温和低冲击的日常运动安排。", mode="completion")]
    if tailored := contextual_task(body, facts, timing):
        rows = [tailored]
    for row in rows:
        row.update(reminder_time=timing.reminder(body.preference), weekdays=None)
    return rows


def model_tasks(answer, options, *, fact_ids=()):
    raw = answer.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    if not raw.startswith('{'):
        start, end = raw.find('{'), raw.rfind('}')
        if start != -1 and end > start:
            raw = raw[start:end + 1]
    result = ModelDraft.model_validate_json(raw)
    if any(task.sessions is not None and task.sessions > task.days for task in result.tasks):
        raise ValueError("Sessions exceed the schedule window")
    ids = {task.id for task in result.tasks}
    by_id = {item['id']: item for item in options}
    if len(ids) != len(result.tasks) or not ids.issubset(by_id):
        raise ValueError("Invalid task selection")
    if any(len(set(task.fact_ids)) != len(task.fact_ids) or not set(task.fact_ids).issubset(fact_ids)
           for task in result.tasks):
        raise ValueError("Invalid health fact reference")
    # The option carries the facts that actually shaped it. A model-selected
    # reference to unrelated authorized context cannot become a published source.
    return [task.model_copy(update={'fact_ids': by_id[task.id].get('fact_ids', [])}) for task in result.tasks]


_PLAN_DRAFT_CANCEL = re.compile(r'^(?:算了|不用了?|取消|不要|暂不创建|不建了|放弃)(?:这个|当前|这份)?(?:计划|草稿)?[。!！]?$')
_PLAN_DRAFT_CONFIRM = re.compile(r'^(?:确认|同意|好的|可以|就按这个|就这样)(?:创建|保存|生效)?(?:这个|这份|当前)?(?:计划|草稿)?(?:吧|了)?[。!！]?$')
_PLAN_DRAFT_MODIFY = re.compile(
    r'(?:改成|改为|调整|换成|修改|延长|缩短|增加|减少|去掉|取消周|周末不做|工作日做|标题改成|名字改成|名称改成|保持不变|其他.{0,6}不变)'
    r'|(?:每周|一周)\s*(?:\d+|[一二两三四五六七])\s*(?:次|天|回)'
    r'|(?:每次|单次|每天)\s*(?:\d+|[一二两三四五六七八九十]+)\s*分钟'
    r'|(?:周|星期)[一二三四五六日天](?!次|回|天|遍).{0,8}(?:做|安排|打卡|不)'
    r'|(?:我想要|我要|给我|换成|不要|不是).{0,16}(?:运动|锻炼|活动|饮食|作息|安排|方案|计划|记录|拉伸|步行|温和|轻松)'
)
_UNRELATED_TOPIC = re.compile(
    r'体检报告|检验报告|化验单|参考范围|参考区间|低密度脂蛋白|高密度脂蛋白|转氨酶|胆红素|糖化血红蛋白|高脂血症|糖尿病|脑梗|家族病史|用药记录|怎么上传'
)
_TITLE_OVERRIDE = re.compile(r'(?:标题|名称|名字)(?:改成|改为|换成|叫)\s*[「“"\']?([^「」“”"\'，。！？\n]{2,40})[」”"\']?')


def is_plan_draft_modification(question):
    """Detect conversational cancellation, confirmation hint, or refinement of an active unconfirmed plan draft."""
    text = (question or '').strip()
    if not text or _UNRELATED_TOPIC.search(text):
        return None
    if _PLAN_DRAFT_CANCEL.fullmatch(text) or re.search(r'(?:取消|放弃|不要)(?:这个|当前|这份)?(?:计划)?草稿', text):
        return 'cancel'
    if _PLAN_DRAFT_CONFIRM.fullmatch(text):
        return 'confirm_hint'
    if _PLAN_DRAFT_MODIFY.search(text):
        return 'modify'
    return None


def _infer_goal(text, fallback='日常活动'):
    if re.search(r'作息|睡眠|睡觉|早睡|入睡|熬夜|午休', text) and not re.search(r'饮食|吃饭|运动|锻炼|散步|跑步', text):
        return '作息规律'
    if re.search(r'饮食|吃饭|早餐|午餐|晚餐|清淡|少油|少盐|蔬菜|减脂餐|控糖餐|喝水|饮水', text):
        return '饮食习惯'
    if re.search(r'记录|核对|复查|清单|监测|测量|打卡', text) and not re.search(r'运动|锻炼|散步|走路|跑步|饮食|睡眠', text):
        return '健康记录'
    if re.search(r'运动|锻炼|活动|散步|走路|跑步|健身', text):
        return '日常活动'
    return fallback


def _infer_preference(text, fallback='flexible'):
    if re.search(r'轮班|倒班|夜班|班次不固定|不固定|灵活', text):
        return 'flexible'
    if re.search(r'早[上晨饭餐]|清晨|上午|起床', text):
        return 'morning'
    if re.search(r'晚[上饭餐]|下班|睡前|傍晚|夜间', text):
        return 'evening'
    return fallback


def _infer_cycle_days(text, fallback=7):
    if re.search(r'28\s*天|四周|4\s*周|一个月|1\s*个月', text):
        return 28
    if re.search(r'14\s*天|两周|2\s*周|半个月', text):
        return 14
    if re.search(r'7\s*天|一周|1\s*周', text):
        return 7
    return fallback


def _infer_restricted(text, fallback_ability='comfortable', fallback_restricted=False):
    if re.search(r'旧伤|膝盖|膝部|腰疼|腰痛|关节|痛|不适|受限|医生要求|不宜|避免负重|不能剧烈|刚手术|恢复期', text):
        return 'limited', True
    if re.search(r'没有(?:活动)?限制|身体正常|无不适|可以正常运动', text):
        return 'comfortable', False
    return fallback_ability, fallback_restricted


def _merge_focus(base_focus, modification):
    """Merge a conversational modification onto prior constraints without creating conflicting frequency/duration."""
    merged = (base_focus or '').strip()
    mod = (modification or '').strip()
    if not merged:
        return mod[:200]
    if _WEEKLY.search(mod):
        merged = _WEEKLY.sub('', merged)
    if _DURATION.search(mod):
        merged = _DURATION.sub('', merged)
    if _WEEKDAY.search(mod):
        merged = _WEEKDAY.sub('', merged)
    combined = f'{merged}；{mod}' if merged.strip('；;，, ') else mod
    return combined[:200]


def infer_chat_plan_request(question, *, request_key, source_message_id=None, use_model=False, destination='',
                            use_context=True, use_archive=False, use_existing=True, base_request=None):
    """Build a WizardRequest directly from natural-language chat input (or a conversational edit)."""
    text = (question or '').strip()
    title_match = _TITLE_OVERRIDE.search(text)
    title_override = title_match.group(1).strip() if title_match else None
    if base_request is not None:
        goal = _infer_goal(text, fallback=base_request.goal)
        preference = _infer_preference(text, fallback=base_request.preference)
        cycle_days = _infer_cycle_days(text, fallback=base_request.cycle_days or 7)
        ability, restricted = _infer_restricted(text, fallback_ability=base_request.ability,
                                                fallback_restricted=base_request.restricted)
        focus = _merge_focus(base_request.context_focus, text)
        src_id = base_request.source_message_id or source_message_id
    else:
        goal = _infer_goal(text)
        preference = _infer_preference(text)
        cycle_days = _infer_cycle_days(text)
        ability, restricted = _infer_restricted(text)
        focus = text[:200]
        src_id = source_message_id
    req = WizardRequest(
        request_key=request_key,
        goal=goal,
        use_archive=use_archive,
        use_existing=use_existing,
        use_context=use_context,
        context_focus=focus,
        source_message_id=src_id,
        ability=ability,
        restricted=restricted,
        preference=preference,
        cycle_days=cycle_days,
        intensity='light',
        destination=destination if use_model else '',
        use_model=use_model,
    )
    return req, title_override


def needs_plan_safety_clarification(question, req, *, has_activity_barrier=False):
    """Ask only essential safety questions in natural language when an activity request lacks key details."""
    if req.goal != '日常活动':
        return None
    timing = plan_timing(req)
    has_detail = bool(
        timing.weekly_from_text or timing.minutes_from_text or timing.weekdays
        or timing.shift_based or timing.record_only or timing.avoid_load
        or req.restricted or has_activity_barrier
        or re.search(r'散步|步行|走路|拉伸|瑜伽|慢跑|轻松|低强度|没有限制|无不适', question or '')
    )
    if has_detail:
        return None
    return (
        '为了在对话里直接为你生成安全可执行的运动计划草稿，请先补充两点：\n\n'
        '1. 每周大概方便安排几天、每次多少分钟？\n'
        '2. 有没有关节旧伤、胸闷不适、轮班作息或医生交代的活动限制？\n\n'
        '直接回复即可，我会马上生成草稿供你确认。'
    )


_MEDICAL_DECISION_GUARD = re.compile(
    r'用药|服药|吃药|停药|减药|加药|换药|处方|剂量|他汀|降压药|降糖药|胰岛素|诊断|确诊|手术|化验单|体检报告|参考范围|低密度脂蛋白|转氨酶|胆红素|高脂血症|糖尿病'
)
_PLAN_PAUSE = re.compile(r'暂停|先停(?:几天|一下|一停)?|休息几天不(?:做|打卡)')
_PLAN_RESUME = re.compile(r'恢复(?:执行|打卡)?|取消暂停|重新(?:开始|启动|恢复)')
_PLAN_END = re.compile(r'(?:终止|结束|停止|不再执行)(?:这个|当前|刚才的|我的|这份)?(?:运动|饮食|作息|生活|健康)?计划|把.{0,12}计划(?:停掉|结束|终止)')
_EXPLICIT_PLAN_TARGET = re.compile(r'(?:这个|当前|刚才的|我的|已有|生效的|运动|锻炼|饮食|作息|睡眠|生活|健康|记录).{0,6}(?:计划|安排|任务|方案)')
_REMINDER_TIME = re.compile(r'(?:(早上|上午|清晨|中午|下午|傍晚|晚上|晚间)\s*)?(\d{1,2})\s*(?:[:：点时]\s*(\d{1,2}|半)?)\s*(?:分)?')
_WEEKDAY_LABELS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')


def format_weekdays_label(mask):
    if mask is None or mask == 127:
        return '每天'
    days = [_WEEKDAY_LABELS[i] for i in range(7) if mask & (1 << i)]
    return '、'.join(days) if days else '未指定'


def classify_active_plan_action(question, *, has_bound_plan=False):
    """Classify conversational management of an already-active lifestyle plan (separate from medical decisions)."""
    text = (question or '').strip()
    if not text or _MEDICAL_DECISION_GUARD.search(text) or _UNRELATED_TOPIC.search(text):
        return None
    mentions_plan = bool(_EXPLICIT_PLAN_TARGET.search(text))
    if not has_bound_plan and not mentions_plan:
        return None
    if _PLAN_PAUSE.search(text):
        return 'pause'
    if _PLAN_RESUME.search(text):
        return 'resume'
    if _PLAN_END.search(text):
        return 'end'
    if _PLAN_DRAFT_MODIFY.search(text) or _REMINDER_TIME.search(text) or re.search(r'取消提醒|不要提醒|关闭提醒', text):
        return 'edit'
    return None


def _parse_reminder_time(text):
    if re.search(r'取消提醒|不要提醒|关闭提醒|不设提醒', text):
        return '__CLEAR__'
    match = _REMINDER_TIME.search(text)
    if not match:
        if re.search(r'(?:改成|调到|安排在)?早上|清晨', text):
            return '08:00'
        if re.search(r'(?:改成|调到|安排在)?晚上|傍晚', text):
            return '19:00'
        return None
    period, hour_str, minute_str = match.group(1), match.group(2), match.group(3)
    hour = int(hour_str)
    minute = 30 if minute_str == '半' else (int(minute_str) if minute_str and minute_str.isdigit() else 0)
    if period in ('下午', '傍晚', '晚上', '晚间') and 1 <= hour <= 11:
        hour += 12
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return f'{hour:02d}:{minute:02d}'
    return None


def _update_note_minutes(note, minutes):
    text = (note or '').strip()
    replacement = f'本项记录预留 {minutes} 分钟。'
    if re.search(r'本项记录预留\s*\d+\s*分钟[。.]?', text):
        return re.sub(r'本项记录预留\s*\d+\s*分钟[。.]?', replacement, text)
    return f'{text} {replacement}'.strip() if text else replacement


def build_plan_change_proposal(plan_dict, action, question, *, today, current_status, logged_days=()):
    """Build a before/after change draft for an existing Plan without deleting or recreating it."""
    plan_id = plan_dict['id']
    base = {
        'plan_id': plan_id,
        'base_revision': plan_dict['revision'],
        'plan_title': plan_dict['title'],
        'plan_kind': plan_dict['kind'],
        'current_status': current_status,
        'action': action,
        'warnings': [],
    }
    status_labels = {'active': '进行中', 'upcoming': '未开始', 'paused': '已暂停', 'ended': '已结束', 'archived': '已归档'}
    if action in ('pause', 'resume', 'end'):
        target_labels = {'pause': '已暂停', 'resume': '进行中', 'end': '已结束'}
        valid = (
            (action == 'pause' and current_status in ('active', 'upcoming'))
            or (action == 'resume' and current_status in ('paused', 'upcoming'))
            or (action == 'end' and current_status in ('active', 'upcoming', 'paused'))
        )
        if not valid:
            return None, f'计划「{plan_dict["title"]}」当前状态为「{status_labels.get(current_status, current_status)}」，不支持该操作。'
        return {
            **base,
            'action_type': 'lifecycle',
            'lifecycle_action': action,
            'changes': [{'field': 'status', 'label': '计划状态',
                         'before': status_labels.get(current_status, current_status),
                         'after': target_labels[action]}],
        }, None

    # Edit action: preserve all unspecified fields, restrictions, and history.
    proposed = {
        'title': plan_dict['title'],
        'kind': plan_dict['kind'],
        'start': plan_dict['start'],
        'end': plan_dict['end'],
        'note': plan_dict.get('note') or '',
        'weekdays': plan_dict.get('weekdays'),
        'reminder_time': plan_dict.get('reminder_time'),
        'input_mode': plan_dict.get('input_mode') or 'completion',
        'target_amount': plan_dict.get('target_amount'),
        'target_unit': plan_dict.get('target_unit'),
    }
    changes = []
    warnings = []
    text = (question or '').strip()

    # 1. Title override
    if title_match := _TITLE_OVERRIDE.search(text):
        new_title = title_match.group(1).strip()[:100]
        if new_title and new_title != proposed['title']:
            changes.append({'field': 'title', 'label': '计划名称', 'before': proposed['title'], 'after': new_title})
            proposed['title'] = new_title

    # 2. Frequency / weekdays
    tmp_req = WizardRequest(
        request_key='planedit_' + '0' * 12,
        goal='日常活动',
        context_focus=text[:200],
        ability='comfortable',
        restricted=False,
        preference='flexible',
        use_model=False,
    )
    timing = plan_timing(tmp_req)
    new_weekdays = None
    if timing.weekdays is not None:
        new_weekdays = timing.weekdays
    elif timing.weekly_from_text:
        sessions = max(1, min(timing.weekly_days, 7))
        if sessions == 7:
            new_weekdays = None
        else:
            start_day = date.fromisoformat(proposed['start'])
            offsets = (index * 7 // sessions for index in range(sessions))
            new_weekdays = sum(1 << ((start_day.weekday() + offset) % 7) for offset in offsets)
    if new_weekdays is not None or (timing.weekly_from_text and timing.weekly_days == 7):
        if (new_weekdays or 127) != (proposed['weekdays'] or 127):
            if plan_dict['start'] < str(today) or logged_days:
                warnings.append('该计划已开始执行或已有打卡记录，现有执行日频率将保持不变，新的频率建议在下一周期调整。')
            else:
                changes.append({'field': 'weekdays', 'label': '每周执行日',
                                'before': format_weekdays_label(proposed['weekdays']),
                                'after': format_weekdays_label(new_weekdays)})
                proposed['weekdays'] = new_weekdays

    # 3. Duration (minutes)
    if timing.daily_minutes is not None:
        old_note = proposed['note']
        new_note = _update_note_minutes(old_note, timing.daily_minutes)
        if new_note != old_note:
            old_m = re.search(r'本项记录预留\s*(\d+)\s*分钟', old_note)
            changes.append({'field': 'duration', 'label': '单次时长',
                            'before': f'{old_m.group(1)} 分钟' if old_m else '未单独限定',
                            'after': f'{timing.daily_minutes} 分钟'})
            proposed['note'] = new_note

    # 4. Cycle / end date
    if re.search(r'延长|缩短|改为\s*(?:7|14|28)\s*天|两周|四周|一个月', text):
        cycle = _infer_cycle_days(text, fallback=0)
        if cycle:
            start_day = date.fromisoformat(proposed['start'])
            new_end = str(start_day + timedelta(days=cycle - 1))
            if new_end >= str(today) and new_end != proposed['end']:
                changes.append({'field': 'end', 'label': '结束日期', 'before': proposed['end'], 'after': new_end})
                proposed['end'] = new_end

    # 5. Reminder time
    rem = _parse_reminder_time(text)
    if rem == '__CLEAR__' and proposed['reminder_time']:
        changes.append({'field': 'reminder_time', 'label': '提醒时间', 'before': proposed['reminder_time'], 'after': '不提醒'})
        proposed['reminder_time'] = None
    elif rem and rem != '__CLEAR__' and rem != proposed['reminder_time']:
        changes.append({'field': 'reminder_time', 'label': '提醒时间',
                        'before': proposed['reminder_time'] or '不提醒', 'after': rem})
        proposed['reminder_time'] = rem

    # 6. Content / note refinement when user specifies extra content without hitting above fields
    if not changes and not warnings:
        if re.search(r'说明|备注|内容|加上|补充|改为|改成|换成', text):
            updated_note = f'{proposed["note"]} 补充调整：{text[:120]}'.strip()[:500]
            changes.append({'field': 'note', 'label': '执行说明', 'before': proposed['note'] or '无', 'after': updated_note})
            proposed['note'] = updated_note

    if not changes and not warnings:
        return None, f'我理解你想调整计划「{plan_dict["title"]}」，请告诉我具体要改哪一项（例如频率改为每周几次、每次几分钟、提醒时间，或暂停/恢复/结束）。'
    return {
        **base,
        'action_type': 'edit',
        'payload': {
            'title': proposed['title'],
            'kind': proposed['kind'],
            'start': proposed['start'],
            'end': proposed['end'],
            'note': proposed['note'],
            'weekdays': proposed['weekdays'],
            'reminder_time': proposed['reminder_time'],
            'input_mode': proposed['input_mode'],
            'target_amount': proposed['target_amount'],
            'target_unit': proposed['target_unit'],
            'revision': plan_dict['revision'],
        },
        'changes': changes,
        'warnings': warnings,
    }, None



