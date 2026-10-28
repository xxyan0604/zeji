"""择吉历法 PDF 生成：共 13 页。

第 1 页   属相吉日注意事项（12 属相依次列出）+ 每日吉时表
第 2-13 页 每月一页：X月为属相A、属相B的大利月；当月吉日表 + 当月所有日信息表
"""
import glob
import os

import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (HRFlowable, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from . import config, day, zodiac

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 每日吉时数据文件（默认 jishi.xlsx，可在 config.ini 的 [files] jishi_file 覆盖）
JISHI_XLSX = config.jishi_path(BASE_DIR)

TOTAL_PAGES = 13

# ==================== 配色（暖纸底 + 藏蓝 + 朱金） ====================
INK = colors.HexColor("#26425F")          # 藏蓝：标题
INK_SOFT = colors.HexColor("#4A6E93")     # 次级蓝
GOLD = colors.HexColor("#C29B3C")         # 金：分隔线 / 强调
GOLD_SOFT = colors.HexColor("#E8DDBB")
PAPER = colors.HexColor("#FCFAF5")        # 纸色底
ROW_ALT = colors.HexColor("#F7F8FA")      # 隔行浅灰蓝
GRID = colors.HexColor("#DCE2E8")         # 表格线
TEXT = colors.HexColor("#2E3A45")         # 正文
MUTED = colors.HexColor("#98A2AC")        # 弱化文字

# 表头配色：主表=暗朱红，吉日表=墨绿；米白字 + 金色下边线
HEAD_MAIN = colors.HexColor("#8C3A32")
HEAD_GOOD = colors.HexColor("#2E6E52")
HEAD_TEXT = colors.HexColor("#FBF4E4")

JIXIAN = colors.HexColor("#B23A2F")       # 「忌」文字
JIXIAN_BG = colors.HexColor("#FBEDEB")    # 「忌」底色
GOOD_BG = colors.HexColor("#EAF4EC")      # 吉时 / 黄道底
GOOD_TEXT = colors.HexColor("#1F7A52")    # 吉文字
BAD_BG = colors.HexColor("#F4F5F6")       # 黑道底
BAD_TEXT = colors.HexColor("#A6ADB5")     # 黑道文字

# 吉神（每日吉时表中的可用时辰）
GOOD_STARS = {"青龙", "明堂", "金匮", "天德", "玉堂", "司命"}

FONT_NAME = "SimHei"      # 黑体：标题 / 表头
FONT_SERIF = "SimSun"     # 宋体：正文 / 表格内容
_SANS_PATHS = [
    (r"C:\Windows\Fonts\simhei.ttf", 0),
    (r"C:\Windows\Fonts\msyh.ttc", 0),
    (r"C:\Windows\Fonts\simsun.ttc", 0),
    ("/System/Library/Fonts/PingFang.ttc", 0),
    ("/Library/Fonts/Arial Unicode.ttf", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
    ("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf", 0),
]
_SERIF_PATHS = [
    (r"C:\Windows\Fonts\simsun.ttc", 0),
    (r"C:\Windows\Fonts\msyh.ttc", 0),
    ("/System/Library/Fonts/Songti.ttc", 0),
    ("/usr/share/fonts/truetype/arphic/uming.ttc", 0),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 0),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
]


# 文件名里带这些关键词的，优先当作中文字体
_CJK_HINTS = ("zenhei", "uming", "ukai", "wqy", "noto", "cjk", "sourcehan",
              "droid", "simhei", "simsun", "msyh", "arphic")


def _try_register(name, path, index=0):
    """尝试注册字体，成功返回 True。"""
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=index))
        return True
    except Exception:
        return False


def _scan_system_fonts():
    """兜底：扫描系统字体目录，返回 [(路径, 子字体索引)]，中文相关优先。"""
    found = []
    for pat in ("/usr/share/fonts/**/*.ttc", "/usr/share/fonts/**/*.ttf",
                "/usr/share/fonts/**/*.otf"):
        found.extend(glob.glob(pat, recursive=True))
    found = sorted(set(found))
    hit = [f for f in found
           if any(h in os.path.basename(f).lower() for h in _CJK_HINTS)]
    rest = [f for f in found if f not in set(hit)]
    return [(f, 0) for f in hit + rest]


