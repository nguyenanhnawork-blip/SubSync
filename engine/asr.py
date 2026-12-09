"""Nhận giọng nói offline. Ưu tiên mlx-whisper (Apple Silicon), fallback faster-whisper."""
from __future__ import annotations

import json
import os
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


def transcribe(wav: str, cache_json: str, language: Optional[str] = None,
               task: str = "transcribe", prompt: str = "",
               log: Callable[[str], None] = print) -> dict:
    """Trả về {"language": str, "task": str, "words": [{s,e,w}], "segments": [{s,e,text}]}."""
    if os.path.exists(cache_json):
        with open(cache_json, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("task") == task and (language is None or data.get("language") == language):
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
        for s in res.get("segments", []):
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
    data = {"language": detected, "task": task, "words": words, "segments": segs}
    with open(cache_json, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    log(f"Xong: {len(segs)} đoạn, {len(words)} từ, ngôn ngữ '{detected}'.")
    return data
