"""Định dạng từng chữ trong sub.

Cú pháp lưu trong text: {thuộc_tính|chữ}. Thuộc tính cách nhau bằng dấu cách:
  c=#f4c430   màu chữ
  s=1.3       cỡ chữ (hệ số so với cỡ chung)
  b           đậm
  hl=#e63946  highlight (nền sau chữ)
Ví dụ: "From the {c=#f4c430 b|Mekong Delta}, long lines…"
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

SPAN = re.compile(r"\{([^|{}]*)\|([^{}]*)\}")


def parse_attrs(a: str) -> Dict[str, object]:
    out: Dict[str, object] = {}
    for tok in a.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            if k == "s":
                try:
                    out["s"] = max(0.3, min(4.0, float(v)))
                except ValueError:
                    pass
            elif k in ("c", "hl") and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                out[k] = v.lower()
        elif tok == "b":
            out["b"] = True
    return out


def runs(text: str) -> List[Tuple[str, dict]]:
    """[(chuỗi, thuộc tính)] theo thứ tự."""
    out, pos = [], 0
    for m in SPAN.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], {}))
        out.append((m.group(2), parse_attrs(m.group(1))))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], {}))
    return [(t, a) for t, a in out if t]


def plain(text: str) -> str:
    return "".join(t for t, _ in runs(text))


def has_markup(text: str) -> bool:
    return bool(SPAN.search(text))


def words(text: str) -> List[List[Tuple[str, dict]]]:
    """Tách thành 'từ'. Mỗi từ là list mảnh (chuỗi, thuộc tính); '\\n' là 1 từ riêng [('\\n', {})]."""
    out: List[List[Tuple[str, dict]]] = []
    cur: List[Tuple[str, dict]] = []
    for t, a in runs(text):
        buf = ""
        for ch in t:
            if ch in " \t\n":
                if buf:
                    cur.append((buf, a))
                    buf = ""
                if cur:
                    out.append(cur)
                    cur = []
                if ch == "\n":
                    out.append([("\n", {})])
            else:
                buf += ch
        if buf:
            cur.append((buf, a))
    if cur:
        out.append(cur)
    return out


def word_text(w) -> str:
    return "".join(t for t, _ in w)
