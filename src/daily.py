"""每日择吉卡片的数据聚合。

把「某一天」的历法信息与七条择吉规则汇总成一份可直接渲染的数据：

    info = daily_info(date(2026, 10, 26))
    info["verdict"]       # "good" 宜嫁娶 / "bad" 不宜嫁娶
    info["rules"]         # 七条规则的逐条取值与是否通过
    info["good_zodiacs"]  # 今天适合哪些属相（须同时是本月大利月属相）
    info["reasons"]       # 不宜嫁娶时的理由（按有无兄弟分别列出）
    info["jishi"]         # 当日吉时
    info["zodiac_tips"]   # 属相的忌三相 / 上下车 / 安床方位
    info["heidao_tip"]    # 黑道日的破解提醒（穿黄鞋黄袜），非黑道日为空串

职责边界与 src/day.py 一致：本模块只做汇总，吉凶判定完全复用
day.day_detail()，不另写一套规则。
"""
from datetime import date

from tyme4py.solar import SolarDay

from . import day, zodiac

# 周堂图：不需要回避的位置（值日名 -> 说明）
_ZHOUTANG_OK = ("堂", "灶", "厨")

# 十二地支 -> 时辰名（与 jishi.xlsx 表头一致）
_BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
_HOUR_RANGES = ["23-1", "1-3", "3-5", "5-7", "7-9", "9-11", "11-13", "13-15",
                "15-17", "17-19", "19-21", "21-23"]
_WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

# 吉神（与 pdf.py 保持一致）
GOOD_STARS = {"青龙", "明堂", "金匮", "天德", "玉堂", "司命"}

# 黑道日的民俗破解法（建星带「黑」或「不可」即为黑道）
HEIDAO_TIP = "黑道日，宜穿黄鞋、黄袜破解"


def is_heidao(jianxing):
    """十二建星是否属黑道：带「黑」（建/满/平/收）或「不可」（闭/破）。

    与 pdf._is_yellow() 互补：黄道之外的日子都算黑道。
    """
    return "不可" in jianxing or "黑" in jianxing

RULE_LABELS = [
    ("zhoutang", "周堂图"),
    ("yanggong", "杨公日"),
    ("yueji", "月忌日"),
    ("jinfujing", "金符经"),
    ("huangheidao", "黄黑道"),
    ("hai", "亥不嫁娶"),
    ("jieqi", "节气月"),
]


def solar_to_lunar(day_date):
    """公历日期 -> (农历年, 农历月, 农历日)。闰月用负数表示，这里取绝对值。"""
    lunar = SolarDay(day_date.year, day_date.month, day_date.day).get_lunar_day()
    return int(lunar.get_year()), abs(int(lunar.get_month())), int(lunar.get_day())


def _lunar_day_name(year, month, day_num):
    from tyme4py.lunar import LunarDay
    return LunarDay(year, month, day_num).get_name()


def good_hours(jishi_rows, day_branch):
    """按日支查吉时表，返回 [(时辰名, 时段, 吉神, 是否吉)]。

    jishi_rows 为 pdf.jishi_data() 的 rows：首列是日支分组（如「寅 申」），
    其后 12 列为各时辰的值神。
    """
    if not jishi_rows:
        return []
    for row in jishi_rows:
        group = str(row[0] or "").replace(" ", "")
        if day_branch in group:
            cells = [str(c or "").strip() for c in row[1:13]]
            break
    else:
        return []

    out = []
    for index, branch in enumerate(_BRANCHES):
        star = cells[index] if index < len(cells) else ""
        out.append({
            "branch": branch,
            "name": f"{branch}时",
            "range": _HOUR_RANGES[index],
            "star": star,
            "ok": star in GOOD_STARS,
        })
    return out


