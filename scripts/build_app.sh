#!/usr/bin/env bash
# Đóng gói dist/SubSync.app (chạy được trên macOS và Linux; cần python3 + pip).
# Trên macOS có thêm: ký ad-hoc + tạo dist/SubSync_<version>.dmg
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VER="$(tr -d '[:space:]' < "$ROOT/VERSION")"
UV_VERSION="${UV_VERSION:-0.13.13}"
DIST="$ROOT/dist"
rm -rf "$DIST"
APP="$DIST/SubSync.app"
A="$APP/Contents"
mkdir -p "$A/MacOS" "$A/Resources/bin" "$A/Resources/app"

sed "s/__VERSION__/$VER/g" "$ROOT/macos/Info.plist" > "$A/Info.plist"
printf 'APPL????' > "$A/PkgInfo"
cp "$ROOT/macos/launcher.sh" "$A/MacOS/SubSync"
cp "$ROOT/macos/AppIcon.icns" "$A/Resources/AppIcon.icns"

# uv (macOS arm64) lấy từ PyPI: tự cài Python + thư viện trên máy người dùng lần đầu mở app
python3 -m pip download "uv==$UV_VERSION" --platform macosx_11_0_arm64 --only-binary=:all: --no-deps -d "$DIST/uvw" -q
python3 - "$DIST/uvw" "$A/Resources/bin/uv" <<'PY'
import glob, sys, zipfile
z = zipfile.ZipFile(glob.glob(sys.argv[1] + "/uv-*.whl")[0])
name = next(n for n in z.namelist() if n.endswith(".data/scripts/uv"))
open(sys.argv[2], "wb").write(z.read(name))
PY
rm -rf "$DIST/uvw"

# mã nguồn app
for f in server.py app_main.py installer.py VERSION CHANGELOG.md requirements.lock requirements.txt; do
  cp "$ROOT/$f" "$A/Resources/app/"
done
(cd "$ROOT" && tar --exclude='__pycache__' -cf - engine static) | (cd "$A/Resources/app" && tar -xf -)
chmod 755 "$A/MacOS/SubSync" "$A/Resources/bin/uv"

if [ "$(uname)" = "Darwin" ]; then
  xattr -cr "$APP" || true
  codesign --force --deep --sign - "$APP"          # ký ad-hoc (không phải chữ ký Apple)
  STAGE="$DIST/dmg"
  mkdir -p "$STAGE"
  cp -R "$APP" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  cp "$ROOT/macos/Hướng dẫn cài SubSync.txt" "$STAGE/"
  hdiutil create -volname "SubSync $VER" -srcfolder "$STAGE" -ov -format UDZO "$DIST/SubSync_${VER}.dmg"
  rm -rf "$STAGE"
  echo "DMG: $DIST/SubSync_${VER}.dmg"
fi
(cd "$DIST" && zip -qry -X "SubSync_${VER}_mac.zip" SubSync.app)
echo "Đã đóng gói SubSync $VER"
