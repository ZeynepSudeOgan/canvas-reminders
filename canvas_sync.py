#!/usr/bin/env python3
"""Sync Canvas assignments and announcements to macOS Reminders and Calendar.

    export CANVAS_URL=https://canvas.university.edu
    export CANVAS_TOKEN=...             # or store it in the Keychain, see README
    python3 canvas_sync.py --dry-run    # print what would be added
    python3 canvas_sync.py              # add to Reminders + Calendar
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from announcements import find_event

KEYCHAIN_SERVICE = "canvas_sync"
DB_PATH = Path(os.environ.get("CANVAS_SYNC_DB") or Path.home() / ".canvas_sync.db")
REMINDERS_LIST = os.environ.get("CANVAS_REMINDERS_LIST", "Canvas")
CALENDAR_NAME = os.environ.get("CANVAS_CALENDAR", "Canvas")
PLANNER_TYPES = {"assignment", "quiz", "discussion_topic"}
ALL_DAY_HOUR = 9  # reminders for all-day items fire at 09:00

try:  # optional: fixes "certificate verify failed" on python.org builds of Python
    import certifi

    SSL_CONTEXT: Optional[ssl.SSLContext] = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = None

# argv: title, notes, hasDate, allDay, year, month, day, hour, minute, listName, calendarName
# Everything user-controlled is passed as arguments, never spliced into the script text.
APPLESCRIPT = """
on run argv
  set theTitle to item 1 of argv
  set theNotes to item 2 of argv
  set hasDate to ((item 3 of argv) is "1")
  set isAllDay to ((item 4 of argv) is "1")
  set listName to item 10 of argv
  set calName to item 11 of argv
  set d to current date
  if hasDate then
    set day of d to 1
    set year of d to ((item 5 of argv) as integer)
    set month of d to ((item 6 of argv) as integer)
    set day of d to ((item 7 of argv) as integer)
    set time of d to (((item 8 of argv) as integer) * hours + ((item 9 of argv) as integer) * minutes)
  end if

  tell application "Reminders"
    if (count of (every list whose name is listName)) is 0 then
      make new list with properties {name:listName}
    end if
    tell (first list whose name is listName)
      if hasDate then
        make new reminder with properties {name:theTitle, body:theNotes, due date:d, remind me date:d}
      else
        make new reminder with properties {name:theTitle, body:theNotes}
      end if
    end tell
  end tell

  if hasDate then
    tell application "Calendar"
      if (count of (every calendar whose name is calName)) is 0 then
        make new calendar with properties {name:calName}
      end if
      tell (first calendar whose name is calName)
        if isAllDay then
          set startD to d
          set time of startD to 0
          make new event with properties {summary:theTitle, description:theNotes, start date:startD, end date:(startD + 1 * days), allday event:true}
        else
          make new event with properties {summary:theTitle, description:theNotes, start date:d, end date:(d + 30 * minutes)}
        end if
      end tell
    end tell
  end if
