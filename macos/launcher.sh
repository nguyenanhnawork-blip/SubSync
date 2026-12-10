#!/bin/bash
# SubSync.app launcher: lần đầu tự cài Python + thư viện (không cần Terminal), sau đó mở cửa sổ app.
CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
RES="$CONTENTS/Resources"
APPSRC="$RES/app"
DATA="$HOME/Library/Application Support/SubSync"
LOGDIR="$HOME/Library/Logs"
LOG="$LOGDIR/SubSync.log"
UV="$RES/bin/uv"
VENV="$DATA/venv"
PY="$VENV/bin/python"
REQ="$APPSRC/requirements.lock"
ICON="$RES/AppIcon.icns"

export UV_PYTHON_INSTALL_DIR="$DATA/python"
export UV_CACHE_DIR="$DATA/uv-cache"
export UV_NO_CONFIG=1
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p "$DATA" "$LOGDIR"
echo "=== $(date) SubSync start ===" >> "$LOG"

alert() {
  osascript - "$1" <<'OSA' >/dev/null 2>&1
on run argv
  set r to display alert "SubSync" message (item 1 of argv) & return & return & "Chi tiết: ~/Library/Logs/SubSync.log" as critical buttons {"Mở log", "Đóng"} default button "Đóng"
  if button returned of r is "Mở log" then do shell script "open -a Console ~/Library/Logs/SubSync.log"
end run
OSA
}

if [ "$(uname -m)" != "arm64" ]; then
  alert "SubSync cần Mac chip Apple (M1/M2/M3/M4)."
  exit 1
fi

HASH="$(shasum "$REQ" 2>/dev/null | cut -c1-12)"
STAMP="$VENV/.subsync-$HASH"

if [ ! -f "$STAMP" ]; then
  # chép uv ra thư mục dữ liệu (ghi được, gỡ được cờ quarantine kể cả khi app chạy từ Downloads)
  mkdir -p "$DATA/bin"
  cp -f "$UV" "$DATA/bin/uv" 2>/dev/null && UV="$DATA/bin/uv"
  chmod +x "$UV" 2>/dev/null
  xattr -d com.apple.quarantine "$UV" 2>/dev/null
  if [ ! -x "$PY" ]; then
    ANS=$(osascript -e "display dialog \"Lần đầu mở, SubSync cần tải Python và thư viện nghe giọng đọc (khoảng 1 GB, 3–10 phút tuỳ mạng).\" & return & return & \"App sẽ tự mở khi cài xong.\" with title \"SubSync\" buttons {\"Huỷ\", \"Cài đặt\"} default button \"Cài đặt\" with icon (POSIX file \"$ICON\")" -e "button returned of result" 2>/dev/null)
    [ "$ANS" = "Cài đặt" ] || exit 0
    osascript -e 'display notification "Đang tải Python…" with title "SubSync"' >/dev/null 2>&1
    "$UV" venv --python 3.12 --python-preference only-managed "$VENV" >> "$LOG" 2>&1 \
      || { alert "Không tạo được môi trường Python. Kiểm tra kết nối mạng rồi mở lại app."; exit 1; }
  fi
  rm -f "$VENV"/.subsync-* 2>/dev/null
  if ! "$PY" "$APPSRC/installer.py" "$UV" "$PY" "$REQ" "$STAMP" "$LOG" >> "$LOG" 2>&1; then
    [ -f "$STAMP" ] || { alert "Cài thư viện lỗi. Kiểm tra kết nối mạng rồi mở lại app."; exit 1; }
  fi
fi

cd "$APPSRC" || exit 1
exec "$PY" "$APPSRC/app_main.py" >> "$LOG" 2>&1
