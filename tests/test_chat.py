"""对话择吉引擎的回归测试。

运行：
    python -m unittest discover -s tests -v
"""
import unittest
from datetime import date

from src import chat, day, zodiac


class ChatSlotTest(unittest.TestCase):
    def setUp(self):
        self.engine = chat.ChatEngine(today=date(2026, 10, 19))

    def test_extract_all_slots_in_one_sentence(self):
        r = self.engine.respond("2027年结婚，女朋友属兔，没有兄弟")
        self.assertEqual(r["slots"], {"year": 2027, "zodiac": "兔", "brother": False})
        self.assertIsNone(r["missing"])
        self.assertIsNotNone(r["result"])

    def test_missing_brother_is_asked(self):
        r = self.engine.respond("2027年，女朋友属兔")
        self.assertEqual(r["missing"], "brother")
        self.assertIsNone(r["result"])
        self.assertIn("兄弟", r["reply"])

    def test_relative_year(self):
        r = self.engine.respond("明年结婚，属龙，有兄弟")
        self.assertEqual(r["slots"]["year"], 2027)

    def test_age_only_gives_candidates(self):
        r = self.engine.respond("女朋友26岁，明年结婚")
        self.assertNotIn("zodiac", r["slots"])
        self.assertEqual(r["quick_replies"], ["龙", "兔"])

    def test_brother_negative_before_positive(self):
        r = self.engine.respond("女方没有兄弟，2027年，属兔")
        self.assertIs(r["slots"]["brother"], False)

    def test_brother_positive(self):
        r = self.engine.respond("女方有哥哥，2027年，属兔")
        self.assertIs(r["slots"]["brother"], True)

    def test_brother_question_is_not_an_answer(self):
        r = self.engine.respond("有兄弟吗？", {"year": 2027, "zodiac": "兔"})
        self.assertEqual(r["missing"], "brother")

    def test_invalid_year_is_ignored(self):
        r = self.engine.respond("1200年结婚", {})
        self.assertNotIn("year", r["slots"])

    def test_reset(self):
        r = self.engine.respond("重新开始", {"year": 2027, "zodiac": "兔", "brother": False})
        self.assertTrue(r["reset"])
        self.assertEqual(r["slots"], {})

    def test_traditional_zodiac_alias(self):
        r = self.engine.respond("兔子，明年，有哥哥")
        self.assertEqual(r["slots"]["zodiac"], "兔")


class ChatResultTest(unittest.TestCase):
    """结果必须一字不差地来自 day.month_days()。"""

    def setUp(self):
        self.engine = chat.ChatEngine(today=date(2026, 10, 19))

    def test_result_matches_core_calculation(self):
        for brother in (False, True):
            r = self.engine.respond("2027年，属兔", {"brother": brother})
            self.assertIsNotNone(r["result"])

            expected_months = zodiac.daliyue_months("兔")
            self.assertEqual([m["month"] for m in r["result"]["months"]], expected_months)

            for month in r["result"]["months"]:
                auspicious, _ = day.month_days(2027, month["month"], brother)
                expected = [dict(zip(day.HEADERS, row)) for row in auspicious]
                self.assertEqual(month["auspicious"], expected)

    def test_result_meta_matches_zodiac_module(self):
        r = self.engine.respond("2027年，属兔", {"brother": False})
        result = r["result"]
        self.assertEqual(result["clash"], zodiac.zodiac_clash("兔"))
        self.assertEqual(result["car"], zodiac.car_direction("兔"))
        room, sit = zodiac.bed_direction("兔")
        self.assertEqual((result["room"], result["sit"]), (room, sit))
        self.assertEqual(result["line"], zodiac.zodiac_line(2027, "兔"))

    def test_explain_good_day_uses_real_row(self):
        r = self.engine.respond("初六为什么是吉日",
                                {"year": 2027, "zodiac": "兔", "brother": False})
        detail = day.day_detail(2027, 1, 6, False)
        self.assertTrue(detail["is_good"])
        self.assertIn(detail["row"][1], r["reply"])

    def test_explain_bad_day_lists_reasons(self):
        r = self.engine.respond("初一为什么是吉日",
                                {"year": 2027, "zodiac": "兔", "brother": False})
        detail = day.day_detail(2027, 1, 1, False)
        self.assertFalse(detail["is_good"])
        for reason in detail["reasons"]:
            self.assertIn(chat._reason_key(reason), r["reply"])

    def test_term_explanation_does_not_invent_dates(self):
        r = self.engine.respond("什么是杨公日",
                                {"year": 2027, "zodiac": "兔", "brother": False})
        self.assertIn("杨公日", r["reply"])
        self.assertIsNone(r["result"])


if __name__ == "__main__":
    unittest.main()
