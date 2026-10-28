"""择吉历法核心计算。

提供某农历月份的：
  - 吉日（可嫁娶的日期）
  - 当月全部日信息

判定维度：周堂图、杨公日、月忌日、金符经、十二建星（黄黑道）、亥不嫁娶、节气月。
"""
from tyme4py.lunar import LunarDay, LunarMonth

# ==================== 基础数据 ====================

# 杨公忌日（按农历月）
YANGGONG_DAYS = {
    1: [13],
    2: [11],
    3: [9],
    4: [7],
    5: [5],
    6: [3],
    7: [1, 29],
    8: [27],
    9: [25],
    10: [23],
    11: [21],
    12: [19],
}

# 金符经九星（按月支所属季节分三组：孟月=1/4/7/10，仲月=2/5/8/11，季月=3/6/9/12）
MENGYUE_NINE_STARS = {
    "甲子": "妖星", "乙丑": "或星", "丙寅": "禾刀", "丁卯": "煞贡", "戊辰": "直星", "己巳": "卜木", "庚午": "角巳", "辛未": "人专", "壬申": "立早",
    "癸酉": "妖星", "甲戌": "或星", "乙亥": "禾刀", "丙子": "煞贡", "丁丑": "直星", "戊寅": "卜木", "己卯": "角巳", "庚辰": "人专", "辛巳": "立早",
    "壬午": "妖星", "癸未": "或星", "甲申": "禾刀", "乙酉": "煞贡", "丙戌": "直星", "丁亥": "卜木", "戊子": "角巳", "己丑": "人专", "庚寅": "立早",
    "辛卯": "妖星", "壬辰": "或星", "癸巳": "禾刀", "甲午": "煞贡", "乙未": "直星", "丙申": "卜木", "丁酉": "角巳", "戊戌": "人专", "己亥": "立早",
    "庚子": "妖星", "辛丑": "或星", "壬寅": "禾刀", "癸卯": "煞贡", "甲辰": "直星", "乙巳": "卜木", "丙午": "角巳", "丁未": "人专", "戊申": "立早",
    "己酉": "妖星", "庚戌": "或星", "辛亥": "禾刀", "壬子": "煞贡", "癸丑": "直星", "甲寅": "卜木", "乙卯": "角巳", "丙辰": "人专", "丁巳": "立早",
    "戊午": "妖星", "己未": "或星", "庚申": "禾刀", "辛酉": "煞贡", "壬戌": "直星", "癸亥": "卜木",
}
ZHONGYUE_NINE_STARS = {
    "甲子": "或星", "乙丑": "禾刀", "丙寅": "煞贡", "丁卯": "直星", "戊辰": "卜木", "己巳": "角巳", "庚午": "人专", "辛未": "立早", "壬申": "妖星",
    "癸酉": "或星", "甲戌": "禾刀", "乙亥": "煞贡", "丙子": "直星", "丁丑": "卜木", "戊寅": "角巳", "己卯": "人专", "庚辰": "立早", "辛巳": "妖星",
    "壬午": "或星", "癸未": "禾刀", "甲申": "煞贡", "乙酉": "直星", "丙戌": "卜木", "丁亥": "角巳", "戊子": "人专", "己丑": "立早", "庚寅": "妖星",
    "辛卯": "或星", "壬辰": "禾刀", "癸巳": "煞贡", "甲午": "直星", "乙未": "卜木", "丙申": "角巳", "丁酉": "人专", "戊戌": "立早", "己亥": "妖星",
    "庚子": "或星", "辛丑": "禾刀", "壬寅": "煞贡", "癸卯": "直星", "甲辰": "卜木", "乙巳": "角巳", "丙午": "人专", "丁未": "立早", "戊申": "妖星",
    "己酉": "或星", "庚戌": "禾刀", "辛亥": "煞贡", "壬子": "直星", "癸丑": "卜木", "甲寅": "角巳", "乙卯": "人专", "丙辰": "立早", "丁巳": "妖星",
    "戊午": "或星", "己未": "禾刀", "庚申": "煞贡", "辛酉": "直星", "壬戌": "卜木", "癸亥": "角巳",
}
JIYUE_NINE_STARS = {
    "甲子": "禾刀", "乙丑": "煞贡", "丙寅": "直星", "丁卯": "卜木", "戊辰": "角巳", "己巳": "人专", "庚午": "立早", "辛未": "妖星", "壬申": "或星",
    "癸酉": "禾刀", "甲戌": "煞贡", "乙亥": "直星", "丙子": "卜木", "丁丑": "角巳", "戊寅": "人专", "己卯": "立早", "庚辰": "妖星", "辛巳": "或星",
    "壬午": "禾刀", "癸未": "煞贡", "甲申": "直星", "乙酉": "卜木", "丙戌": "角巳", "丁亥": "人专", "戊子": "立早", "己丑": "妖星", "庚寅": "或星",
    "辛卯": "禾刀", "壬辰": "煞贡", "癸巳": "直星", "甲午": "卜木", "乙未": "角巳", "丙申": "人专", "丁酉": "立早", "戊戌": "妖星", "己亥": "或星",
    "庚子": "禾刀", "辛丑": "煞贡", "壬寅": "直星", "癸卯": "卜木", "甲辰": "角巳", "乙巳": "人专", "丙午": "立早", "丁未": "妖星", "戊申": "或星",
    "己酉": "禾刀", "庚戌": "煞贡", "辛亥": "直星", "壬子": "卜木", "癸丑": "角巳", "甲寅": "人专", "乙卯": "立早", "丙辰": "妖星", "丁巳": "或星",
    "戊午": "禾刀", "己未": "煞贡", "庚申": "直星", "辛酉": "卜木", "壬戌": "角巳", "癸亥": "人专",
}

