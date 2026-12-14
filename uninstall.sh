#!/bin/bash
# Stops the background job and removes the Keychain entry. Reminders/Calendar items stay.
set -uo pipefail

LABEL="com.canvas-reminders.sync"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
rm -f "$PLIST"
security delete-generic-password -s canvas_sync >/dev/null 2>&1 && echo "Removed token from Keychain."
echo "Uninstalled. Also revoke the token in Canvas (Account > Settings) if you no longer need it."
