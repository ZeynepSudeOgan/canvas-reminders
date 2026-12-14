"""Detect quizzes / exams / deadlines in Canvas announcements and resolve their dates.

English only. Pure functions (no network, no OS calls), so everything is unit-testable.
Relative dates ("Friday", "tomorrow") are resolved against the day the announcement was posted.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Optional

# (label, pattern). The first pattern that matches a sentence decides its label.
EVENT_PATTERNS = [
    (label, re.compile(pattern, re.I))
    for label, pattern in [
        ("Quiz", r"\bquiz(?:zes)?\b"),
        ("Midterm", r"\bmid-?terms?\b"),
        ("Final exam", r"\bfinal\s+exams?\b|\bfinals\b"),
        ("Exam", r"\bexam(?:s|ination)?\b"),
        ("Test", r"\btests?\b"),
        ("Presentation", r"\bpresentations?\b"),
        ("Demo", r"\b(?:demo|defen[cs]e|viva)\b"),
        ("Deadline", r"\bdeadlines?\b|\bdue\b(?!\s+to\b)|\bsubmi(?:t|ssions?)\b"),
    ]
]

CANCEL_RE = re.compile(
    r"\b(?:cancel(?:l?ed)?|postponed|called off|no\s+(?:quiz|exam|class|lecture))\b", re.I
)

MONTH_NUM = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
WEEKDAY_NUM = {d: i for i, d in enumerate("mon tue wed thu fri sat sun".split())}

_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# "December 18", "Dec. 18th, 2026"
MD_RE = re.compile(r"\b" + _MONTH + r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", re.I)
# "18 December", "18th of December 2026"
DM_RE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r"\b\.?(?:,?\s+(\d{4}))?", re.I)
# "18/12", "18/12/2026"  (two-part dotted numbers like 3.5 are NOT dates: too many false hits)
NUM_SLASH_RE = re.compile(r"(?<![\d/.])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])")
# "18.12.2026"
NUM_DOT_RE = re.compile(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?![\d.])")
REL_RE = re.compile(r"\b(day after tomorrow|tomorrow|today|tonight)\b", re.I)
WEEKDAY_RE = re.compile(
    r"\b(?:(this|next|coming|upcoming)\s+)?"
    r"(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thu(?:rs?)?|fri)\b",
    re.I,
)

_AMPM = r"(a\.?m\.?|p\.?m\.?)(?![a-z])"
TIME_COLON_RE = re.compile(r"(?<![\d:.])(\d{1,2}):(\d{2})(?![\d:])(?:\s*" + _AMPM + ")?", re.I)
TIME_AMPM_RE = re.compile(r"(?<![\d:.])(\d{1,2})(?:[.:](\d{2}))?\s*" + _AMPM, re.I)
TIME_AT_DOT_RE = re.compile(r"\bat\s+(\d{1,2})\.(\d{2})\b", re.I)

# Split at newlines and at ". " only when a capital letter follows ("Dec. 18" stays together).
SENTENCE_SPLIT_RE = re.compile(r"\n+|(?<=[.!?])\s+(?=[A-Z])")


@dataclass(frozen=True)
class Event:
    kind: str                  # "Quiz", "Exam", "Deadline", ...
    day: Optional[date]        # None if the text names no date we can resolve
    at: Optional[time]         # None if no time of day was found
    snippet: str               # the sentence the event was found in
    cancelled: bool            # text says cancelled/postponed: do not auto-add


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style)\b.*?>.*?</\1>", " ", raw or "")
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw).replace(" ", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _event_kind(sentence: str) -> Optional[str]:
    for label, pattern in EVENT_PATTERNS:
        if pattern.search(sentence):
            return label
    return None


def _month_day(month: int, day: int, year: Optional[str], ref: date) -> Optional[date]:
    try:
        if year:
            y = int(year)
            return date(y + 2000 if y < 100 else y, month, day)
        d = date(ref.year, month, day)
        if d < ref - timedelta(days=60):  # e.g. posted in December, "January 5" -> next year
            d = date(ref.year + 1, month, day)
        return d
    except ValueError:
        return None


def _weekday_date(weekday: int, modifier: str, ref: date) -> date:
    if modifier == "next":  # that weekday in the following Monday-Sunday week
        return ref - timedelta(days=ref.weekday()) + timedelta(days=7 + weekday)
    delta = (weekday - ref.weekday()) % 7
    if modifier == "this":  # "this Friday" said on a Friday means today
        return ref + timedelta(days=delta)
    return ref + timedelta(days=delta or 7)  # plain "Friday": the next one, never today


def parse_date(sentence: str, ref: date, day_first: bool = True) -> Optional[date]:
    """First date mentioned in `sentence`. Explicit dates beat 'tomorrow', which beats weekdays."""
    for m in MD_RE.finditer(sentence):
        d = _month_day(MONTH_NUM[m.group(1).lower()[:3]], int(m.group(2)), m.group(3), ref)
        if d:
            return d
    for m in DM_RE.finditer(sentence):
        d = _month_day(MONTH_NUM[m.group(2).lower()[:3]], int(m.group(1)), m.group(3), ref)
        if d:
            return d
    for regex in (NUM_SLASH_RE, NUM_DOT_RE):
        for m in regex.finditer(sentence):
            a, b = int(m.group(1)), int(m.group(2))
            day, month = (a, b) if day_first else (b, a)
            d = _month_day(month, day, m.group(3), ref) if 1 <= month <= 12 else None
            if d:
                return d
    m = REL_RE.search(sentence)
    if m:
        word = m.group(1).lower()
        return ref + timedelta(days={"day after tomorrow": 2, "tomorrow": 1}.get(word, 0))
    m = WEEKDAY_RE.search(sentence)
    if m:
        return _weekday_date(WEEKDAY_NUM[m.group(2).lower()[:3]], (m.group(1) or "").lower(), ref)
    return None


def _make_time(hour: int, minute: int, ampm: Optional[str]) -> Optional[time]:
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.lower().startswith("p") else 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def parse_time(sentence: str) -> Optional[time]:
    m = TIME_COLON_RE.search(sentence)
    if m:
        return _make_time(int(m.group(1)), int(m.group(2)), m.group(3))
    m = TIME_AMPM_RE.search(sentence)
    if m:
        return _make_time(int(m.group(1)), int(m.group(2) or 0), m.group(3))
    m = TIME_AT_DOT_RE.search(sentence)
    if m:
        return _make_time(int(m.group(1)), int(m.group(2)), None)
    return None


def find_event(title: str, message_html: str, posted: date, day_first: bool = True) -> Optional[Event]:
    """Return the first quiz/exam/deadline event in an announcement, or None."""
    text = html_to_text(message_html)
    sentences = [s.strip() for s in [title or ""] + SENTENCE_SPLIT_RE.split(text) if s and s.strip()]
    cancelled = bool(CANCEL_RE.search(" ".join(sentences)))

    undated: Optional[Event] = None
    for i, sentence in enumerate(sentences):
        kind = _event_kind(sentence)
        if not kind:
            continue
        following = sentences[i + 1] if i + 1 < len(sentences) else ""
        for source in (sentence, following):  # "There is a quiz. It is on Friday at 10:00."
            day = parse_date(source, posted, day_first)
            if day:
                at = parse_time(source) or (parse_time(following) if source is sentence else None)
                return Event(kind, day, at, sentence[:200], cancelled)
        if undated is None:
            undated = Event(kind, None, None, sentence[:200], cancelled)
    return undated