# 十二建星（黄黑道），key=月支，value={日支: 建星}
MONTH_JIAN_XING = {
    "寅": {"寅": "建（黑）", "卯": "除（黄）", "辰": "满（黑）", "巳": "平（黑）", "午": "定（黄）", "未": "执（黄）",
           "申": "破（不可）", "酉": "危（黄）", "戌": "成（可）", "亥": "收（黑）", "子": "开（可）", "丑": "闭（不可）"},
    "卯": {"卯": "建（黑）", "辰": "除（黄）", "巳": "满（黑）", "午": "平（黑）", "未": "定（黄）", "申": "执（黄）",
           "酉": "破（不可）", "戌": "危（黄）", "亥": "成（可）", "子": "收（黑）", "丑": "开（可）", "寅": "闭（不可）"},
    "辰": {"辰": "建（黑）", "巳": "除（黄）", "午": "满（黑）", "未": "平（黑）", "申": "定（黄）", "酉": "执（黄）",
           "戌": "破（不可）", "亥": "危（黄）", "子": "成（可）", "丑": "收（黑）", "寅": "开（可）", "卯": "闭（不可）"},
    "巳": {"巳": "建（黑）", "午": "除（黄）", "未": "满（黑）", "申": "平（黑）", "酉": "定（黄）", "戌": "执（黄）",
           "亥": "破（不可）", "子": "危（黄）", "丑": "成（可）", "寅": "收（黑）", "卯": "开（可）", "辰": "闭（不可）"},
    "午": {"午": "建（黑）", "未": "除（黄）", "申": "满（黑）", "酉": "平（黑）", "戌": "定（黄）", "亥": "执（黄）",
           "子": "破（不可）", "丑": "危（黄）", "寅": "成（可）", "卯": "收（黑）", "辰": "开（可）", "巳": "闭（不可）"},
    "未": {"未": "建（黑）", "申": "除（黄）", "酉": "满（黑）", "戌": "平（黑）", "亥": "定（黄）", "子": "执（黄）",
           "丑": "破（不可）", "寅": "危（黄）", "卯": "成（可）", "辰": "收（黑）", "巳": "开（可）", "午": "闭（不可）"},
    "申": {"申": "建（黑）", "酉": "除（黄）", "戌": "满（黑）", "亥": "平（黑）", "子": "定（黄）", "丑": "执（黄）",
           "寅": "破（不可）", "卯": "危（黄）", "辰": "成（可）", "巳": "收（黑）", "午": "开（可）", "未": "闭（不可）"},
    "酉": {"酉": "建（黑）", "戌": "除（黄）", "亥": "满（黑）", "子": "平（黑）", "丑": "定（黄）", "寅": "执（黄）",
           "卯": "破（不可）", "辰": "危（黄）", "巳": "成（可）", "午": "收（黑）", "未": "开（可）", "申": "闭（不可）"},
    "戌": {"戌": "建（黑）", "亥": "除（黄）", "子": "满（黑）", "丑": "平（黑）", "寅": "定（黄）", "卯": "执（黄）",
           "辰": "破（不可）", "巳": "危（黄）", "午": "成（可）", "未": "收（黑）", "申": "开（可）", "酉": "闭（不可）"},
    "亥": {"亥": "建（黑）", "子": "除（黄）", "丑": "满（黑）", "寅": "平（黑）", "卯": "定（黄）", "辰": "执（黄）",
           "巳": "破（不可）", "午": "危（黄）", "未": "成（可）", "申": "收（黑）", "酉": "开（可）", "戌": "闭（不可）"},
    "子": {"子": "建（黑）", "丑": "除（黄）", "寅": "满（黑）", "卯": "平（黑）", "辰": "定（黄）", "巳": "执（黄）",
           "午": "破（不可）", "未": "危（黄）", "申": "成（可）", "酉": "收（黑）", "戌": "开（可）", "亥": "闭（不可）"},
    "丑": {"丑": "建（黑）", "寅": "除（黄）", "卯": "满（黑）", "辰": "平（黑）", "巳": "定（黄）", "午": "执（黄）",
           "未": "破（不可）", "申": "危（黄）", "酉": "成（可）", "戌": "收（黑）", "亥": "开（可）", "子": "闭（不可）"},
}

