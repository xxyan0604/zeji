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

    def test_brother_question_with_you_mei_you_is_not_an_answer(self):
        r = self.engine.respond("有没有兄弟", {"year": 2027, "zodiac": "兔"})
        self.assertEqual(r["missing"], "brother")

    def test_bare_bu_duan_short_answers_fill_brother(self):
        """被追问后回答「没有/没/无/木有/有的」必须能识别（回归：曾反复追问）。"""
        for word, expected in (("没有", False), ("没", False), ("无", False),
                               ("木有", False), ("没有哦", False), ("冇", False),
                               ("有的", True), ("有", True)):
            r = self.engine.respond(word, {"year": 2027, "zodiac": "兔"})
            self.assertIs(r["slots"]["brother"], expected, msg=word)
            self.assertIsNone(r["missing"], msg=word)
            self.assertIsNotNone(r["result"], msg=word)

    def test_short_answer_not_parsed_when_slot_already_set(self):
        """兄弟已确认时，别的句子里出现“没有”不能覆盖已确认的值。"""
        r = self.engine.respond("2028年没有别的说法吧",
                                {"year": 2027, "zodiac": "兔", "brother": True})
        self.assertIs(r["slots"]["brother"], True)

    def test_long_sentence_with_mei_you_not_misread(self):
        """兄弟槽位缺失时，长句里出现“没有”不应被当成兄弟回答。"""
        r = self.engine.respond("我们家没有这种讲究呀", {"year": 2027, "zodiac": "兔"})
        self.assertEqual(r["missing"], "brother")

    def test_short_answer_with_punctuation_still_parsed(self):
        r = self.engine.respond("没有，再想想", {"year": 2027, "zodiac": "兔"})
        self.assertIs(r["slots"]["brother"], False)
        self.assertIsNone(r["missing"])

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

    def test_birth_year_is_not_wedding_year(self):
        r = self.engine.respond("我女朋友1999年出生，想2027年办事，家里有个弟弟")
        self.assertEqual(r["slots"].get("year"), 2027)
        self.assertIs(r["slots"].get("brother"), True)
        self.assertNotIn("zodiac", r["slots"])

    def test_birth_year_only_does_not_set_year(self):
        r = self.engine.respond("她1999年出生的，属兔")
        self.assertNotIn("year", r["slots"])
        self.assertEqual(r["slots"]["zodiac"], "兔")

    def test_future_year_before_zodiac_is_wedding_year(self):
        """「2027年属兔」指婚期，不是出生年。"""
        r = self.engine.respond("2027年属兔，没有兄弟")
        self.assertEqual(r["slots"], {"year": 2027, "zodiac": "兔", "brother": False})

    def test_past_birth_year_with_relative_wedding_year(self):
        r = self.engine.respond("我女朋友1999年属兔，想明年结婚")
        self.assertEqual(r["slots"]["year"], 2027)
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


class _FakeLLM:
    """测试替身：不联网，只按预设返回。"""

    enabled = True

    def __init__(self, slots=None, text="", fail=False):
        self.slots = slots or {}
        self.text = text
        self.fail = fail

    def extract_slots(self, message):
        if self.fail:
            raise chat.LLMError("fake failure")
        return {"slots": self.slots, "usage": {"total_tokens": 10}, "latency_ms": 1}

    def rephrase(self, facts, allowed_days, allowed_months):
        if self.fail:
            raise chat.LLMError("fake failure")
        return {"text": self.text, "usage": {"total_tokens": 20}, "latency_ms": 1}


class ChatLLMTest(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 10, 19)

    def test_llm_fills_slot_rule_missed(self):
        engine = chat.ChatEngine(today=self.today, llm=_FakeLLM(slots={"zodiac": "兔"}))
        r = engine.respond("我对象九九年生的", {"year": 2027})
        self.assertEqual(r["slots"]["zodiac"], "兔")
        self.assertEqual(r["missing"], "brother")

    def test_llm_does_not_overwrite_confirmed_slot(self):
        engine = chat.ChatEngine(today=self.today, llm=_FakeLLM(slots={"year": 2028}))
        r = engine.respond("属兔", {"year": 2027})
        self.assertEqual(r["slots"]["year"], 2027)

    def test_rephrase_accepted_when_facts_match(self):
        text = "2027年属兔，一月有3个吉日：初六、十六、廿一；七月有2个吉日：十六、廿四。"
        engine = chat.ChatEngine(today=self.today, llm=_FakeLLM(text=text))
        r = engine.respond("2027年，属兔，无兄弟")
        self.assertIn("3个吉日", r["reply"])
        self.assertEqual(engine.last_meta["rephrase"]["guard"], "ok")

    def test_rephrase_rejected_on_wrong_date(self):
        engine = chat.ChatEngine(
            today=self.today,
            llm=_FakeLLM(text="2027年属兔，一月有5个吉日：初五。"),
        )
        r = engine.respond("2027年，属兔，无兄弟")
        self.assertIn("已按现有规则算好", r["reply"])
        self.assertEqual(engine.last_meta["rephrase"]["guard"], "reject")

    def test_rephrase_rejected_on_wrong_year(self):
        engine = chat.ChatEngine(
            today=self.today,
            llm=_FakeLLM(text="2028年属兔，一月有3个吉日：初六、十六、廿一。"),
        )
        r = engine.respond("2027年，属兔，无兄弟")
        self.assertIn("2027 年", r["reply"])
        self.assertEqual(engine.last_meta["rephrase"]["guard"], "reject")

    def test_llm_failure_falls_back_to_rules(self):
        engine = chat.ChatEngine(today=self.today, llm=_FakeLLM(fail=True))
        r = engine.respond("2027年，属兔，没有兄弟")
        self.assertIn("已按现有规则算好", r["reply"])
        self.assertIn("error", engine.last_meta["rephrase"])

    def test_guard_allows_month_length(self):
        result = chat._build_result(2027, "兔", False)
        text = "2027年属兔，一月三十天、七月三十天，一月有3个吉日，七月有2个吉日。"
        self.assertTrue(chat._guard_rephrase(text, result))

    def test_guard_rejects_wrong_count(self):
        result = chat._build_result(2027, "兔", False)
        self.assertFalse(chat._guard_rephrase("2027年属兔，一月有五个吉日。", result))

    def test_guard_rejects_wrong_zodiac(self):
        result = chat._build_result(2027, "兔", False)
        self.assertFalse(chat._guard_rephrase("2027年属龙，一月有3个吉日。", result))


if __name__ == "__main__":
    unittest.main()