def register_font():
    """注册系统中文字体：黑体（标题）+ 宋体（正文），并返回黑体名。

    先按内置路径列表查找；都不命中时扫描系统字体目录兜底。
    """
    global FONT_SERIF

    ok_sans = any(_try_register(FONT_NAME, p, i) for p, i in _SANS_PATHS
                  if os.path.exists(p))
    if not ok_sans:
        ok_sans = any(_try_register(FONT_NAME, p, i) for p, i in _scan_system_fonts())
    if not ok_sans:
        raise RuntimeError("未找到系统中文字体，请安装中文字体（如 fonts-wqy-zenhei）"
                           "或在 _SANS_PATHS 中指定字体路径")

    for path, idx in _SERIF_PATHS:
        if os.path.exists(path) and _try_register(FONT_SERIF, path, idx):
            return FONT_NAME
    for path, idx in _scan_system_fonts():
        if _try_register(FONT_SERIF, path, idx):
            return FONT_NAME

    FONT_SERIF = FONT_NAME   # 找不到宋体则回退黑体
    return FONT_NAME


def font_path(kind="sans"):
    """返回可直接给 PIL 等库使用的中文字体文件路径。

    kind: "sans" 取黑体（标题/强调），"serif" 取宋体（正文）。
    返回 (路径, 子字体索引)；找不到时返回 (None, 0)。
    """
    for path, index in (_SANS_PATHS if kind == "sans" else _SERIF_PATHS):
        if os.path.exists(path):
            return path, index
    for path, index in _scan_system_fonts():
        return path, index
    return None, 0


def _rule(color=GOLD_SOFT, thickness=0.8, space_before=2, space_after=2):
    return HRFlowable(width="100%", thickness=thickness, color=color,
                      spaceBefore=space_before, spaceAfter=space_after,
                      lineCap="round")


# ==================== 表格样式 ====================

def _is_yellow(val):
    """黄黑道是否属黄道/可用。"""
    return "不可" not in val and ("黄" in val or "可" in val)


def _cell_font_color(col_name, val):
    """按列给文字上色。"""
    if col_name == "杨公日" or col_name == "月忌日":
        return JIXIAN if val == "忌" else None
    if col_name == "黄黑道":
        if "不可" in val:
            return JIXIAN
        return GOOD_TEXT if _is_yellow(val) else MUTED
    if col_name == "金符经":
        return MUTED if val in day.NINE_STARS_XIONG else GOOD_TEXT
    if col_name == "亥不嫁娶":
        return JIXIAN if val == "亥" else None
    return None


def _data_table(rows, accent=HEAD_MAIN):
    """构建 9 列择吉数据表。accent 用于表头底色（吉日表用墨绿）。"""
    headers = day.HEADERS
    data = [headers] + rows
    page_width = A4[0] - 3 * cm
    widths = [0.09, 0.22, 0.09, 0.095, 0.095, 0.09, 0.12, 0.115, 0.09]
    col_widths = [w * page_width for w in widths]

    style = [
        # 表头
        ('BACKGROUND', (0, 0), (-1, 0), accent),
        ('TEXTCOLOR', (0, 0), (-1, 0), HEAD_TEXT),
        ('FONTNAME', (0, 0), (-1, 0), FONT_NAME),
        ('FONTSIZE', (0, 0), (-1, 0), 9),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, 0), 5),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
        ('LINEBELOW', (0, 0), (-1, 0), 1.6, GOLD),
        # 数据
        ('FONTNAME', (0, 1), (-1, -1), FONT_SERIF),
        ('FONTSIZE', (0, 1), (-1, -1), 8.4),
        ('TEXTCOLOR', (0, 1), (-1, -1), TEXT),
        ('ALIGN', (0, 1), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 1), (-1, -1), 2.4),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 2.4),
        # 边框：外框略深，内线浅
        ('GRID', (0, 0), (-1, -1), 0.4, GRID),
        ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor("#B9C3CD")),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ROW_ALT]),
        # 日期列弱化底色，形成首列区分
        ('BACKGROUND', (0, 1), (0, -1), colors.HexColor("#EFEFEA")),
        ('TEXTCOLOR', (0, 1), (0, -1), INK),
        ('FONTSIZE', (0, 1), (0, -1), 9.5),
    ]

    # 单元格级上色（覆盖隔行底色）
    for r, row in enumerate(rows, start=1):
        for c, val in enumerate(row):
            col_name = headers[c]
            if col_name in ("杨公日", "月忌日") and val == "忌":
                style.append(('BACKGROUND', (c, r), (c, r), JIXIAN_BG))
            color = _cell_font_color(col_name, val)
            if color is not None:
                style.append(('TEXTCOLOR', (c, r), (c, r), color))

    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(style))
    return table


