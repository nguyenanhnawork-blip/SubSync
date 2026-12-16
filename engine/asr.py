"""Nhận giọng nói offline. Ưu tiên mlx-whisper (Apple Silicon), fallback faster-whisper."""
from __future__ import annotations

import json
import os
import re
import platform
import subprocess
from typing import Callable, Optional

from .media import ffmpeg_bin

MODEL_TRANSCRIBE_MLX = "mlx-community/whisper-large-v3-turbo"
MODEL_TRANSLATE_MLX = "mlx-community/whisper-large-v3-mlx"  # turbo không dịch tốt
MODEL_FW = "large-v3"


def extract_wav(clip: str, out_wav: str) -> str:
    if not os.path.exists(out_wav):
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", clip, "-vn", "-ac", "1",
                        "-ar", "16000", "-c:a", "pcm_s16le", out_wav], check=True)
    return out_wav


def _is_apple_silicon() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


TRANSCRIPT_VERSION = 2   # tăng khi đổi cách nghe để không dùng lại transcript cũ


def transcribe(wav: str, cache_json: str, language: Optional[str] = None,
               task: str = "transcribe", prompt: str = "",
               log: Callable[[str], None] = print) -> dict:
    """Trả về {"language": str, "task": str, "words": [{s,e,w}], "segments": [{s,e,text}]}."""
    if os.path.exists(cache_json):
        with open(cache_json, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("task") == task and (language is None or data.get("language") == language) \
                and data.get("v", 1) >= TRANSCRIPT_VERSION:
            log("Dùng lại transcript đã lưu.")
            return data

    lang = language or None
    words, segs = [], []
    if _is_apple_silicon():
        import mlx_whisper
        repo = MODEL_TRANSLATE_MLX if task == "translate" else MODEL_TRANSCRIBE_MLX
        log(f"Đang nghe bằng {repo} (lần đầu sẽ tải model ~1.5 GB)…")
        res = mlx_whisper.transcribe(
            wav, path_or_hf_repo=repo, language=lang, task=task,
            word_timestamps=(task == "transcribe"), condition_on_previous_text=False,
            initial_prompt=prompt[:400] or None, verbose=None)
        detected = res.get("language") or lang or "?"
        raw = res.get("segments", [])
        if task == "transcribe":
            # bỏ câu Whisper bịa ở đoạn nhạc ("Hãy subscribe…") và nghe lại đúng khúc đó để lấy lời thật
            from mlx_whisper.audio import load_audio, SAMPLE_RATE
            audio = load_audio(wav)
            good = [sg for sg in raw if not _is_noise(sg)]
            good += _retry_hallucinated(audio, raw, 0.0, detected, word_timestamps=True)
            good.sort(key=lambda sg: float(sg["start"]))
            edges = [0.0] + [x for sg in good for x in (float(sg["start"]), float(sg["end"]))] + [len(audio) / SAMPLE_RATE]
            for k in range(0, len(edges), 2):       # khúc dài Whisper nhảy cóc qua
                if edges[k + 1] - edges[k] >= 6.0:
                    good += _retry_window(audio, edges[k], edges[k + 1], detected, strict=True, word_timestamps=True)
            if len(good) != len(raw) or any(a is not b for a, b in zip(good, raw)):
                log(f"Đã lọc câu bịa / nghe lại khúc bị sót ({len(raw)} → {len(good)} đoạn).")
            raw = sorted(good, key=lambda sg: float(sg["start"]))
        for s in raw:
            segs.append({"s": float(s["start"]), "e": float(s["end"]), "text": s["text"].strip()})
            for w in s.get("words", []) or []:
                words.append({"s": float(w["start"]), "e": float(w["end"]), "w": w["word"].strip(),
                              "p": round(float(w.get("probability", 1.0)), 3)})
    else:
        from faster_whisper import WhisperModel
        log(f"Đang nghe bằng faster-whisper {MODEL_FW} (CPU, sẽ chậm)…")
        m = WhisperModel(MODEL_FW, device="auto", compute_type="int8")
        it, info = m.transcribe(wav, language=lang, task=task, vad_filter=True,
                                word_timestamps=(task == "transcribe"),
                                condition_on_previous_text=False,
                                initial_prompt=prompt[:400] or None)
        detected = info.language
        for s in it:
            segs.append({"s": s.start, "e": s.end, "text": s.text.strip()})
            for w in (s.words or []):
                words.append({"s": w.start, "e": w.end, "w": w.word.strip(), "p": round(w.probability, 3)})
            log(f"… {s.end:6.1f}s")
    if task == "translate" or not words:  # không có word timestamp: chia đều theo segment
        words = []
        for s in segs:
            toks = s["text"].split()
            if not toks:
                continue
            d = (s["e"] - s["s"]) / len(toks)
            for i, t in enumerate(toks):
                words.append({"s": s["s"] + i * d, "e": s["s"] + (i + 1) * d, "w": t})
    data = {"language": detected, "task": task, "words": words, "segments": segs, "v": TRANSCRIPT_VERSION}
    with open(cache_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    log(f"Xong: {len(segs)} đoạn, {len(words)} từ, ngôn ngữ '{detected}'.")
    return data


# ---------------- clip nhiều ngôn ngữ (vd: người Việt + người Trung) ----------------
# Câu Whisper hay "bịa" ra ở đoạn chỉ có nhạc / im lặng
HALLUCINATION = re.compile(
    r"subscribe|đăng ký kênh|ghiền mì gõ|like và share|bỏ lỡ những video|video hấp dẫn|cảm ơn các bạn đã (theo dõi|xem)|"
    r"thanks for watching|please subscribe|字幕|订阅|請不吝點贊|by amara", re.I)


def _is_repeat(txt: str) -> bool:
    """Câu bịa kiểu lặp ("I have a very good time I have a very good time…"): 1 cụm 2–6 từ lặp ≥ 3 lần."""
    w = re.findall(r"\w+", txt.lower())
    if len(w) < 6:
        return False
    for n in range(2, 7):
        grams = [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]
        if grams and max(grams.count(g) for g in set(grams)) >= 3 and len(set(w)) <= len(w) / 2:
            return True
    return False


def _is_noise(seg) -> bool:
    txt = (seg.get("text") or "").strip()
    if not txt or HALLUCINATION.search(txt) or _is_repeat(txt):
        return True
    return float(seg.get("no_speech_prob", 0)) > 0.6 and float(seg.get("avg_logprob", 0)) < -0.8
RETRY_PROMPT = {"vi": "Đây là lời thoại trong một phim tài liệu.", "en": "This is dialogue from a documentary film.",
                "zh": "这是一部纪录片中的对白。"}


def _retry_hallucinated(audio, segs, s0, lang, **kw):
    """Whisper hay nghe nhạc nền + lời dẫn thành câu bịa ("Hãy subscribe…") và nuốt mất lời thật.
    Đoạn bịa dài thì nghe lại đúng khúc đó với câu gợi ý ngữ cảnh. Trả về các đoạn thay thế (giờ tuyệt đối)."""
    import mlx_whisper
    from mlx_whisper.audio import SAMPLE_RATE
    out = []
    for sg in segs:
        if not HALLUCINATION.search(sg.get("text") or "") or sg["end"] - sg["start"] < 4.0:
            continue
        out += _retry_window(audio, s0 + float(sg["start"]), s0 + float(sg["end"]), lang, **kw)
    return out


def _retry_window(audio, A, B, lang, strict=False, **kw):
    """Nghe lại khúc [A, B] với câu gợi ý ngữ cảnh. strict: chỉ nhận đoạn nghe rõ (dùng khi lấp khoảng trống)."""
    import mlx_whisper
    from mlx_whisper.audio import SAMPLE_RATE
    out = []
    if True:
        total = len(audio) / SAMPLE_RATE
        # Whisper rất nhạy với ranh giới cắt: thử vài khung lệch nhẹ, rồi chia đôi, lấy lần đầu nghe ra lời thật
        tries = [[(A, B + 0.5)], [(A, B + 1.5)], [(max(0.0, A - 0.5), B)], [(A, (A + B) / 2 + 0.5), ((A + B) / 2 - 0.5, B + 0.5)]]
        for plan in tries:
            got = []
            for a, b in plan:
                b = min(b, total)
                chunk = audio[int(a * SAMPLE_RATE):int(b * SAMPLE_RATE)]
                res = mlx_whisper.transcribe(chunk, path_or_hf_repo=MODEL_TRANSCRIBE_MLX, language=lang,
                                             initial_prompt=RETRY_PROMPT.get(lang), condition_on_previous_text=False,
                                             verbose=None, **kw)
                for r in res.get("segments", []):
                    if r["end"] > r["start"] and not _is_noise(r) and not (strict and (
                            float(r.get("avg_logprob", 0)) < -0.6 or float(r.get("no_speech_prob", 0)) > 0.4)):
                        r = dict(r, start=float(r["start"]) + a, end=min(float(r["end"]) + a, B))
                        if r["start"] >= B or (got and r["start"] < got[-1]["end"] - 0.3):
                            continue          # ngoài khung gốc / trùng phần chồng khi chia đôi
                        if r.get("words"):
                            r["words"] = [dict(w, start=float(w["start"]) + a, end=float(w["end"]) + a) for w in r["words"]
                                          if float(w["start"]) + a < B]
                        got.append(r)
            if got:
                out += got
                break
    return out


def _lang_probs(model, chunk, langs):
    """Xác suất từng ngôn ngữ trong `langs` cho 1 đoạn audio (numpy float32, 16 kHz)."""
    import mlx.core as mx
    from mlx_whisper.audio import log_mel_spectrogram, pad_or_trim, N_SAMPLES
    from mlx_whisper.decoding import detect_language
    mel = log_mel_spectrogram(pad_or_trim(mx.array(chunk), N_SAMPLES), n_mels=model.dims.n_mels)
    _, probs = detect_language(model, mel)
    p = probs[0] if isinstance(probs, list) else probs
    sub = {l: float(p.get(l, 0.0)) for l in langs}
    tot = sum(sub.values()) or 1.0
    return {l: v / tot for l, v in sub.items()}


def transcribe_mixed(wav: str, cache_json: str, langs=("vi", "zh"),
                     log: Callable[[str], None] = print, progress: Callable[[float], None] | None = None) -> dict:
    """Nghe clip có nhiều ngôn ngữ: chia đoạn, nhận ngôn ngữ từng đoạn, rồi transcript
    mỗi khối cùng ngôn ngữ bằng đúng ngôn ngữ đó. Mỗi từ có thêm khoá "lang".
    Trả về {"language": "mixed", "langs": [...], "blocks": [{s,e,lang,p}], "words": [...]}."""
    langs = list(langs)
    if os.path.exists(cache_json):
        with open(cache_json, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("language") == "mixed" and data.get("langs") == langs and data.get("v", 1) >= TRANSCRIPT_VERSION:
            log("Dùng lại transcript song ngữ đã lưu.")
            return data
    if not _is_apple_silicon():
        raise RuntimeError("Nhận nhiều ngôn ngữ trong 1 clip hiện chỉ chạy trên Mac chip Apple.")
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.audio import load_audio, SAMPLE_RATE
    from mlx_whisper.transcribe import ModelHolder

    prog = progress or (lambda x: None)
    audio = load_audio(wav)
    dur = len(audio) / SAMPLE_RATE
    log("Bước 1/3: tìm các đoạn có lời…")
    seg_res = mlx_whisper.transcribe(wav, path_or_hf_repo=MODEL_TRANSCRIBE_MLX, language=langs[0],
                                     condition_on_previous_text=False, verbose=None)
    raw = seg_res.get("segments", [])
    good = [s for s in raw if s["end"] > s["start"] and not _is_noise(s)]
    good += _retry_hallucinated(audio, raw, 0.0, langs[0])
    good.sort(key=lambda s: float(s["start"]))
    # Whisper hay nhảy cóc qua cả khúc có lời (sau đoạn nhạc): nghe lại các khoảng trống dài
    edges = [0.0] + [x for s in good for x in (float(s["start"]), float(s["end"]))] + [dur]
    for k in range(0, len(edges), 2):
        if edges[k + 1] - edges[k] >= 6.0:
            good += _retry_window(audio, edges[k], edges[k + 1], langs[0], strict=True)
    segs = sorted((float(s["start"]), float(s["end"])) for s in good)
    prog(0.3)

    log(f"Bước 2/3: nhận ngôn ngữ {len(segs)} đoạn ({' / '.join(langs)})…")
    model = ModelHolder.get_model(MODEL_TRANSCRIBE_MLX, mx.float16)
    labeled = []
    for k, (s, e) in enumerate(segs):
        a, b = int(s * SAMPLE_RATE), int(e * SAMPLE_RATE)
        pr = _lang_probs(model, audio[a:b], langs)
        best = max(pr, key=pr.get)
        labeled.append({"s": s, "e": e, "lang": best, "p": round(pr[best], 3)})
        prog(0.3 + 0.2 * (k + 1) / max(1, len(segs)))
    # đoạn ngắn/không chắc: theo ngôn ngữ của đoạn kề nếu 2 bên giống nhau
    for k in range(1, len(labeled) - 1):
        L, M, R = labeled[k - 1], labeled[k], labeled[k + 1]
        if L["lang"] == R["lang"] != M["lang"] and (M["p"] < 0.75 or M["e"] - M["s"] < 1.5):
            M["lang"], M["p"] = L["lang"], 0.5
    # gộp đoạn liền nhau cùng ngôn ngữ thành khối
    blocks = []
    for x in labeled:
        if blocks and blocks[-1]["lang"] == x["lang"] and x["s"] - blocks[-1]["e"] < 3.0:
            blocks[-1]["e"] = x["e"]
            blocks[-1]["p"] = min(blocks[-1]["p"], x["p"])
        else:
            blocks.append(dict(x))
    log("Khối ngôn ngữ: " + ", ".join(f"{b['s']:.0f}-{b['e']:.0f}s {b['lang']}" for b in blocks))

    log(f"Bước 3/3: transcript {len(blocks)} khối theo đúng ngôn ngữ…")
    words = []
    for k, b in enumerate(blocks):
        s0 = max(0.0, b["s"] - 0.3)
        e0 = min(dur, b["e"] + 0.3)
        chunk = audio[int(s0 * SAMPLE_RATE):int(e0 * SAMPLE_RATE)]
        res = mlx_whisper.transcribe(chunk, path_or_hf_repo=MODEL_TRANSCRIBE_MLX, language=b["lang"],
                                     word_timestamps=True, condition_on_previous_text=False, verbose=None)
        good = [dict(sg, words=[dict(w, start=float(w["start"]) + s0, end=float(w["end"]) + s0)
                                for w in sg.get("words", []) or []])
                for sg in res.get("segments", []) if not _is_noise(sg)]
        good += _retry_hallucinated(audio, res.get("segments", []), s0, b["lang"], word_timestamps=True)
        for sg in good:
            for w in sg.get("words", []) or []:
                ws, we = float(w["start"]), float(w["end"])
                mid = (ws + we) / 2
                if mid < b["s"] - 0.05 or mid > b["e"] + 0.05:   # từ lẫn từ khối bên cạnh
                    continue
                words.append({"s": ws, "e": we, "w": w["word"].strip(), "lang": b["lang"],
                              "p": round(float(w.get("probability", 1.0)), 3)})
        prog(0.5 + 0.5 * (k + 1) / len(blocks))
    words.sort(key=lambda w: w["s"])
    data = {"language": "mixed", "langs": langs, "task": "transcribe", "blocks": blocks, "words": words,
            "v": TRANSCRIPT_VERSION}
    with open(cache_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    log(f"Xong: {len(blocks)} khối, {len(words)} từ.")
    return data


def transcribe_window(wav: str, s: float, e: float, lang: str) -> list:
    """Nghe riêng khúc [s, e] bằng 1 ngôn ngữ, trả về từ (giờ tuyệt đối, có "lang")."""
    import mlx_whisper
    from mlx_whisper.audio import load_audio, SAMPLE_RATE
    audio = load_audio(wav)
    s, e = max(0.0, s), min(len(audio) / SAMPLE_RATE, e)
    chunk = audio[int(s * SAMPLE_RATE):int(e * SAMPLE_RATE)]
    res = mlx_whisper.transcribe(chunk, path_or_hf_repo=MODEL_TRANSCRIBE_MLX, language=lang, word_timestamps=True,
                                 initial_prompt=RETRY_PROMPT.get(lang), condition_on_previous_text=False, verbose=None)
    good = [dict(sg, words=[dict(w, start=float(w["start"]) + s, end=float(w["end"]) + s) for w in sg.get("words", []) or []])
            for sg in res.get("segments", []) if not _is_noise(sg)]
    good += _retry_hallucinated(audio, res.get("segments", []), s, lang, word_timestamps=True)
    return [{"s": float(w["start"]), "e": float(w["end"]), "w": w["word"].strip(), "lang": lang,
             "p": round(float(w.get("probability", 1.0)), 3)}
            for sg in good for w in sg.get("words", []) or [] if s <= (float(w["start"]) + float(w["end"])) / 2 <= e]