# 金符经凶星（命中即不宜嫁娶）
NINE_STARS_XIONG = ["妖星", "或星", "禾刀", "卜木", "角巳", "立早"]
# 十二建星凶日
JIANXING_XIONG = ["闭（不可）", "破（不可）"]
# 月忌日
YUEJI_DAYS = (5, 14, 23)
# 亥不嫁娶
HAI_BRANCH = "亥"

# 农历月 -> 节气月地支（立春起寅月）
MONTH_BRANCH_MAP = {
    1: "寅", 2: "卯", 3: "辰", 4: "巳", 5: "午", 6: "未",
    7: "申", 8: "酉", 9: "戌", 10: "亥", 11: "子", 12: "丑",
}

# 周堂图：大月（30 天）/小月（29 天）排列，以及需排除的余数集合
# 八个字分别对应家里的人/物：夫=新郎 姑=婆婆 堂=吉位 翁=公公 第=兄弟 灶=吉位 妇=新娘 厨=吉位
# 「谁在世、值谁就冲犯谁」：翁姑夫妇必然在，故人人皆忌；「第」只有兄弟在世才需回避。
# 因此两组集合的差别恒为一个元素——有兄弟时多忌「第」（大月余数 5 / 小月余数 3）。
BIG_MONTH_ZHOUTANG = {1: "夫", 2: "姑", 3: "堂", 4: "翁", 5: "第", 6: "灶", 7: "妇", 0: "厨"}
LITTLE_MONTH_ZHOUTANG = {1: "妇", 2: "灶", 3: "第", 4: "翁", 5: "堂", 6: "姑", 7: "夫", 0: "厨"}
# 大月：夫1 姑2 翁4 妇7 人人皆忌；有兄弟再加 第5
BIG_MONTH_EXCLUDE_BROTHER = (1, 2, 4, 5, 7)
BIG_MONTH_EXCLUDE_NO_BROTHER = (1, 2, 4, 7)
# 小月（逆序）：妇1 翁4 姑6 夫7 人人皆忌；有兄弟再加 第3
LITTLE_MONTH_EXCLUDE_BROTHER = (1, 3, 4, 6, 7)
LITTLE_MONTH_EXCLUDE_NO_BROTHER = (1, 4, 6, 7)

# 表格列名
HEADERS = ["日期", "干支历", "周堂图", "杨公日", "月忌日", "金符经", "黄黑道", "亥不嫁娶", "节气月"]


# ==================== 单项规则 ====================

def yanggong_day(day, month):
    """杨公忌日：返回该月杨公忌日列表（保留 day 参数以兼容旧调用）。"""
    return YANGGONG_DAYS[int(month)]


def jinfujing_day(riganzhi, month):
    """金符经九星。孟月(1/4/7/10)、仲月(2/5/8/11)、季月(3/6/9/12)。"""
    month = int(month)
    if month in (1, 4, 7, 10):
        return MENGYUE_NINE_STARS.get(riganzhi)
    if month in (2, 5, 8, 11):
        return ZHONGYUE_NINE_STARS.get(riganzhi)
    if month in (3, 6, 9, 12):
        return JIYUE_NINE_STARS.get(riganzhi)
    return None


