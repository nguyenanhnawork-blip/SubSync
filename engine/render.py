"""Vẽ sub style B (chữ trắng Montserrat trên card tối bo góc) ra PNG trong suốt."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import List

from PIL import Image, ImageDraw, ImageFont

import json

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static", "fonts")
with open(os.path.join(FONT_DIR, "fonts.json"), encoding="utf-8") as _f:
    BUNDLED = {f["id"]: f for f in json.load(_f)}
FONT_PATH = os.path.join(FONT_DIR, "montserrat", "Montserrat[wght].ttf")

WEIGHT_NAMES = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
                600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}


def face_name(weight) -> str:
    w = min(WEIGHT_NAMES, key=lambda k: abs(k - int(weight)))
    return WEIGHT_NAMES[w]


def bundled_file(fid: str, weight: int) -> str:
    f = BUNDLED.get(fid) or BUNDLED["montserrat"]
    files = f["files"]
    if "var" in files:
        return os.path.join(FONT_DIR, f["id"], files["var"])
    w = min(files, key=lambda k: abs(int(k) - int(weight)))
    return os.path.join(FONT_DIR, f["id"], files[w])


def bundled_files(fid: str) -> list:
    f = BUNDLED.get(fid)
    return [os.path.join(FONT_DIR, fid, x) for x in f["files"].values()] if f else []

DEFAULT_STYLE = {
    "font_path": "bundled:montserrat",  # bundled:<id> = font đi kèm app, hoặc đường dẫn .ttf/.otf
    "font_family": "Montserrat",
    "font_face": "Medium",
    "font_size": 72,        # px, quy về khung cao 2160
    "weight": 500,          # Montserrat Medium
    "line_height": 1.32,
    "text_color": "#ffffff",
    "box_color": "#080c16",
    "box_opacity": 0.70,
    "pad_x": 48,
    "pad_y": 26,
    "radius": 22,
    "bottom": 110,          # khoảng cách mép dưới card tới mép khung
    "max_width": 2600,      # độ rộng tối đa 1 dòng chữ
    "max_chars": 110,       # số ký tự tối đa mỗi cue khi tự tách
    "align": "center",      # center | left | right
    "margin_x": 200,        # lề trái/phải khi căn trái/phải
    "offset_x": 0,          # dời thêm so với vị trí chuẩn (px trên khung 3840x2160)
    "offset_y": 0,          # dương = lên trên
    "box_on": True,         # hiện card nền
    "shadow_on": False,     # đổ bóng chữ
    "shadow_color": "#000000",
    "shadow_opacity": 0.75,
    "shadow_blur": 10,
    "shadow_x": 0,
    "shadow_y": 4,
}
# thuộc tính sub được phép chỉnh riêng
CUE_KEYS = [k for k in DEFAULT_STYLE if k != "max_chars"]


def cue_style(global_style: dict | None, cue: dict | None) -> dict:
    s = merged(global_style)
    ts = (s.get("track_styles") or {}).get((cue or {}).get("track") or "")
    if isinstance(ts, dict):                  # style riêng của loại sub (ENG / VIE)
        s.update({k: v for k, v in ts.items() if k in CUE_KEYS and v is not None and v != ""})
    if cue and isinstance(cue.get("style"), dict):
        s.update({k: v for k, v in cue["style"].items() if k in CUE_KEYS and v is not None and v != ""})
    return s
REF_H = 2160


def merged(style: dict | None) -> dict:
    s = dict(DEFAULT_STYLE)
    if style:
        s.update({k: v for k, v in style.items() if k in DEFAULT_STYLE})
        ts = style.get("track_styles")
        if isinstance(ts, dict):
            s["track_styles"] = {t: {k: v for k, v in d.items() if k in DEFAULT_STYLE}
                                 for t, d in ts.items() if isinstance(d, dict)}
    return s


def font_file(s: dict) -> str:
    p = s.get("font_path") or "bundled:montserrat"
    if p.startswith("bundled:"):
        return bundled_file(p.split(":", 1)[1], s.get("weight", 500))
    p = os.path.expanduser(p)
    return p if os.path.isfile(p) else FONT_PATH


@lru_cache(maxsize=32)
def _load_font(path: str, size: int, weight: int, index: int = 0) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, size, index=index)
    try:  # chỉ font variable mới có trục độ đậm
        axes = f.get_variation_axes()
        vals = []
        for a in axes:
            name = a.get("name", b"")
            name = name.decode("utf-8", "ignore") if isinstance(name, bytes) else str(name)
            if "weight" in name.lower() or "wght" in name.lower():
                vals.append(max(a["minimum"], min(a["maximum"], weight)))
            else:
                vals.append(a["default"])
        if vals:
            f.set_variation_by_axes(vals)
    except Exception:
        pass
    return f


def get_font(size: int, weight: int, path: str = FONT_PATH) -> ImageFont.FreeTypeFont:
    return _load_font(path, int(size), int(weight))


def font_weights(font_path: str) -> list:
    """Các độ đậm font có: [{"w": 500, "name": "Medium"}, ...]."""
    font_path = font_path or "bundled:montserrat"
    if font_path.startswith("bundled:"):
        f = BUNDLED.get(font_path.split(":", 1)[1]) or BUNDLED["montserrat"]
        if "var" not in f["files"]:
            return [{"w": int(w), "name": WEIGHT_NAMES.get(int(w), str(w))} for w in sorted(f["files"], key=int)]
        path = os.path.join(FONT_DIR, f["id"], f["files"]["var"])
    else:
        path = os.path.expanduser(font_path)
    try:
        ft = ImageFont.truetype(path, 20)
    except Exception:
        return [{"w": 400, "name": "Regular"}]
    try:
        for a in ft.get_variation_axes():
            name = a.get("name", b"")
            name = name.decode("utf-8", "ignore") if isinstance(name, bytes) else str(name)
            if "weight" in name.lower() or "wght" in name.lower():
                return [{"w": w, "name": n} for w, n in WEIGHT_NAMES.items() if a["minimum"] <= w <= a["maximum"]]
    except Exception:
        pass
    style = (ft.getname()[1] or "Regular").replace(" ", "").lower()
    for w, n in WEIGHT_NAMES.items():
        if n.lower() == style:
            return [{"w": w, "name": n}]
    return [{"w": 400, "name": ft.getname()[1] or "Regular"}]


def font_names(path: str) -> tuple:
    """(family, style) để ghi vào FCPXML."""
    try:
        fam, sty = ImageFont.truetype(path, 20).getname()
        return fam or "Montserrat", sty or "Regular"
    except Exception:
        return "Montserrat", "Regular"


def sfont(s: dict, size: float) -> ImageFont.FreeTypeFont:
    return get_font(max(8, int(round(size))), int(s["weight"]), font_file(s))


def _hex(c: str, alpha: float = 1.0):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4)) + (int(round(alpha * 255)),)


WEAK_END = {"the", "a", "an", "of", "to", "and", "or", "in", "on", "at", "for", "with", "by", "from",
            "its", "their", "this", "that", "is", "are", "be", "as", "–", "-"}


def _break_cost(first_line: str, size: float) -> float:
    """Ngắt dòng sau dấu câu thì thưởng, sau mạo từ/giới từ thì phạt."""
    if first_line[-1:] in ",;:.!?":
        return -6.0 * size
    if first_line.split(" ")[-1].lower() in WEAK_END:
        return 2.0 * size
    return 0.0


def _balanced(items, space_w, max_w, size):
    """items: list (plain_text, width). Trả list các dòng (list chỉ số)."""
    out, para = [], []

    def flush(idx):
        if not idx:
            return
        ws = [items[i][1] for i in idx]
        total = sum(ws) + space_w * (len(idx) - 1)
        if total <= max_w:
            out.append(idx)
            return
        best = None
        for j in range(1, len(idx)):
            wa = sum(ws[:j]) + space_w * (j - 1)
            wb = sum(ws[j:]) + space_w * (len(idx) - j - 1)
            if wa <= max_w and wb <= max_w:
                first = " ".join(items[i][0] for i in idx[:j])
                score = max(wa, wb) + (0 if wa <= wb * 1.05 else 0.15 * (wa - wb)) + _break_cost(first, size)
                if best is None or score < best[0]:
                    best = (score, j)
        if best:
            out.append(idx[:best[1]])
            out.append(idx[best[1]:])
            return
        line, lw = [], 0.0
        for i in idx:
            w = items[i][1]
            add = w if not line else lw + space_w + w
            if add <= max_w or not line:
                line.append(i)
                lw = add
            else:
                out.append(line)
                line, lw = [i], w
        if line:
            out.append(line)

    for i, (t, _w) in enumerate(items):
        if t == "\n":
            flush(para)
            para = []
        else:
            para.append(i)
    flush(para)
    return out


def wrap(text: str, font, max_w: float) -> List[str]:
    """Ngắt dòng chữ thường (không định dạng)."""
    from .richtext import plain
    words = [w for w in plain(text).replace("\n", " \n ").split(" ") if w]
    items = [(w, 0.0 if w == "\n" else font.getlength(w)) for w in words]
    return [" ".join(items[i][0] for i in line) for line in _balanced(items, font.getlength(" "), max_w, font.size)]


def _piece_font(s: dict, k: float, a: dict):
    st = dict(s)
    if a.get("b"):
        st["weight"] = 700
    return sfont(st, s["font_size"] * k * float(a.get("s", 1.0))), s["font_size"] * k * float(a.get("s", 1.0))


def layout(text: str, W: int, H: int, s: dict) -> dict:
    """Tính vị trí card, từng dòng, từng mảnh chữ (pixel của khung W x H)."""
    from .richtext import words as rwords, word_text
    k = H / REF_H
    base = sfont(s, s["font_size"] * k)
    space_w = base.getlength(" ")
    ws = []
    for w in rwords(text):
        if w == [("\n", {})]:
            ws.append({"text": "\n", "w": 0.0, "pieces": []})
            continue
        pieces = []
        for t, a in w:
            f, size = _piece_font(s, k, a)
            pieces.append({"t": t, "a": a, "font": f, "size": size, "w": f.getlength(t)})
        ws.append({"text": word_text(w), "w": sum(p["w"] for p in pieces), "pieces": pieces})
    idx_lines = _balanced([(w["text"], w["w"]) for w in ws], space_w, s["max_width"] * k, base.size)
    lines = [[ws[i] for i in line] for line in idx_lines]
    lh = s["font_size"] * s["line_height"] * k
    widths = [sum(w["w"] for w in l) + space_w * (len(l) - 1) for l in lines] or [0]
    heights = [lh * max([1.0] + [float(p["a"].get("s", 1.0)) for w in l for p in w["pieces"]]) for l in lines]
    px, py = s["pad_x"] * k, s["pad_y"] * k
    box_w = max(widths) + 2 * px
    box_h = sum(heights) + 2 * py
    align = s.get("align", "center")
    if align == "left":
        x0 = s["margin_x"] * k
    elif align == "right":
        x0 = W - s["margin_x"] * k - box_w
    else:
        x0 = (W - box_w) / 2
    x0 += float(s.get("offset_x", 0)) * k
    y1 = H - s["bottom"] * k - float(s.get("offset_y", 0)) * k
    y0 = y1 - box_h
    asc, desc = base.getmetrics()
    return {"font": base, "lines": [" ".join(w["text"] for w in l) for l in lines], "wlines": lines,
            "widths": widths, "heights": heights, "lh": lh, "px": px, "py": py, "space_w": space_w,
            "box": (x0, y0, x0 + box_w, y1), "align": align, "k": k, "base_shift": (asc - desc) / 2}


def render_cue(text: str, W: int, H: int, style: dict | None = None, draw_text: bool = True,
               draw_box: bool = True) -> Image.Image:
    """draw_box: vẽ card + highlight. draw_text: vẽ chữ."""
    s = merged(style)
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    L = layout(text, W, H, s)
    if not L["lines"]:
        return im
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = L["box"]
    k = L["k"]
    if draw_box and s.get("box_on", True) and s["box_opacity"] > 0:
        d.rounded_rectangle([x0, y0, x1, y1], radius=s["radius"] * k,
                            fill=_hex(s["box_color"], s["box_opacity"]))
    col = s["text_color"]
    y = y0 + L["py"]
    items = []  # (x, baseline, piece)
    hls = []    # (xa, xb, top, bottom, color)
    for li, wl in enumerate(L["wlines"]):
        lw, lhh = L["widths"][li], L["heights"][li]
        if L["align"] == "left":
            x = x0 + L["px"]
        elif L["align"] == "right":
            x = x1 - L["px"] - lw
        else:
            x = (x0 + x1) / 2 - lw / 2
        base = y + lhh / 2 + L["base_shift"]
        prev_hl = None
        for wi, w in enumerate(wl):
            if wi:
                # khoảng trắng nằm trong highlight nếu 2 từ liền kề cùng màu highlight
                nxt = w["pieces"][0]["a"].get("hl") if w["pieces"] else None
                if prev_hl and nxt == prev_hl and hls:
                    hls[-1][1] = x + L["space_w"]
                x += L["space_w"]
            for p in w["pieces"]:
                hl = p["a"].get("hl")
                if hl:
                    pad = p["size"] * 0.14
                    top, bot = base - p["size"] * 0.80, base + p["size"] * 0.24
                    if hls and hls[-1][4] == hl and abs(hls[-1][1] - x) < 1:
                        hls[-1][1] = x + p["w"]
                        hls[-1][2] = min(hls[-1][2], top)
                        hls[-1][3] = max(hls[-1][3], bot)
                    else:
                        hls.append([x - pad, x + p["w"], top, bot, hl, pad])
                items.append((x, base, p))
                x += p["w"]
            prev_hl = w["pieces"][-1]["a"].get("hl") if w["pieces"] else None
        y += lhh
    if draw_box:
        for xa, xb, top, bot, c, pad in hls:
            d.rounded_rectangle([xa, top, xb + pad, bot], radius=(bot - top) * 0.22, fill=_hex(c))
    if draw_text:
        if s.get("shadow_on"):
            from PIL import ImageFilter
            sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            sd = ImageDraw.Draw(sh)
            sc = _hex(s.get("shadow_color", "#000000"), float(s.get("shadow_opacity", 0.75)))
            dx, dy = float(s.get("shadow_x", 0)) * k, float(s.get("shadow_y", 4)) * k
            for x, base, p in items:
                sd.text((x + dx, base + dy), p["t"], font=p["font"], fill=sc, anchor="ls")
            blur = float(s.get("shadow_blur", 10)) * k
            if blur > 0.3:
                sh = sh.filter(ImageFilter.GaussianBlur(blur / 2))
            im = Image.alpha_composite(im, sh)
            d = ImageDraw.Draw(im)
        for x, base, p in items:
            d.text((x, base), p["t"], font=p["font"], fill=_hex(p["a"].get("c") or col), anchor="ls")
    return im
