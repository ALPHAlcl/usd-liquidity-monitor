#!/bin/bash
# 安装到 ~/.xwatch/liq 并注册 launchd（macOS）
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DST="$HOME/.xwatch/liq"
PLIST_DIR="$HOME/Library/LaunchAgents"
PY=/usr/bin/python3

mkdir -p "$DST/tests" "$PLIST_DIR"
cp "$SRC"/liqmon.py "$SRC"/liqpage.py "$SRC"/liqbacktest.py "$SRC"/liqcheck.py "$SRC"/export_pdf.sh "$DST"/
cp "$SRC"/tests/test_liqmon.py "$DST"/tests/
chmod +x "$DST/liqmon.py" "$DST/export_pdf.sh"

make_plist() {  # $1=label $2=args... ；这里只处理两个固定任务
  :
}

cat > "$PLIST_DIR/com.user.liqmon.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.user.liqmon</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>$DST/liqmon.py</string></array>
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$DST/liq.out</string>
  <key>StandardErrorPath</key><string>$DST/liq.err</string>
</dict>
</plist>
PLIST

cat > "$PLIST_DIR/com.user.liqbacktest.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.user.liqbacktest</string>
  <key>ProgramArguments</key>
  <array><string>$PY</string><string>$DST/liqbacktest.py</string></array>
  <key>StartCalendarInterval</key>
  <dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>3</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$DST/liqbacktest.out</string>
  <key>StandardErrorPath</key><string>$DST/liqbacktest.err</string>
</dict>
</plist>
PLIST

launchctl bootout "gui/$(id -u)/com.user.liqmon" 2>/dev/null || true
launchctl bootout "gui/$(id -u)/com.user.liqbacktest" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST_DIR/com.user.liqmon.plist"
launchctl bootstrap "gui/$(id -u)" "$PLIST_DIR/com.user.liqbacktest.plist"

echo "已安装到 $DST"
echo "首次回补历史：$PY $DST/liqmon.py --backfill"
echo "汇总页：$DST/liq-history.html"
