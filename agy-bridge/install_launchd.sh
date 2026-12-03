#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LABEL="${AGY_BRIDGE_LABEL:-com.user.agy-bridge}"
PYTHON_BIN="${AGY_BRIDGE_PYTHON:-$(command -v python3)}"
MAX_CONCURRENT="${AGY_BRIDGE_MAX_CONCURRENT:-2}"
TURBO_MODE="${AGY_BRIDGE_TURBO:-0}"
PLIST_DST="$HOME/Library/LaunchAgents/${LABEL}.plist"
UID_NUM="$(id -u)"

if [ -z "$PYTHON_BIN" ] || [ ! -x "$PYTHON_BIN" ]; then
  echo "Error: python3 not found. Set AGY_BRIDGE_PYTHON=/path/to/python3 and retry." >&2
  exit 1
fi

mkdir -p "$SCRIPT_DIR"/{inbox,running,outbox,archive,logs}
mkdir -p "$HOME/Library/LaunchAgents"
chmod +x "$SCRIPT_DIR/agy_bridge.py" "$SCRIPT_DIR/dispatch_agy.py"

cat > "$PLIST_DST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${LABEL}</string>

    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON_BIN}</string>
        <string>${SCRIPT_DIR}/agy_bridge.py</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${SCRIPT_DIR}</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>HOME</key>
        <string>${HOME}</string>
        <key>PATH</key>
        <string>${HOME}/.local/bin:/opt/homebrew/bin:${HOME}/.venv/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
        <key>AGY_BRIDGE_MAX_CONCURRENT</key>
        <string>${MAX_CONCURRENT}</string>
        <key>AGY_BRIDGE_POLL_SEC</key>
        <string>1.0</string>
        <key>AGY_BRIDGE_DEFAULT_TIMEOUT</key>
        <string>300</string>
        <key>AGY_BRIDGE_TURBO</key>
        <string>${TURBO_MODE}</string>
    </dict>

    <key>RunAtLoad</key>
    <true/>

    <key>KeepAlive</key>
    <true/>

    <key>StandardOutPath</key>
    <string>${SCRIPT_DIR}/logs/launchd.out.log</string>

    <key>StandardErrorPath</key>
    <string>${SCRIPT_DIR}/logs/launchd.err.log</string>
</dict>
</plist>
EOF

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
launchctl bootstrap "gui/${UID_NUM}" "$PLIST_DST"
launchctl kickstart -k "gui/${UID_NUM}/${LABEL}"

echo "✅ ${LABEL} installed and started (python=${PYTHON_BIN}, turbo=${TURBO_MODE})"
launchctl print "gui/${UID_NUM}/${LABEL}" | grep -E "state =|pid =" || true
