"""接口权限回归测试：PDF 下载必须登录。

运行：
    python -m unittest discover -s tests -v
"""
import unittest

import app as webapp

QUERY = "year=2027&zodiac=%E5%85%94&brother=0"


class PdfAuthTest(unittest.TestCase):
    def setUp(self):
        # 测试不联网：强制关掉 LLM 增强层（只影响本进程内这个模块变量）
        self._llm = webapp.LLM
        webapp.LLM = None
        self.client = webapp.app.test_client()

    def tearDown(self):
        webapp.LLM = self._llm

    def login(self):
        r = self.client.post("/api/login", json={"password": webapp.ACCESS_PASSWORD})
        self.assertEqual(r.status_code, 200)

    def test_person_pdf_requires_login(self):
        r = self.client.get("/api/person/pdf?" + QUERY)
        self.assertEqual(r.status_code, 401)
        self.assertIn("未登录", r.get_json()["error"])

    def test_person_pdf_works_after_login(self):
        self.login()
        r = self.client.get("/api/person/pdf?" + QUERY)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/pdf")
        r.close()

    def test_year_pdf_still_requires_login(self):
        self.assertEqual(self.client.get("/api/year/2027/pdf").status_code, 401)

    def test_person_json_still_public(self):
        r = self.client.get("/api/person?" + QUERY)
        self.assertEqual(r.status_code, 200)

    def test_public_json_has_no_pdf_link(self):
        """公开接口不下发 PDF 下载链接，避免绕过登录直接下载。"""
        self.assertNotIn("pdf_enabled", self.client.get("/api/person?" + QUERY).get_json())

    def test_chat_result_has_no_pdf_link(self):
        r = self.client.post("/api/chat",
                             json={"message": "2027年属兔，没有兄弟", "slots": {}})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("pdf", r.get_json()["result"])


if __name__ == "__main__":
    unittest.main()