end run
"""

Entry = Dict[str, Any]  # key, source, title, start (datetime|None), all_day, notes


# ---------- configuration ----------

def get_base_url() -> str:
    url = os.environ.get("CANVAS_URL", "").strip().rstrip("/")
    if not url:
        sys.exit("CANVAS_URL is not set. Example: export CANVAS_URL=https://canvas.university.edu")
    if url.startswith("http://"):
        sys.exit("CANVAS_URL must use https:// (your token would be sent unencrypted).")
    return url if url.startswith("https://") else "https://" + url


def get_token() -> str:
    token = os.environ.get("CANVAS_TOKEN", "").strip()
    if token:
        return token
    if sys.platform == "darwin":
        r = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
            capture_output=True, text=True,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    sys.exit(
        "No Canvas token found. Set CANVAS_TOKEN, or store it in the Keychain:\n"
        f"  security add-generic-password -a \"$USER\" -s {KEYCHAIN_SERVICE} -w"
    )


# ---------- Canvas API ----------

def _next_link(header: str) -> Optional[str]:
    for part in header.split(","):
        if 'rel="next"' in part and "<" in part:
            return part[part.index("<") + 1 : part.index(">")]
    return None


def paginate(url: str, token: str) -> Iterator[Any]:
    """Yield every item of a paginated Canvas list endpoint."""
    base = get_base_url()
    while url:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=30, context=SSL_CONTEXT) as resp:
                data = json.load(resp)
                link = resp.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                sys.exit("Canvas rejected the token (401). Create a new one: Account > Settings > New Access Token.")
            raise
        yield from data
        url = _next_link(link)
        if url and not url.startswith(base + "/"):  # never send the token to another host
            break


def fetch_planner_items(base: str, token: str, today: date) -> List[Any]:
    url = f"{base}/api/v1/planner/items?start_date={today.isoformat()}&per_page=100"
    return list(paginate(url, token))


def fetch_courses(base: str, token: str) -> Dict[str, str]:
    url = f"{base}/api/v1/courses?enrollment_state=active&per_page=100"
    return {f"course_{c['id']}": c.get("name") or c.get("course_code") or str(c["id"])
            for c in paginate(url, token) if "id" in c}


def fetch_announcements(base: str, token: str, course_codes: List[str], today: date, days: int) -> List[Any]:
    out: List[Any] = []
    for i in range(0, len(course_codes), 10):  # Canvas limits context_codes per request
        params = [("context_codes[]", c) for c in course_codes[i : i + 10]]
        params += [
            ("start_date", (today - timedelta(days=days)).isoformat()),
            ("end_date", (today + timedelta(days=1)).isoformat()),
            ("active_only", "true"),
            ("per_page", "100"),
        ]
        out += list(paginate(f"{base}/api/v1/announcements?{urllib.parse.urlencode(params)}", token))
    return out


# ---------- turning Canvas data into entries ----------

def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()


def planner_item_to_entry(item: Any, base: str) -> Optional[Entry]:
    ptype = item.get("plannable_type")
    if ptype not in PLANNER_TYPES:
        return None
    p = item.get("plannable") or {}
    due = p.get("due_at") or p.get("todo_date")
    if not due:
        return None
    subs = item.get("submissions")
    if isinstance(subs, dict) and subs.get("submitted"):
        return None  # already handed in
    course = item.get("context_name") or ""
    title = p.get("title", "(untitled)")
    return {
        "key": f"canvas:{ptype}:{p['id']}",
        "source": "assignment",
        "title": f"[{course}] {title}" if course else title,
        "start": _parse_iso(due).replace(tzinfo=None),
        "all_day": False,
        "notes": base + (item.get("html_url") or ""),
    }


def announcement_to_entry(
    a: Any, courses: Dict[str, str], today: date, day_first: bool = True
) -> Tuple[Optional[Entry], Optional[str]]:
    """Returns (entry, None) to add, or (None, reason) when an announcement is skipped."""
    posted = _parse_iso(a["posted_at"]).date() if a.get("posted_at") else today
    ev = find_event(a.get("title") or "", a.get("message") or "", posted, day_first)
    if ev is None:
        return None, None  # not about a quiz/exam/deadline: ignore silently
    course = courses.get(a.get("context_code", ""), "")
    label = f"[{course}] " if course else ""
    title = f"{label}{ev.kind}: {a.get('title') or '(announcement)'}"
    if ev.cancelled:
        return None, f"{title} (cancelled/postponed, check manually)"
    start = None
    if ev.day:
        if ev.day < today:
            return None, f"{title} (date {ev.day} already passed)"
        start = datetime.combine(ev.day, ev.at or time(ALL_DAY_HOUR, 0))
    return {
        "key": f"canvas:announcement:{a['id']}",
        "source": "announcement",
        "title": title,
        "start": start,
        "all_day": bool(ev.day and ev.at is None),
        "notes": f"{ev.snippet}\n{a.get('html_url') or ''}".strip(),
    }, None


# ---------- macOS ----------

def add_to_macos(e: Entry) -> None:
    s: Optional[datetime] = e["start"]
    date_args = [str(s.year), str(s.month), str(s.day), str(s.hour), str(s.minute)] if s else ["0"] * 5
    subprocess.run(
        ["osascript", "-e", APPLESCRIPT, e["title"], e["notes"], "1" if s else "0",
         "1" if e["all_day"] else "0", *date_args, REMINDERS_LIST, CALENDAR_NAME],
        check=True, capture_output=True, text=True,
    )


def describe(e: Entry) -> str:
    s = e["start"]
    if s is None:
        when = "no date found -> reminder without due date"
    elif e["all_day"]:
        when = f"{s:%a %d %b %Y} (all day)"
    else:
        when = f"{s:%a %d %b %Y %H:%M}"
    return f"  [{e['source']}] {e['title']}  ->  {when}"


# ---------- main ----------

def _today() -> date:
    return date.today()


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="only print, add nothing")
    ap.add_argument("--no-announcements", action="store_true", help="skip announcement scanning")
    ap.add_argument("--announcement-days", type=int, default=7, help="how far back to read announcements (default 7)")
    ap.add_argument("--mdy", action="store_true", help="read 12/18 as month/day (default is day/month)")
    args = ap.parse_args(argv)

    if not args.dry_run and sys.platform != "darwin":
        sys.exit("Adding to Reminders/Calendar only works on macOS. Use --dry-run elsewhere.")

    base, token, today = get_base_url(), get_token(), _today()

    entries = [e for e in (planner_item_to_entry(i, base) for i in fetch_planner_items(base, token, today)) if e]
    skipped: List[str] = []
    if not args.no_announcements:
        try:
            courses = fetch_courses(base, token)
            for a in fetch_announcements(base, token, sorted(courses), today, args.announcement_days):
                entry, reason = announcement_to_entry(a, courses, today, day_first=not args.mdy)
                if entry:
                    entries.append(entry)
                elif reason:
                    skipped.append(reason)
        except urllib.error.HTTPError as err:
            print(f"Warning: could not read announcements (HTTP {err.code}); assignments still synced.", file=sys.stderr)

    db = sqlite3.connect(DB_PATH)
    db.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, title TEXT, due TEXT)")
    new = [e for e in entries if not db.execute("SELECT 1 FROM seen WHERE key=?", (e["key"],)).fetchone()]

    print(f"{len(entries)} upcoming items found, {len(new)} new.")
    for e in new:
        print(describe(e))
        if args.dry_run:
            continue
        try:
            add_to_macos(e)
        except subprocess.CalledProcessError as err:
            print(f"    failed: {(err.stderr or '').strip()}", file=sys.stderr)
            continue
        db.execute("INSERT INTO seen VALUES (?,?,?)", (e["key"], e["title"], e["start"].isoformat() if e["start"] else ""))
        db.commit()
    if args.dry_run:
        for reason in skipped:
            print(f"  [skipped] {reason}")
        print("Dry run: nothing was added.")


if __name__ == "__main__":
    main()
