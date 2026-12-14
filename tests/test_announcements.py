import sys
import unittest
from datetime import date, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from announcements import find_event  # noqa: E402

THU = date(2026, 12, 10)  # a Thursday
FRI = date(2026, 12, 11)  # a Friday


class FindEventTests(unittest.TestCase):
    def ev(self, title, msg="", posted=THU, **kw):
        return find_event(title, msg, posted, **kw)

    def test_plain_weekday_in_title(self):
        e = self.ev("Quiz on Friday")
        self.assertEqual((e.kind, e.day, e.at), ("Quiz", date(2026, 12, 11), None))

    def test_this_friday_with_time(self):
        e = self.ev("Announcement", "<p>There will be a quiz <b>this Friday</b> at 10:30.</p>")
        self.assertEqual((e.day, e.at), (date(2026, 12, 11), time(10, 30)))

    def test_next_weekday_means_following_week(self):
        self.assertEqual(self.ev("Midterm exam next Monday, 14:00").day, date(2026, 12, 14))
        self.assertEqual(self.ev("Quiz next Friday").day, date(2026, 12, 18))

    def test_same_weekday_means_next_week(self):
        self.assertEqual(self.ev("Quiz on Friday", posted=FRI).day, date(2026, 12, 18))
        self.assertEqual(self.ev("Quiz this Friday", posted=FRI).day, FRI)

    def test_month_name_and_pm(self):
        e = self.ev("Final exam is on December 28 at 2 pm")
        self.assertEqual((e.kind, e.day, e.at), ("Final exam", date(2026, 12, 28), time(14, 0)))

    def test_day_first_and_ordinal(self):
        self.assertEqual(self.ev("Project due 20 December").day, date(2026, 12, 20))
        self.assertEqual(self.ev("Presentations on the 18th of December").day, date(2026, 12, 18))

    def test_numeric_dates(self):
        self.assertEqual(self.ev("Presentations on 18/12").day, date(2026, 12, 18))
        self.assertEqual(self.ev("Exam 18.12.2026 at 09:00").day, date(2026, 12, 18))
        self.assertEqual(self.ev("Presentations on 12/18", day_first=False).day, date(2026, 12, 18))

    def test_tomorrow_and_today(self):
        self.assertEqual(self.ev("Quiz tomorrow").day, FRI)
        self.assertEqual(self.ev("Quiz today").day, THU)

    def test_time_in_following_sentence(self):
        e = self.ev("Quiz", "There is a quiz. It is on Friday at 3pm.")
        self.assertEqual((e.day, e.at), (FRI, time(15, 0)))

    def test_message_html(self):
        e = self.ev("Heads up", "<p>Quiz&nbsp;on <b>Friday</b></p><p>Bring a pen.</p>")
        self.assertEqual(e.day, FRI)

    def test_year_rollover_and_past(self):
        self.assertEqual(self.ev("Quiz on January 5", posted=date(2026, 12, 20)).day, date(2027, 1, 5))
        self.assertEqual(self.ev("Quiz on December 10", posted=date(2026, 12, 14)).day, date(2026, 12, 10))

    def test_no_date_found(self):
        e = self.ev("Reminder", "Don't forget the deadline.")
        self.assertEqual((e.kind, e.day), ("Deadline", None))

    def test_no_event(self):
        self.assertIsNone(self.ev("Welcome to the course", "Please read the syllabus."))
        self.assertIsNone(self.ev("Room change", "Due to a technical problem the lecture is moved."))

    def test_cancelled(self):
        self.assertTrue(self.ev("Friday quiz cancelled").cancelled)
        self.assertTrue(self.ev("Announcement", "There will be no quiz on Friday.").cancelled)
        self.assertFalse(self.ev("Quiz on Friday").cancelled)

    def test_decimal_is_not_a_date(self):
        e = self.ev("Quiz on Friday", "It is worth 3.5 points.")
        self.assertEqual(e.day, FRI)

    def test_invalid_dates_ignored(self):
        self.assertIsNone(self.ev("Quiz on February 30").day)
        self.assertIsNone(self.ev("Exam at 25:00 on 31/02").at)


if __name__ == "__main__":
    unittest.main()
