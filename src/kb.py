"""术语知识库：持久化、检索、导入导出。

存放：单个 JSON 文件（默认 data/kb.json）

    {
      "version": 1,
      "updated": "2026-10-19T21:00:00+08:00",
      "entries": [
        {"id": "周堂图-a1b2c3d4", "title": "周堂图", "aliases": ["周堂"],
         "text": "……", "source": "内置", "updated": "……"}
      ]
    }

职责边界（重要）：
    知识库只回答「这个词是什么意思」这类民俗释义；
    「哪天是吉日」永远由 day.month_days() 计算，本模块不参与吉凶判定。

导入格式（markdown 或纯文本）：

    ## 术语名
    别名：别名一、别名二
    正文，可以多行

没有 ## 标题时，整篇按一个条目处理（标题取文件名）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from datetime import datetime

VERSION = 1
MAX_TITLE = 60
MAX_ALIASES = 20
MAX_TEXT = 4000
MAX_ENTRIES = 500

DEFAULT_MIN_SCORE = 12         # 低于此分视为“没检索到”
STRONG_SCORE = 30              # 无模型时直接引用条目的门槛

_write_lock = threading.Lock()


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clean_text(value, limit):
    text = str(value or "").replace("\r\n", "\n").strip()
    return text[:limit]


# 标题开头的序号前缀：一、/ 12. / （三）/ 第三章 之类。要求序号后必须有分隔符，
# 避免把「十二建星」「60甲子」这类以数字开头的正常标题误伤。
_NUMBERING_RE = re.compile(
    r"^\s*(?:"
    r"第\s*[0-9〇零一二三四五六七八九十百两]+\s*[章节篇回节讲部分]"  # 第三章 / 第十一节
    r"|[0-9〇零一二三四五六七八九十百两]{1,4}\s*[、.．，,::：—-]"    # 一、 / 12. / 3，
    r"|[（(]\s*[0-9〇零一二三四五六七八九十百两]{1,4}\s*[）)]"       # （三） / (12)
    r")\s*")


def clean_title(title):
    """剥掉标题开头的序号前缀：「二、黄黑道日」→「黄黑道日」。

    书籍/文档常见「## 二、黄黑道日」式标题；编号不是词的一部分，
    留着它会导致「黄黑道日是什么意思」永远匹配不到这条（子串匹配失败）。
    """
    title = str(title or "").strip()
    prev = None
    while prev != title:
        prev = title
        title = _NUMBERING_RE.sub("", title, count=1).strip()
    return title


# ==================== 展示：markdown 清洗与表格提取 ====================

_CODE_FENCE_RE = re.compile(r"^\s*(```|~~~).*?$")
_HEADING_MARK_RE = re.compile(r"^\s*#{1,6}\s*")
_QUOTE_RE = re.compile(r"^\s*>\s?")
_RULE_RE = re.compile(r"^\s*([-*_])\s*\1\s*\1[\s\1]*$")
_TABLE_SPLIT_RE = re.compile(r"\s*\|\s*")

MAX_TABLE_ROWS = 40          # 对话里最多展示的行数，超出在正文中提示


def plain_text(text):
    """去掉 markdown 记号，得到适合在聊天窗口直接显示的纯文本。"""
    out = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if _CODE_FENCE_RE.match(line):
            continue
        if _RULE_RE.match(line):
            continue
        line = _HEADING_MARK_RE.sub("", line)
        line = _QUOTE_RE.sub("", line)
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"\1", line)
        line = re.sub(r"`(.+?)`", r"\1", line)
        out.append(line.rstrip())
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _is_table_row(line):
    return line.strip().startswith("|") and line.strip().count("|") >= 2


def _split_cells(line):
    cells = _TABLE_SPLIT_RE.split(line.strip())
    if cells and cells[0] == "":
        cells = cells[1:]
    if cells and cells[-1] == "":
        cells = cells[:-1]
    return [c.replace("**", "").strip() for c in cells]


MAX_TABLES = 3              # 一次回答最多展示的表格数


def extract_tables(text):
    """抽出正文里的所有 markdown 表格。

    返回 (去掉表格后的正文, 表格列表)。每个表格：
    {"headers": [...], "rows": [[...]], "total": 行数, "truncated": bool}
    超过 MAX_TABLES 的表格不展示，只在正文里留一句提示。
    """
    lines = str(text or "").replace("\r\n", "\n").split("\n")

    # 1) 找出所有连续的表格行区间
    blocks, start, end = [], -1, -1
    for i, line in enumerate(lines):
        if _is_table_row(line):
            if start < 0:
                start = i
            end = i
        elif start >= 0:
            blocks.append((start, end))
            start = -1
    if start >= 0:
        blocks.append((start, end))

    if not blocks:
        return plain_text(text), []

    # 2) 逐个解析
    tables, keep = [], []
    for start, end in blocks:
        raw_rows = [lines[i] for i in range(start, end + 1) if _is_table_row(lines[i])]
        if len(raw_rows) < 2:
            continue
        headers = _split_cells(raw_rows[0])
        body = []
        for line in raw_rows[1:]:
            cells = _split_cells(line)
            if all(re.fullmatch(r":?-{2,}:?", c or "") for c in cells):
                continue                  # 分隔行 | --- | --- |
            body.append(cells)
        if not body:
            continue
        if not any(headers):              # 「| | | |」式空表头
            headers = []
        total = len(body)
        truncated = total > MAX_TABLE_ROWS
        if len(tables) < MAX_TABLES:
            tables.append({
                "headers": headers,
                "rows": body[:MAX_TABLE_ROWS],
                "total": total,
                "truncated": truncated,
            })
        keep.append((start, end))

    # 3) 正文里剔除表格行，保留说明文字与子标题
    drop = set()
    for start, end in keep:
        drop.update(range(start, end + 1))
    rest = "\n".join(line for i, line in enumerate(lines) if i not in drop)
    rest = plain_text(rest)
    hidden = len(keep) - len(tables)
    if hidden > 0:
        rest = f"{rest}\n\n（另有 {hidden} 张表格未在对话里展开，可到知识库条目中查看）".strip()
    return rest, tables


# ==================== 自动别名 ====================

_VOCAB = set()          # 由 register_vocab() 注入（内置术语的标题与别名）
_PAREN_RE = re.compile(r"[（(]([^（()）]{2,20})[）)]")


def register_vocab(words):
    """注入已知词汇（内置术语标题/别名），用于给导入条目自动补别名。"""
    for word in words or ():
        word = str(word or "").strip()
        if len(word) >= 2:
            _VOCAB.add(word)


def auto_aliases(title, text=""):
    """按标题与正文推断别名，减少「换了个问法就搜不到」的情况。

    规则（都要求候选词确实在正文里出现过，避免胡乱造词）：
      1. 标题括号里的内容：十二建星（黄黑道）→ 黄黑道
      2. 标题末尾 3 字的简称：女命行嫁大利月 → 大利月
      3. 已知词汇表中被标题包含的短词：女命行嫁大利月 → 大利月
    """
    title = str(title or "").strip()
    text = str(text or "")
    found = []

    def add(word):
        word = str(word or "").strip()
        if len(word) < 2 or len(word) >= len(title) or word == title:
            return
        if word not in text:          # 正文里没出现过，说明不是文里的说法
            return
        if word not in found:
            found.append(word)

    for part in _PAREN_RE.findall(title):
        add(part)

    if len(title) >= 5:
        add(title[-3:])

    for word in _VOCAB:
        if word in title:
            add(word)

    return found


def entry_id(title):
    """同一标题生成稳定 id，导入时按 id 覆盖而非重复新增。"""
    key = re.sub(r"\s+", "", str(title or "")).strip()
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
    safe = re.sub(r"[^\w\u4e00-\u9fff-]", "", key)[:40] or "entry"
    return f"{safe}-{digest}"


def normalize_entry(raw, source="", keep_id=False):
    """把外部输入整理成合法条目；缺标题或正文返回 None。"""
    if not isinstance(raw, dict):
        return None
    title = clean_title(_clean_text(raw.get("title"), MAX_TITLE + 20))[:MAX_TITLE]
    text = _clean_text(raw.get("text"), MAX_TEXT)
    if not title or not text:
        return None

    aliases = raw.get("aliases")
    if isinstance(aliases, str):
        aliases = re.split(r"[、,，;；/|\s]+", aliases)
    cleaned = []
    for item in list(aliases or []) + auto_aliases(title, text):
        item = _clean_text(item, MAX_TITLE)
        if item and item != title and item not in cleaned:
            cleaned.append(item)
        if len(cleaned) >= MAX_ALIASES:
            break

    entry = {
        "id": _clean_text(raw.get("id"), 80) if keep_id else entry_id(title),
        "title": title,
        "aliases": cleaned,
        "text": text,
        "source": _clean_text(raw.get("source") or source, 40),
        "updated": _clean_text(raw.get("updated"), 40) or _now(),
    }
    if not entry["id"]:
        entry["id"] = entry_id(title)
    return entry


# ==================== 读写 ====================

def empty():
    return {"version": VERSION, "updated": None, "entries": []}


def load(path):
    """读取知识库；文件不存在或损坏时返回空库（不抛异常，避免拖垮对话页）。"""
    if not path or not os.path.exists(path):
        return empty()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return empty()

    entries = []
    for raw in (data.get("entries") or []):
        entry = normalize_entry(raw, keep_id=True)
        if entry:
            entries.append(entry)
    return {
        "version": VERSION,
        "updated": data.get("updated"),
        "entries": entries,
    }


def save(path, data):
    """原子写入：先写 .tmp 再替换，避免并发读到半截文件。"""
    data = dict(data or {})
    data["version"] = VERSION
    data["updated"] = _now()
    data["entries"] = list(data.get("entries") or [])

    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}.{int(time.time() * 1000)}"
    with _write_lock:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    return data


def seed(terms, source="内置"):
    """把 chat.py 里的内置术语转成条目（首次启动时迁移用）。"""
    entries = []
    for item in terms or []:
        entry = normalize_entry(
            {"title": item.get("title"), "aliases": list(item.get("keys") or []),
             "text": item.get("text")},
            source=source,
        )
        if entry and all(e["id"] != entry["id"] for e in entries):
            entries.append(entry)
    return entries


# ==================== 检索 ====================

def _bigrams(text):
    s = re.sub(r"[^\w\u4e00-\u9fff]", "", str(text or ""))
    if len(s) < 2:
        return set(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def score_entry(query, entry):
    """关键词命中给高分，二元组重合给低分（用于兜底召回）。"""
    query = (query or "").strip()
    if not query:
        return 0
    title = entry.get("title") or ""
    text = entry.get("text") or ""
    score = 0

    keys = [title] + list(entry.get("aliases") or [])
    best = 0
    for key in keys:
        key = (key or "").strip()
        if not key:
            continue
        if query == key:
            best = max(best, 100)
        elif key in query:
            best = max(best, 45 + min(len(key), 10))
        elif query in key:
            best = max(best, 35)
    score += best

    # 兜底召回：问句里通常不会出现条目关键词，用二元组重合找相关条目。
    # 上限 24 分，保证「只有模糊匹配」时不会越过 STRONG_SCORE（无模型不直接引用原文）。
    q_grams, t_grams = _bigrams(query), _bigrams(title + text)
    if q_grams and t_grams:
        hit = len(q_grams & t_grams)
        if hit >= 2:
            score += min(24, 6 * hit)
    return score


def search(query, entries, limit=3, min_score=DEFAULT_MIN_SCORE):
    """返回 [{"entry": {...}, "score": int}]，按分数降序。"""
    scored = []
    for entry in entries or []:
        value = score_entry(query, entry)
        if value >= min_score:
            scored.append({"entry": entry, "score": value})
    scored.sort(key=lambda x: (-x["score"], x["entry"]["title"]))
    return scored[:max(1, int(limit))]


# ==================== 维护 ====================

def upsert(data, raw, source=""):
    """新增或更新（按标题生成的 id 覆盖）。失败返回 (data, error)。"""
    entry = normalize_entry(raw, source=source)
    if entry is None:
        return data, "标题和正文都不能为空"
    entries = list(data.get("entries") or [])
    for index, item in enumerate(entries):
        if item["id"] == entry["id"]:
            entry["updated"] = _now()
            entries[index] = entry
            return save_payload(data, entries), None
    if len(entries) >= MAX_ENTRIES:
        return data, f"条目数量已达上限（{MAX_ENTRIES} 条）"
    entries.append(entry)
    return save_payload(data, entries), None


def update(data, entry_id, raw, source=""):
    """按 id 更新内容；id 保持不变，因此改标题不会产生孤儿条目。"""
    entry = normalize_entry(raw, source=source)
    if entry is None:
        return data, "标题和正文都不能为空"
    entries = list(data.get("entries") or [])
    for index, item in enumerate(entries):
        if item.get("id") == entry_id:
            entry["id"] = entry_id
            entry["updated"] = _now()
            entries[index] = entry
            return save_payload(data, entries), None
    return data, "条目不存在"


def delete(data, entry_id):
    entries = [e for e in (data.get("entries") or []) if e.get("id") != entry_id]
    if len(entries) == len(data.get("entries") or []):
        return data, False
    return save_payload(data, entries), True


def save_payload(data, entries):
    new = dict(data or {})
    new["entries"] = entries
    new["updated"] = _now()
    return new


def merge(existing, incoming, mode="merge"):
    """合并导入结果，返回 (data, stats)。

    mode=merge：按 id 覆盖同标题条目，其余保留；
    mode=replace：整库替换为导入内容。
    """
    incoming = list(incoming or [])[:MAX_ENTRIES]

    if mode == "replace":
        return {
            "version": VERSION,
            "updated": None,
            "entries": incoming,
        }, {"added": len(incoming), "updated": 0, "total": len(incoming)}

    index = {}
    for entry in (existing.get("entries") or []):
        index[entry["id"]] = entry
    added = updated = 0
    for entry in incoming:
        if entry["id"] in index:
            updated += 1
        else:
            added += 1
        index[entry["id"]] = entry

    entries = list(index.values())
    kept = len(entries) - len(incoming) if len(entries) > len(incoming) else 0
    return {
        "version": VERSION,
        "updated": None,
        "entries": entries[:MAX_ENTRIES],
    }, {"added": added, "updated": updated, "kept": kept, "total": len(entries)}


# ==================== 导入 / 导出 ====================

_HEADING_RE = re.compile(r"^#{1,6}\s*(.+?)\s*$")
_ALIAS_RE = re.compile(r"^(?:别名|关键词|别名词)\s*[:：]\s*(.+)$")


def parse_text(text, source=""):
    """解析 markdown / 纯文本，返回条目列表。

    支持：
        ## 标题
        别名：a、b
        正文……
    无标题时整篇作为一条，标题取 source（去掉扩展名）。
    """
    text = str(text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    blocks = []
    current = None
    for line in text.split("\n"):
        heading = _HEADING_RE.match(line)
        if heading:
            level = len(line) - len(line.lstrip("#"))
            # 三级及更深的标题并入上一级条目（否则「金符经」下的三张九星表
            # 会被切成独立条目，问「金符经」只剩一句干巴巴的说明）
            if level >= 3 and current is not None and current.get("title"):
                current["body"].append("")
                current["body"].append(clean_title(heading.group(1).strip()))
                continue
            if current:
                blocks.append(current)
            current = {"title": heading.group(1).strip(), "aliases": [], "body": []}
            continue
        if current is None:
            current = {"title": "", "aliases": [], "body": []}
        alias = _ALIAS_RE.match(line.strip())
        if alias:
            current["aliases"].extend(
                x for x in re.split(r"[、,，;；/|]+", alias.group(1)) if x.strip())
            continue
        current["body"].append(line)

    if current:
        blocks.append(current)

    entries, seen = [], set()
    for block in blocks:
        title = block["title"]
        body = "\n".join(block["body"]).strip()
        if not title:
            if not body:
                continue
            title = re.sub(r"\.(md|markdown|txt|json)$", "", source or "").strip() or "未命名条目"
        entry = normalize_entry({"title": title, "aliases": block["aliases"], "text": body},
                                source=source)
        if entry and entry["id"] not in seen:
            seen.add(entry["id"])
            entries.append(entry)
    return entries


def import_text(text, source="", mode="merge", existing=None):
    """导入文本，返回 (data, stats, error)。"""
    parsed = parse_text(text, source=source)
    if not parsed:
        return (existing or empty()), {"added": 0, "updated": 0, "total": 0}, "没有解析出任何条目"

    data, stats = merge(existing or empty(), parsed, mode=mode)
    stats = dict(stats)
    stats["parsed"] = len(parsed)
    return data, stats, None


def export_text(entries):
    """导出成可再次导入的 markdown 文本。"""
    parts = []
    for entry in entries or []:
        block = f"## {entry.get('title', '')}"
        if entry.get("aliases"):
            block += "\n别名：" + "、".join(entry["aliases"])
        block += "\n\n" + (entry.get("text") or "").strip() + "\n"
        parts.append(block)
    return "\n".join(parts)


def describe(path, data):
    """给管理台用的概要信息。data 为 load() 的返回值。"""
    entries = (data or {}).get("entries") or []
    size = 0
    if path and os.path.exists(path):
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
    return {
        "file": path,
        "size": size,
        "count": len(entries),
        "chars": sum(len(e.get("text") or "") for e in entries),
        "aliases": sum(len(e.get("aliases") or []) for e in entries),
        "updated": (data or {}).get("updated"),
    }
