"""Khớp script với transcript để ra timing cho từng cue sub."""
from __future__ import annotations

import re

import bisect
from difflib import SequenceMatcher
from typing import List, Optional

from .script import build_units, split_sentences, tokens

VI_CHARS = set("ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ")


def guess_lang(paras: List[str]) -> str:
    txt = " ".join(paras).lower()
    n = sum(1 for c in txt if c in VI_CHARS)
    return "vi" if n > len(txt) * 0.01 else "en"


class TokenTimeline:
    """Script token -> thời gian, nội suy giữa các điểm neo khớp được."""

    def __init__(self, script_toks: List[str], words: List[dict]):
        asr_toks, asr_s, asr_e = [], [], []
        for w in words:
            for t in tokens(w["w"]):
                asr_toks.append(t)
                asr_s.append(w["s"])
                asr_e.append(w["e"])
        n = len(script_toks)
        self.n = n
        self.start = [None] * n
        self.end = [None] * n
        self.matched = [False] * n
        sm = SequenceMatcher(None, script_toks, asr_toks, autojunk=False)
        for a, b, size in sm.get_matching_blocks():
            # bỏ khớp lẻ 1 token phổ biến (dễ sai) trừ khi là số
            if size == 1 and not script_toks[a].isdigit() and len(script_toks[a]) < 4:
                continue
            for k in range(size):
                self.start[a + k] = asr_s[b + k]
                self.end[a + k] = asr_e[b + k]
                self.matched[a + k] = True
        anchors = [i for i in range(n) if self.matched[i]]
        self.ratio = len(anchors) / max(1, n)
        t0 = words[0]["s"] if words else 0.0
        t1 = words[-1]["e"] if words else 1.0
        for i in range(n):
            if self.matched[i]:
                continue
            j = bisect.bisect_left(anchors, i)
            prev_i = anchors[j - 1] if j > 0 else None
            next_i = anchors[j] if j < len(anchors) else None
            ta = self.end[prev_i] if prev_i is not None else t0
            tb = self.start[next_i] if next_i is not None else t1
            ia = prev_i if prev_i is not None else -1
            ib = next_i if next_i is not None else n
            f0 = (i - ia - 1 + 0.0) / max(1, ib - ia - 1)
            f1 = (i - ia + 0.0) / max(1, ib - ia - 1)
            self.start[i] = ta + (tb - ta) * f0
            self.end[i] = ta + (tb - ta) * f1

    def time_at(self, a: int, b: int, f: float) -> float:
        """Thời điểm tại phân số f (0..1) trong dải token [a, b)."""
        if b <= a:
            a, b = max(0, min(a, self.n - 1)), max(0, min(a, self.n - 1)) + 1
        x = a + f * (b - a)
        i = int(x)
        if i >= b:
            return self.end[b - 1]
        frac = x - i
        return self.start[i] + (self.end[i] - self.start[i]) * frac

    def conf(self, a: int, b: int) -> float:
        if b <= a:
            return 0.0
        return sum(self.matched[a:b]) / (b - a)


def _flatten(units):
    """units: para -> sentence -> cue. Trả list cue với chỉ số."""
    out = []
    for pi, para in enumerate(units):
        for si, sent in enumerate(para):
            for ci, cue in enumerate(sent):
                out.append({"text": cue, "para": pi, "sent": si, "cue": ci})
    return out


