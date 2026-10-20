"""对话式择吉引擎（确定性，不依赖外部模型）。

职责只有三件：
  1. 从自然语言里抽取三个槽位：结婚年份 / 女方属相 / 是否有兄弟；
  2. 槽位不全时追问，槽位齐全时调用 day / zodiac 的现有函数计算；
  3. 把计算结果组织成话术，并回答术语与“某天为什么是吉日”。

所有吉凶判定都来自 day.month_days() / day.day_detail()，本模块不自行判断。
会话状态由前端回传 slots，服务端不保存会话，多 worker 部署也不会串话。
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date

from . import day, kb, zodiac
from .llm import LLMError

ZODIACS = list(zodiac.ZODIAC_ORDER)
MIN_YEAR, MAX_YEAR = 1900, 2100

# ==================== 术语知识库 ====================
# 只解释“这个词是什么意思”，不回答“哪天是吉日”——后者永远走计算。
_TERMS = [
    {
        "keys": ["周堂图", "周堂"],
        "title": "周堂图",
        "text": (
            "周堂图是嫁娶择日里的一张值日表：把一个农历月的日子按「夫、姑、堂、翁、第、灶、妇、厨」"
            "八个位置循环排列，大月（30 天）和小月（29 天）的排列方向相反。落在「夫、姑、翁、第、妇」"
            "等位置时要回避，而且分「女方有兄弟」「无兄弟」两套回避表。本工具按日期除以 8 的余数查表。"
        ),
    },
    {
        "keys": ["杨公日", "杨公忌日", "杨公忌", "杨公十三忌"],
        "title": "杨公日",
        "text": (
            "杨公日也叫杨公忌日、杨公十三忌，传统上认为是需要回避嫁娶的日子。本工具的固定表是："
            "正月十三、二月十一、三月初九、四月初七、五月初五、六月初三、七月初一和廿九、"
            "八月廿七、九月廿五、十月廿三、十一月廿一、十二月十九。"
        ),
    },
    {
        "keys": ["月忌日", "月忌"],
        "title": "月忌日",
        "text": "月忌日是每月固定回避的三天：初五、十四、廿三。这三天传统上不宜办喜事，本工具直接排除。",
    },
    {
        "keys": ["金符经", "九星", "妖星", "煞贡", "直星", "人专"],
        "title": "金符经（九星）",
        "text": (
            "金符经九星是逐日轮值的九个星名：妖星、或星、禾刀、煞贡、直星、卜木、角巳、人专、立早。"
            "查表要同时看日干支和月份——正月/四月/七月/十月（孟月）、二月/五月/八月/十一月（仲月）、"
            "三月/六月/九月/十二月（季月）各有一张表。本工具把妖星、或星、禾刀、卜木、角巳、立早视为"
            "不宜嫁娶，煞贡、直星、人专为吉。"
        ),
    },
    {
        "keys": ["十二建星", "建星", "黄黑道", "黄道", "黑道", "建除"],
        "title": "十二建星（黄黑道）",
        "text": (
            "十二建星也叫建除十二神，依次是建、除、满、平、定、执、破、危、成、收、开、闭，"
            "按日支与当月月建的关系排列。其中破、闭为「不可」，定、执、危、成、开为黄道可用，"
            "其余为黑道。本工具据此判定表格里的「黄黑道」一列。"
        ),
    },
    {
        "keys": ["亥不嫁娶", "亥日", "亥"],
        "title": "亥不嫁娶",
        "text": "地支为亥的日子称为亥日。传统有「亥不嫁娶」的说法，本工具把日支为亥的日子直接排除。",
    },
    {
        "keys": ["节气月", "月令"],
        "title": "节气月",
        "text": (
            "节气月是按二十四节气划分的月份，立春起为寅月，惊蛰起为卯月，依次类推。农历月和节气月"
            "并不完全重合，本工具会检查日柱所在月令是否与该农历月对应的节气月一致，不一致就排除。"
        ),
    },
    {
        "keys": ["大利月"],
        "title": "大利月",
        "text": (
            "大利月是按女方属相选出的两个最有利的农历月份。本工具的表是：鼠/马为六月、十二月；"
            "牛/羊为五月、十一月；虎/猴为二月、八月；兔/鸡为正月、七月；龙/狗为四月、十月；"
            "蛇/猪为三月、九月。"
        ),
    },
    {
        "keys": ["忌三相", "三相"],
        "title": "忌三相",
        "text": (
            "忌三相指与女方属相相冲、相害、相刑的三个属相。婚礼当天这三个属相的人一般回避迎送、"
            "陪嫁等环节。例如属兔的忌三相是龙、鼠、猴。"
        ),
    },
    {
        "keys": ["下车方向", "下车", "面向"],
        "title": "下车方向",
        "text": "下车方向指新娘下车（或出门上车）时应面向的方位，按女方属相查表。例如属兔面向西。",
    },
    {
        "keys": ["安床", "坐向", "床位"],
        "title": "安床",
        "text": "安床指新房床位的房间与坐向，按女方属相查表。例如属兔宜北房西间或南房东间，坐南向北。",
    },
    {
        "keys": ["吉日规则", "判定规则", "为什么是吉日", "怎么算", "规则"],
        "title": "吉日判定规则",
        "text": (
            "本工具把七条规则同时套在每一天上：周堂图、杨公日、月忌日、金符经、十二建星（黄黑道）、"
            "亥不嫁娶、节气月。七条全部通过才算吉日——是一票否决，不是打分。所以一个月通常只剩三到五天。"
        ),
    },
    {
        "keys": ["农历", "公历", "阳历", "阴历"],
        "title": "农历与公历",
        "text": (
            "本工具输出的所有日期都是农历（例如「初六」），不是公历。安排婚期时，请先把农历日期"
            "换算成公历，再对外通知亲友。"
        ),
    },
]

# ==================== 文本归一化 ====================

_FULLWIDTH = str.maketrans("０１２３４５６７８９", "0123456789")
_CN_DIGIT = {"〇": "0", "零": "0", "○": "0", "一": "1", "二": "2", "两": "2",
             "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}

_ZODIAC_ALIASES = {
    "老鼠": "鼠", "耗子": "鼠",
    "老虎": "虎",
    "兔子": "兔",
    "猴子": "猴",
    "公鸡": "鸡",
    "犬": "狗",
}

_ZODIAC_CHARS = "鼠牛虎兔龙蛇马羊猴鸡狗猪"

_CN_MONTH = {
    "正": 1, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "冬": 11, "十二": 12, "腊": 12,
}

_DAY_NAME_RE = re.compile(
    r"(初[一二三四五六七八九十]|十[一二三四五六七八九]|二十[一二三四五六七八九]?|廿[一二三四五六七八九]?|三十)"
)

_GREETING = (
    "你好，我是择吉助手。告诉我女方属相、打算哪一年结婚、女方有没有兄弟，"
    "我就按现在的规则把两个大利月和吉日算给你。"
)

_HELP = (
    "你可以这样说：\n"
    "· 「2027 年，女朋友属兔，没有兄弟」\n"
    "· 「改成 2028 年」\n"
    "· 「初六为什么是吉日」\n"
    "· 「什么是杨公日」\n"
    "我会先收集年份、属相、兄弟三项，再用现有规则逐日计算。"
)

_DISCLAIMER = "以上为传统民俗参考，不构成决策建议。"


def _normalize(text):
    text = str(text or "").translate(_FULLWIDTH).replace("\u3000", " ")
    return text.strip()[:500]


# ==================== 槽位抽取 ====================

def _parse_year(text, today):
    """抽取结婚年份；只认明确的四位/两位年份或相对年份，避免把年龄当成年份。"""
    def _birth_context(pos):
        # “1999年出生 / 99年生 / 1999年属兔”里的年份是出生年，不是婚年
        return bool(re.match(r"\s*年?\s*(出生|生人|生的|生|属)", text[pos:pos + 8]))

    # 「1999年出生 / 1999年属兔」是出生年；「2027年属兔」指婚期。
    # 无法从句式区分时，用年份与今年比较：小于今年按出生年跳过。
    for m in re.finditer(r"(?<!\d)((?:19|20)\d{2})(?!\d)", text):
        year = int(m.group(1))
        if not (MIN_YEAR <= year <= MAX_YEAR):
            continue
        if _birth_context(m.end()) and year < today.year:
            continue
        return year

    for m in re.finditer(r"([〇零○一二两三四五六七八九]{4})\s*年", text):
        year = int("".join(_CN_DIGIT[c] for c in m.group(1)))
        if not (MIN_YEAR <= year <= MAX_YEAR):
            continue
        if _birth_context(m.end()) and year < today.year:
            continue
        return year

    for word, delta in (("大后年", 3), ("后年", 2), ("明年", 1), ("来年", 1),
                        ("次年", 1), ("今年", 0), ("本年", 0), ("去年", -1)):
        if word in text:
            return today.year + delta

    for m in re.finditer(r"(?<!\d)(\d{2})\s*年", text):
        if _birth_context(m.end()):
            continue
        n = int(m.group(1))
        year = 2000 + n if n < 50 else 1900 + n
        if MIN_YEAR <= year <= MAX_YEAR:
            return year
    return None


def _parse_zodiac(text):
    """抽取女方属相。先看“女方/她/女朋友”上下文，再看“属X”，最后才认单独的生肖字。"""
    cleaned = text.replace("马上", "").replace("马虎", "")

    m = re.search(
        r"(?:女方|女生|新娘|她|女朋友|对象|老婆|媳妇)[^，。,.!?！？]{0,8}?属\s*([%s])" % _ZODIAC_CHARS,
        cleaned,
    )
    if m:
        return m.group(1)

    m = re.search(r"属\s*([%s])" % _ZODIAC_CHARS, cleaned)
    if m:
        return m.group(1)

    m = re.search(r"([%s])\s*(?:年|生肖|属相)" % _ZODIAC_CHARS, cleaned)
    if m:
        return m.group(1)

    for alias, value in sorted(_ZODIAC_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias in cleaned:
            return value

    found = {c for c in cleaned if c in _ZODIAC_CHARS}
    if len(found) == 1:
        return found.pop()
    return None


_NEG_BROTHER = ("没有兄弟", "无兄弟", "没兄弟", "没有哥哥", "没有弟弟", "没有兄",
                "无兄", "独生女", "独生", "独女", "就她一个", "没有兄弟姐妹", "没兄弟姐妹")
_POS_BROTHER = ("有兄弟", "有哥哥", "有弟弟", "有个哥哥", "有个弟弟", "有兄",
                "兄弟俩", "兄妹俩", "姐弟俩", "哥哥", "弟弟")

# 追问“有无兄弟”时的口语短答：只在槽位缺失且输入很短时才生效，
# 避免“没有”“有”这类词在别的句子里被误当成兄弟回答。
_SHORT_NEG_BROTHER = ("没有", "没", "无", "木有", "冇", "米有", "没得",
                      "没有哦", "没有呀", "没有啦", "没有哈", "没有啊", "没有的",
                      "没哦", "没呀", "没啦", "无哦", "无呀", "无啦", "一个都没有")
_SHORT_POS_BROTHER = ("有", "有的", "有哦", "有呀", "有啦", "有哈", "有啊", "有嘞",
                      "是有的", "有一个")


def _parse_brother(text):
    if "有没有" in text:
        return None          # “有没有兄弟”是在提问
    if re.search(r"(吗|呢|么)[？?]?\s*$", text):
        return None          # “有兄弟吗”是在提问，不当成回答
    if any(k in text for k in _NEG_BROTHER):
        return False
    if any(k in text for k in _POS_BROTHER):
        return True
    return None


def _parse_short_brother(text):
    """追问后的短回答：「没有」「没」「无」「木有」「有的」「有」等。

    只在 brother 槽位缺失时由 respond() 调用，且限制很短的输入，
    防止把无关句子里出现的“没有/有”误当成兄弟情况。
    标点不计入长度：「没有，再想想」也算有效回答。
    """
    if not text:
        return None
    stripped = re.sub(r"[，。！？、,.!?~～\s]+", "", text)
    if not stripped or len(stripped) > 8:
        return None
    if "有没有" in stripped or re.search(r"(吗|呢|么)[？?]?\s*$", stripped):
        return None
    if any(k in stripped for k in _SHORT_NEG_BROTHER):
        return False
    if any(k in stripped for k in _SHORT_POS_BROTHER):
        return True
    return None


def _parse_age(text):
    m = re.search(r"(\d{1,2})\s*(?:周)?岁", text)
    if not m:
        return None
    age = int(m.group(1))
    return age if 15 <= age <= 60 else None


def _zodiacs_from_age(age, today):
    """按当前年份倒推两个可能的出生年（周岁生日是否已过），给出候选属相。"""
    candidates = []
    for birth_year in (today.year - age, today.year - age - 1):
        z = ZODIACS[(birth_year - 4) % 12]
        if z not in candidates:
            candidates.append(z)
    return candidates


def _parse_month(text):
    m = re.search(r"(十[一二]?|[一二三四五六七八九]|1[0-2]|[1-9])\s*月", text)
    if not m:
        return None
    raw = m.group(1)
    if raw.isdigit():
        month = int(raw)
        return month if 1 <= month <= 12 else None
    return _CN_MONTH.get(raw)


def _parse_day_name(text):
    m = _DAY_NAME_RE.search(text)
    return m.group(1) if m else None


# ==================== 槽位与结果 ====================

def _sanitize_slots(raw):
    out = {}
    if not isinstance(raw, dict):
        return out

    try:
        year = int(raw.get("year"))
        if MIN_YEAR <= year <= MAX_YEAR:
            out["year"] = year
    except (TypeError, ValueError):
        pass

    z = raw.get("zodiac")
    if isinstance(z, str):
        z = z.strip()
        z = _ZODIAC_ALIASES.get(z, z)
        if z in ZODIACS:
            out["zodiac"] = z

    b = raw.get("brother")
    if isinstance(b, bool):
        out["brother"] = b
    elif isinstance(b, str):
        if b.strip().lower() in ("1", "true", "yes", "y", "是", "有"):
            out["brother"] = True
        elif b.strip().lower() in ("0", "false", "no", "n", "否", "无"):
            out["brother"] = False
    return out


def _missing(slots):
    for key in ("year", "zodiac", "brother"):
        if key not in slots or slots[key] is None:
            return key
    return None


def _reason_key(reason):
    for prefix in ("周堂图", "金符经", "黄黑道", "节气月"):
        if reason.startswith(prefix):
            return prefix
    return reason


def _build_result(year, zodiac_name, brother):
    """用现有计算函数产出结构化结果；吉日直接取 day.month_days() 的返回。"""
    room, sit = zodiac.bed_direction(zodiac_name)
    months = []
    for month in zodiac.daliyue_months(zodiac_name):
        auspicious, all_rows = day.month_days(year, month, brother)
        reasons = Counter()
        for index in range(1, len(all_rows) + 1):
            detail = day.day_detail(year, month, index, brother)
            for reason in detail["reasons"]:
                reasons[_reason_key(reason)] += 1
        months.append({
            "month": month,
            "month_name": zodiac.MONTH_NAMES[month],
            "day_count": len(all_rows),
            "auspicious": [dict(zip(day.HEADERS, row)) for row in auspicious],
            "excluded": dict(reasons),
        })

    return {
        "year": year,
        "zodiac": zodiac_name,
        "brother": brother,
        "line": zodiac.zodiac_line(year, zodiac_name),
        "clash": zodiac.zodiac_clash(zodiac_name),
        "car": zodiac.car_direction(zodiac_name),
        "room": room,
        "sit": sit,
        "headers": list(day.HEADERS),
        "months": months,
        # 公开接口不下发下载链接：PDF 需登录后在管理台获取
        "detail": f"/?year={year}&zodiac={zodiac_name}&brother={int(brother)}",
    }


def _summary_text(result):
    brother_text = "有兄弟" if result["brother"] else "无兄弟"
    lines = [
        f"已按现有规则算好：{result['year']} 年 · 属{result['zodiac']} · {brother_text}。",
        "",
        f"女方的两个大利月是{'、'.join(zodiac.daliyue_names(result['zodiac']))}：",
    ]
    for month in result["months"]:
        names = "、".join(row["日期"] for row in month["auspicious"])
        if names:
            lines.append(f"· {month['month_name']}（{month['day_count']} 天）："
                         f"{len(month['auspicious'])} 个吉日 —— {names}")
        else:
            lines.append(f"· {month['month_name']}（{month['day_count']} 天）：本月无合适日期")

    lines += [
        "",
        f"忌三相：{'、'.join(result['clash'])}；上下车面向{result['car']}；"
        f"安床在{result['room']}，{result['sit']}。",
        "以上日期均为农历。可以继续问「初六为什么是吉日」，或点下面的按钮看完整表格。",
    ]
    return "\n".join(lines)


def _ask_text(slots, today, age_candidates=None):
    missing = _missing(slots)
    if missing == "year":
        return (f"先从婚期开始：打算哪一年办婚礼？可以直接说年份，比如「{today.year + 1}」"
                f"或「明年」。")
    if missing == "zodiac":
        if age_candidates:
            names = "或".join(age_candidates)
            return (f"按 {today.year} 年倒推，这个年龄可能属{names}（取决于生日是否已过、"
                    f"按周岁还是虚岁）。为免算错，女方属相到底是哪一个？")
        return "女方属相是什么？比如「属兔」「属龙」。"
    return ("最后一个信息：女方家里有兄弟吗？周堂图的回避表会因此不同。"
            "可直接回复「有」或「没有」。")


def _quick_for(slots, today):
    missing = _missing(slots)
    if missing == "year":
        return [str(today.year + i) for i in range(3)]
    if missing == "zodiac":
        return list(ZODIACS)
    if missing == "brother":
        return ["没有", "有兄弟", "无兄弟"]
    return ["解释一下吉日规则", "重新测算"]


def builtin_entries():
    """内置术语条目（供管理台「恢复内置术语」写回文件使用）。"""
    return _builtin_entries()


def builtin_titles():
    """内置术语的标题集合。管理台用它判断哪些条目不可删除。"""
    return {item.get("title") for item in _TERMS if item.get("title")}


def _builtin_entries():
    """内置术语（底库：始终参与问答，也用于首次生成 kb.json）。"""
    out = []
    for item in _TERMS:
        entry = kb.normalize_entry(
            {"title": item.get("title"), "aliases": list(item.get("keys") or []),
             "text": item.get("text")},
            source="内置",
        )
        if entry:
            out.append(entry)
    return out


def _match_term(text, entries):
    """按「最长命中」选条目：标题与别名都算。

    标题会额外尝试剥掉序号前缀的形式，兼容早期导入的
    「二、黄黑道日」式标题（编号不是词的一部分，用户提问时不会带）。
    """
    best = None
    for item in entries or []:
        keys = [item.get("title", "")]
        cleaned = kb.clean_title(item.get("title", ""))
        if cleaned:
            keys.append(cleaned)
        keys += list(item.get("aliases") or [])
        for key in keys:
            key = str(key or "").strip()
            if key and key in text and (best is None or len(key) > len(best[1])):
                best = (item, key)
    return best[0] if best else None


_QUESTION_WORDS = ("什么", "为什么", "怎么", "如何", "哪些", "意思", "含义", "区别",
                   "注意", "讲讲", "介绍", "吗", "呢", "能不能", "可以吗", "?", "？")


def _entry_body(entry):
    """把知识库条目整理成对话里能直接看的内容：(纯文本正文, 表格或 None)。

    正文会去掉 markdown 记号（** 加粗、> 引用、``` 围栏等）；
    如果条目里有表格，正文只保留说明文字，表格单独结构化返回给前端渲染。
    """
    title = entry.get("title") or ""
    body, tables = kb.extract_tables(entry.get("text") or "")
    return f"【{title}】\n{body}".strip(), tables


def _looks_like_question(text):
    return any(word in text for word in _QUESTION_WORDS)


_MONTH_TOKEN_RE = re.compile(r"(十一|十二|十|正|一|二|三|四|五|六|七|八|九|冬|腊)月")
_MONTH_EQUIV = {"正月": "一月", "冬月": "十一月", "腊月": "十二月"}
_YEAR_TOKEN_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_CN_NUMBER = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _day_tokens(text):
    """提取日期词；“三十天/二十天”是月长，不算日期。"""
    tokens = []
    for match in _DAY_NAME_RE.finditer(text):
        if text[match.end():match.end() + 1] == "天":
            continue
        tokens.append(match.group(1))
    return tokens


def _to_number(text):
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if text.startswith("十"):
        return 10 + _CN_NUMBER.get(text[1:], 0)
    if "十" in text:
        tens, _, ones = text.partition("十")
        return _CN_NUMBER.get(tens, 0) * 10 + (_CN_NUMBER.get(ones, 0) if ones else 0)
    return _CN_NUMBER.get(text)


def _guard_rephrase(text, result):
    """校验模型改写：只允许出现结果里真实存在的日期、月份与年份。"""
    if not text or len(text) > 400:
        return False

    allowed_days = {row["日期"] for month in result["months"] for row in month["auspicious"]}
    allowed_months = {month["month_name"] for month in result["months"]}

    if any(token not in allowed_days for token in _day_tokens(text)):
        return False

    for token in _MONTH_TOKEN_RE.findall(text):
        token += "月"
        if _MONTH_EQUIV.get(token, token) not in allowed_months:
            return False

    if any(int(year) != result["year"] for year in _YEAR_TOKEN_RE.findall(text)):
        return False

    if any(z != result["zodiac"] for z in re.findall(r"属([%s])" % _ZODIAC_CHARS, text)):
        return False

    # 数量也要对得上，防止“3 个吉日”被改写成“5 个”
    number = r"([一二三四五六七八九十\d]+)"
    month_matches = list(_MONTH_TOKEN_RE.finditer(text))
    for index, match in enumerate(month_matches):
        month_name = match.group(1) + "月"
        month_name = _MONTH_EQUIV.get(month_name, month_name)
        end = month_matches[index + 1].start() if index + 1 < len(month_matches) else len(text)
        segment = re.split(r"[。；\n]", text[match.end():end])[0]
        for value in re.findall(number + r"\s*个吉日", segment):
            expected = next((len(item["auspicious"]) for item in result["months"]
                             if item["month_name"] == month_name), None)
            if expected is None or _to_number(value) != expected:
                return False

    total = sum(len(month["auspicious"]) for month in result["months"])
    for value in re.findall(r"(?:一共|共)\s*" + number + r"\s*个吉日", text):
        if _to_number(value) != total:
            return False

    return True


# ==================== 引擎 ====================

class ChatEngine:
    """无状态对话引擎：每次调用都从 (message, slots) 重新开始。

    llm 为可选增强层：只负责抽取槽位和改写话术，吉凶与日期永远由规则引擎给出。
    llm 为 None 或调用失败时，行为与纯规则版本完全一致。
    """

    def __init__(self, today=None, llm=None,
                 use_llm_extract=True, use_llm_rephrase=True,
                 kb_path=None, use_llm_kb=True):
        self.today = today or date.today()
        self.llm = llm
        self.use_llm_extract = bool(use_llm_extract)
        self.use_llm_rephrase = bool(use_llm_rephrase)
        self.use_llm_kb = bool(use_llm_kb)
        self.kb_path = kb_path          # 为 None 时用内置术语兜底
        self.last_meta = {}

    def _llm_ready(self):
        return bool(self.llm) and bool(getattr(self.llm, "enabled", False))

    def _kb_entries(self):
        """知识库条目 = 知识库文件 + 内置术语底库。

        内置术语始终参与（按标题去重，文件里的同名条目优先）：
        这样即使知识库文件是旧版本写出来的、条目被改坏或缺失，
        「亥不嫁娶是什么」这类基础释义也永远答得上来。
        """
        file_entries = []
        if self.kb_path:
            try:
                file_entries = [e for e in (kb.load(self.kb_path).get("entries") or [])
                                if isinstance(e, dict) and e.get("title")]
            except Exception:
                file_entries = []
        if not file_entries:
            return _builtin_entries()

        known = {str(e["title"]).strip() for e in file_entries}
        merged = list(file_entries)
        merged += [e for e in _builtin_entries() if str(e.get("title")).strip() not in known]
        return merged

    def respond(self, message="", slots=None):
        self.last_meta = {}
        slots = _sanitize_slots(slots)
        text = _normalize(message)

        if not text:
            return self._reply(
                f"{_GREETING}\n\n{_ask_text(slots, self.today)}",
                slots,
                _quick_for(slots, self.today),
            )

        if any(k in text for k in ("重新开始", "重置", "清空", "清除", "重来", "再来一次")):
            return self._reply(
                f"已清空，我们重新来。\n\n{_ask_text({}, self.today)}",
                {},
                _quick_for({}, self.today),
                reset=True,
            )

        if text in ("帮助", "help", "怎么用", "能做什么", "你会什么") or "帮助" in text:
            return self._reply(f"{_HELP}\n\n{_ask_text(slots, self.today)}", slots,
                               _quick_for(slots, self.today))

        if text.lower() in ("你好", "hi", "hello", "在吗", "在不在", "您好"):
            return self._reply(f"{_GREETING}\n\n{_ask_text(slots, self.today)}", slots,
                               _quick_for(slots, self.today))

        if any(k in text for k in ("谢谢", "多谢", "感谢")):
            return self._reply("不客气。需要换个年份或属相再算一次，直接告诉我就行。", slots,
                               _quick_for(slots, self.today))

        # ---- 抽取槽位 ----
        updated = dict(slots)
        year = _parse_year(text, self.today)
        if year is not None:
            updated["year"] = year
        zodiac_name = _parse_zodiac(text)
        if zodiac_name:
            updated["zodiac"] = zodiac_name
        brother = _parse_brother(text)
        if brother is None and "brother" not in updated:
            # 刚追问完“有无兄弟”，接受「没有」「有的」这类口语短答
            brother = _parse_short_brother(text)
        if brother is not None:
            updated["brother"] = brother

        complete = _missing(updated) is None

        # ---- 解释类问题优先，不打断已有结果 ----
        if complete:
            day_name = _parse_day_name(text)
            if day_name:
                return self._reply(self._explain_day(updated, day_name, text), updated,
                                   ["解释一下吉日规则", "重新测算"])

            if any(k in text for k in ("怎么只有", "为什么这么少", "怎么这么少", "才几个",
                                       "排除", "为什么没有", "怎么没有")):
                return self._reply(self._explain_stats(updated), updated,
                                   ["解释一下吉日规则", "重新测算"])

        # ---- 知识库：先按关键词命中，再按语义检索兜底 ----
        entries = self._kb_entries()
        term = _match_term(text, entries)
        if term and (any(k in text for k in ("什么", "意思", "含义", "解释", "为什么", "怎么",
                                            "讲讲", "介绍", "啥")) or len(text) <= 8):
            self.last_meta["kb"] = {"mode": "term", "hits": [term["title"]]}
            reply, tables = _entry_body(term)
            if not complete:
                reply += f"\n\n{_ask_text(updated, self.today)}"
            return self._reply(reply, updated, _quick_for(updated, self.today), tables=tables)

        if _looks_like_question(text):
            kb_reply, tables = self._answer_from_kb(text, entries, updated, complete)
            if kb_reply:
                return self._reply(kb_reply, updated, _quick_for(updated, self.today),
                                   tables=tables)

        # ---- 只给了年龄、没给属相：给出候选并追问 ----
        age = _parse_age(text)
        if age and not zodiac_name and "zodiac" not in updated:
            candidates = _zodiacs_from_age(age, self.today)
            return self._reply(
                _ask_text(updated, self.today, age_candidates=candidates),
                updated,
                candidates,
            )

        # ---- LLM 补抽槽位：只补规则没抓到的字段，不覆盖已确认的值 ----
        if self._llm_ready() and self.use_llm_extract and _missing(updated) is not None:
            try:
                extracted = self.llm.extract_slots(text)
                for key in ("year", "zodiac", "brother"):
                    if key not in updated and key in extracted["slots"]:
                        updated[key] = extracted["slots"][key]
                self.last_meta["extract"] = {
                    "slots": extracted["slots"],
                    "usage": extracted["usage"],
                    "ms": extracted["latency_ms"],
                }
            except LLMError as exc:
                self.last_meta["extract"] = {"error": str(exc)[:160]}

        complete = _missing(updated) is None
        changed = updated != slots

        if complete:
            result = _build_result(updated["year"], updated["zodiac"], updated["brother"])
            prefix = ""
            if changed:
                changes = []
                if slots.get("year") is not None and slots["year"] != updated["year"]:
                    changes.append(f"年份改为 {updated['year']} 年")
                if slots.get("zodiac") is not None and slots["zodiac"] != updated["zodiac"]:
                    changes.append(f"属相改为{updated['zodiac']}")
                if slots.get("brother") is not None and slots["brother"] != updated["brother"]:
                    changes.append("兄弟情况改为" + ("有兄弟" if updated["brother"] else "无兄弟"))
                if changes:
                    prefix = "好的，" + "；".join(changes) + "。\n\n"

            template = prefix + _summary_text(result)
            if not changed:
                template = "目前的信息是：\n\n" + _summary_text(result)
            reply = self._maybe_rephrase(template, result)

            quick = ["解释一下吉日规则", "重新测算"]
            for month in result["months"]:
                if month["auspicious"]:
                    quick.insert(0, f"{month['auspicious'][0]['日期']}为什么是吉日")
                    break
            return self._reply(reply, updated, quick, result=result)

        return self._reply(_ask_text(updated, self.today), updated,
                           _quick_for(updated, self.today))

    # ---------- 内部 ----------

    def _with_tail(self, body, slots, complete):
        """知识库回答统一补免责声明（模型自己写了就不重复），信息不全时顺带追问。"""
        reply = (body or "").strip()
        if "不构成" not in reply and "民俗参考" not in reply:
            reply += "\n\n" + _DISCLAIMER
        if not complete:
            reply += "\n\n" + _ask_text(slots, self.today)
        return reply

    def _answer_from_kb(self, text, entries, slots, complete):
        """按知识库回答释义类问题，返回 (正文, 表格)。

        没检索到或有风险时返回 (None, None)，交给后面的流程。
        """
        hits = kb.search(text, entries, limit=3)
        if not hits:
            return None, None

        titles = [hit["entry"]["title"] for hit in hits]
        snippets = [{"title": hit["entry"]["title"], "text": hit["entry"]["text"]}
                    for hit in hits]

        if self._llm_ready() and self.use_llm_kb:
            try:
                out = self.llm.answer(text, snippets)
                answer = (out.get("text") or "").strip()
                if answer:
                    self.last_meta["kb"] = {
                        "mode": "llm",
                        "hits": titles,
                        "usage": out.get("usage"),
                        "ms": out.get("latency_ms"),
                    }
                    return self._with_tail(answer, slots, complete), None
                self.last_meta["kb"] = {"mode": "llm", "hits": titles, "error": "空回复"}
            except LLMError as exc:
                self.last_meta["kb"] = {"mode": "llm", "hits": titles,
                                        "error": str(exc)[:160]}

        # 无模型或模型不可用：只有检索足够确定时才直接引用原文，避免答非所问
        top = hits[0]
        if top["score"] < kb.STRONG_SCORE:
            self.last_meta["kb"] = {"mode": "skip", "hits": titles,
                                    "top_score": top["score"]}
            return None, None

        self.last_meta["kb"] = {"mode": "direct", "hits": titles,
                                "top_score": top["score"]}
        body, tables = _entry_body(top["entry"])
        return self._with_tail(body, slots, complete), tables

    def _maybe_rephrase(self, template, result):
        """让模型润色话术；任何事实偏差都退回模板。"""
        if not (self._llm_ready() and self.use_llm_rephrase):
            return template

        days = [row["日期"] for month in result["months"] for row in month["auspicious"]]
        months = [month["month_name"] for month in result["months"]]
        if not days:
            return template

        try:
            out = self.llm.rephrase(template, days, months)
        except LLMError as exc:
            self.last_meta["rephrase"] = {"error": str(exc)[:160]}
            return template

        text = (out.get("text") or "").strip()
        ok = _guard_rephrase(text, result)
        self.last_meta["rephrase"] = {
            "usage": out.get("usage"),
            "ms": out.get("latency_ms"),
            "guard": "ok" if ok else "reject",
        }
        if not ok:
            return template

        if "民俗" not in text and "建议" not in text:
            text = text + "\n\n" + _DISCLAIMER
        return text

    def _reply(self, text, slots, quick=None, result=None, reset=False, tables=None):
        return {
            "reply": text,
            "slots": slots,
            "missing": _missing(slots),
            "quick_replies": list(quick or []),
            "result": result,
            "reset": reset,
            "tables": list(tables or []),
        }

    def _explain_day(self, slots, day_name, text):
        year, zodiac_name, brother = slots["year"], slots["zodiac"], slots["brother"]
        month_hint = _parse_month(text)
        months = ([month_hint] if month_hint in zodiac.daliyue_months(zodiac_name)
                  else zodiac.daliyue_months(zodiac_name))

        found = []
        for month in months:
            _, all_rows = day.month_days(year, month, brother)
            for index, row in enumerate(all_rows, 1):
                if row[0] == day_name:
                    found.append((month, index, day.day_detail(year, month, index, brother)))

        if not found:
            return (f"在 {year} 年属{zodiac_name}的两个大利月里，没有找到「{day_name}」。"
                    f"你可以问「{zodiac.daliyue_names(zodiac_name)[0]}有哪几天」。")

        lines = []
        if len(found) > 1:
            lines.append(f"「{day_name}」在两个大利月里都有，分别看：")
        for month, _, detail in found:
            row = detail["row"]
            head = f"{zodiac.MONTH_NAMES[month]} {row[0]}（{row[1]}）"
            if detail["is_good"]:
                lines.append(
                    f"{head}是吉日，七条规则全部通过：周堂图「{row[2]}」、杨公日{row[3]}、"
                    f"月忌日{row[4]}、金符经「{row[5]}」、黄黑道「{row[6]}」、"
                    f"{'亥日' if row[7] == '亥' else '非亥日'}、节气月「{row[8]}」。"
                )
            else:
                lines.append(f"{head}不是吉日，未通过：" + "；".join(detail["reasons"]) + "。")

        lines.append(_DISCLAIMER)
        return "\n\n".join(lines)

    def _explain_stats(self, slots):
        year, zodiac_name, brother = slots["year"], slots["zodiac"], slots["brother"]
        parts = []
        for month in zodiac.daliyue_months(zodiac_name):
            auspicious, all_rows = day.month_days(year, month, brother)
            reasons = Counter()
            for index in range(1, len(all_rows) + 1):
                for reason in day.day_detail(year, month, index, brother)["reasons"]:
                    reasons[_reason_key(reason)] += 1
            top = "、".join(f"{name} {count} 天" for name, count in reasons.most_common(4))
            parts.append(
                f"{zodiac.MONTH_NAMES[month]}共 {len(all_rows)} 天，"
                f"{len(auspicious)} 天通过全部七条规则。被排除最多的规则：{top or '无'}。"
            )
        parts.append("同一天可能同时触发多条规则，所以各项合计会大于被排除的天数。")
        return "\n".join(parts)


# 供 app.py 直接复用的单例风格实例（无状态，可安全共享）
DEFAULT_ENGINE = ChatEngine()
