"""每日宜忌卡片测试：数据聚合 + PNG 渲染 + 接口。

运行：
    python -m unittest discover -s tests -v
"""
import os
import tempfile
import unittest
from datetime import date, timedelta

from src import card
from src import daily as daily_mod


class DailyInfoTest(unittest.TestCase):
    """daily_info 数据聚合正确性。"""

    def test_basic_fields(self):
        info = daily_mod.daily_info(date(2026, 10, 26))
        self.assertEqual(info["date"], "2026-10-26")
        self.assertEqual(info["weekday"], "星期一")
        self.assertEqual(info["ganzhi"]["day"], "癸酉")
        self.assertEqual(info["lunar_text"], "农历丙午年九月十七")
        # 农历九月的大利月属相
        self.assertEqual(info["daliyue_zodiacs"], ["蛇", "猪"])

    def test_bad_day_reasons(self):
        """2026-10-26 命中周堂图 / 金符经 / 黄黑道三条，为不宜日。"""
        info = daily_mod.daily_info(date(2026, 10, 26))
        self.assertEqual(info["verdict"], "bad")
        self.assertFalse(info["is_good"]["无兄弟"])
        self.assertEqual(len(info["reasons"]["无兄弟"]), 3)
        keys = {r["key"] for r in info["rules"]["无兄弟"] if not r["ok"]}
        self.assertEqual(keys, {"zhoutang", "jinfujing", "huangheidao"})

    def test_verdict_matches_core_engine(self):
        """单日判定必须与核心引擎 day.day_detail() 完全一致，防止两套逻辑。"""
        from src import day as day_mod
        d = date(2026, 10, 1)
        while d < date(2026, 11, 1):
            info = daily_mod.daily_info(d)
            lunar = (info["lunar_year"], info["lunar_month"], info["lunar_day"])
            self.assertEqual(
                info["is_good"]["无兄弟"],
                day_mod.day_detail(*lunar, brother=False)["is_good"],
                msg=str(d),
            )
            self.assertEqual(
                info["is_good"]["有兄弟"],
                day_mod.day_detail(*lunar, brother=True)["is_good"],
                msg=str(d),
            )
            d += timedelta(days=1)

    def test_heidao_flag(self):
        """建星带「黑」或「不可」即黑道，其余（黄/可）为黄道。"""
        for val in ("闭（不可）", "破（不可）", "建（黑）", "满（黑）", "平（黑）", "收（黑）"):
            self.assertTrue(daily_mod.is_heidao(val), msg=val)
        for val in ("开（可）", "成（可）", "除（黄）", "定（黄）", "执（黄）", "危（黄）"):
            self.assertFalse(daily_mod.is_heidao(val), msg=val)

    def test_heidao_tip(self):
        """黑道日给破解提醒（穿黄鞋黄袜），黄道日没有。"""
        bad = daily_mod.daily_info(date(2026, 10, 26))      # 黄黑道 闭（不可）
        self.assertIn("黄鞋", bad["heidao_tip"])
        self.assertIn("黄袜", bad["heidao_tip"])
        rule = next(r for r in bad["rules"]["无兄弟"] if r["key"] == "huangheidao")
        self.assertEqual(rule["tip"], bad["heidao_tip"])

        good = daily_mod.daily_info(date(2026, 10, 22))     # 黄黑道 危（黄）
        self.assertEqual(good["verdict"], "good")
        self.assertEqual(good["heidao_tip"], "")

        # 吉日逢黑道（收（黑））同样要给破解提醒
        mixed = daily_mod.daily_info(date(2026, 10, 12))
        self.assertEqual(mixed["verdict"], "good")
        self.assertTrue(mixed["heidao_tip"])

    def test_hours_follow_jishi_table(self):
        rows = [
            ["时辰\\n日期"] + ["玄武"] * 12,
            ["子 午"] + ["天刑"] * 4 + ["金匮"] + ["天刑"] * 7,
        ]
        hours = daily_mod.good_hours(rows, "子")
        self.assertEqual(len(hours), 12)
        self.assertTrue(hours[4]["ok"])            # 第 5 列 = 金匮（午时位）
        self.assertFalse(hours[0]["ok"])

    def test_rich_verdict_consistency(self):
        """七条规则里只要有一条不过，verdict 必须是 bad。"""
        for d in (date(2026, 10, 12), date(2026, 10, 30)):
            info = daily_mod.daily_info(d)
            passed = all(r["ok"] for r in info["rules"]["无兄弟"])
            self.assertEqual(info["verdict"], "good" if passed else "bad", msg=str(d))


class CardRenderTest(unittest.TestCase):
    """卡片渲染（需要中文字体，CI 无字体时跳过）。"""

    @classmethod
    def setUpClass(cls):
        try:
            card._font(24)
        except RuntimeError:
            raise unittest.SkipTest("环境中没有中文字体")

    def test_build_card_size(self):
        for d in (date(2026, 10, 12), date(2026, 10, 26)):   # 吉日 / 不宜日各一张
            img = card.build_card(card.card_info(d))
            self.assertEqual(img.size, (1080, 1440))

    def test_layout_never_overflows(self):
        """全年逐日排版，内容必须留在画布内。"""
        from PIL import Image, ImageDraw
        scratch = ImageDraw.Draw(Image.new("RGB", (card.W, card.H)))
        d = date(2026, 1, 1)
        worst = 0
        while d < date(2027, 1, 1):
            worst = max(worst, card._draw_card(scratch, card.card_info(d)))
            d += timedelta(days=1)
        self.assertLessEqual(worst, card.H - 40)

    def test_render_card_writes_file(self):
        info = card.card_info(date(2026, 10, 26))
        with tempfile.TemporaryDirectory() as tmp:
            path = card.render_card(date(2026, 10, 26), out_path=os.path.join(tmp, "c.png"),
                                    info=info)
            self.assertTrue(os.path.getsize(path) > 10000)
            self.assertTrue(os.path.exists(os.path.join(tmp, "c.png")))


class DailyApiTest(unittest.TestCase):
    """每日卡片接口。"""

    def setUp(self):
        self.client = __import__("app").app.test_client()

    def test_api_daily(self):
        r = self.client.get("/api/daily?date=2026-10-26")
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data["date"], "2026-10-26")
        self.assertIn("verdict", data)
        self.assertIn("rules", data)

    def test_api_daily_rejects_bad_date(self):
        r = self.client.get("/api/daily?date=not-a-date")
        self.assertEqual(r.status_code, 400)

    def test_api_daily_card_png(self):
        r = self.client.get("/api/daily/card?date=2026-10-26")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "image/png")
        self.assertGreater(len(r.data), 10000)
        r.close()

    def test_daily_page_public(self):
        r = self.client.get("/daily")
        self.assertEqual(r.status_code, 200)
        r.close()


if __name__ == "__main__":
    unittest.main()