def align(target_paras: List[str], words: List[dict], max_chars: int,
          source_paras: Optional[List[str]] = None, vo_lang: Optional[str] = None) -> dict:
    units = build_units(target_paras, max_chars)
    cues = _flatten(units)
    tgt_lang = guess_lang(target_paras)
    mode = "direct"
    note = ""

    if source_paras:
        mode = "parallel"
    elif vo_lang and vo_lang != tgt_lang:
        mode = "translated"  # words đã là bản dịch Whisper sang tiếng Anh

    if mode in ("direct", "translated"):
        stoks, owner = [], []
        for idx, c in enumerate(cues):
            t = tokens(c["text"])
            stoks += t
            owner += [idx] * len(t)
        tl = TokenTimeline(stoks, words)
        ranges = {}
        for k, o in enumerate(owner):
            r = ranges.setdefault(o, [k, k + 1])
            r[1] = k + 1
        for idx, c in enumerate(cues):
            a, b = ranges.get(idx, (0, 0))
            if b > a:
                c["start"], c["end"] = tl.start[a], tl.end[b - 1]
                c["conf"] = tl.conf(a, b)
            else:
                c["start"] = c["end"] = None
                c["conf"] = 0.0
        note = f"Khớp {tl.ratio:.0%} token script với giọng đọc."
    else:
        # script nguồn (cùng ngôn ngữ giọng đọc), song song từng đoạn với sub
        src_units = [split_sentences(p) for p in source_paras]
        stoks = []
        para_rng, sent_rng = [], []
        for sents in src_units:
            pa = len(stoks)
            srs = []
            for s in sents:
                a = len(stoks)
                stoks += tokens(s)
                srs.append((a, len(stoks)))
            para_rng.append((pa, len(stoks)))
            sent_rng.append(srs)
        tl = TokenTimeline(stoks, words)
        same_count = len(source_paras) == len(target_paras)
        if not same_count:
            note = (f"Script nguồn có {len(source_paras)} đoạn, sub có {len(target_paras)} đoạn: "
                    f"khớp theo tỉ lệ vị trí, cần soát kỹ. ")
        total_chars = sum(len(p) for p in target_paras) or 1
        cum = [0]
        for p in target_paras:
            cum.append(cum[-1] + len(p))
        for pi, para in enumerate(units):
            sent_lens = [sum(len(c) + 1 for c in s) for s in para]
            plen = sum(sent_lens) or 1
            if same_count:
                sp = pi
            else:
                frac_mid = (cum[pi] + cum[pi + 1]) / 2 / total_chars
                sp = None
            for si, sent in enumerate(para):
                clens = [len(c) + 1 for c in sent]
                slen = sum(clens) or 1
                off = 0
                for ci, ctext in enumerate(sent):
                    f0 = off / slen
                    f1 = (off + clens[ci]) / slen
                    off += clens[ci]
                    c = next(x for x in cues if x["para"] == pi and x["sent"] == si and x["cue"] == ci)
                    if sp is not None and len(sent_rng[sp]) == len(para):
                        a, b = sent_rng[sp][si]
                        g0, g1 = f0, f1
                    elif sp is not None:
                        a, b = para_rng[sp]
                        before = sum(sent_lens[:si])
                        g0 = (before + f0 * sent_lens[si]) / plen
                        g1 = (before + f1 * sent_lens[si]) / plen
                    else:
                        a, b = 0, len(stoks)
                        before = cum[pi] + sum(sent_lens[:si]) * (cum[pi + 1] - cum[pi]) / plen
                        span = sent_lens[si] * (cum[pi + 1] - cum[pi]) / plen
                        g0 = (before + f0 * span) / total_chars
                        g1 = (before + f1 * span) / total_chars
                    c["start"] = tl.time_at(a, b, g0)
                    c["end"] = tl.time_at(a, b, g1)
                    c["conf"] = tl.conf(a, b)
        note += f"Khớp {tl.ratio:.0%} token script nguồn với giọng đọc."

    finalize(cues)
    for i, c in enumerate(cues):
        c["id"] = i + 1
    return {"mode": mode, "note": note, "cues": cues}


def finalize(cues: List[dict], min_dur: float = 0.9, tail: float = 0.25, close_gap: float = 0.45):
    # điền cue không có thời gian
    for i, c in enumerate(cues):
        if c.get("start") is None:
            prev_e = cues[i - 1]["end"] if i > 0 and cues[i - 1].get("end") is not None else 0.0
            c["start"], c["end"] = prev_e, prev_e + 2.0
    for i in range(1, len(cues)):  # thứ tự tăng dần
        if cues[i]["start"] < cues[i - 1]["start"] + 0.3:
            cues[i]["start"] = cues[i - 1]["start"] + 0.3
            cues[i]["end"] = max(cues[i]["end"], cues[i]["start"] + min_dur)
    for i, c in enumerate(cues):
        nxt = cues[i + 1]["start"] if i + 1 < len(cues) else None
        c["end"] = max(c["end"], c["start"] + min_dur)
        c["end"] += tail
        if nxt is not None:
            if c["end"] > nxt:
                c["end"] = max(c["start"] + 0.2, nxt)
            elif nxt - c["end"] < close_gap:
                c["end"] = nxt
        c["start"] = round(c["start"], 3)
        c["end"] = round(c["end"], 3)


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def cues_from_words(words: List[dict], max_chars: int, max_dur: float = 7.0, pause: float = 0.55,
                    fits=None) -> dict:
    """Không có script: chia transcript thành sub theo câu, chỗ ngắt hơi và giới hạn ký tự.
    fits(text) -> bool: chữ có nằm vừa 1 dòng không (đo bằng font thật); có fits thì mỗi sub chỉ 1 dòng."""
    ws = [w for w in words if w.get("w", "").strip()]
    cues, cur = [], []

    cjk = sum(1 for w in ws if CJK.search(w.get("w", ""))) > len(ws) * 0.5

    def text_of(lst):
        t = ("" if cjk else " ").join(w["w"].strip() for w in lst)
        for a, b in ((" ,", ","), (" .", "."), (" ?", "?"), (" !", "!"), (" :", ":"), (" ;", ";")):
            t = t.replace(a, b)
        return t.strip()

    def flush(lst):
        if not lst:
            return
        t = text_of(lst)
        if not t:
            return
        probs = [w.get("p", 1.0) for w in lst]
        conf = min(sum(probs) / len(probs), min(probs) + 0.3)
        cues.append({"text": t, "start": lst[0]["s"], "end": lst[-1]["e"], "conf": round(conf, 2), "para": 0})

    for i, w in enumerate(ws):
        if cur:
            gap = w["s"] - cur[-1]["e"]
            cur_txt = text_of(cur)
            nxt_txt = text_of(cur + [w])
            too_long = len(nxt_txt) > (max_chars * 0.45 if cjk else max_chars) \
                or w["e"] - cur[0]["s"] > max_dur or (fits is not None and not fits(nxt_txt))
            sent_end = cur_txt[-1:] in ".?!…。？！" and len(cur_txt) >= (8 if cjk else 18)
            breath = gap >= pause and len(cur_txt) >= (6 if cjk else 14)
            if too_long:
                # lùi về dấu phẩy gần nhất nếu nó nằm sau 40% cue
                cut = None
                for j in range(len(cur) - 1, 0, -1):
                    if cur[j - 1]["w"].strip()[-1:] in ",;:，；：、" and len(text_of(cur[:j])) >= 0.4 * len(cur_txt):
                        cut = j
                        break
                if cut:
                    flush(cur[:cut])
                    cur = cur[cut:]
                else:
                    flush(cur)
                    cur = []
            elif sent_end or breath:
                flush(cur)
                cur = []
        cur.append(w)
    flush(cur)
    finalize(cues)
    for i, c in enumerate(cues):
        c["id"] = i + 1
    low = sum(1 for c in cues if c["conf"] < 0.45)
    return {"mode": "transcript", "note": f"Tự transcript {len(cues)} sub từ giọng đọc, {low} sub nghe không chắc cần soát.",
            "cues": cues}


