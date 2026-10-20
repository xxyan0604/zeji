"""知识库模块的回归测试。

运行：
    python -m unittest discover -s tests -v
"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import date

from src import chat, kb


def make_entry(title, text, aliases=(), source="测试"):
    return kb.normalize_entry({"title": title, "aliases": list(aliases), "text": text},
                              source=source)


class KbEntryTest(unittest.TestCase):
    def test_normalize_rejects_empty(self):
        self.assertIsNone(kb.normalize_entry({"title": "", "text": "正文"}))
        self.assertIsNone(kb.normalize_entry({"title": "标题", "text": "  "}))
        self.assertIsNone(kb.normalize_entry("not a dict"))

    def test_normalize_cleans_aliases(self):
        entry = kb.normalize_entry(
            {"title": "杨公日", "aliases": "杨公忌日、杨公十三忌", "text": "正文"})
        self.assertEqual(entry["aliases"], ["杨公忌日", "杨公十三忌"])
        self.assertTrue(entry["id"])

    def test_normalize_alias_accepts_list_and_drops_duplicate_title(self):
        entry = kb.normalize_entry(
            {"title": "周堂图", "aliases": ["周堂", "周堂图"], "text": "正文"})
        self.assertEqual(entry["aliases"], ["周堂"])

    def test_entry_id_is_stable(self):
        self.assertEqual(kb.entry_id("杨公日"), kb.entry_id("杨公日"))
        self.assertNotEqual(kb.entry_id("杨公日"), kb.entry_id("月忌日"))

    def test_seed_from_builtin_terms(self):
        entries = kb.seed(chat._TERMS, source="内置")
        self.assertEqual(len(entries), len(chat._TERMS))
        titles = {e["title"] for e in entries}
        self.assertIn("周堂图", titles)
        self.assertIn("杨公日", titles)


class KbSearchTest(unittest.TestCase):
    def setUp(self):
        self.entries = [
            make_entry("杨公日", "杨公日也叫杨公忌日，是需要回避嫁娶的日子。",
                       ["杨公忌日", "杨公十三忌"]),
            make_entry("周堂图", "周堂图是嫁娶择日的一张值日表。", ["周堂"]),
        ]

    def test_exact_title_hits(self):
        hits = kb.search("杨公日", self.entries)
        self.assertEqual(hits[0]["entry"]["title"], "杨公日")
        self.assertGreaterEqual(hits[0]["score"], 100)

    def test_alias_hits(self):
        hits = kb.search("杨公忌日是什么意思", self.entries)
        self.assertEqual(hits[0]["entry"]["title"], "杨公日")

    def test_longest_match_wins(self):
        hits = kb.search("杨公十三忌", self.entries)
        self.assertEqual(hits[0]["entry"]["title"], "杨公日")

    def test_no_hit_returns_empty(self):
        self.assertEqual(kb.search("今天天气怎么样", self.entries), [])

    def test_fuzzy_hit_needs_two_bigrams(self):
        entry = [make_entry("择日总览", "嫁娶择日要看周堂图、杨公日与月忌日等规则。")]
        self.assertTrue(kb.search("嫁娶择日在看什么", entry))
        self.assertEqual(kb.search("完全无关的一段话呀", entry, min_score=12), [])

    def test_fuzzy_score_never_reaches_strong(self):
        """只有模糊匹配时不能越过 STRONG_SCORE，否则无模型会直接引用原文。"""
        entry = [make_entry("择日总览", "嫁娶择日要看周堂图、杨公日与月忌日等规则。")]
        hits = kb.search("嫁娶择日在看什么", entry)
        self.assertLess(hits[0]["score"], kb.STRONG_SCORE)


class KbStoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "sub", "kb.json")
        self.data = kb.empty()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_save_creates_dir_and_roundtrip(self):
        data, error = kb.upsert(self.data, {"title": "术语A", "text": "正文A"})
        self.assertIsNone(error)
        kb.save(self.path, data)
        self.assertTrue(os.path.exists(self.path))
        loaded = kb.load(self.path)
        self.assertEqual(len(loaded["entries"]), 1)
        self.assertEqual(loaded["entries"][0]["title"], "术语A")

    def test_load_missing_file_is_empty(self):
        self.assertEqual(kb.load(os.path.join(self.dir, "nope.json"))["entries"], [])

    def test_load_broken_file_is_empty(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(kb.load(self.path)["entries"], [])

    def test_upsert_overwrites_same_title(self):
        data, _ = kb.upsert(self.data, {"title": "术语A", "text": "旧"})
        data, _ = kb.upsert(data, {"title": "术语A", "text": "新"})
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][0]["text"], "新")

    def test_upsert_rejects_blank(self):
        data, error = kb.upsert(self.data, {"title": " ", "text": ""})
        self.assertIsNotNone(error)
        self.assertEqual(data["entries"], [])

    def test_update_keeps_id_on_rename(self):
        data, _ = kb.upsert(self.data, {"title": "旧标题", "text": "正文"})
        entry_id = data["entries"][0]["id"]
        data, error = kb.update(data, entry_id, {"title": "新标题", "text": "正文2"})
        self.assertIsNone(error)
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][0]["id"], entry_id)
        self.assertEqual(data["entries"][0]["title"], "新标题")

    def test_update_missing_id_errors(self):
        data, error = kb.update(self.data, "not-exist", {"title": "x", "text": "y"})
        self.assertEqual(error, "条目不存在")

    def test_delete(self):
        data, _ = kb.upsert(self.data, {"title": "A", "text": "a"})
        data, _ = kb.upsert(data, {"title": "B", "text": "b"})
        target = data["entries"][0]["id"]
        data, removed = kb.delete(data, target)
        self.assertTrue(removed)
        self.assertEqual([e["title"] for e in data["entries"]], ["B"])
        data, removed = kb.delete(data, target)
        self.assertFalse(removed)


class KbImportTest(unittest.TestCase):
    def test_parse_heading_and_alias(self):
        text = "## 杨公日\n别名：杨公忌日、杨公十三忌\n这是正文。\n\n## 月忌日\n每月三天。"
        entries = kb.parse_text(text, source="kb.md")
        self.assertEqual([e["title"] for e in entries], ["杨公日", "月忌日"])
        self.assertEqual(entries[0]["aliases"], ["杨公忌日", "杨公十三忌"])
        self.assertEqual(entries[0]["text"], "这是正文。")
        self.assertEqual(entries[1]["text"], "每月三天。")

    def test_parse_without_heading_uses_filename(self):
        entries = kb.parse_text("只有一段正文。", source="迎亲讲究.md")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "迎亲讲究")

    def test_parse_empty(self):
        self.assertEqual(kb.parse_text("   "), [])

    def test_import_merge_keeps_existing(self):
        existing = {"version": 1, "updated": None, "entries": [make_entry("旧术语", "旧正文")]}
        data, stats, error = kb.import_text("## 新术语\n新正文", source="导入.md",
                                            mode="merge", existing=existing)
        self.assertIsNone(error)
        self.assertEqual(stats["added"], 1)
        self.assertEqual({e["title"] for e in data["entries"]}, {"旧术语", "新术语"})

    def test_import_replace_drops_existing(self):
        existing = {"version": 1, "updated": None, "entries": [make_entry("旧术语", "旧正文")]}
        data, stats, error = kb.import_text("## 新术语\n新正文", source="导入.md",
                                            mode="replace", existing=existing)
        self.assertIsNone(error)
        self.assertEqual([e["title"] for e in data["entries"]], ["新术语"])

    def test_import_same_title_updates(self):
        existing = {"version": 1, "updated": None, "entries": [make_entry("术语", "旧")]}
        data, stats, error = kb.import_text("## 术语\n新正文", mode="merge", existing=existing)
        self.assertEqual(stats["updated"], 1)
        self.assertEqual(data["entries"][0]["text"], "新正文")

    def test_import_empty_text_errors(self):
        data, stats, error = kb.import_text("")
        self.assertIsNotNone(error)

    def test_export_roundtrip(self):
        entries = [make_entry("术语A", "正文A", ["别名A"])]
        text = kb.export_text(entries)
        self.assertIn("## 术语A", text)
        self.assertIn("别名：别名A", text)
        parsed = kb.parse_text(text, source="kb.md")
        self.assertEqual(parsed[0]["title"], "术语A")
        self.assertEqual(parsed[0]["aliases"], ["别名A"])
        self.assertEqual(parsed[0]["text"], "正文A")


class ChatKbTest(unittest.TestCase):
    """对话引擎必须优先使用知识库文件，文件为空时回退内置术语。"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "kb.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_fallback_to_builtin_when_file_missing(self):
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        self.assertIn("杨公日", engine.respond("什么是杨公日")["reply"])

    def test_kb_entry_overrides_builtin(self):
        kb.save(self.path, {"version": 1, "updated": None,
                            "entries": [make_entry("杨公日", "自定义释义：由管理员维护。")]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond("什么是杨公日")["reply"]
        self.assertIn("自定义释义", reply)
        self.assertNotIn("杨公十三忌", reply)

    def test_new_kb_entry_is_answerable(self):
        kb.save(self.path, {"version": 1, "updated": None,
                            "entries": [make_entry("迎亲路线", "不走回头路。", ["接亲路线"])]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        self.assertIn("不走回头路", engine.respond("接亲路线有什么讲究吗")["reply"])

    def test_kb_answer_does_not_invent_dates(self):
        """释义类回答不得凭空给出“某月某日”的吉日结论。"""
        kb.save(self.path, {"version": 1, "updated": None,
                            "entries": [make_entry("迎亲路线", "不走回头路。")]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond("迎亲路线有什么讲究")["reply"]
        self.assertNotIn("吉日", reply.split("以上为传统民俗参考")[0])

    def test_unrelated_question_falls_through_to_slot_flow(self):
        """知识库没有相关内容时，回到正常的测算流程而不是硬答。"""
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond("今天晚上吃什么好")["reply"]
        self.assertIn("婚期", reply)

    def test_builtin_terms_answer_even_if_kb_file_is_old(self):
        """知识库文件是旧版本写的（有条目但不含目标术语）时，内置术语仍要兜底。"""
        kb.save(self.path, {"version": 1, "updated": None, "entries": [
            {"id": "old-1", "title": "旧条目A", "text": "随便的内容"},
            {"id": "old-2", "title": "旧条目B", "text": "另一条内容"},
        ]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond(
            "亥不嫁娶是什么意思", {"year": 2027, "zodiac": "蛇", "brother": False})["reply"]
        self.assertIn("亥不嫁娶", reply)
        self.assertIn("地支为亥", reply)

    def test_kb_file_entry_overrides_builtin(self):
        """同名条目以知识库文件为准（管理员可以改内置术语的文案）。"""
        kb.save(self.path, {"version": 1, "updated": None, "entries": [
            make_entry("亥不嫁娶", "自定义覆盖文本。", ["亥日"]),
        ]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond("亥不嫁娶是什么意思")["reply"]
        self.assertIn("自定义覆盖文本", reply)
        self.assertNotIn("本工具把日支为亥", reply)

    def test_builtin_titles_exposed(self):
        titles = chat.builtin_titles()
        self.assertIn("亥不嫁娶", titles)
        self.assertTrue(chat.builtin_entries())

    def test_clean_title_strips_numbering(self):
        for raw, want in [
            ("二、黄黑道日", "黄黑道日"),
            ("11、彭祖百忌日", "彭祖百忌日"),
            ("1. 正月、四月", "正月、四月"),
            ("（三）安床", "安床"),
            ("第三章 周堂图", "周堂图"),
            ("十二建星（黄黑道）", "十二建星（黄黑道）"),   # 无分隔符不剥
            ("60甲子速查表", "60甲子速查表"),               # 数字开头但不带分隔符
            ("杨公日", "杨公日"),
        ]:
            self.assertEqual(kb.clean_title(raw), want, raw)

    def test_import_strips_numbering_from_titles(self):
        data, stats, err = kb.import_text("## 二、黄黑道日\n穿黄鞋解之。")
        self.assertIsNone(err)
        self.assertEqual(data["entries"][0]["title"], "黄黑道日")

    def test_sub_headings_merge_into_parent_entry(self):
        """### 子标题并入上一级条目，避免表格被切成孤立条目。"""
        data, _, err = kb.import_text(
            "## 金符经\n说明文字。\n\n### 1. 正月\n| 甲子 | 乙丑 |\n| --- | --- |\n| 妖星 | 惑星 |\n")
        self.assertIsNone(err)
        self.assertEqual([e["title"] for e in data["entries"]], ["金符经"])
        self.assertIn("甲子", data["entries"][0]["text"])

    def test_auto_aliases_from_title(self):
        entry = kb.normalize_entry(
            {"title": "女命行嫁大利月", "text": "大利月是按女方属相选出的月份。"})
        self.assertIn("大利月", entry["aliases"])
        entry = kb.normalize_entry(
            {"title": "十二建星（黄黑道）", "text": "黄黑道是建除十二神的吉凶划分。"})
        self.assertIn("黄黑道", entry["aliases"])
        self.assertEqual(entry["title"], "十二建星（黄黑道）")

    def test_auto_alias_requires_word_in_body(self):
        """正文里没出现过的切片，不能被当成别名（避免胡乱造词）。"""
        entry = kb.normalize_entry({"title": "起九星歌诀", "text": "这是完全无关的正文。"})
        self.assertEqual(entry["aliases"], [])

    def test_plain_text_strips_markdown(self):
        raw = "## 标题\n**加粗** 与 `代码`\n> 引用行\n\n---\n\n```\n代码块\n```\n正文"
        out = kb.plain_text(raw)
        for marker in ("**", "`", "> ", "---", "```", "##"):
            self.assertNotIn(marker, out)
        self.assertIn("加粗", out)

    def test_extract_tables(self):
        raw = ("说明文字。\n\n| 甲子 | 乙丑 |\n| --- | --- |\n| 妖星 | 惑星 |\n| 丙寅 | 丁卯 |\n")
        rest, tables = kb.extract_tables(raw)
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["headers"], ["甲子", "乙丑"])
        self.assertEqual(tables[0]["rows"], [["妖星", "惑星"], ["丙寅", "丁卯"]])
        self.assertNotIn("|", rest)
        self.assertIn("说明文字", rest)

    def test_extract_tables_caps_rows_and_count(self):
        rows = "\n".join(f"| a{i} | b{i} |" for i in range(60))
        raw = f"| 甲 | 乙 |\n| --- | --- |\n{rows}"
        _, tables = kb.extract_tables(raw)
        self.assertEqual(tables[0]["total"], 60)
        self.assertEqual(len(tables[0]["rows"]), kb.MAX_TABLE_ROWS)
        self.assertTrue(tables[0]["truncated"])

    def test_entry_reply_returns_tables(self):
        kb.save(self.path, {"version": 1, "updated": None, "entries": [
            make_entry("金符经", "说明。\n\n| 甲子 | 乙丑 |\n| --- | --- |\n| 妖星 | 惑星 |"),
        ]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        r = engine.respond("金符经是什么")
        self.assertEqual(len(r["tables"]), 1)
        self.assertNotIn("|", r["reply"])

    def test_numbered_title_still_matches_after_import(self):
        """早期导入的「二、黄黑道日」式标题，提问时不带编号也要能命中。"""
        kb.save(self.path, {"version": 1, "updated": None, "entries": [
            {"id": "old-1", "title": "二、黄黑道日", "text": "命新人穿黄鞋解之。"},
        ]})
        engine = chat.ChatEngine(today=date(2026, 10, 19), kb_path=self.path)
        reply = engine.respond("黄黑道日是什么意思")["reply"]
        self.assertIn("穿黄鞋", reply)
        self.assertNotIn("十二建星", reply)


if __name__ == "__main__":
    unittest.main()
