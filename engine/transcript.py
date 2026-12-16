"""Tạo 2 transcript song song (ENG + VIE) từ giọng nói: Whisper nghe, Claude sửa lỗi nghe và dịch.

Đoạn i của bản ENG và bản VIE cùng nội dung, cùng timecode, nên dùng thẳng làm Script ENG / Script VIE
cho bước dựng sub song ngữ.
"""
from __future__ import annotations

import json
import os
import re
from typing import Callable, List

MODEL = "claude-opus-5-5"
CHUNK = 120                      # số đoạn mỗi lần gửi Claude (clip dài thì chia nhiều lần)

SYSTEM = """Bạn là biên tập viên phụ đề cho phim doanh nghiệp / phim tài liệu tại Việt Nam.
Bạn nhận các đoạn lời thoại do máy nghe (Whisper) chép ra, có thể sai chính tả, sai dấu, nghe nhầm từ,
hoặc lẫn câu bịa khi chỉ có nhạc nền. Mỗi đoạn có ngôn ngữ người nói ("vi", "en", "zh"…).

Với mỗi đoạn, trả về:
- "vi": lời tiếng Việt. Người nói tiếng Việt: chép lại đúng lời họ nói (verbatim), chỉ sửa lỗi nghe/chính tả/dấu
  câu, giữ cách nói tự nhiên, không viết lại câu. Người nói tiếng khác: dịch sang tiếng Việt tự nhiên, gọn, dùng được làm phụ đề.
- "en": lời tiếng Anh. Người nói tiếng Anh: chép lại đúng lời (verbatim), chỉ sửa lỗi nghe. Người nói tiếng khác:
  dịch sang tiếng Anh tự nhiên, gọn, dùng được làm phụ đề.
- "speaker_lang": ngôn ngữ người nói thật sự ("vi", "en", "zh"…), sửa lại nếu máy đoán sai.
- "skip": true nếu đoạn là câu bịa / không phải lời thoại (vd. "Hãy subscribe kênh…", lời bài hát nền, chữ lặp vô nghĩa);
  khi đó "vi" và "en" để trống.

Quy tắc:
- Giữ nguyên số đoạn và thứ tự, mỗi "i" đúng một kết quả. Không gộp, không tách đoạn.
- Dùng các đoạn trước/sau để hiểu ngữ cảnh, đoán đúng tên riêng, tên dự án, thuật ngữ kỹ thuật.
- Tên riêng, tên công ty, tên dự án viết thống nhất trong cả bài.
- Số liệu, đơn vị giữ chính xác như lời nói."""

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "i": {"type": "integer"},
                    "speaker_lang": {"type": "string"},
                    "vi": {"type": "string"},
                    "en": {"type": "string"},
                    "skip": {"type": "boolean"},
                },
                "required": ["i", "speaker_lang", "vi", "en", "skip"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


def segments_from_words(words: List[dict], max_len: float = 9.0, pause: float = 0.9) -> List[dict]:
    """Chia từ thành đoạn: đổi ngôn ngữ, ngừng lâu, hết câu (khi đoạn đã ≥ 2.5s) hoặc dài quá max_len."""
    segs, cur = [], []

    def flush():
        if cur:
            segs.append({"s": cur[0]["s"], "e": cur[-1]["e"], "lang": max(set(w.get("lang", "vi") for w in cur),
                                                                         key=[w.get("lang", "vi") for w in cur].count),
                         "text": " ".join(w["w"].strip() for w in cur if w["w"].strip())})
            cur.clear()

    for w in sorted(words, key=lambda w: w["s"]):
        if cur:
            last = cur[-1]
            dur = last["e"] - cur[0]["s"]
            if (w.get("lang") != last.get("lang") or w["s"] - last["e"] >= pause or dur >= max_len
                    or (dur >= 2.0 and re.search(r"[.!?。！？]$", last["w"].strip()))):
                flush()
        cur.append(w)
    flush()
    return [s for s in segs if s["text"]]


CHAT_FORMAT = """
Trả lời DUY NHẤT 1 khối code ```json, không giải thích gì thêm, đúng dạng:
{"items": [{"i": 1, "speaker_lang": "vi", "vi": "…", "en": "…", "skip": false}, …]}
Phải có đủ mọi "i" từ 1 đến {n}, đúng thứ tự."""


def chat_prompt(segs: List[dict], notes: str = "") -> str:
    """Prompt để dán vào Claude chat (claude.ai): hướng dẫn + lời thoại máy nghe được."""
    data = [{"i": k + 1, "lang": s["lang"], "start": round(s["s"], 1), "text": s["text"]} for k, s in enumerate(segs)]
    parts = [SYSTEM, CHAT_FORMAT.replace("{n}", str(len(segs)))]
    if notes:
        parts.append("Ghi chú của người dùng (tên riêng, thuật ngữ…):\n" + notes)
    parts.append(f"Lời thoại ({len(segs)} đoạn):\n```json\n" + json.dumps(data, ensure_ascii=False, indent=0) + "\n```")
    return "\n\n".join(parts)


def parse_reply(segs: List[dict], text: str) -> List[dict]:
    """Đọc kết quả người dùng dán từ Claude chat → danh sách đoạn {s, e, speaker_lang, vi, en}."""
    blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, re.S) or [text]
    items = []
    for t in blocks:                          # dán nhiều phần (Claude trả 2 lần) cũng được
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b < a:
            continue
        try:
            data = json.loads(t[a:b + 1])
        except json.JSONDecodeError as e:
            raise ValueError(f"Kết quả bị thiếu hoặc lỗi định dạng (có thể Claude trả chưa hết): {e.msg}.")
        items += data.get("items", []) if isinstance(data, dict) else data
    if not items:
        raise ValueError("Không thấy kết quả JSON. Hãy copy cả khối code Claude trả về.")
    by_i = {int(it.get("i", 0)): it for it in items if isinstance(it, dict)}
    missing = [k + 1 for k in range(len(segs)) if k + 1 not in by_i]
    if missing:
        raise ValueError(f"Kết quả thiếu {len(missing)} đoạn (vd. đoạn {missing[0]}). "
                         f"Nhắn Claude \"trả tiếp phần còn lại\" rồi dán cả 2 phần, hoặc copy lại cho đủ.")
    out = []
    for k, s in enumerate(segs):
        it = by_i[k + 1]
        vi, en = (it.get("vi") or "").strip(), (it.get("en") or "").strip()
        if it.get("skip") or not (vi and en):
            continue
        out.append({"s": s["s"], "e": s["e"], "speaker_lang": it.get("speaker_lang") or s["lang"], "vi": vi, "en": en})
    if not out:
        raise ValueError("Kết quả không có đoạn nào.")
    return out


