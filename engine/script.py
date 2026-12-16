"""Đọc file script (docx / txt / md / srt) và tách thành đoạn, câu, cue."""
from __future__ import annotations

import os
import re
import unicodedata
from typing import List

SENT_END = re.compile(r'(?<=[.!?…])["”’)]?\s+(?=["“‘(]?[A-ZÀ-Ỹ0-9-])')


def read_paragraphs(path: str) -> List[str]:
    ext = os.path.splitext(path)[1].lower()
    paras: List[str] = []
    if ext == ".docx":
        import docx  # python-docx
        d = docx.Document(path)
        for p in d.paragraphs:
            paras.append(p.text)
        for t in d.tables:  # script dạng bảng: lấy cột chữ dài nhất mỗi hàng
            for r in t.rows:
                cells = [c.text.strip() for c in r.cells]
                if cells:
                    paras.append(max(cells, key=len))
    elif ext == ".srt":
        txt = open(path, encoding="utf-8-sig").read()
        for block in re.split(r"\n\s*\n", txt):
            lines = [l for l in block.strip().splitlines()
                     if l.strip() and not re.match(r"^\d+$", l.strip()) and "-->" not in l]
            if lines:
                paras.append(" ".join(lines))
    else:
        txt = open(path, encoding="utf-8-sig").read()
        paras = re.split(r"\n", txt)
    out = []
    for p in paras:
        p = re.sub(r"\s+", " ", p).strip()
        if not p:
            continue
        p = re.sub(r"^[-–•*]\s+", "", p)  # bỏ gạch đầu dòng
        if ext != ".srt" and is_heading(p):      # SRT là lời thoại, không có tiêu đề: giữ mọi đoạn để 2 bản khớp số đoạn
            continue
        out.append(p)
    return out


def read_srt_times(path: str) -> List[tuple] | None:
    """Timecode (giây) của từng đoạn trong file SRT, cùng thứ tự với read_paragraphs(). Không phải SRT → None."""
    if not path or os.path.splitext(path)[1].lower() != ".srt":
        return None
    txt = open(path, encoding="utf-8-sig").read()
    out = []
    for block in re.split(r"\n\s*\n", txt):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", block)
        lines = [l for l in block.strip().splitlines()
                 if l.strip() and not re.match(r"^\d+$", l.strip()) and "-->" not in l]
        p = re.sub(r"^[-–•*]\s+", "", re.sub(r"\s+", " ", " ".join(lines)).strip())
        if not p:
            continue
        if not m:
            return None
        g = [int(x) for x in m.groups()]
        out.append((g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000, g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000))
    return out


def is_heading(p: str) -> bool:
    words = p.split()
    letters = [c for c in p if c.isalpha()]
    if not letters:
        return True
    upper = sum(1 for c in letters if c.isupper()) / len(letters)
    return len(words) <= 6 and upper > 0.9 and not p.endswith((".", "?", "!"))


def split_sentences(p: str) -> List[str]:
    parts = [s.strip() for s in SENT_END.split(p) if s.strip()]
    return parts or [p]


def split_cues(sentence: str, max_chars: int) -> List[str]:
    """Tách câu dài thành các cue <= max_chars, ưu tiên cắt ở dấu câu gần giữa."""
    s = sentence.strip()
    if len(s) <= max_chars:
        return [s]
    # điểm cắt ứng viên: sau , ; : và trước từ nối
    cands = []
    for m in re.finditer(r"[,;:](?=\s)", s):
        cands.append((m.end(), 0))
    for m in re.finditer(r"\s(?=(and|but|which|while|with|from|to|that|so|or|as|because|then|where|under|through|together)\b)", s):
        cands.append((m.start(), 1))
    mid = len(s) / 2
    best = None
    for pos, pen in cands:
        left, right = s[:pos].strip(), s[pos:].strip()
        if len(left) < 12 or len(right) < 12:
            continue
        score = abs(pos - mid) + pen * len(s) * 0.12
        if best is None or score < best[0]:
            best = (score, pos)
    if best is None:  # cắt ở khoảng trắng gần giữa
        sp = [m.start() for m in re.finditer(r"\s", s)]
        pos = min(sp, key=lambda x: abs(x - mid)) if sp else int(mid)
    else:
        pos = best[1]
    return split_cues(s[:pos].strip(), max_chars) + split_cues(s[pos:].strip(), max_chars)


def build_units(paras: List[str], max_chars: int):
    """Trả về list đoạn; mỗi đoạn là list câu; mỗi câu là list cue text."""
    return [[split_cues(s, max_chars) for s in split_sentences(p)] for p in paras]


# ---------- chuẩn hoá token cho việc khớp ----------
_NUM = re.compile(r"(?<=\d)[.,](?=\d{3}\b)")


def strip_accents(s: str) -> str:
    s = s.replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def tokens(text: str) -> List[str]:
    t = _NUM.sub("", text.lower())
    t = strip_accents(t)
    return re.findall(r"[a-z0-9]+", t)
