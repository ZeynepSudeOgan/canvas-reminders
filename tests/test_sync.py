import contextlib
import io
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import canvas_sync  # noqa: E402

TODAY = date(2026, 12, 10)  # Thursday
COURSES = {"course_7": "NET401 Network Security"}


def ann(id_, title, message="", posted="2026-12-10T08:00:00Z"):
    return {"id": id_, "title": title, "message": message, "posted_at": posted,
            "context_code": "course_7", "html_url": f"https://canvas.example.edu/courses/7/discussion_topics/{id_}"}


class EntryTests(unittest.TestCase):
    def test_planner_item(self):
        item = {"plannable_type": "assignment", "context_name": "NET401",
                "plannable": {"id": 5, "title": "HW3", "due_at": "2026-12-18T20:59:00Z"},
                "html_url": "/courses/7/assignments/5", "submissions": {"submitted": False}}
        e = canvas_sync.planner_item_to_entry(item, "https://canvas.example.edu")
        self.assertEqual(e["key"], "canvas:assignment:5")
        self.assertEqual(e["title"], "[NET401] HW3")
        self.assertEqual(e["notes"], "https://canvas.example.edu/courses/7/assignments/5")

    def test_submitted_item_skipped(self):
        item = {"plannable_type": "assignment", "plannable": {"id": 5, "title": "x", "due_at": "2026-12-18T10:00:00Z"},
                "submissions": {"submitted": True}}
        self.assertIsNone(canvas_sync.planner_item_to_entry(item, "https://x"))

    def test_announcement_with_date(self):
        e, reason = canvas_sync.announcement_to_entry(ann(1, "Quiz on Friday"), COURSES, TODAY)
        self.assertIsNone(reason)
        self.assertEqual(e["title"], "[NET401 Network Security] Quiz: Quiz on Friday")
        self.assertEqual(e["start"].date(), date(2026, 12, 11))
        self.assertTrue(e["all_day"])

    def test_announcement_with_time_is_not_all_day(self):
        e, _ = canvas_sync.announcement_to_entry(ann(2, "Exam", "Exam on Friday at 14:00."), COURSES, TODAY)
        self.assertFalse(e["all_day"])
        self.assertEqual(e["start"], datetime(2026, 12, 11, 14, 0))

    def test_undated_announcement_becomes_reminder_only(self):
        e, _ = canvas_sync.announcement_to_entry(ann(3, "Reminder", "Don't forget the deadline."), COURSES, TODAY)
        self.assertIsNone(e["start"])

    def test_skips(self):
        e, reason = canvas_sync.announcement_to_entry(ann(4, "Friday quiz cancelled"), COURSES, TODAY)
        self.assertIsNone(e)
        self.assertIn("cancelled", reason)
        e, reason = canvas_sync.announcement_to_entry(ann(5, "Quiz on December 1"), COURSES, TODAY)
        self.assertIsNone(e)
        self.assertIn("passed", reason)
        self.assertEqual(canvas_sync.announcement_to_entry(ann(6, "Welcome"), COURSES, TODAY), (None, None))


class EndToEndDryRun(unittest.TestCase):
    def test_dry_run(self):
        planner = [{"plannable_type": "assignment", "context_name": "NET401",
                    "plannable": {"id": 5, "title": "HW3", "due_at": "2026-12-18T20:59:00Z"}, "html_url": "/a/5"}]
        courses = [{"id": 7, "name": "NET401 Network Security"}]
        announcements = [ann(1, "Quiz on Friday"), ann(2, "Welcome"), ann(3, "Midterm cancelled")]

        def fake_paginate(url, token):
            if "/planner/items" in url:
                return iter(planner)
            if "/announcements" in url:
                self.assertIn("context_codes%5B%5D=course_7", url)
                return iter(announcements)
            return iter(courses)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CANVAS_URL": "canvas.example.edu", "CANVAS_TOKEN": "t"}), \
                mock.patch.object(canvas_sync, "DB_PATH", Path(tmp) / "seen.db"), \
                mock.patch.object(canvas_sync, "paginate", fake_paginate), \
                mock.patch.object(canvas_sync, "_today", lambda: TODAY):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                canvas_sync.main(["--dry-run"])
        text = out.getvalue()
        self.assertIn("2 upcoming items found, 2 new.", text)
        self.assertIn("[assignment] [NET401] HW3", text)
        self.assertIn("[announcement] [NET401 Network Security] Quiz: Quiz on Friday", text)
        self.assertIn("[skipped]", text)


if __name__ == "__main__":
    unittest.main()
