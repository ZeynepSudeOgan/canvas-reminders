# canvas-reminders

Automatically add your **Canvas** assignments, quizzes and exam announcements to **macOS Reminders and Calendar**.

Everything runs on your own Mac and talks only to your own Canvas. No server, no third-party service, no dependencies (Python standard library only).

## What it does

- Reads your upcoming assignments, quizzes and discussions from the Canvas planner and adds each one as a reminder (due date set) and a calendar event.
- **Reads announcements too.** When a teacher writes "Quiz this Friday at 10:30" or "Midterm exam on December 18", it finds the event, works out the date, and adds it.
- If an announcement mentions a quiz/exam/deadline but gives no usable date, you still get a reminder (without a due date) linking to the announcement, so nothing slips through.
- Skips assignments you already submitted, announcements that say *cancelled / postponed*, and dates that already passed.
- Never adds the same item twice (local SQLite file at `~/.canvas_sync.db`).

## Requirements

- macOS with Python 3.9 or newer (`python3 --version`)
- A Canvas account and permission to create an access token (a few universities disable this)

## Quick start

```bash
git clone https://github.com/<your-username>/canvas-reminders.git ~/canvas-reminders
cd ~/canvas-reminders
./install.sh
```

The installer asks for your Canvas URL and token, stores the token in the **macOS Keychain**, runs a dry run to check the connection, and installs a background job that syncs every 15 minutes.

Create the token in Canvas under **Account → Settings → Approved Integrations → New Access Token**.

Keep the folder out of Downloads, Desktop and Documents: background jobs cannot read those without extra permissions.

### Try it by hand first

```bash
export CANVAS_URL=https://canvas.university.edu
export CANVAS_TOKEN=...                  # or store it in the Keychain, see below
python3 canvas_sync.py --dry-run         # prints what it would add, changes nothing
python3 canvas_sync.py                   # actually adds
```

The token is read from `CANVAS_TOKEN` if set, otherwise from the Keychain item `canvas_sync`:

```bash
security add-generic-password -a "$USER" -s canvas_sync -w   # prompts for the token
```

## How announcement detection works

Only English. For each announcement from the last 7 days it looks for these words: `quiz`, `midterm`, `final exam`, `exam`, `test`, `presentation`, `demo / defense / viva`, `deadline`, `due`, `submit / submission`.

Dates are resolved relative to the day the announcement was **posted**:

| Text | Result (posted Thu 10 Dec 2026) |
|---|---|
| "Quiz on Friday" | Fri 11 Dec, all day |
| "Quiz this Friday at 10:30" | Fri 11 Dec, 10:30 |
| "Midterm next Monday, 14:00" | Mon 14 Dec, 14:00 |
| "Final exam is on December 28 at 2 pm" | Mon 28 Dec, 14:00 |
| "Project due 20 December" | Sun 20 Dec, all day |
| "Presentations on 18/12" | Fri 18 Dec, all day |
| "Quiz tomorrow" | Fri 11 Dec, all day |
| "Don't forget the deadline" | reminder without date |
| "Friday quiz is cancelled" | skipped |

Rules of thumb: a plain weekday ("Friday") means the *next* one, never today; "next Friday" means Friday of the following week; numeric dates are read as day/month (`--mdy` switches to month/day); all-day items get a 09:00 reminder.

This is keyword matching, not AI. It will occasionally miss an unusual phrasing or pick a wrong date, so glance at what lands in Reminders. Run `--dry-run` to see exactly what it detects.

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `CANVAS_URL` | required | e.g. `https://canvas.university.edu` |
| `CANVAS_TOKEN` | Keychain item `canvas_sync` | your access token |
| `CANVAS_REMINDERS_LIST` | `Canvas` | Reminders list to add to (created if missing) |
| `CANVAS_CALENDAR` | `Canvas` | Calendar to add to (created if missing) |
| `CANVAS_SYNC_DB` | `~/.canvas_sync.db` | where already-added items are remembered |
| `CANVAS_SYNC_INTERVAL` | `900` | seconds between runs (installer only) |

Flags: `--dry-run`, `--no-announcements`, `--announcement-days N`, `--mdy`.

## Privacy and security

- The token is stored in your Keychain, not in a file, and is sent only to your Canvas URL over HTTPS.
- The script refuses `http://` URLs and refuses to follow pagination links to any other host.
- Announcement text is only matched against patterns. It is never executed, and titles are passed to AppleScript as arguments, not spliced into code.
- Never commit your token. `.gitignore` excludes `.env`, `*.db` and logs. If a token ever leaks, delete it in Canvas (Account → Settings) and create a new one.

To remove everything: `./uninstall.sh`.

## Troubleshooting

- **`CERTIFICATE_VERIFY_FAILED`**: Python from python.org does not install certificates by default. Run `/Applications/Python*/Install\ Certificates.command` or `python3 -m pip install certifi` (the script uses certifi automatically when present).
- **`401`**: wrong or expired token. Create a new one in Canvas.
- **Nothing appears after install**: check `~/Library/Logs/canvas-reminders.log`, and allow Reminders/Calendar access if macOS asks (System Settings → Privacy & Security → Automation).
- **Can't create a token**: some schools disable it. Canvas's calendar feed (Calendar → Calendar Feed) can be subscribed to in Calendar.app instead, without this tool.

## Limitations

- If a teacher changes a due date after the item was added, it is not updated.
- Only announcements and planner items of courses you are enrolled in as a student.
- Google Classroom support is planned.

## Development

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT
