"""Dời sub từ clip cũ sang clip mới (đã cắt/chèn/đổi nhịp) bằng cách so 2 transcript."""
from __future__ import annotations

import bisect
from difflib import SequenceMatcher
from typing import List

from .script import tokens


def _tok_times(words: List[dict]):
    toks, times = [], []
    for w in words:
        for t in tokens(w["w"]):
            toks.append(t)
            times.append(float(w["s"]))
    return toks, times


def anchors(old_words: List[dict], new_words: List[dict]):
    """Các cặp (thời điểm cũ, thời điểm mới) của những đoạn lời khớp nhau, tăng dần."""
    ot, os_ = _tok_times(old_words)
    nt, ns = _tok_times(new_words)
    sm = SequenceMatcher(None, ot, nt, autojunk=False)
    pairs = []
    for a, b, size in sm.get_matching_blocks():
        if size < 3:          # bỏ khớp lẻ tẻ, dễ sai
            continue
        for k in range(size):
            pairs.append((os_[a + k], ns[b + k]))
    pairs.sort()
    out = []
    for o, n in pairs:        # giữ đơn điệu
        if not out or (o > out[-1][0] and n > out[-1][1]):
            out.append((o, n))
    ratio = len(out) / max(1, len(ot))
    return out, ratio, os_


def remap(cues: List[dict], pairs, new_duration: float, fps: float = 25.0, old_times=None) -> dict:
    if len(pairs) < 2:
        raise RuntimeError("Hai bản clip gần như không có lời đọc trùng nhau, không dời sub tự động được.")
    olds = [p[0] for p in pairs]

    def local(t):
        """Ánh xạ t (cũ) -> mới bằng độ lệch của mốc gần nhất bên trái (giữ nguyên độ dài đoạn)."""
        i = bisect.bisect_right(olds, t) - 1
        if i < 0:
            i = 0
        return t + (pairs[i][1] - pairs[i][0])

    out, moved, review = [], 0, 0
    for c in cues:
        s, e = float(c["start"]), float(c["end"])
        lo, hi = bisect.bisect_left(olds, s), bisect.bisect_right(olds, e)
        inside = pairs[lo:hi]
        ns = local(s)
        ne = ns + (e - s)
        conf = 1.0
        if inside:
            # dùng mốc khớp trong sub để đặt đầu/cuối chính xác
            g0, g1 = inside[0][0] - s, e - inside[-1][0]
            ns = inside[0][1] - (g0 if g0 < 0.7 else 0.15)
            ne = inside[-1][1] + (g1 if g1 < 1.2 else 0.4)
            span_old, span_new = inside[-1][0] - inside[0][0], inside[-1][1] - inside[0][1]
            if span_old > 0.5 and abs(span_new - span_old) > 0.6:
                conf = 0.3          # có cắt/chèn ngay trong câu
            if old_times:
                n_old = bisect.bisect_right(old_times, e) - bisect.bisect_left(old_times, s)
                if n_old and len(inside) / n_old < 0.6:
                    conf = 0.3      # phần lớn lời của sub không còn trong bản mới
        else:
            conf = 0.3              # đoạn này không nghe thấy lời khớp (có thể đã bị cắt)
        if ne - ns < 0.3:
            ne = ns + max(0.6, e - s)
            conf = min(conf, 0.3)
        nc = dict(c)
        nc["start"], nc["end"] = round(max(0.0, ns), 3), round(min(new_duration, ne), 3)
        if nc["end"] - nc["start"] < 2 / fps:
            nc["end"] = min(new_duration, nc["start"] + 0.6)
            conf = 0.3
        if abs(nc["start"] - s) > 1 / fps:
            moved += 1
        if conf < 0.45:
            review += 1
        nc["conf"] = conf
        out.append(nc)
    out.sort(key=lambda c: c["start"])
    for i in range(len(out) - 1):          # không chồng nhau
        if out[i]["end"] > out[i + 1]["start"]:
            out[i]["end"] = max(out[i]["start"] + 2 / fps, out[i + 1]["start"])
    return {"cues": out, "moved": moved, "review": review}
