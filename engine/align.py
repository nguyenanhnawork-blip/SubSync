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
def _chunks_one_line(words: List[str], fits, min_k: int = 1) -> Optional[List[List[str]]]:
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
    n = max(n, min(min_k, max(1, len(words) // 3)))   # mỗi đoạn ít nhất ~3 từ
    # chia cân theo số ký tự, nếu không vừa thì tăng số đoạn
    total = sum(len(w) + 1 for w in words)
    cum, acc = [], 0
    for w in words:
        acc += len(w) + 1
        cum.append(acc)
    for k in range(n, n + 4):
        if k > len(words):
            break
        avg, cuts, last = total / k, [], -1
        for j in range(1, k):                  # chỗ cắt: gần mốc chia đều, ưu tiên sau dấu câu
            T = avg * j
            best, best_sc = None, 1e9
            for i in range(last + 1, len(words) - (k - j)):
                d = abs(cum[i] - T) / avg
                if d > 0.35:
                    continue
                sc = d - (0.3 if re.search(r"[,.;:?!…，。；：？！]$", words[i]) else 0)
                if sc < best_sc:
                    best, best_sc = i, sc
            if best is None:
                best = min(range(last + 1, len(words) - (k - j)), key=lambda i: abs(cum[i] - T))
            cuts.append(best)
            last = best
        out, a = [], 0
        for c in cuts + [len(words) - 1]:
            out.append(words[a:c + 1])
            a = c + 1
        if all(out) and all(fits(" ".join(c)) for c in out):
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


def split_one_line(cues: List[dict], fits, next_id=None, max_dur: Optional[float] = None) -> dict:
    """Tách sub đang 2 dòng trở lên (hoặc dài hơn max_dur giây) thành nhiều sub 1 dòng ngắn hơn;
    thời gian chia theo số ký tự. Sub có định dạng từng chữ ({…|…}) được giữ nguyên."""
    import math
    out, n_split, n_skip = [], 0, 0
    nid = next_id or (max([int(c.get("id", 0)) for c in cues if str(c.get("id", "")).isdigit()] or [0]) + 1)
    for c in cues:
        text = c.get("text", "")
        dur0 = c["end"] - c["start"]
        min_k = math.ceil(dur0 / max_dur - 0.15) if max_dur else 1
        if not text.strip() or (fits(text.replace("\n", " ")) and min_k <= 1):
            out.append(c)
            continue
        if "{" in text:
            n_skip += 1
            out.append(c)
            continue
        cjk = bool(CJK.search(text))
        words = list(text.replace("\n", "")) if cjk else text.replace("\n", " ").split()
        join = "" if cjk else " "
        parts = _chunks_one_line(words, lambda t: fits(t.replace(" ", "") if cjk else t), min_k)
        if not parts or len(parts) < 2:
            n_skip += 1
            out.append(c)
            continue
        texts = [join.join(pw) if not cjk else "".join(pw) for pw in parts]
        weights = [max(1, len(t)) for t in texts]
        tot, dur = sum(weights), c["end"] - c["start"]
        src_words = (c.get("src") or "").split()
        alt_words = (c.get("alt") or "").split()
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
            if alt_words:
                a = round(len(alt_words) * (acc_w - weights[k]) / tot)
                b = round(len(alt_words) * acc_w / tot)
                nc["alt"] = " ".join(alt_words[a:b])
            out.append(nc)
            t0 = t1
        n_split += 1
    return {"cues": out, "split": n_split, "skipped": n_skip}


# ---------------- song ngữ có sẵn 2 transcript song song EN + VIE ----------------
def snap_to_times(cues: List[dict], times: List[tuple] | None, tol: float = 0.8) -> tuple:
    """Script là SRT đã có timecode từng đoạn: đoạn nào app canh lệch quá tol giây so với timecode
    thì đặt lại sub của đoạn đó vào đúng khung giờ trong SRT (chia theo độ dài chữ). Trả (cues, số đoạn đã sửa)."""
    if not times or not cues:
        return cues, 0
    by = {}
    for c in cues:
        by.setdefault(c.get("para"), []).append(c)
    fixed = 0
    for pi, cs in by.items():
        if pi is None or not (0 <= pi < len(times)):
            continue
        ts, te = times[pi]
        if te <= ts:
            continue
        cs.sort(key=lambda c: c["start"])
        if abs(cs[0]["start"] - ts) <= tol and abs(cs[-1]["end"] - te) <= 2 * tol:
            continue
        fixed += 1
        lens = [max(1, len(c["text"])) for c in cs]
        tot, acc = sum(lens), 0
        for c, ln in zip(cs, lens):
            c["start"] = round(ts + (te - ts) * acc / tot, 3)
            acc += ln
            c["end"] = round(ts + (te - ts) * acc / tot, 3)
    out = sorted(cues, key=lambda c: c["start"])
    for i in range(1, len(out)):
        if out[i]["start"] < out[i - 1]["end"]:
            out[i - 1]["end"] = max(out[i - 1]["start"] + 0.2, out[i]["start"])
    return out, fixed


def _keep_para_order(cues: List[dict]) -> List[dict]:
    """Hai nhóm (người nói Việt / người nói Anh) được canh riêng, nên câu không nghe thấy của nhóm này có thể
    bị đặt chen vào giữa khúc của nhóm kia (vd. đoạn 32 nhảy lên trước đoạn 28). Giữ đúng thứ tự đoạn:
    sub nằm sai thứ tự được dời về đúng chỗ của đoạn mình, sub bị ép quá ngắn thì giãn ra lấp chỗ trống."""
    if not cues:
        return cues
    cues = sorted(cues, key=lambda c: (c["start"], c["para"]))
    # dãy con dài nhất có số đoạn không giảm theo thời gian = các sub đúng chỗ
    n = len(cues)
    import bisect
    tails, tails_i, prev = [], [], [-1] * n
    for i, c in enumerate(cues):
        k = bisect.bisect_right(tails, c["para"])
        if k == len(tails):
            tails.append(c["para"]); tails_i.append(i)
        else:
            tails[k] = c["para"]; tails_i[k] = i
        prev[i] = tails_i[k - 1] if k else -1
    keep, i = set(), tails_i[-1] if tails_i else -1
    while i >= 0:
        keep.add(i); i = prev[i]
    good = [c for i, c in enumerate(cues) if i in keep]
    bad = [c for i, c in enumerate(cues) if i not in keep]
    for c in bad:                             # đặt lại sub lạc: ngay trước / sau các sub cùng đoạn, hoặc vào khe giữa 2 đoạn kề
        same = [g for g in good if g["para"] == c["para"]]
        before = [g for g in good if g["para"] < c["para"]]
        after = [g for g in good if g["para"] > c["para"]]
        lo = max((g["end"] for g in before), default=0.0)
        hi = min((g["start"] for g in after), default=lo + 30.0)
        if same:
            lo = max(lo, min(g["start"] for g in same) - 6.0)
            hi = min(hi, max(g["end"] for g in same) + 6.0)
        c["conf"] = 0.0
        c["_float"] = True
        c["start"], c["end"] = lo, hi        # tạm: chia lại thời gian ở dưới
        good.append(c)
    good.sort(key=lambda c: (c["para"], c["start"]))
    # sub cùng đoạn liền nhau: sub lạc lấy chỗ trống quanh nó trong khoảng [lo, hi]
    out = []
    for c in good:
        out.append(c)
    out.sort(key=lambda c: (c["para"], c.get("_float", False) and 1 or 0, c["start"]))
    out.sort(key=lambda c: c["para"])
    # chia lại thời gian cho các nhóm sub lạc: chiếm khe trống giữa sub đứng trước và sub đứng sau
    i = 0
    while i < len(out):
        if not out[i].get("_float"):
            i += 1
            continue
        j = i
        while j < len(out) and out[j].get("_float"):
            j += 1
        a = out[i - 1]["end"] if i > 0 else out[i]["start"]
        b = out[j]["start"] if j < len(out) else out[i]["end"]
        if b - a < 0.4 * (j - i):             # không có khe: lấy bớt của sub đứng trước / sau
            b = max(b, a + 1.2 * (j - i))
        lens = [max(1, len(out[k]["text"])) for k in range(i, j)]
        tot, acc = sum(lens), 0
        for k, ln in zip(range(i, j), lens):
            out[k]["start"] = a + (b - a) * acc / tot
            acc += ln
            out[k]["end"] = a + (b - a) * acc / tot
            out[k].pop("_float", None)
        i = j
    # chồng lấn: cắt sub trước; sub bị ép quá ngắn (< 0.06s/ký tự) thì giãn ra lấp khe phía sau
    for i in range(1, len(out)):
        if out[i]["start"] < out[i - 1]["end"]:
            out[i - 1]["end"] = max(out[i - 1]["start"] + 0.2, out[i]["start"])
            if out[i]["start"] < out[i - 1]["end"]:
                out[i]["start"] = out[i - 1]["end"]
                out[i]["end"] = max(out[i]["end"], out[i]["start"] + 0.2)
    for i, c in enumerate(out):
        nxt = out[i + 1]["start"] if i + 1 < len(out) else c["end"] + 3.0
        need = 0.06 * len(c["text"])
        if c["end"] - c["start"] < need and nxt > c["end"]:
            c["end"] = min(nxt, c["start"] + max(need, 1.0))
    return [c for c in out if c["end"] - c["start"] > 0.05]


def align_bilingual(en_paras: List[str], vi_paras: List[str], words: List[dict], max_chars: int,
                    times: List[tuple] | None = None) -> dict:
    """2 transcript dịch song song (đoạn i của EN = đoạn i của VIE), giọng nói lẫn Việt + Anh.
    words: từ của transcript song ngữ, mỗi từ có "lang".
    Đoạn nói tiếng Việt -> sub ENG lấy chữ từ bản EN; đoạn nói tiếng Anh -> sub VIE lấy chữ từ bản VIE."""
    if len(en_paras) != len(vi_paras):
        raise ValueError(f"Transcript EN có {len(en_paras)} đoạn, VIE có {len(vi_paras)} đoạn. "
                         f"Hai file cần chia đoạn giống nhau (đoạn 1 khớp đoạn 1…).")
    w_vi = [w for w in words if w.get("lang") == "vi"]
    w_en = [w for w in words if w.get("lang") != "vi"]

    def para_conf(paras, ws):
        toks, rng = [], []
        for p in paras:
            a = len(toks)
            toks += tokens(p)
            rng.append((a, len(toks)))
        tl = TokenTimeline(toks, ws) if ws and toks else None
        return [tl.conf(a, b) if tl else 0.0 for a, b in rng]

    c_vi, c_en = para_conf(vi_paras, w_vi), para_conf(en_paras, w_en)
    n = len(en_paras)
    conf = [max(c_vi[i], c_en[i]) for i in range(n)]
    spoken = [None] * n
    for i in range(n):
        if max(c_vi[i], c_en[i]) >= 0.15 and abs(c_vi[i] - c_en[i]) >= 0.05:
            spoken[i] = "vi" if c_vi[i] > c_en[i] else "en"
    if times and len(times) == n:            # đoạn không rõ mà script có timecode: xem trong khung giờ đó nghe ra tiếng gì
        for i in range(n):
            if spoken[i] is None:
                ts, te = times[i]
                ls = [w.get("lang") for w in words if ts - 0.2 <= (w["s"] + w["e"]) / 2 <= te + 0.2]
                if len(ls) >= 3:
                    spoken[i] = "vi" if ls.count("vi") * 2 > len(ls) else "en"
    for i in range(n):                       # còn lại: theo đoạn kề gần nhất (hai bên bằng nhau → đoạn trước, cùng người nói tiếp)
        if spoken[i] is None:
            near = [(abs(j - i), j > i, spoken[j]) for j in range(n) if spoken[j]]
            spoken[i] = min(near)[2] if near else "vi"

    cues, info = [], {}
    for lang, ws, tgt_all, src_all, track in (("vi", w_vi, en_paras, vi_paras, "en"),
                                              ("en", w_en, vi_paras, en_paras, "vi")):
        idx = [i for i in range(n) if spoken[i] == lang and tgt_all[i].strip()]
        info[lang] = len(idx)
        if not idx or not ws:
            continue
        res = align([tgt_all[i] for i in idx], ws, max_chars, [src_all[i] for i in idx], lang)
        # bản ngôn ngữ còn lại cho từng sub (để toggle ENG ⇄ VIE đổi luôn chữ): cắt đoạn nguồn theo tỉ lệ chữ
        alt_of = {}
        by_para = {}
        for k, c in enumerate(res["cues"]):
            by_para.setdefault(c["para"], []).append(k)
        for pi, ks in by_para.items():
            src_words = src_all[idx[pi]].split()
            lens = [max(1, len(res["cues"][k]["text"])) for k in ks]
            tot, acc = sum(lens), 0
            for k, ln in zip(ks, lens):
                a = round(len(src_words) * acc / tot)
                acc += ln
                b = round(len(src_words) * acc / tot)
                alt_of[k] = " ".join(src_words[a:b])
        for k, c in enumerate(res["cues"]):
            heard = [w["w"].strip() for w in ws if c["start"] - 0.05 <= (w["s"] + w["e"]) / 2 <= c["end"] + 0.05]
            cues.append({"start": c["start"], "end": c["end"], "text": c["text"], "conf": round(c.get("conf", 0), 2),
                         "para": idx[c["para"]], "track": track, "src_lang": lang,
                         "src": " ".join(heard), "alt": alt_of.get(k, "")})
    cues = _keep_para_order(cues)
    for i, c in enumerate(cues, 1):
        c["id"] = i
    n_untr = 0
    for c in cues:                           # sub VIE mà chữ vẫn là tiếng Anh: transcript VIE chưa dịch câu này
        if c["track"] == "vi" and guess_lang([c["text"]]) != "vi":
            c["conf"] = 0.0
            n_untr += 1
    note = (f"{n} đoạn: {info.get('vi', 0)} đoạn người nói tiếng Việt → sub ENG, "
            f"{info.get('en', 0)} đoạn người nói tiếng Anh → sub VIE.")
    if n_untr:
        note += (f" {n_untr} sub VIE vẫn là chữ tiếng Anh (transcript VIE giữ nguyên lời gốc): "
                 f"đã đánh dấu \"Cần soát\" để dịch.")
    # thời gian từng đoạn + khoảng trống quanh đoạn khớp kém (để nghe lại)
    span = {}
    for c in cues:
        a, b = span.get(c["para"], (c["start"], c["end"]))
        span[c["para"]] = (min(a, c["start"]), max(b, c["end"]))
    weak = []
    for i in range(n):
        if conf[i] >= 0.35 or not (en_paras[i].strip() and vi_paras[i].strip()):
            continue
        prev = [span[j][1] for j in range(i - 1, -1, -1) if j in span and conf[j] >= 0.35][:1]
        nxt = [span[j][0] for j in range(i + 1, n) if j in span and conf[j] >= 0.35][:1]
        a = prev[0] if prev else 0.0
        b = nxt[0] if nxt else (span[i][1] + 5.0 if i in span else a + 10.0)
        if times and len(times) == n:        # có timecode: chỉ nghe lại đúng khung giờ của đoạn, không lấn sang đoạn kề
            a, b = times[i][0] - 0.3, times[i][1] + 0.3
        if b - a > 0.5:
            if weak and a <= weak[-1]["e"] + 0.5:
                weak[-1]["e"] = max(weak[-1]["e"], b)
                weak[-1]["paras"].append(i)
            else:
                weak.append({"s": a, "e": b, "paras": [i]})
    return {"cues": cues, "spoken": spoken, "conf": conf, "weak": weak, "note": note}


def bilingual_score(paras_en, paras_vi, idx, words) -> float:
    """Khớp tốt cỡ nào giữa các đoạn idx (bản cùng ngôn ngữ với từng từ) và words."""
    vi_t = [t for i in idx for t in tokens(paras_vi[i])]
    en_t = [t for i in idx for t in tokens(paras_en[i])]
    w_vi = [w for w in words if w.get("lang") == "vi"]
    w_en = [w for w in words if w.get("lang") != "vi"]
    m = 0
    if vi_t and w_vi:
        m += sum(TokenTimeline(vi_t, w_vi).matched)
    if en_t and w_en:
        m += sum(TokenTimeline(en_t, w_en).matched)
    return m / max(1, min(len(vi_t), len(en_t)) if vi_t and en_t else len(vi_t) + len(en_t))


def regions_from_cues(cues: List[dict], join_gap: float = 3.0) -> List[dict]:
    """Khúc VIE = các sub track "vi" liền nhau (không có sub ENG chen giữa)."""
    regions, last_track = [], None
    for c in sorted(cues, key=lambda c: c["start"]):
        if c.get("track") == "vi":
            if regions and last_track == "vi" and c["start"] - regions[-1]["e"] < join_gap:
                regions[-1]["e"] = round(c["end"], 3)
            else:
                regions.append({"s": round(c["start"], 3), "e": round(c["end"], 3), "lang": c.get("src_lang", "en")})
        last_track = c.get("track")
    return regions