def make_client(api_key: str | None):
    import anthropic
    return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()


def _ask(client, segs: List[dict], start: int, notes: str, context_before: List[dict]) -> List[dict]:
    payload = {
        "ghi_chu_cua_nguoi_dung": notes or "",
        "doan_truoc_de_hieu_ngu_canh": [{"lang": s["lang"], "text": s["text"]} for s in context_before],
        "doan_can_xu_ly": [{"i": start + k, "lang": s["lang"], "start": round(s["s"], 1), "text": s["text"]}
                           for k, s in enumerate(segs)],
    }
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=SYSTEM,
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude từ chối xử lý đoạn này.")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Câu trả lời của Claude bị cắt (quá dài).")
    text = next(b.text for b in msg.content if b.type == "text")
    items = {it["i"]: it for it in json.loads(text)["items"]}
    out = []
    for k in range(len(segs)):
        it = items.get(start + k)
        if it is None:
            raise RuntimeError(f"Claude trả thiếu đoạn {start + k + 1}.")
        out.append(it)
    return out


def build(words: List[dict], api_key: str | None, notes: str = "", log: Callable = print,
          progress: Callable = lambda x: None) -> List[dict]:
    """Trả về danh sách đoạn {s, e, speaker_lang, vi, en} (đã bỏ câu bịa)."""
    segs = segments_from_words(words)
    if not segs:
        raise RuntimeError("Không nghe được lời thoại nào trong clip.")
    client = make_client(api_key)
    res = []
    for a in range(0, len(segs), CHUNK):
        part = segs[a:a + CHUNK]
        log(f"Claude đang sửa lỗi nghe và dịch đoạn {a + 1}–{a + len(part)} / {len(segs)}…")
        res += _ask(client, part, a, notes, segs[max(0, a - 10):a])
        progress((a + len(part)) / len(segs))
    out = []
    for s, it in zip(segs, res):
        if it.get("skip") or not (it["vi"].strip() and it["en"].strip()):
            continue
        out.append({"s": s["s"], "e": s["e"], "speaker_lang": it["speaker_lang"],
                    "vi": it["vi"].strip(), "en": it["en"].strip()})
    return out


def _tc(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(paras: List[dict], key: str, path: str):
    with open(path, "w", encoding="utf-8") as f:
        for k, p in enumerate(paras, 1):
            f.write(f"{k}\n{_tc(p['s'])} --> {_tc(p['e'])}\n{p[key]}\n\n")


def free_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    k = 2
    while os.path.exists(f"{base}_{k}{ext}"):
        k += 1
    return f"{base}_{k}{ext}"


def save(paras: List[dict], clip: str) -> tuple:
    """Ghi 2 file SRT cạnh clip: <tên clip>_transcript_ENG.srt và _VIE.srt (không ghi đè file có sẵn)."""
    base = os.path.splitext(clip)[0]
    en = free_path(base + "_transcript_ENG.srt")
    vi = free_path(base + "_transcript_VIE.srt")
    write_srt(paras, "en", en)
    write_srt(paras, "vi", vi)
    return en, vi
