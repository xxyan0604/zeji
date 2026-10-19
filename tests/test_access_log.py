"""访问日志的轮转与读取测试。"""
import logging
import os
import tempfile
import unittest

from src import access_log


class AccessLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "access.log")
        self.logger = access_log.create_logger(self.path, max_bytes=600, backup_count=2)

    def tearDown(self):
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)
        self.tmp.cleanup()

    def _write(self, count):
        for i in range(count):
            access_log.write(self.logger, {
                "ts": f"2026-10-19T18:00:{i % 60:02d}+08:00",
                "ip": "127.0.0.1",
                "method": "GET",
                "path": "/api/chat" if i % 2 == 0 else "/admin",
                "status": 200 if i % 3 else 500,
                "ms": i,
                "event": "chat",
                "msg": "属兔" if i % 2 == 0 else "登录",
            })

    def test_rotation_creates_backup_files(self):
        self._write(80)
        self.assertTrue(os.path.exists(self.path))
        self.assertTrue(os.path.exists(self.path + ".1"))
        self.assertLessEqual(os.path.getsize(self.path), 700)

    def test_read_returns_newest_first_and_respects_limit(self):
        self._write(30)
        entries = access_log.read_entries(self.path, backup_count=2, limit=10)
        self.assertEqual(len(entries), 10)
        timestamps = [entry["ts"] for entry in entries]
        self.assertEqual(timestamps, sorted(timestamps, reverse=True))

    def test_keyword_filter(self):
        self._write(20)
        entries = access_log.read_entries(self.path, backup_count=2, limit=50, keyword="属兔")
        self.assertTrue(entries)
        self.assertTrue(all("属兔" in entry.get("msg", "") for entry in entries))

    def test_status_filter(self):
        self._write(20)
        entries = access_log.read_entries(self.path, backup_count=2, limit=50, status="5xx")
        self.assertTrue(entries)
        self.assertTrue(all(str(entry["status"]).startswith("5") for entry in entries))

    def test_path_filter(self):
        self._write(20)
        entries = access_log.read_entries(self.path, backup_count=2, limit=50, path_prefix="/admin")
        self.assertTrue(entries)
        self.assertTrue(all(entry["path"].startswith("/admin") for entry in entries))

    def test_describe_lists_files(self):
        self._write(80)
        info = access_log.describe(self.path, backup_count=2)
        self.assertGreaterEqual(len(info["files"]), 2)
        self.assertGreater(info["total_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
