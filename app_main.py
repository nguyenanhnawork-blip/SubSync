"""Chạy SubSync trong cửa sổ riêng (bản .app): server nội bộ + cửa sổ WebKit, không cần trình duyệt."""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.setdefault("SUBSYNC_DATA", os.path.expanduser("~/Library/Application Support/SubSync"))
os.environ["SUBSYNC_BUNDLE"] = "1"   # bản .app: cập nhật bằng cách tải .dmg mới từ trang Release
os.makedirs(DATA, exist_ok=True)
ICON = os.path.join(APP_DIR, "static", "icon_1024.png")


def free_port(preferred: int = 8765) -> int:
    for port in list(range(preferred, preferred + 20)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def brand_app():
    """Tên và icon trên Dock / menu là SubSync thay vì Python."""
    try:
        from Foundation import NSBundle, NSProcessInfo
        info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
        if info is not None:
            info["CFBundleName"] = "SubSync"
            info["CFBundleDisplayName"] = "SubSync"
        NSProcessInfo.processInfo().setProcessName_("SubSync")
    except Exception as e:  # noqa
        print("brand name:", e)
    try:
        from AppKit import NSApplication, NSImage
        nsapp = NSApplication.sharedApplication()
        nsapp.setActivationPolicy_(0)          # NSApplicationActivationPolicyRegular: có Dock + menu bar
        img = NSImage.alloc().initWithContentsOfFile_(ICON)
        if img is not None:
            nsapp.setApplicationIconImage_(img)
        nsapp.activateIgnoringOtherApps_(True)
    except Exception as e:  # noqa
        print("brand icon:", e)


def strip_undo_menu():
    """Bỏ Undo/Redo của menu Edit để ⌘Z / ⇧⌘Z đi vào app (hoàn tác sub) thay vì WebKit."""
    try:
        from AppKit import NSApplication
        menu = NSApplication.sharedApplication().mainMenu()
        if menu is None:
            return
        for i in range(menu.numberOfItems()):
            sub = menu.itemAtIndex_(i).submenu()
            if sub is None:
                continue
            for j in reversed(range(sub.numberOfItems())):
                it = sub.itemAtIndex_(j)
                if it.keyEquivalent() in ("z", "Z") and it.keyEquivalentModifierMask() & (1 << 20):
                    sub.removeItemAtIndex_(j)
    except Exception as e:  # noqa
        print("menu:", e)


def main():
    port = free_port()
    os.environ["SUBSYNC_PORT"] = str(port)
    sys.path.insert(0, APP_DIR)
    import server  # noqa: E402

    t = threading.Thread(target=lambda: server.app.run(host="127.0.0.1", port=port, threaded=True, debug=False),
                         daemon=True)
    t.start()
    url = f"http://127.0.0.1:{port}/"
    for _ in range(100):  # chờ server lên
        try:
            urllib.request.urlopen(url + "api/fonts", timeout=0.5)
            break
        except Exception:
            time.sleep(0.1)

    import webview
    from webview.menu import Menu, MenuAction, MenuSeparator
    brand_app()
    win = webview.create_window("SubSync", url, width=1500, height=940, min_size=(1100, 680),
                                background_color="#0b0d12", text_select=True)

    def js(name):
        return lambda *a: win.evaluate_js(f"window.SubSyncMenu && window.SubSyncMenu.{name}()")

    menu = [
        Menu("Tệp", [
            MenuAction("Trang chủ", js("home")),
            MenuSeparator(),
            MenuAction("Mở clip…", js("openClip")),
            MenuAction("Mở project từ file…", js("openProject")),
            MenuAction("Lưu  (⌘S)", js("saveProject")),
            MenuAction("Lưu thành bản mới…  (⇧⌘S)", js("saveProjectAs")),
            MenuSeparator(),
            MenuAction("Thay clip, giữ sub…", js("replace")),
            MenuAction("Xuất file…", js("export")),
            MenuSeparator(),
            MenuAction("Xuất bảng dịch (.csv)…", js("exportTranslation")),
            MenuAction("Nhập bảng dịch…", js("importTranslation")),
        ]),
        Menu("Sửa", [
            MenuAction("Hoàn tác  (Ctrl Z)", js("undo")),
            MenuAction("Làm lại  (Ctrl ⇧ Z)", js("redo")),
            MenuSeparator(),
            MenuAction("Tìm sub…", js("find")),
            MenuSeparator(),
            MenuAction("Toggle ENG / VIE (sub 2 ngôn ngữ)", js("dual")),
            MenuAction("Ép mọi sub về 1 dòng", js("oneLine")),
        ]),
        Menu("Xem", [
            MenuAction("Phóng to khung xem  (2)", js("zoomIn")),
            MenuAction("Thu nhỏ khung xem  (1)", js("zoomOut")),
            MenuAction("Vừa khung  (F)", js("fit")),
            MenuSeparator(),
            MenuAction("Tab Sub", js("tabSubs")),
            MenuAction("Tab Style", js("tabStyle")),
        ]),
        Menu("Trợ giúp", [
            MenuAction("Phím tắt  (?)", js("help")),
            MenuAction("Kiểm tra cập nhật…", js("checkUpdate")),
            MenuAction("Có gì mới", js("whatsNew")),
            MenuSeparator(),
            MenuAction("Xem log", js("log")),
        ]),
    ]

    def on_start():
        try:
            from PyObjCTools import AppHelper
            AppHelper.callAfter(brand_app)
            AppHelper.callAfter(strip_undo_menu)
        except Exception as e:  # noqa
            print("on_start:", e)

    try:
        webview.start(on_start, private_mode=False, storage_path=os.path.join(DATA, "webview"), menu=menu)
    except TypeError:  # pywebview cũ chưa có menu=
        webview.start(on_start, private_mode=False, storage_path=os.path.join(DATA, "webview"))
    os._exit(0)


if __name__ == "__main__":
    main()