# ---------------- ép mỗi sub nằm trên 1 dòng ----------------
def _chunks_one_line(words: List[str], fits) -> Optional[List[List[str]]]:
    """Chia danh sách từ thành ít đoạn nhất mà đoạn nào cũng vừa 1 dòng, độ dài các đoạn cân nhau."""
    if not words:
        return None
    # số đoạn tối thiểu theo cách nhồi tham lam
    n, cur = 1, []
    for w in words:
        if cur and not fits(" ".join(cur + [w])):
            n += 1
            cur = [w]
        else:
            cur.append(w)
    if any(not fits(w) for w in words):
        return None  # 1 từ đã dài hơn 1 dòng
    # chia cân theo số ký tự, nếu không vừa thì tăng số đoạn
    total = sum(len(w) + 1 for w in words)
    for k in range(n, n + 4):
        out, acc, target, cur = [], 0, total / k, []
        for i, w in enumerate(words):
            cur.append(w)
            acc += len(w) + 1
            left_words, left_chunks = len(words) - i - 1, k - len(out) - 1
            if left_chunks > 0 and (acc >= target * (len(out) + 1) or left_words == left_chunks):
                out.append(cur)
                cur = []
        if cur:
            out.append(cur)
        if len(out) == k and all(fits(" ".join(c)) for c in out):
            return out
    # dự phòng: tham lam
    out, cur = [], []
    for w in words:
        if cur and not fits(" ".join(cur + [w])):
            out.append(cur)
            cur = [w]
        else:
            cur.append(w)
    out.append(cur)
    return out


def split_one_line(cues: List[dict], fits, next_id=None) -> dict:
    """Tách sub đang 2 dòng trở lên thành nhiều sub 1 dòng; thời gian chia theo số ký tự.
    Sub có định dạng từng chữ ({…|…}) được giữ nguyên."""
    out, n_split, n_skip = [], 0, 0
    nid = next_id or (max([int(c.get("id", 0)) for c in cues if str(c.get("id", "")).isdigit()] or [0]) + 1)
    for c in cues:
        text = c.get("text", "")
        if not text.strip() or fits(text.replace("\n", " ")):
            out.append(c)
            continue
        if "{" in text:
            n_skip += 1
            out.append(c)
            continue
        cjk = bool(CJK.search(text))
        words = list(text.replace("\n", "")) if cjk else text.replace("\n", " ").split()
        join = "" if cjk else " "
        parts = _chunks_one_line(words, lambda t: fits(t.replace(" ", "") if cjk else t))
        if not parts or len(parts) < 2:
            n_skip += 1
            out.append(c)
            continue
        texts = [join.join(pw) if not cjk else "".join(pw) for pw in parts]
        weights = [max(1, len(t)) for t in texts]
        tot, dur = sum(weights), c["end"] - c["start"]
        src_words = (c.get("src") or "").split()
        t0, acc_w = c["start"], 0
        for k, t in enumerate(texts):
            acc_w += weights[k]
            t1 = c["end"] if k == len(texts) - 1 else round(c["start"] + dur * acc_w / tot, 3)
            nc = dict(c)
            nc.update(text=t, start=round(t0, 3), end=t1)
            if k:
                nc["id"] = nid
                nid += 1
            if src_words:
                a = round(len(src_words) * (acc_w - weights[k]) / tot)
                b = round(len(src_words) * acc_w / tot)
                nc["src"] = " ".join(src_words[a:b])
            out.append(nc)
            t0 = t1
        n_split += 1
    return {"cues": out, "split": n_split, "skipped": n_skip}
