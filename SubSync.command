#!/bin/bash
# Double-click để chạy SubSync (lần đầu sẽ cài thư viện, mất vài phút).
cd "$(dirname "$0")" || exit 1
PY=""
for c in /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 /opt/homebrew/bin/python3.10 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then echo "Không tìm thấy python3. Cài bằng: xcode-select --install"; read -r; exit 1; fi
echo "Python: ${PY} ($("${PY}" --version 2>&1), $("${PY}" -c 'import platform;print(platform.machine())'))"
if [ ! -x .venv/bin/python ]; then
  echo "Tạo môi trường Python…"
  "${PY}" -m venv .venv || { echo "Tạo venv lỗi"; read -r; exit 1; }
fi
if [ ! -f .venv/.installed ] || [ requirements.txt -nt .venv/.installed ]; then
  echo "Cài thư viện (lần đầu tải ~600 MB, 3–10 phút tuỳ mạng)…"
  .venv/bin/python -m pip install --upgrade pip --progress-bar on
  .venv/bin/python -m pip install --only-binary=:all: --progress-bar on -r requirements.txt \
    || { echo; echo "Cài thư viện lỗi. Chụp màn hình gửi Claude."; read -r; exit 1; }
  touch .venv/.installed
fi
exec .venv/bin/python server.py
