#!/bin/bash
set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
PYTHON="$(python3 -c "import sys; print(sys.executable)")"
DISPLAY="${DISPLAY:-:0}"
MY_UID="$(id -u)"

mkdir -p "$UNIT_DIR"

cat > "$UNIT_DIR/stockwatch.service" <<EOF
[Unit]
Description=StockWatch - stock monitoring and alerts
After=graphical-session.target

[Service]
Type=oneshot
WorkingDirectory=$PROJECT_DIR
ExecStart=$PYTHON -m core.main
Environment=DISPLAY=$DISPLAY
Environment=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$MY_UID/bus

[Install]
WantedBy=default.target
EOF

cp "$PROJECT_DIR/stockwatch.timer" "$UNIT_DIR/"

systemctl --user daemon-reload
systemctl --user enable stockwatch.timer
systemctl --user start stockwatch.timer

echo "✓ StockWatch installed"
echo "  Project: $PROJECT_DIR"
echo "  Python:  $PYTHON"
echo "  Timer:   every 30 min"
echo ""
echo "Status:   systemctl --user status stockwatch.timer"
echo "Run now:  systemctl --user start stockwatch.service"
echo "Logs:     journalctl --user -u stockwatch.service -n 50 --no-pager"
