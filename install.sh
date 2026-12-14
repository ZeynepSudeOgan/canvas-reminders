#!/bin/bash
# Stores your Canvas token in the macOS Keychain and installs a launchd job
# that runs canvas_sync.py every 15 minutes (CANVAS_SYNC_INTERVAL seconds).
set -euo pipefail

if [ "$(uname)" != "Darwin" ]; then
  echo "This tool only works on macOS." >&2
  exit 1
fi

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LABEL="com.canvas-reminders.sync"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/canvas-reminders.log"
INTERVAL="${CANVAS_SYNC_INTERVAL:-900}"
PY="$(python3 -c 'import sys; print(sys.executable)')"

case "$DIR" in
  "$HOME/Downloads"*|"$HOME/Desktop"*|"$HOME/Documents"*)
    echo "Please move this folder out of Downloads/Desktop/Documents (e.g. to ~/canvas-reminders)." >&2
    echo "Background jobs are not allowed to read those folders without extra permissions." >&2
    exit 1;;
esac

if [ -z "${CANVAS_URL:-}" ]; then
  read -r -p "Canvas URL (e.g. https://canvas.university.edu): " CANVAS_URL
fi
CANVAS_URL="${CANVAS_URL%/}"
case "$CANVAS_URL" in https://*) ;; *) CANVAS_URL="https://$CANVAS_URL";; esac

echo
echo "Create a token in Canvas: Account > Settings > Approved Integrations > New Access Token."
echo "Paste it below (input is hidden). It is stored in your Keychain, never in a file."
security add-generic-password -a "$USER" -s canvas_sync -U -w

echo
echo "Testing the connection (nothing is added yet)..."
CANVAS_URL="$CANVAS_URL" "$PY" "$DIR/canvas_sync.py" --dry-run

esc() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }
ENV_XML="    <key>CANVAS_URL</key><string>$(esc "$CANVAS_URL")</string>"
for v in CANVAS_REMINDERS_LIST CANVAS_CALENDAR; do
  if [ -n "${!v:-}" ]; then
    ENV_XML="$ENV_XML
    <key>$v</key><string>$(esc "${!v}")</string>"
  fi
done

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$(esc "$PY")</string>
    <string>$(esc "$DIR")/canvas_sync.py</string>
  </array>
  <key>WorkingDirectory</key><string>$(esc "$DIR")</string>
  <key>EnvironmentVariables</key>
  <dict>
$ENV_XML
  </dict>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$(esc "$LOG")</string>
  <key>StandardErrorPath</key><string>$(esc "$LOG")</string>
</dict>
</plist>
EOF

UID_N="$(id -u)"
launchctl bootout "gui/$UID_N/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_N" "$PLIST"

echo
echo "Installed. It runs now and then every $((INTERVAL / 60)) minutes. Log: $LOG"
echo "macOS may ask for permission to control Reminders and Calendar on the first run. Click OK."