def _rule_items(row, month_branch, jieqi_month, zhoutang_ok):
    """按 day.py 的行数据拆出七条规则的展示信息。"""
    _, sixty, zhoutang, yanggong, yueji, nine_star, jianxing, hai, jieqi = row
    return [
        {"key": "zhoutang", "label": "周堂图", "value": zhoutang,
         "ok": zhoutang_ok, "hint": "值日位置"},
        {"key": "yanggong", "label": "杨公日", "value": yanggong,
         "ok": yanggong != "忌", "hint": "杨公忌日"},
        {"key": "yueji", "label": "月忌日", "value": yueji,
         "ok": yueji != "忌", "hint": "初五、十四、廿三"},
        {"key": "jinfujing", "label": "金符经", "value": nine_star,
         "ok": nine_star not in day.NINE_STARS_XIONG, "hint": "九星值日"},
        {"key": "huangheidao", "label": "黄黑道", "value": jianxing,
         "ok": jianxing not in day.JIANXING_XIONG, "hint": "十二建星",
         "tip": HEIDAO_TIP if is_heidao(jianxing) else ""},
        {"key": "hai", "label": "亥不嫁娶", "value": "非亥" if hai != "亥" else "亥日",
         "ok": hai != "亥", "hint": "彭祖百忌"},
        {"key": "jieqi", "label": "节气月", "value": f"{jieqi}月",
         "ok": month_branch == jieqi,
         "hint": f"日支月令 {month_branch}" if month_branch == jieqi
                 else f"日支月令 {month_branch}，应为 {jieqi}"},
    ]


def daily_info(day_date=None, jishi_rows=None):
    """汇总某一天的全部卡片数据。"""
    day_date = day_date or date.today()
    year, month, day_num = solar_to_lunar(day_date)
    sixty = str(SolarDay(day_date.year, day_date.month, day_date.day)
                .get_lunar_day().get_sixty_cycle_day())
    year_gz, month_gz, day_gz = sixty[0:2], sixty[3:5], sixty[6:8]

    # 七条规则（周堂图随有无兄弟变化，其余相同）
    detail = {b: day.day_detail(year, month, day_num, brother=b) for b in (False, True)}
    base_row = detail[False]["row"]
    month_branch, jieqi_month = month_gz[1], base_row[8]

    rules = {
        "无兄弟": _rule_items(base_row, month_branch, jieqi_month,
                              not any(r.startswith("周堂图") for r in detail[False]["reasons"])),
        "有兄弟": _rule_items(detail[True]["row"], month_branch, jieqi_month,
                              not any(r.startswith("周堂图") for r in detail[True]["reasons"])),
    }

    daliyue = zodiac.zodiacs_of_month(month)
    good_zodiacs = {
        "无兄弟": daliyue if detail[False]["is_good"] else [],
        "有兄弟": daliyue if detail[True]["is_good"] else [],
    }

    hours = good_hours(jishi_rows, day_gz[1])

    tips = []
    for item in daliyue:
        room, sit = zodiac.bed_direction(item)
        tips.append({
            "zodiac": item,
            "clash": zodiac.zodiac_clash(item),
            "car": zodiac.car_direction(item),
            "room": room,
            "sit": sit,
        })

    is_good_any = detail[False]["is_good"] or detail[True]["is_good"]
    heidao_tip = next((r["tip"] for r in rules["无兄弟"] if r.get("tip")), "")
    return {
        "date": day_date.isoformat(),
        "solar": f"{day_date.year}年{day_date.month}月{day_date.day}日",
        "weekday": _WEEKDAYS[day_date.weekday()],
        "lunar_year": year,
        "lunar_month": month,
        "lunar_day": day_num,
        "lunar_month_name": zodiac.MONTH_NAMES[month],
        "lunar_day_name": _lunar_day_name(year, month, day_num),
        "lunar_text": f"农历{sixty[0:2]}年{zodiac.MONTH_NAMES[month]}"
                      f"{_lunar_day_name(year, month, day_num)}",
        "ganzhi": {"year": year_gz, "month": month_gz, "day": day_gz, "full": sixty},
        "day_count": detail[False]["day_count"],
        "rules": rules,
        "is_good": {"无兄弟": detail[False]["is_good"], "有兄弟": detail[True]["is_good"]},
        "reasons": {"无兄弟": detail[False]["reasons"], "有兄弟": detail[True]["reasons"]},
        "daliyue_zodiacs": daliyue,
        "good_zodiacs": good_zodiacs,
        "hours": hours,
        "good_hours_text": "、".join(h["name"] for h in hours if h["ok"]) or "当日无吉时",
        "zodiac_tips": tips,
        "heidao_tip": heidao_tip,
        "verdict": "good" if is_good_any else "bad",
    }
