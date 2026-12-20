import unittest
from bot.main import reply_for, make_task, append_task

class T(unittest.TestCase):
    def test_start_formal(self):
        self.assertIn("سراب وسند", reply_for("/start"))
    def test_task_reply_has_id(self):
        self.assertIn("tg-7", reply_for("راجع الفرص", "tg-7"))
    def test_append_no_dup(self):
        q = {"tasks": []}; t = make_task("مهمة", 7, "2026-12-20")
        self.assertTrue(append_task(q, t)); self.assertFalse(append_task(q, t))
        self.assertEqual(q["tasks"][0]["status"], "pending")

if __name__ == "__main__":
    unittest.main()
