#!/bin/bash
# 把汇总页/回测页导出成 PDF（headless Chrome，不需要装任何东西）
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
STAMP="$(date +%Y-%m-%d)"
PROFILE="/tmp/chpdf.$$"
mkdir -p "$PROFILE"
shoot() {  # $1=html $2=out
  "$CHROME" --headless=new --disable-gpu --no-pdf-header-footer \
    --user-data-dir="$PROFILE" --virtual-time-budget=3000 \
    --print-to-pdf="$2" "file://$1" 2>/dev/null
}
shoot "$DIR/liq-history.html"  "$DIR/美元流动性监控-$STAMP.pdf"
shoot "$DIR/liq-backtest.html" "$DIR/规则回测-$STAMP.pdf"
rm -rf "$PROFILE"
ls -lh "$DIR"/*.pdf | awk '{print $5, $9}'