def jianxing_day(yuedizhi, ridizhi):
    """十二建星（黄黑道）。"""
    return MONTH_JIAN_XING[yuedizhi][ridizhi]


# ==================== 主逻辑 ====================

def _split_sixty(sixty_str):
    """把 '丁未年丁未月癸巳日' 拆成 (年干支, 月干支, 日干支)。"""
    year_gz = sixty_str[0:2]
    month_gz = sixty_str[3:5]
    day_gz = sixty_str[6:8]
    return year_gz, month_gz, day_gz


def _build_day(year, month, day_num, day_count, brother):
    """构造单日信息，返回 (行数据, 是否吉日, 未通过规则列表)。"""
    lunar = LunarDay(year, month, day_num)
    sixty = str(lunar.get_sixty_cycle_day())
    _, month_gz, day_gz = _split_sixty(sixty)
    month_branch = month_gz[1]      # 月支
    day_branch = day_gz[1]          # 日支

    # 周堂图
    if day_count == 30:
        zhoutang = BIG_MONTH_ZHOUTANG[day_num % 8]
        exclude_remainders = BIG_MONTH_EXCLUDE_BROTHER if brother else BIG_MONTH_EXCLUDE_NO_BROTHER
    else:
        zhoutang = LITTLE_MONTH_ZHOUTANG[day_num % 8]
        exclude_remainders = LITTLE_MONTH_EXCLUDE_BROTHER if brother else LITTLE_MONTH_EXCLUDE_NO_BROTHER
    zhoutang_bad = day_num % 8 in exclude_remainders

    yanggong = "忌" if day_num in YANGGONG_DAYS[month] else "不忌"
    yueji = "忌" if day_num in YUEJI_DAYS else "不忌"
    nine_star = jinfujing_day(day_gz, month) or ""
    jianxing = jianxing_day(month_branch, day_branch)
    hai = HAI_BRANCH if day_branch == HAI_BRANCH else "非亥"
    jieqi_month = MONTH_BRANCH_MAP[month]

    bad = (
        zhoutang_bad
        or yanggong == "忌"
        or yueji == "忌"
        or nine_star in NINE_STARS_XIONG
        or jianxing in JIANXING_XIONG
        or hai == HAI_BRANCH
        or month_branch != jieqi_month
    )

    # 逐条记录不通过的原因，供解释用；判定逻辑与上面的 bad 完全一致
    reasons = []
    if zhoutang_bad:
        reasons.append(f"周堂图为「{zhoutang}」，需回避")
    if yanggong == "忌":
        reasons.append("杨公日")
    if yueji == "忌":
        reasons.append("月忌日")
    if nine_star in NINE_STARS_XIONG:
        reasons.append(f"金符经为「{nine_star}」")
    if jianxing in JIANXING_XIONG:
        reasons.append(f"黄黑道为「{jianxing}」")
    if hai == HAI_BRANCH:
        reasons.append("亥日不嫁娶")
    if month_branch != jieqi_month:
        reasons.append(f"节气月不符（日支月令「{month_branch}」，应为「{jieqi_month}」）")

    row = [lunar.get_name(), sixty, zhoutang, yanggong, yueji, nine_star, jianxing, hai, jieqi_month]
    return row, not bad, reasons


def day_detail(year, month, day_num, brother=False):
    """单日详情：行数据 + 是否吉日 + 未通过的规则。

    只读封装，判定结果与 month_days() 完全一致。
    """
    lunar_month = LunarMonth(year, month)
    day_count = lunar_month.get_day_count()
    if not (1 <= day_num <= day_count):
        raise ValueError(f"日期超出范围：{year}年{month}月共{day_count}天")
    row, is_good, reasons = _build_day(year, month, day_num, day_count, brother)
    return {
        "row": row,
        "is_good": is_good,
        "reasons": reasons,
        "day_count": day_count,
    }



def month_days(year, month, brother=False):
    """计算某农历月的吉日与全部日信息。

    返回 (auspicious_rows, all_rows)，每行 9 列，列名见 HEADERS。
    """
    lunar_month = LunarMonth(year, month)
    day_count = lunar_month.get_day_count()
    auspicious, all_rows = [], []
    for day_num in range(1, day_count + 1):
        row, is_good, _ = _build_day(year, month, day_num, day_count, brother)
        all_rows.append(row)
        if is_good:
            auspicious.append(row)
    return auspicious, all_rows
