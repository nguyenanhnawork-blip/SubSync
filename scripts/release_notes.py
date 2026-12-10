"""In phần ghi chú của 1 phiên bản trong CHANGELOG.md (dùng cho trang Release)."""
import re
import sys

ver = sys.argv[1]
text = open("CHANGELOG.md", encoding="utf-8").read()
m = re.search(rf"^##\s+v?{re.escape(ver)}\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
notes = m.group(1).strip() if m else "- Cập nhật."
print("**Tải file nào?** Mac chip Apple (M1–M4): file `SubSync_" + ver + ".dmg`. "
      "Mở file, kéo **SubSync** vào **Applications**. Lần đầu mở: chuột phải → **Open** "
      "(nếu vẫn bị chặn: System Settings → Privacy & Security → **Open Anyway**).\n")
print("---\n")
print(notes)
