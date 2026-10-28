"""每日择吉小红书卡片：把 daily_info() 的数据渲染成 1080×1440 竖版 PNG。

用法：
    from src import card
    path = card.render_card()                     # 今天
    path = card.render_card(date(2026, 10, 12))   # 指定日期
    img  = card.build_card(card.card_info())      # 只要 PIL.Image

版面自上而下：
    ① 日期头   公历 / 农历 / 干支历 / 本月大利月
    ② 结论条   宜嫁娶（朱红）或 不宜嫁娶（灰）+ 理由
    ③ 七条规则 周堂图·杨公日·月忌日·金符经·黄黑道·亥不嫁娶·节气月·有兄弟
    ④ 当日吉时 十二时辰色块（吉神绿、黑道灰）
    ⑤ 属相宜忌 本月大利月属相的忌三相 / 上下车 / 安床坐帐
    ⑥ 页脚     免责声明

只负责「把算好的数据画出来」，吉凶判定完全来自 src/day.py。
"""
import os
from datetime import date

from PIL import Image, ImageDraw, ImageFont

from . import daily as daily_mod
from . import pdf as pdf_mod

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "output")

W, H = 1080, 1440          # 小红书竖版 3:4
M = 60                     # 左右边距
CW = W - 2 * M             # 内容宽 960

# ==================== 配色（与 pdf.py 同一套暖纸 + 藏蓝 + 朱金） ====================
BG_TOP = (253, 250, 244)
BG_BOTTOM = (246, 240, 229)
PANEL = (255, 255, 255)
BORDER = (233, 224, 203)
INK = (38, 66, 95)
INK_SOFT = (74, 110, 147)
GOLD = (194, 155, 60)
GOLD_SOFT = (232, 221, 187)
TEXT = (46, 58, 69)
MUTED = (150, 159, 168)
RED = (183, 58, 47)
RED_SOFT = (252, 238, 234)
GREEN = (31, 122, 82)
GREEN_SOFT = (233, 244, 236)
NEUTRAL_BG = (244, 245, 246)
NEUTRAL_BD = (230, 232, 235)
GREY = (108, 117, 125)
WHITE = (255, 255, 255)

# ==================== 版面尺寸 ====================
HDR_H = 200
BAND_PAD = 26
STAMP_H = 78
SUB_LINE = 30
SEC_H = 40
ROW_H = 80
ROW_GAP = 12
CHIP_H = 58
CHIP_GAP = 12
TIP_H = 88
TIP_GAP = 12
GAP = 16

_font_cache = {}


def _font(size, kind="sans"):
    """按字号取中文字体（带缓存）。kind: sans 黑体 / serif 宋体。"""
    key = (size, kind)
    if key not in _font_cache:
        path, index = pdf_mod.font_path(kind)
        if not path:
            raise RuntimeError(
                "未找到中文字体，请安装 fonts-wqy-zenhei 或在本机字体目录放入中文字体")
        _font_cache[key] = ImageFont.truetype(path, size, index=index)
    return _font_cache[key]


# ==================== 绘制小工具 ====================