# ==================== 每日吉时表 ====================

def _load_jishi_rows():
    """读取每日吉时数据文件（默认 jishi.xlsx），返回 (表头, 数据行)。"""
    if not os.path.exists(JISHI_XLSX):
        return None, None
    wb = openpyxl.load_workbook(JISHI_XLSX, data_only=True)
    ws = wb.active
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    rows = [r for r in rows if any(v is not None and str(v).strip() for v in r)]
    if not rows:
        return None, None
    return rows[0], rows[1:]


def jishi_data():
    """每日吉时表（供 API 使用）：{'header': [...], 'rows': [[...]]}。

    header 首列为『时辰\\n日期』。
    """
    header, rows = _load_jishi_rows()
    if header is None:
        return {"header": [], "rows": []}

    def _s(v):
        return "" if v is None else str(v)

    return {
        "header": [_s(h) for h in header],
        "rows": [[_s(c) for c in r] for r in rows],
    }


_cell_style_cache = {}


def _cell_style(font_size=8.2, color=TEXT):
    key = (font_size, str(color))
    if key not in _cell_style_cache:
        _cell_style_cache[key] = getSampleStyleSheet()["Normal"].clone(
            f"Jishi{font_size}{abs(hash(str(color))) % 9999}",
            fontName=FONT_NAME, fontSize=font_size, leading=font_size + 1.5,
            alignment=1, textColor=color)
    return _cell_style_cache[key]


def _jishi_table(header, data_rows):
    """每日吉时表：首行=时辰，首列=日期（日支组）。吉神绿底，黑道弱化。"""
    def cell(text, **kw):
        return Paragraph(str(text).replace("\n", "<br/>"), _cell_style(**kw))

    widths = [68] + [(A4[0] - 3 * cm - 68) / 12.0] * 12
    table_data = [[cell(str(header[0]).replace("\n", "<br/>"), color=HEAD_TEXT)]
                  + [cell(v, color=HEAD_TEXT) for v in header[1:]]]

    style = [
        ('BACKGROUND', (0, 0), (-1, 0), HEAD_MAIN),
        ('GRID', (0, 0), (-1, -1), 0.4, GRID),
        ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor("#B9C3CD")),
        ('LINEBELOW', (0, 0), (-1, 0), 1.6, GOLD),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('TOPPADDING', (0, 0), (-1, -1), 4.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4.5),
    ]
    for r, row in enumerate(data_rows, start=1):
        table_data.append([cell(row[0], color=INK)] + [cell(v) for v in row[1:]])
        style.append(('BACKGROUND', (0, r), (0, r), colors.HexColor("#EFEFEA")))
        for c, val in enumerate(row[1:], start=1):
            star = str(val).strip()
            if star in GOOD_STARS:
                style.append(('BACKGROUND', (c, r), (c, r), GOOD_BG))
            else:
                style.append(('BACKGROUND', (c, r), (c, r), BAD_BG))
                style.append(('TEXTCOLOR', (c, r), (c, r), BAD_TEXT))
    table = Table(table_data, colWidths=widths)
    table.setStyle(TableStyle(style))
    return table