def _rr(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _text(draw, xy, s, size, color, kind="sans", anchor="la", stroke=0):
    font = _font(size, kind)
    draw.text(xy, s, font=font, fill=color, anchor=anchor,
              stroke_width=stroke,
              stroke_fill=color if stroke else None)


def _tw(draw, s, size, kind="sans"):
    """文本宽度。"""
    return draw.textlength(s, font=_font(size, kind))


def _wrap(draw, s, size, max_w, kind="sans", max_lines=2):
    """按像素宽度逐字换行（中文没有空格，逐字符切分最稳）。"""
    lines, cur = [], ""
    for ch in s:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if cur and _tw(draw, cur + ch, size, kind) > max_w:
            lines.append(cur)
            cur = ch
        else:
            cur = cur + ch
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip("；;、，,") + "…"
    return lines


# ==================== 数据 ====================

def card_info(day_date=None):
    """取某一天的卡片数据（含每日吉时表）。"""
    rows = pdf_mod.jishi_data().get("rows") or []
    return daily_mod.daily_info(day_date, jishi_rows=rows)


def _verdict_text(info):
    """结论条的副标题：吉日给结论，凶日给理由。"""
    no_bro = info["is_good"]["无兄弟"]
    has_bro = info["is_good"]["有兄弟"]
    if no_bro:
        return ("无兄弟、有兄弟皆宜" if has_bro
                else "无兄弟者宜；有兄弟者需回避（周堂图不同）")
    reasons = info["reasons"]["无兄弟"]
    return "；".join(reasons) if reasons else "当日不宜嫁娶"


# ==================== 各区块 ====================

def _background(draw):
    """纸色渐变底 + 金色内框。"""
    for i in range(H):
        t = i / (H - 1)
        draw.line(
            [(0, i), (W, i)],
            fill=(int(BG_TOP[0] + (BG_BOTTOM[0] - BG_TOP[0]) * t),
                  int(BG_TOP[1] + (BG_BOTTOM[1] - BG_TOP[1]) * t),
                  int(BG_TOP[2] + (BG_BOTTOM[2] - BG_TOP[2]) * t)))
    _rr(draw, [22, 22, W - 22, H - 22], 36, outline=GOLD_SOFT, width=2)


def _header(draw, y, info):
    """① 日期头：公历大号 + 农历 / 干支 / 大利月。"""
    _rr(draw, [M, y, W - M, y + HDR_H], 28, fill=PANEL, outline=BORDER)
    _, rest = info["solar"].split("年", 1)          # "10月26日"
    _text(draw, (M + 36, y + 34), rest, 58, INK, stroke=1)
    _text(draw, (M + 40, y + 122),
          f"{info['date'][:4]} 年 · {info['weekday']}", 26, MUTED)

    dx = 536
    draw.line([(dx, y + 34), (dx, y + HDR_H - 34)], fill=GOLD_SOFT, width=2)

    gz = info["ganzhi"]
    right = [
        ("农历", info["lunar_text"].replace("农历", "", 1)),
        ("干支", f"{gz['year']}年 {gz['month']}月 {gz['day']}日"),
        ("大利月", "、".join(info["daliyue_zodiacs"]) + " 属相"),
    ]
    ty = y + 40
    for label, value in right:
        _text(draw, (dx + 30, ty), label, 24, MUTED)
        _text(draw, (dx + 30 + 76, ty), value, 28, TEXT)
        ty += 46
    return y + HDR_H


def _verdict(draw, y, info):
    """② 结论条：宜嫁娶（朱红）/ 不宜嫁娶（灰）+ 理由 + 黑道日破解提醒。"""
    good = info["verdict"] == "good"
    sub = _wrap(draw, _verdict_text(info), 24, CW - 80, max_lines=2)
    # 黑道日（含「黑」或「不可」）追加一行破解提醒；吉日逢黑道同样提醒
    tip = ("破解：" + info["heidao_tip"]) if info.get("heidao_tip") else None
    rows = len(sub) + (1 if tip else 0)
    h = BAND_PAD * 2 + STAMP_H + 8 + rows * SUB_LINE
    box = [M, y, W - M, y + h]
    _rr(draw, box, 28, fill=RED if good else GREY)
    _rr(draw, [M + 9, y + 9, W - M - 9, y + h - 9], 22,
        outline=(216, 104, 92) if good else (146, 154, 162), width=2)

    stamp = "宜 嫁 娶" if good else "不宜嫁娶"
    _text(draw, (W // 2, y + BAND_PAD), stamp, 74, WHITE, anchor="ma", stroke=1)
    ty = y + BAND_PAD + STAMP_H + 8
    for line in sub:
        _text(draw, (W // 2, ty), line, 24, (255, 236, 232) if good else (233, 236, 240),
              anchor="ma")
        ty += SUB_LINE
    if tip:
        _text(draw, (W // 2, ty), tip, 24, (255, 214, 138), anchor="ma", stroke=1)
    return y + h


def _section(draw, y, title):
    """小节标题：金色竖条 + 文字。"""
    draw.rounded_rectangle([M, y + 8, M + 6, y + 32], radius=3, fill=GOLD)
    _text(draw, (M + 18, y + 2), title, 30, INK)
    return y + SEC_H


def _cell(draw, box, item):
    """规则格：标签 + 取值 + 吉/忌徽章（ok 为 None 时画中性「同」）。"""
    x0, y0, x1, y1 = box
    ok = item["ok"]
    neutral = ok is None
    _rr(draw, box, 20, fill=PANEL, outline=BORDER)
    _text(draw, (x0 + 24, y0 + 13), item["label"], 22, MUTED)
    _text(draw, (x0 + 24, y0 + 40), item["value"], 30,
          GREY if neutral else (INK if ok else RED), stroke=1)

    bw, bh = 64, 40
    bx1, bx0 = x1 - 20, x1 - 20 - bw
    by0 = y0 + (y1 - y0 - bh) // 2
    if neutral:
        badge_bg, badge_fg, badge = NEUTRAL_BG, GREY, "同"
    else:
        badge_bg = GREEN_SOFT if ok else RED_SOFT
        badge_fg = GREEN if ok else RED
        badge = "吉" if ok else "忌"
    _rr(draw, [bx0, by0, bx1, by0 + bh], bh // 2, fill=badge_bg)
    _text(draw, ((bx0 + bx1) // 2, by0 + bh // 2), badge,
          24, badge_fg, anchor="mm")


def _brother_cell(info):
    """「女方有兄弟」格：只反映周堂图本身因兄弟带来的差异。

    当天对所有人都不宜时（无兄弟也不宜），兄弟与否并非影响因素，
    此时显示中性的「同」，避免被误读成「因为有兄弟才不宜」。
    """
    no_bro = info["is_good"]["无兄弟"]
    zhoutang_has = info["rules"]["有兄弟"][0]["ok"]
    if not no_bro:
        return {"key": "brother", "label": "女方有兄弟",
                "value": "与无兄弟同", "ok": None}
    return {"key": "brother", "label": "女方有兄弟",
            "value": "可用" if zhoutang_has else "需回避", "ok": zhoutang_has}


def _rules(draw, y, info):
    """③ 七条规则 + 「有兄弟」结论，共 8 格，两列四行。"""
    items = list(info["rules"]["无兄弟"])
    items.append(_brother_cell(info))

    col_w = (CW - ROW_GAP) // 2
    for i, item in enumerate(items):
        col, row = i % 2, i // 2
        x0 = M + col * (col_w + ROW_GAP)
        cy = y + row * (ROW_H + ROW_GAP)
        _cell(draw, [x0, cy, x0 + col_w, cy + ROW_H], item)
    rows = (len(items) + 1) // 2
    return y + rows * ROW_H + (rows - 1) * ROW_GAP


def _hours(draw, y, info):
    """④ 十二时辰色块：吉神绿底，黑道灰底。"""
    hours = info["hours"]
    if not hours:
        _text(draw, (M + 6, y + 4), "（未配置每日吉时表 jishi.xlsx）", 24, MUTED)
        return y + 40

    per_row = 6
    chip_w = (CW - (per_row - 1) * CHIP_GAP) // per_row
    for i, h in enumerate(hours):
        col, row = i % per_row, i // per_row
        x0 = M + col * (chip_w + CHIP_GAP)
        y0 = y + row * (CHIP_H + CHIP_GAP)
        ok = h["ok"]
        _rr(draw, [x0, y0, x0 + chip_w, y0 + CHIP_H], 14,
            fill=GREEN_SOFT if ok else NEUTRAL_BG,
            outline=(199, 226, 210) if ok else NEUTRAL_BD)
        cx = x0 + chip_w // 2
        _text(draw, (cx, y0 + 8), h["name"], 24, INK if ok else MUTED, anchor="ma")
        _text(draw, (cx, y0 + 34), h["star"] or "—", 18,
              GREEN if ok else MUTED, anchor="ma")
    rows = (len(hours) + per_row - 1) // per_row
    return y + rows * CHIP_H + (rows - 1) * CHIP_GAP


def _tips(draw, y, info):
    """⑤ 本月大利月属相的忌三相 / 上下车 / 安床坐帐。"""
    for tip in info["zodiac_tips"]:
        box = [M, y, W - M, y + TIP_H]
        _rr(draw, box, 20, fill=PANEL, outline=BORDER)
        cx, cy = M + 46, y + TIP_H // 2
        draw.ellipse([cx - 27, cy - 27, cx + 27, cy + 27], fill=RED_SOFT)
        _text(draw, (cx, cy), tip["zodiac"], 30, RED, anchor="mm")

        _text(draw, (M + 96, y + 14),
              f"属{tip['zodiac']} · 忌三相：{'、'.join(tip['clash'])}", 26, TEXT)
        _text(draw, (M + 96, y + 50),
              f"上下车面向{tip['car']}｜安床{tip['room']}，{tip['sit']}",
              22, MUTED)

        good = info["verdict"] == "good"
        _text(draw, (W - M - 22, y + TIP_H // 2),
              "今日宜嫁娶" if good else "今日不宜", 24,
              GREEN if good else GREY, anchor="rm")
        y += TIP_H + TIP_GAP
    return y - TIP_GAP


def _footer(draw, y):
    """⑥ 页脚声明。"""
    ty = y + 8
    draw.line([(M, ty), (W - M, ty)], fill=GOLD_SOFT, width=2)
    _text(draw, (W // 2, ty + 14),
          "择吉历法 · 依据传统民俗规则自动生成，仅供参考", 22, MUTED, anchor="ma")
    return ty + 14 + 30


# ==================== 对外接口 ====================

def _draw_card(draw, info):
    """在给定画布上完整绘制一张卡片，返回内容结束的 y 坐标（用于溢出检测）。"""
    y = 52
    y = _header(draw, y, info)
    y += GAP
    y = _verdict(draw, y, info)
    y += GAP
    y = _section(draw, y, "七条择吉规则")
    y = _rules(draw, y, info)
    y += 12
    y = _section(draw, y, "当日吉时")
    y = _hours(draw, y, info)
    y += GAP
    y = _section(draw, y, "本月大利月 · 属相宜忌")
    y = _tips(draw, y, info)
    y += 14
    return _footer(draw, y)


def build_card(info):
    """把 daily_info() 的数据画成一张 PIL.Image（1080×1440）。"""
    img = Image.new("RGB", (W, H), BG_TOP)
    draw = ImageDraw.Draw(img)
    _background(draw)
    _draw_card(draw, info)
    return img


def render_card(day_date=None, out_path=None, info=None):
    """渲染并保存卡片 PNG，返回文件路径。

    day_date  指定日期（默认今天）；out_path 为空时写到 output/zeji-YYYYMMDD.png。
    """
    if info is None:
        info = card_info(day_date)
    if out_path is None:
        day_date = day_date or date.today()
        out_path = os.path.join(OUT_DIR, f"zeji-{day_date.strftime('%Y%m%d')}.png")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    build_card(info).save(out_path, format="PNG")
    return out_path