# ==================== 各页内容 ====================

def _legend(styles):
    """每日吉时表的图例。"""
    good = [f'<font color="#1F7A52">●</font>吉时（青龙·明堂·金匮·天德·玉堂·司命）']
    bad = [f'<font color="#A6ADB5">●</font>其余为黑道凶时']
    return Paragraph("　".join(good + bad), styles["note"])


def _footer(year, total=TOTAL_PAGES, subtitle=None):
    text = subtitle or f"{year}年择吉历法数据表格"

    def on_page(canvas, doc):
        canvas.saveState()
        w, _ = A4
        left, right = 1.5 * cm, w - 1.5 * cm
        canvas.setStrokeColor(GOLD_SOFT)
        canvas.setLineWidth(0.7)
        canvas.line(left, 1.18 * cm, right, 1.18 * cm)
        canvas.setFont(FONT_NAME, 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(left, 0.85 * cm, text)
        canvas.drawRightString(right, 0.85 * cm, f"第 {doc.page} 页 / {total}")
        canvas.restoreState()
    return on_page


def _jishi_block(styles):
    """『二、每日吉时』小节：标题 + 图例 + 表格。"""
    block = [
        Paragraph("二、每日吉时", styles["h2"]),
        _rule(GOLD_SOFT, 0.7, 1, 4),
        _legend(styles),
        Spacer(1, 0.15 * cm),
    ]
    header, rows = _load_jishi_rows()
    if header is None:
        block.append(Paragraph(
            f"（未找到吉时数据文件 {os.path.basename(JISHI_XLSX)} 或表格为空）",
            styles["normal"]))
    else:
        block.append(_jishi_table(header, rows))
    return block


def _page1(year, styles):
    elements = [
        Paragraph(f"<b>{year}年属相吉日注意事项</b>", styles["title"]),
        _rule(GOLD, 1.4, 4, 10),
        Paragraph("一、十二属相择吉要点", styles["h2"]),
        _rule(GOLD_SOFT, 0.7, 1, 5),
    ]
    for idx, z in enumerate(zodiac.ZODIAC_ORDER, start=1):
        elements.append(Paragraph(
            f'<font color="#C29B3C"><b>{idx:>2}</b></font>　{zodiac.zodiac_line(year, z)}',
            styles["zodiac"]))
    elements.append(Spacer(1, 0.45 * cm))
    elements += _jishi_block(styles)
    return elements


def _person_page1(year, zodiac_name, styles):
    """个人版第 1 页：单个属相的择吉要点 + 每日吉时表。"""
    elements = [
        Paragraph(f"<b>{year}年{zodiac_name}属相吉日注意事项</b>", styles["title"]),
        _rule(GOLD, 1.4, 4, 10),
        Paragraph("一、择吉要点", styles["h2"]),
        _rule(GOLD_SOFT, 0.7, 1, 5),
        Paragraph(
            f'<font color="#C29B3C"><b>◆</b></font>　{zodiac.zodiac_line(year, zodiac_name)}',
            styles["zodiac_one"]),
        Spacer(1, 0.55 * cm),
    ]
    elements += _jishi_block(styles)
    return elements


def _month_page(year, month, styles, brother, person_zodiac=None):
    auspicious, all_rows = day.month_days(year, month, brother)
    month_cn = zodiac.MONTH_NAMES[month]
    if person_zodiac:
        head_title = f"{month_cn}为属相{person_zodiac}的大利月"
    else:
        zodiacs = "、".join(f"属相{z}" for z in zodiac.zodiacs_of_month(month))
        head_title = f"{month_cn}为{zodiacs}的大利月"

    head = [
        Paragraph(f"<b>{head_title}</b>", styles["h1"]),
        _rule(GOLD, 1.2, 3, 8),
    ]

    good_block = [
        Paragraph(f"◆ {month_cn}合适日期（吉日）", styles["h2"]),
        _rule(GOLD_SOFT, 0.7, 1, 4),
    ]
    if auspicious:
        good_block.append(_data_table(auspicious, accent=HEAD_GOOD))
    else:
        good_block.append(Paragraph("本月无合适日期。", styles["normal"]))

    all_block = [
        Paragraph(f"◆ {month_cn}所有日期", styles["h2"]),
        _rule(GOLD_SOFT, 0.7, 1, 4),
        _data_table(all_rows),
    ]

    elements = head + [Spacer(1, 0.3 * cm)]
    elements += good_block
    elements += [Spacer(1, 0.35 * cm)]
    elements += all_block
    return elements


def _styles():
    styles = getSampleStyleSheet()
    return {
        "title": styles["Title"].clone(
            "CJKTitle", fontName=FONT_NAME, fontSize=21.5, leading=30,
            textColor=INK, spaceAfter=0),
        "h1": styles["Heading1"].clone(
            "CJKH1", fontName=FONT_NAME, fontSize=16, leading=22,
            textColor=INK, alignment=1, spaceAfter=0),
        "h2": styles["Heading2"].clone(
            "CJKH2", fontName=FONT_NAME, fontSize=12.5, leading=17,
            textColor=INK_SOFT, spaceAfter=0, spaceBefore=0),
        "normal": styles["Normal"].clone(
            "CJKNormal", fontName=FONT_SERIF, fontSize=10.5, leading=17.5,
            textColor=TEXT, firstLineIndent=0, leftIndent=6),
        "zodiac": styles["Normal"].clone(
            "CJKZodiac", fontName=FONT_SERIF, fontSize=12, leading=20,
            textColor=TEXT, firstLineIndent=0, leftIndent=2),
        "zodiac_one": styles["Normal"].clone(
            "CJKZodiacOne", fontName=FONT_SERIF, fontSize=14, leading=26,
            textColor=TEXT, firstLineIndent=0, leftIndent=2),
        "note": styles["Normal"].clone(
            "CJKNote", fontName=FONT_SERIF, fontSize=9, leading=13.5,
            textColor=MUTED, leftIndent=6),
    }


def build_pdf(year, brother=False, output_path=None):
    """生成一整年的择吉历法 PDF，返回输出路径。"""
    register_font()
    styles = _styles()
    if output_path is None:
        output_path = os.path.join(BASE_DIR, f"{year}年择吉历法数据表格.pdf")

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        topMargin=1.45 * cm, bottomMargin=1.5 * cm,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        title=f"{year}年择吉历法数据表格",
    )

    elements = _page1(year, styles)
    for month in range(1, 13):
        elements.append(PageBreak())
        elements.extend(_month_page(year, month, styles, brother))

    footer = _footer(year)
    doc.build(elements, onFirstPage=footer, onLaterPages=footer)
    return output_path


def build_person_pdf(year, zodiac_name, brother=False, output_path=None):
    """生成某个属相的个人版择吉历法 PDF（3 页）。

    第 1 页：该属相择吉要点 + 每日吉时表；
    第 2、3 页：该属相两个大利月，每月一页（吉日表 + 全部日期表）。
    """
    if zodiac_name not in zodiac.ZODIAC_ORDER:
        raise ValueError(f"未知属相：{zodiac_name}")
    register_font()
    styles = _styles()
    months = zodiac.daliyue_months(zodiac_name)
    total = 1 + len(months)
    subtitle = f"{year}年{zodiac_name}属相择吉历法数据表格"
    if output_path is None:
        output_path = os.path.join(BASE_DIR, f"{subtitle}.pdf")

    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        topMargin=1.45 * cm, bottomMargin=1.5 * cm,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        title=subtitle,
    )

    elements = _person_page1(year, zodiac_name, styles)
    for month in months:
        elements.append(PageBreak())
        elements.extend(_month_page(year, month, styles, brother,
                                    person_zodiac=zodiac_name))

    footer = _footer(year, total=total, subtitle=subtitle)
    doc.build(elements, onFirstPage=footer, onLaterPages=footer)
    return output_path
