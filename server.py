"""SubSync — app local dựng sub tự động: nghe clip final, khớp script, chỉnh trên timeline, xuất file."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser

from flask import Flask, jsonify, request, send_file, send_from_directory

from engine import asr
from engine.resync import anchors, remap
from engine.align import align, align_bilingual, bilingual_score, cues_from_words, guess_lang, regions_from_cues, snap_to_times, split_one_line
from engine.exporters import BURNIN_FORMATS, burnin_format, export_burnin, export_fcpxml, export_prores, export_srt
from engine.media import ffmpeg_bin, make_thumbs, probe, waveform
from engine.render import BUNDLED, DEFAULT_STYLE, bundled_files, font_file, font_names, font_weights, merged
from engine.script import read_paragraphs, read_srt_times

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SUBSYNC_DATA") or APP_DIR   # bản .app: ~/Library/Application Support/SubSync
PROJ_ROOT = os.path.join(DATA_DIR, "projects")
os.makedirs(PROJ_ROOT, exist_ok=True)
PORT = int(os.environ.get("SUBSYNC_PORT", "8765"))

app = Flask(__name__, static_folder=os.path.join(APP_DIR, "static"), static_url_path="/static")

STATE: dict = {"project": None, "dir": None}
JOB = {"running": False, "name": "", "progress": 0.0, "log": [], "error": None, "result": None, "t0": 0}
LOCK = threading.Lock()


# Sub song ngữ: giọng nói ngôn ngữ nào thì hiện sub track nào.
# Người Việt nói → sub tiếng Anh (track "en"); người Trung (hoặc nói tiếng Anh) → sub tiếng Việt (track "vi").
DUAL_TRACKS = [{"id": "en", "label": "ENG"}, {"id": "vi", "label": "VIE"}]
VOICE_TO_TRACK = {"vi": "en", "zh": "vi", "en": "vi"}
MIXED_LANGS = ("vi", "zh", "en")


def one_line_fits(p):
    """Hàm đo: chữ (với style chung của project) có vừa 1 dòng trên khung hình không."""
    from engine.render import REF_H, layout
    info = p.get("info") or {}
    W, H = info.get("width") or 3840, info.get("height") or 2160
    ref_w = int(REF_H * W / H)
    st = merged(p.get("style"))
    cache = {}

    def fits(t):
        if t not in cache:
            cache[t] = len(layout(t, ref_w, REF_H, st)["lines"]) <= 1
        return cache[t]
    return fits


ONE_LINE_MAX_DUR = 5.0   # sub 1 dòng: không để 1 sub kéo quá 5 giây


def project_tracks(p):
    t = p.get("tracks")
    return t if t and len(t) > 1 else None


# ---------------- helpers ----------------
def log(msg: str):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    JOB["log"] = (JOB["log"] + [line])[-200:]


def proj_dir_for(clip: str) -> str:
    st = os.stat(clip)
    h = hashlib.md5(f"{clip}|{st.st_size}".encode()).hexdigest()[:8]
    stem = os.path.splitext(os.path.basename(clip))[0]
    d = os.path.join(PROJ_ROOT, f"{stem}_{h}")
    os.makedirs(d, exist_ok=True)
    return d


def save_project():
    p = STATE["project"]
    if p:
        with open(os.path.join(STATE["dir"], "project.json"), "w", encoding="utf-8") as f:
            json.dump(p, f, ensure_ascii=False, indent=1)


def run_job(name, fn):
    with LOCK:
        if JOB["running"]:
            return False
        JOB.update(running=True, name=name, progress=0.0, log=[], error=None, result=None, t0=time.time())

    def wrapper():
        try:
            JOB["result"] = fn()
        except Exception as e:  # noqa
            traceback.print_exc()
            JOB["error"] = str(e)
            log("LỖI: " + str(e))
        finally:
            JOB["running"] = False
    threading.Thread(target=wrapper, daemon=True).start()
    return True


def needs_proxy(clip: str) -> bool:
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", clip], capture_output=True, text=True).stderr
    import re
    m = re.search(r"Video: (\w+)", r)
    codec = m[1] if m else ""
    ext = os.path.splitext(clip)[1].lower()
    return not (codec in ("h264", "hevc") and ext in (".mp4", ".mov", ".m4v"))


# ---------------- routes ----------------
@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.post("/api/pick")
def pick():
    kind = request.json.get("kind", "clip")
    prompt = {"clip": "Chọn clip final", "script": "Chọn script tiếng Anh (ENG)",
              "source": "Chọn script tiếng Việt (VIE)",
              "font": "Chọn file font (.ttf / .otf), ví dụ trong ~/Library/Fonts"}.get(kind, "Chọn file")
    if platform.system() != "Darwin":
        return jsonify(ok=False, error="Hộp chọn file chỉ có trên macOS. Hãy dán đường dẫn.")
    extra = ' of type {"public.truetype-ttf-font", "public.opentype-font", "public.font"}' if kind == "font" else ""
    what = "folder" if kind == "folder" else "file"
    if kind == "folder":
        prompt = "Chọn thư mục lưu file xuất"
    r = subprocess.run(["osascript", "-e", f'POSIX path of (choose {what} with prompt "{prompt}"{extra})'],
                       capture_output=True, text=True)
    path = r.stdout.strip()
    if not path:
        return jsonify(ok=False, error="Đã huỷ")
    if kind == "font":
        fam, face = font_names(path)
        return jsonify(ok=True, path=path, family=fam, face=face)
    return jsonify(ok=True, path=path)


@app.get("/api/fonts")
def fonts():
    return jsonify([{"id": f["id"], "name": f["name"], "family": f["family"]} for f in BUNDLED.values()])


# ---------------- font đã chọn: nhớ qua các lần mở app ----------------
PREFS_PATH = os.path.join(DATA_DIR, "prefs.json")
FONT_STYLE_KEYS = ("font_path", "font_family", "font_face", "weight")


def load_prefs() -> dict:
    try:
        with open(PREFS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_prefs(prefs: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = PREFS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PREFS_PATH)


def font_exists(path: str) -> bool:
    return path.startswith("bundled:") or os.path.isfile(os.path.expanduser(path))


def user_fonts() -> list:
    """Font trên máy đã từng chọn (file còn tồn tại), mới nhất trước."""
    return [f for f in load_prefs().get("user_fonts", []) if font_exists(f.get("font_path", ""))]


def startup_font_style() -> dict:
    """Font khởi động cho project mới: font chọn gần nhất, nếu file vẫn còn."""
    d = load_prefs().get("default_font") or {}
    return {k: d[k] for k in FONT_STYLE_KEYS if k in d} if font_exists(d.get("font_path", "")) else {}


@app.get("/api/user_fonts")
def api_user_fonts():
    return jsonify(fonts=user_fonts(), default=startup_font_style())


@app.post("/api/font_pref")
def api_font_pref():
    """Lưu font vừa chọn làm font khởi động; font trên máy thì thêm vào danh sách để chọn lại nhanh."""
    body = request.json or {}
    if body.get("forget"):
        prefs = load_prefs()
        prefs["user_fonts"] = [f for f in prefs.get("user_fonts", []) if f.get("font_path") != body["forget"]]
        if (prefs.get("default_font") or {}).get("font_path") == body["forget"]:
            prefs.pop("default_font", None)
        save_prefs(prefs)
        return jsonify(ok=True, fonts=user_fonts())
    st = {k: body[k] for k in FONT_STYLE_KEYS if body.get(k) not in (None, "")}
    if not st.get("font_path") or not font_exists(st["font_path"]):
        return jsonify(ok=False, error="Không thấy file font")
    prefs = load_prefs()
    prefs["default_font"] = st
    if not st["font_path"].startswith("bundled:"):
        lst = [f for f in prefs.get("user_fonts", []) if f.get("font_path") != st["font_path"]]
        prefs["user_fonts"] = ([{k: st[k] for k in ("font_path", "font_family", "font_face") if k in st}] + lst)[:20]
    save_prefs(prefs)
    return jsonify(ok=True, fonts=user_fonts())


@app.get("/api/font_weights")
def api_font_weights():
    return jsonify(font_weights(request.args.get("p", "")))


@app.post("/api/install_font")
def install_font():
    """Chép font đi kèm vào ~/Library/Fonts để FCP dùng được cho FCPXML."""
    import shutil
    fid = request.json.get("id", "")
    files = bundled_files(fid)
    if not files:
        return jsonify(ok=False, error="Không có font này")
    dst = os.path.expanduser("~/Library/Fonts")
    os.makedirs(dst, exist_ok=True)
    done = []
    for f in files:
        target = os.path.join(dst, os.path.basename(f))
        if not os.path.exists(target):
            shutil.copy2(f, target)
            done.append(os.path.basename(f))
    msg = (f"Đã cài {', '.join(done)} vào ~/Library/Fonts. Khởi động lại FCP để nhận font."
           if done else "Font đã có sẵn trong máy.")
    return jsonify(ok=True, message=msg)


@app.get("/api/font")
def font():
    p = STATE["project"]
    if request.args.get("p"):
        st = {"font_path": request.args["p"], "weight": int(float(request.args.get("w", 500)))}
    else:
        st = p["style"] if p else {}
    return send_file(font_file(st), conditional=True, max_age=0)


PROJECT_KEYS = ("clip", "cues", "style", "script", "source", "vo_lang", "out_w", "out_h",
                "export_name", "export_dir", "align_note")


def osa(script: str) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.strip()


def next_version_name(path: str) -> str:
    """CII_V11.subsync -> CII_V11_v2.subsync, CII_V11_v2.subsync -> CII_V11_v3.subsync (bỏ qua tên đã có)."""
    d, base = os.path.split(path)
    stem = base[:-8] if base.endswith(".subsync") else base
    m = re.match(r"^(.*)_v(\d+)$", stem)
    root, n = (m.group(1), int(m.group(2)) + 1) if m else (stem, 2)
    while os.path.exists(os.path.join(d, f"{root}_v{n}.subsync")):
        n += 1
    return f"{root}_v{n}.subsync"


@app.post("/api/project_save")
def project_save():
    """Lưu project ra file .subsync. as_new=True: luôn hỏi tên (Save As, gợi ý _v2, _v3…)."""
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    body = request.json or {}
    if body.get("cues") is not None:
        p["cues"] = body["cues"]
    if body.get("style"):
        p["style"] = merged(body["style"])
    stem = os.path.splitext(os.path.basename(p["clip"]))[0]
    cur = p.get("project_file") or ""
    path = body.get("path")
    if not path and cur and not body.get("as_new") and os.path.isdir(os.path.dirname(cur)):
        path = cur                                   # Lưu: ghi đè file đang mở
    if not path:
        if platform.system() != "Darwin":
            return jsonify(ok=False, error="Chỉ hỗ trợ trên macOS")
        if cur:
            default_dir, default_name = os.path.dirname(cur), next_version_name(cur)
        else:
            default_dir, default_name = os.path.dirname(p["clip"]), f"{stem}.subsync"
        title = "Lưu thành bản mới" if body.get("as_new") else "Lưu project SubSync"
        path = osa(f'POSIX path of (choose file name with prompt "{title}" '
                   f'default name "{default_name.replace(chr(34), "")}" '
                   f'default location (POSIX file "{default_dir.replace(chr(34), "")}"))')
        if not path:
            return jsonify(ok=False, error="Đã huỷ")
    if not path.endswith(".subsync"):
        path += ".subsync"
    data = {k: p.get(k) for k in PROJECT_KEYS if k in p}
    data["subsync_version"] = 1
    data["saved_at"] = time.strftime("%Y-%m-%d %H:%M")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    p["project_file"] = path
    save_project()
    return jsonify(ok=True, path=path)


def import_project_file(path: str, clip_override: str | None = None):
    """Đọc file .subsync, ghi vào project của clip. Trả (clip, lỗi)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        assert isinstance(data.get("cues"), list)
    except Exception:
        return None, "File không phải project SubSync"
    clip = clip_override or data.get("clip", "")
    if not os.path.isfile(clip):
        name = (os.path.basename(clip) or "clip").replace('"', "")
        clip = osa(f'POSIX path of (choose file with prompt "Không thấy clip {name}. Chọn lại clip cho project này")')
        if not clip or not os.path.isfile(clip):
            return None, "Chưa chọn clip cho project"
    d = proj_dir_for(clip)
    p = {k: data[k] for k in PROJECT_KEYS if k in data}
    p["clip"] = clip
    p["project_file"] = path
    with open(os.path.join(d, "project.json"), "w", encoding="utf-8") as f:
        json.dump(p, f, ensure_ascii=False, indent=1)
    return clip, None


VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mxf", ".mkv", ".avi", ".webm", ".mts", ".m2ts", ".mpg", ".mpeg", ".wav", ".mp3", ".m4a", ".aif", ".aiff"}


@app.post("/api/project_import")
def project_import():
    """Mở file .subsync: nếu không thấy clip gốc thì hỏi chọn lại clip."""
    body = request.json or {}
    path = body.get("path")
    if not path:
        if platform.system() != "Darwin":
            return jsonify(ok=False, error="Chỉ hỗ trợ trên macOS")
        path = osa('POSIX path of (choose file with prompt "Mở project SubSync (.subsync)")')
        if not path:
            return jsonify(ok=False, error="Đã huỷ")
    clip, err = import_project_file(path, body.get("clip"))
    if err:
        return jsonify(ok=False, error=err)
    return jsonify(ok=True, clip=clip)


@app.get("/api/recent")
def recent():
    out = []
    for d in os.listdir(PROJ_ROOT):
        pj = os.path.join(PROJ_ROOT, d, "project.json")
        if not os.path.isfile(pj):
            continue
        try:
            with open(pj, encoding="utf-8") as f:
                p = json.load(f)
        except Exception:
            continue
        if os.path.splitext(p.get("clip", ""))[1].lower() not in VIDEO_EXT:
            continue                            # project lỗi tạo từ file không phải video
        mt = os.path.getmtime(pj)
        out.append({"clip": p.get("clip", ""), "name": os.path.basename(p.get("clip", d)),
                    "cues": len(p.get("cues", [])), "mtime": mt,
                    "when": time.strftime("%d/%m %H:%M", time.localtime(mt)),
                    "exists": os.path.isfile(p.get("clip", ""))})
    out.sort(key=lambda x: -x["mtime"])
    return jsonify(out[:8])


@app.post("/api/open")
def open_clip():
    clip = os.path.expanduser(request.json["clip"].strip())
    if not os.path.isfile(clip):
        return jsonify(ok=False, error="Không thấy file: " + clip)
    ext = os.path.splitext(clip)[1].lower()
    if ext == ".subsync":                     # chọn nhầm file project vào ô clip: mở project luôn
        clip, err = import_project_file(clip)
        if err:
            return jsonify(ok=False, error=err)
    elif ext not in VIDEO_EXT:
        return jsonify(ok=False, error=f"{os.path.basename(clip)} không phải file video. "
                                          "Muốn mở project .subsync thì dùng Tệp → Mở project từ file.")
    d = proj_dir_for(clip)
    pj = os.path.join(d, "project.json")
    if os.path.exists(pj):
        with open(pj, encoding="utf-8") as f:
            p = json.load(f)
        p["clip"] = clip
    else:
        p = {"clip": clip, "cues": [], "style": {**DEFAULT_STYLE, **startup_font_style()}, "script": "", "source": "",
             "vo_lang": "auto", "out_w": 3840, "out_h": 2160}
    p["info"] = probe(clip)
    p["style"] = merged(p.get("style"))
    STATE.update(project=p, dir=d)
    save_project()
    start_thumbs()
    setup_proxy(p, d)
    return jsonify(ok=True, project=p)


def make_proxy(clip, proxy):
    log("Clip không xem trực tiếp được trên trình duyệt, đang tạo proxy xem trước…")
    enc = ["-c:v", "h264_videotoolbox", "-b:v", "6M"] if "h264_videotoolbox" in subprocess.run(
        [ffmpeg_bin(), "-hide_banner", "-encoders"], capture_output=True, text=True).stdout else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", clip, "-vf", "scale=-2:720",
                    *enc, "-c:a", "aac", "-b:a", "160k", proxy + ".part.mp4"], check=True)
    os.replace(proxy + ".part.mp4", proxy)
    log("Proxy xong.")


def setup_proxy(p, d, start_job=True):
    """Gán p['proxy']; trả True nếu cần tạo proxy mới."""
    p["proxy"] = None
    if not needs_proxy(p["clip"]):
        return False
    proxy = os.path.join(d, "preview_proxy.mp4")
    p["proxy"] = proxy
    if os.path.exists(proxy):
        return False
    if start_job:
        run_job("proxy", lambda: make_proxy(p["clip"], proxy))
    return True


@app.post("/api/replace")
def replace_clip():
    """Thay clip đang mở bằng clip mới, giữ sub. mode=keep: giữ timing; mode=resync: dời sub theo lời đọc."""
    old_p, old_d = STATE["project"], STATE["dir"]
    if not old_p:
        return jsonify(ok=False, error="Chưa mở clip")
    body = request.json
    clip = os.path.expanduser(body.get("clip", "").strip())
    mode = body.get("mode", "keep")
    if not os.path.isfile(clip):
        return jsonify(ok=False, error="Không thấy file: " + clip)
    if os.path.abspath(clip) == os.path.abspath(old_p["clip"]):
        return jsonify(ok=False, error="Đây là clip đang mở.")
    d = proj_dir_for(clip)
    keep = ("style", "script", "source", "vo_lang", "out_w", "out_h", "export_name", "export_dir", "burnin_fmt", "tracks", "regions")
    p = {k: json.loads(json.dumps(old_p.get(k))) for k in keep if k in old_p}
    p.update(clip=clip, cues=json.loads(json.dumps(old_p.get("cues", []))), replaced_from=old_p["clip"])
    p["info"] = probe(clip)
    p["style"] = merged(p.get("style"))
    dur = p["info"]["duration"] or 1e9
    old_clip, old_lang = old_p["clip"], old_p.get("vo_lang", "auto")

    def finish(note):
        p["align_note"] = note
        STATE.update(project=p, dir=d)
        save_project()
        start_thumbs()
        return {"project": p, "note": note}

    if mode == "keep":
        for c in p["cues"]:
            c["end"] = min(c["end"], dur)
        p["cues"] = [c for c in p["cues"] if c["start"] < dur - 0.05]
        need = setup_proxy(p, d, start_job=False)
        res = finish(f"Thay clip, giữ nguyên timing từ {os.path.basename(old_clip)}.")
        if need:
            run_job("proxy", lambda: make_proxy(clip, p["proxy"]))
        return jsonify(ok=True, project=res["project"], job=need)

    def job():
        lang = None if old_lang == "auto" else old_lang
        log(f"Nghe bản cũ: {os.path.basename(old_clip)}")
        if not os.path.isfile(old_clip) and not os.path.exists(os.path.join(old_d, "transcript.json")):
            raise RuntimeError("Không còn clip cũ để so sánh. Hãy dùng chế độ giữ nguyên timing.")
        old_tr = os.path.join(old_d, "transcript.json")
        if os.path.exists(old_tr):
            with open(old_tr, encoding="utf-8") as f:
                ow = json.load(f)
            if ow.get("task") != "transcribe":
                ow = None
        else:
            ow = None
        if ow is None:
            wav = asr.extract_wav(old_clip, os.path.join(old_d, "audio16k.wav"))
            ow = asr.transcribe(wav, old_tr, lang, "transcribe", "", log)
        JOB["progress"] = 0.4
        log(f"Nghe bản mới: {os.path.basename(clip)}")
        wav2 = asr.extract_wav(clip, os.path.join(d, "audio16k.wav"))
        nw = asr.transcribe(wav2, os.path.join(d, "transcript.json"), lang or ow.get("language"), "transcribe", "", log)
        JOB["progress"] = 0.85
        pairs, ratio, old_times = anchors(ow["words"], nw["words"])
        log(f"Lời đọc trùng giữa 2 bản: {ratio:.0%}")
        r = remap(p["cues"], pairs, dur, p["info"]["fps"] or 25, old_times)
        p["cues"] = r["cues"]
        setup_proxy(p, d, start_job=False)
        if p.get("proxy") and not os.path.exists(p["proxy"]):
            make_proxy(clip, p["proxy"])
        JOB["progress"] = 1.0
        return finish(f"Dời sub sang {os.path.basename(clip)}: {r['moved']} sub đổi vị trí, "
                      f"{r['review']} sub cần soát (viền cam).")

    if not run_job("replace", job):
        return jsonify(ok=False, error="Đang có tác vụ khác chạy")
    return jsonify(ok=True, job=True)


@app.get("/api/video")
def video():
    p = STATE["project"]
    if not p:
        return "no clip", 404
    src = p.get("proxy") if p.get("proxy") and os.path.exists(p["proxy"]) else p["clip"]
    return send_file(src, conditional=True)


THUMBS = {"dir": None, "state": "idle", "meta": None}


def start_thumbs():
    p, d = STATE["project"], os.path.join(STATE["dir"], "thumbs")
    THUMBS.update(dir=d, state="running", meta=None)

    def work():
        try:
            meta = make_thumbs(p["clip"], d, p["info"]["duration"])
            if THUMBS["dir"] == d:
                THUMBS.update(state="ready", meta=meta)
        except Exception as e:  # noqa
            print("thumbs lỗi:", e, flush=True)
            if THUMBS["dir"] == d:
                THUMBS["state"] = "error"
    threading.Thread(target=work, daemon=True).start()


@app.get("/api/thumbs")
def thumbs():
    return jsonify(state=THUMBS["state"], meta=THUMBS["meta"])


@app.get("/api/thumbs/<name>")
def thumb_sheet(name):
    if not THUMBS["dir"] or "/" in name or ".." in name:
        return "", 404
    return send_from_directory(THUMBS["dir"], name, max_age=3600)


@app.get("/api/waveform")
def wave():
    p = STATE["project"]
    if not p:
        return jsonify([])
    wf = os.path.join(STATE["dir"], "waveform.json")
    if not os.path.exists(wf):
        with open(wf, "w") as f:
            json.dump(waveform(p["clip"]), f)
    return send_file(wf, mimetype="application/json")


# ---------------- tạo transcript ENG + VIE (Whisper nghe, Claude sửa lỗi + dịch) ----------------
KEYCHAIN_SERVICE = "SubSync Claude API key"


def claude_key() -> str:
    """API key Anthropic: lưu trong Keychain của macOS (máy khác: prefs.json), hoặc biến môi trường."""
    if sys.platform == "darwin":
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return load_prefs().get("claude_api_key") or os.environ.get("ANTHROPIC_API_KEY", "")


def set_claude_key(key: str):
    if sys.platform == "darwin":
        subprocess.run(["security", "delete-generic-password", "-s", KEYCHAIN_SERVICE], capture_output=True)
        if key:
            subprocess.run(["security", "add-generic-password", "-s", KEYCHAIN_SERVICE, "-a", "SubSync", "-w", key],
                           capture_output=True, check=True)
        return
    prefs = load_prefs()
    prefs["claude_api_key"] = key
    save_prefs(prefs)


@app.get("/api/claude_key")
def get_claude_key():
    k = claude_key()
    return jsonify(ok=True, has=bool(k), masked=(k[:10] + "…" + k[-4:]) if len(k) > 16 else "")


@app.post("/api/claude_key")
def post_claude_key():
    key = ((request.json or {}).get("key") or "").strip()
    if key:
        try:                                  # thử key: lấy thông tin model (không tốn phí)
            from engine.transcript import MODEL, make_client
            make_client(key).models.retrieve(MODEL)
        except Exception as e:  # noqa
            msg = str(e)
            if "401" in msg or "authentication" in msg.lower():
                msg = "API key không đúng hoặc đã bị thu hồi."
            return jsonify(ok=False, error=msg)
    set_claude_key(key)
    return jsonify(ok=True)


@app.post("/api/make_transcript")
def make_transcript():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    key = claude_key()
    if not key:
        return jsonify(ok=False, need_key=True, error="Cần API key Claude để dịch.")
    notes = ((request.json or {}).get("notes") or "").strip()

    def job():
        from engine import transcript
        d = STATE["dir"]
        wav = asr.extract_wav(p["clip"], os.path.join(d, "audio16k.wav"))
        JOB["progress"] = 0.05

        def prog(x):
            JOB["progress"] = 0.05 + 0.6 * x
        tr = asr.transcribe_mixed(wav, os.path.join(d, "transcript_mixed.json"), MIXED_LANGS, log, prog)
        JOB["progress"] = 0.65

        def prog2(x):
            JOB["progress"] = 0.65 + 0.33 * x
        paras = transcript.build(tr["words"], key, notes, log, prog2)
        en, vi = transcript.save(paras, p["clip"])
        p["script"], p["source"], p["vo_lang"] = en, vi, "mixed"
        save_project()
        n_en = sum(1 for x in paras if x["speaker_lang"] == "en")
        note = (f"Đã tạo transcript {len(paras)} đoạn ({len(paras) - n_en} đoạn người nói tiếng Việt, "
                f"{n_en} đoạn tiếng nước ngoài) → {os.path.basename(en)} · {os.path.basename(vi)}")
        log(note)
        JOB["progress"] = 1.0
        return {"script": en, "source": vi, "note": note}

    if not run_job("transcript", job):
        return jsonify(ok=False, error="Đang chạy việc khác")
    return jsonify(ok=True)


# cách không cần API key: app nghe → copy prompt sang Claude chat → dán kết quả về
@app.post("/api/tr_hear")
def tr_hear():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    notes = ((request.json or {}).get("notes") or "").strip()

    def job():
        from engine import transcript
        d = STATE["dir"]
        wav = asr.extract_wav(p["clip"], os.path.join(d, "audio16k.wav"))
        JOB["progress"] = 0.05

        def prog(x):
            JOB["progress"] = 0.05 + 0.9 * x
        tr = asr.transcribe_mixed(wav, os.path.join(d, "transcript_mixed.json"), MIXED_LANGS, log, prog)
        segs = transcript.segments_from_words(tr["words"])
        if not segs:
            raise RuntimeError("Không nghe được lời thoại nào trong clip.")
        prompt = transcript.chat_prompt(segs, notes)
        with open(os.path.join(d, "tr_segments.json"), "w", encoding="utf-8") as f:
            json.dump({"segs": segs, "prompt": prompt}, f, ensure_ascii=False)
        log(f"Đã nghe xong: {len(segs)} đoạn lời thoại. Copy sang Claude để sửa lỗi và dịch.")
        JOB["progress"] = 1.0
        return {"n": len(segs), "chars": len(prompt)}

    if not run_job("hear", job):
        return jsonify(ok=False, error="Đang chạy việc khác")
    return jsonify(ok=True)


@app.get("/api/tr_state")
def tr_state():
    path = os.path.join(STATE["dir"] or "", "tr_segments.json")
    if not STATE["project"] or not os.path.isfile(path):
        return jsonify(ok=True, heard=False)
    return jsonify(ok=True, heard=True, n=len(json.load(open(path, encoding="utf-8"))["segs"]))


@app.post("/api/tr_copy")
def tr_copy():
    """Chép prompt vào clipboard của máy (pbcopy chắc ăn hơn clipboard của webview)."""
    path = os.path.join(STATE["dir"] or "", "tr_segments.json")
    if not STATE["project"] or not os.path.isfile(path):
        return jsonify(ok=False, error="Chưa nghe clip.")
    prompt = json.load(open(path, encoding="utf-8"))["prompt"]
    if sys.platform == "darwin":
        subprocess.run(["pbcopy"], input=prompt.encode("utf-8"), check=True)
        return jsonify(ok=True)
    return jsonify(ok=True, text=prompt)


@app.post("/api/tr_paste")
def tr_paste():
    p = STATE["project"]
    path = os.path.join(STATE["dir"] or "", "tr_segments.json")
    if not p or not os.path.isfile(path):
        return jsonify(ok=False, error="Chưa nghe clip.")
    from engine import transcript
    segs = json.load(open(path, encoding="utf-8"))["segs"]
    try:
        paras = transcript.parse_reply(segs, (request.json or {}).get("text") or "")
    except ValueError as e:
        return jsonify(ok=False, error=str(e))
    en, vi = transcript.save(paras, p["clip"])
    p["script"], p["source"], p["vo_lang"] = en, vi, "mixed"
    save_project()
    n_en = sum(1 for x in paras if x["speaker_lang"] == "en")
    note = (f"Đã tạo transcript {len(paras)} đoạn ({len(paras) - n_en} đoạn người nói tiếng Việt, "
            f"{n_en} đoạn tiếng nước ngoài) → {os.path.basename(en)} · {os.path.basename(vi)}")
    log(note)
    return jsonify(ok=True, script=en, source=vi, note=note)


@app.post("/api/align")
def do_align():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    body = request.json
    p["script"] = body.get("script", p.get("script", "")).strip()
    p["source"] = body.get("source", p.get("source", "")).strip()
    p["vo_lang"] = body.get("vo_lang", "auto")
    if body.get("style"):
        p["style"] = merged(body["style"])
    for k in ("script", "source"):
        if p[k] and not os.path.isfile(os.path.expanduser(p[k])):
            return jsonify(ok=False, error="Không thấy file script: " + p[k])
    save_project()

    def job():
        d = STATE["dir"]
        # 2 ô script: ENG (p["script"]) và VIE (p["source"]); vai trò (sub hay giọng đọc) tự chia theo ngôn ngữ
        f_en = read_paragraphs(os.path.expanduser(p["script"])) if p["script"] else []
        f_vi = read_paragraphs(os.path.expanduser(p["source"])) if p["source"] else []
        en_p, vi_p = f_en, f_vi
        # timecode sẵn trong script SRT (đoạn i của 2 file cùng giờ): dùng để kéo đoạn canh lệch về đúng chỗ
        srt_times = None
        for f, path in ((f_en, p["script"]), (f_vi, p["source"])):
            t = read_srt_times(os.path.expanduser(path)) if path else None
            if t and len(t) == len(f):
                srt_times = t
                break
        if (en_p and guess_lang(en_p) == "vi" and not (vi_p and guess_lang(vi_p) == "vi")) or \
                (vi_p and guess_lang(vi_p) != "vi" and not (en_p and guess_lang(en_p) != "vi")):
            en_p, vi_p = vi_p, en_p              # chọn nhầm ô: tự đổi lại
        if en_p or vi_p:
            log("Script: " + " · ".join(x for x in (f"ENG {len(en_p)} đoạn" if en_p else "",
                                                     f"VIE {len(vi_p)} đoạn" if vi_p else "") if x))
        else:
            log("Không có script → tự transcript giọng đọc thành sub cùng ngôn ngữ.")
        tgt, src = en_p or vi_p, None          # tạm; chia vai lại sau khi biết giọng đọc
        JOB["progress"] = 0.05
        wav = asr.extract_wav(p["clip"], os.path.join(d, "audio16k.wav"))
        JOB["progress"] = 0.1
        if p["vo_lang"] == "auto" and en_p and vi_p and len(en_p) == len(vi_p):
            log("Có cả Script ENG và Script VIE → dùng chế độ Song ngữ (người nói tiếng nào cũng ra đúng sub).")
            p["vo_lang"] = "mixed"
        elif p["vo_lang"] == "vi" and en_p and vi_p and \
                sum(1 for x in vi_p if len(x) > 25 and guess_lang([x]) != "vi") >= max(2, len(vi_p) // 20):
            log("Script VIE có nhiều câu tiếng Anh (người nước ngoài nói) → dùng chế độ Song ngữ.")
            p["vo_lang"] = "mixed"
        if p["vo_lang"] == "mixed":
            def prog(x):
                JOB["progress"] = 0.1 + 0.85 * x
            tr = asr.transcribe_mixed(wav, os.path.join(d, "transcript_mixed.json"), MIXED_LANGS, log, prog)
            max_chars = int(p["style"]["max_chars"])
            fits = one_line_fits(p)
            if en_p and vi_p:                    # có sẵn 2 transcript EN + VIE dịch song song
                log(f"Transcript EN: {len(en_p)} đoạn · transcript VIE: {len(vi_p)} đoạn")
                words = list(tr["words"])
                res = align_bilingual(en_p, vi_p, words, max_chars, srt_times)
                if res["weak"]:                  # đoạn transcript chưa khớp giọng nói: nghe lại khúc đó bằng cả 2 tiếng
                    log(f"Nghe lại {len(res['weak'])} khúc chưa khớp transcript…")
                    fixed = 0
                    for k, w in enumerate(res["weak"]):
                        if w["e"] - w["s"] > 90:
                            continue
                        old = [x for x in words if w["s"] <= (x["s"] + x["e"]) / 2 <= w["e"]]
                        best, best_sc = old, bilingual_score(en_p, vi_p, w["paras"], old)
                        for lg in ("vi", "en"):
                            cand = asr.transcribe_window(wav, w["s"], w["e"], lg)
                            sc = bilingual_score(en_p, vi_p, w["paras"], cand)
                            if sc > best_sc + 0.1:
                                best, best_sc = cand, sc
                        if best is not old:
                            words = [x for x in words if not (w["s"] <= (x["s"] + x["e"]) / 2 <= w["e"])] + best
                            words.sort(key=lambda x: x["s"])
                            fixed += 1
                        JOB["progress"] = 0.95 + 0.04 * (k + 1) / len(res["weak"])
                    if fixed:
                        log(f"Đã sửa {fixed} khúc.")
                        res = align_bilingual(en_p, vi_p, words, max_chars, srt_times)
                cues, n_snap = snap_to_times(res["cues"], srt_times)
                if n_snap:
                    log(f"Script SRT có sẵn timecode: kéo {n_snap} đoạn canh lệch về đúng giờ trong file.")
                cues = split_one_line(cues, fits, max_dur=ONE_LINE_MAX_DUR)["cues"]
                for i, c in enumerate(cues, 1):
                    c["id"] = i
                regions = regions_from_cues(cues)
                p["cues"], p["tracks"], p["regions"] = cues, [dict(t) for t in DUAL_TRACKS], regions
                p["align_note"] = f"[song ngữ + 2 transcript] {len(cues)} sub, {len(regions)} khúc VIE. {res['note']}"
                save_project()
                log(p["align_note"])
                JOB["progress"] = 1.0
                return {"cues": p["cues"], "tracks": p["tracks"], "regions": p["regions"], "note": p["align_note"]}
            if en_p or vi_p:
                log("Chế độ song ngữ cần cả script ENG và VIE; mới có 1 file nên bỏ qua, tự nghe giọng nói.")
            cues = []
            for b in tr["blocks"]:
                bw = [w for w in tr["words"] if w["lang"] == b["lang"] and b["s"] - 0.1 <= (w["s"] + w["e"]) / 2 <= b["e"] + 0.1]
                for c in cues_from_words(bw, max_chars, ONE_LINE_MAX_DUR, fits=fits)["cues"]:
                    cues.append({"start": c["start"], "end": c["end"], "text": c["text"], "src": c["text"],
                                 "src_lang": b["lang"], "track": VOICE_TO_TRACK.get(b["lang"], "vi"),
                                 "conf": c["conf"], "para": 0})
            cues.sort(key=lambda c: c["start"])
            for i in range(1, len(cues)):          # không để 2 sub chồng nhau
                if cues[i]["start"] < cues[i - 1]["end"]:
                    cues[i - 1]["end"] = cues[i]["start"]
            cues = [c for c in cues if c["end"] - c["start"] > 0.05]
            for i, c in enumerate(cues, 1):
                c["id"] = i
            regions = []
            for b in tr["blocks"]:
                if b["lang"] == "vi":
                    continue
                if regions and regions[-1]["lang"] == b["lang"] and b["s"] - regions[-1]["e"] < 3.0:
                    regions[-1]["e"] = round(b["e"], 3)
                else:
                    regions.append({"s": round(b["s"], 3), "e": round(b["e"], 3), "lang": b["lang"]})
            for c in cues:                        # khúc phủ trọn các sub thuộc nó
                if c["track"] == "vi":
                    for r in regions:
                        if r["s"] - 0.6 <= (c["start"] + c["end"]) / 2 <= r["e"] + 0.6:
                            r["s"], r["e"] = min(r["s"], c["start"]), max(r["e"], c["end"])
            p["cues"], p["tracks"], p["regions"] = cues, [dict(t) for t in DUAL_TRACKS], regions
            n_en = sum(1 for c in cues if c["track"] == "en")
            p["align_note"] = (f"[song ngữ] {len(cues)} sub: {n_en} sub ENG (người nói tiếng Việt), "
                               f"{len(cues) - n_en} sub VIE (người nói tiếng Anh/Trung), {len(regions)} khúc VIE. Chữ đang là lời gốc: "
                               f"dịch bằng Tệp → Xuất bảng dịch / Nhập bảng dịch, hoặc sửa tay.")
            save_project()
            log(p["align_note"])
            JOB["progress"] = 1.0
            return {"cues": p["cues"], "tracks": p["tracks"], "regions": p["regions"], "note": p["align_note"]}
        lang = None if p["vo_lang"] == "auto" else p["vo_lang"]
        prompt_src = " ".join((vi_p if lang == "vi" else en_p if lang == "en" else []) or vi_p or en_p)
        tr = asr.transcribe(wav, os.path.join(d, "transcript.json"), lang, "transcribe", prompt_src, log)
        vo_lang = tr["language"]
        # chia vai: sub = ngôn ngữ khác giọng đọc (nếu có), script cùng ngôn ngữ giọng đọc dùng để căn thời gian
        if en_p and vi_p:
            tgt, src = (en_p, vi_p) if vo_lang == "vi" else (vi_p, en_p)
            log(f"Giọng đọc '{vo_lang}' → sub {'ENG' if vo_lang == 'vi' else 'VIE'}, script còn lại dùng để căn thời gian.")
        else:
            tgt, src = en_p or vi_p, None
        JOB["progress"] = 0.75
        if not tgt:
            res = cues_from_words(tr["words"], int(p["style"]["max_chars"]), ONE_LINE_MAX_DUR, fits=one_line_fits(p))
            p["cues"] = [{"id": c["id"], "start": c["start"], "end": c["end"], "text": c["text"],
                          "conf": c["conf"], "para": 0} for c in res["cues"]]
            p["align_note"] = f"[{res['mode']}] {res['note']}"
            save_project()
            log(res["note"])
            JOB["progress"] = 1.0
            return {"cues": p["cues"], "note": p["align_note"]}
        tgt_lang = guess_lang(tgt)
        words = tr["words"]
        if not src and vo_lang != tgt_lang:
            log(f"Giọng đọc là '{vo_lang}', sub là '{tgt_lang}' và chưa có script giọng đọc → "
                f"dịch giọng đọc sang tiếng Anh để khớp (kém chính xác hơn).")
            trx = asr.transcribe(wav, os.path.join(d, "transcript_translate.json"), vo_lang, "translate", "", log)
            words = trx["words"]
        JOB["progress"] = 0.95
        res = align(tgt, words, int(p["style"]["max_chars"]), src, vo_lang)
        cues = [{"id": c["id"], "start": c["start"], "end": c["end"], "text": c["text"],
                 "conf": round(c.get("conf", 0), 2), "para": c["para"]} for c in res["cues"]]
        if srt_times and len(srt_times) == len(tgt):
            cues, n_snap = snap_to_times(cues, srt_times)
            if n_snap:
                log(f"Script SRT có sẵn timecode: kéo {n_snap} đoạn canh lệch về đúng giờ trong file.")
        cues = split_one_line(cues, one_line_fits(p), max_dur=ONE_LINE_MAX_DUR)["cues"]
        for i, c in enumerate(cues, 1):
            c["id"] = i
        p["cues"] = cues
        p["align_note"] = f"[{res['mode']}] {res['note']}"
        save_project()
        log(f"Đã dựng {len(p['cues'])} sub. {res['note']}")
        JOB["progress"] = 1.0
        return {"cues": p["cues"], "note": p["align_note"]}

    if not run_job("align", job):
        return jsonify(ok=False, error="Đang có tác vụ khác chạy")
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify({k: JOB[k] for k in ("running", "name", "progress", "log", "error", "result")}
                   | {"elapsed": time.time() - JOB["t0"] if JOB["t0"] else 0})


@app.post("/api/save")
def save():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False)
    body = request.json
    if "cues" in body:
        p["cues"] = body["cues"]
    if "tracks" in body:
        p["tracks"] = body["tracks"] or None
    if "regions" in body:
        p["regions"] = body["regions"] or []
    if "style" in body:
        p["style"] = merged(body["style"])
    for k in ("out_w", "out_h"):
        if k in body:
            p[k] = int(body[k])
    save_project()
    return jsonify(ok=True)


BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def export_targets(p, body):
    """Tên và đường dẫn từng file xuất."""
    stem = os.path.splitext(os.path.basename(p["clip"]))[0]
    name = BAD_CHARS.sub("_", (body.get("name") or "").strip()).strip(" .") or f"{stem}_SUB"
    out_dir = os.path.expanduser((body.get("dir") or "").strip()) or os.path.join(os.path.dirname(p["clip"]), f"{stem}_SUB")
    W, H = int(body.get("out_w", p.get("out_w", 3840))), int(body.get("out_h", p.get("out_h", 2160)))
    bf = burnin_format(body.get("burnin_fmt", p.get("burnin_fmt")))
    files = {"prores": f"{name}_ProRes4444_{W}x{H}.mov", "fcpxml_card": f"{name}_card.fcpxml",
             "fcpxml": f"{name}.fcpxml", "srt": f"{name}.srt", "burnin": f"{name}_burnin{bf['suffix']}{bf['ext']}"}
    return name, out_dir, W, H, {k: os.path.join(out_dir, v) for k, v in files.items()}


def srt_outputs(p, path):
    """[(đường dẫn, track id | None)]: sub song ngữ xuất mỗi track 1 file SRT."""
    tr = project_tracks(p)
    if not tr:
        return [(path, None)]
    stem = os.path.splitext(path)[0]
    return [(f"{stem}_{t['label']}.srt", t["id"]) for t in tr]


@app.post("/api/export_preview")
def export_preview():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False)
    body = request.json
    name, out_dir, W, H, t = export_targets(p, body)
    kinds = body.get("kinds", [])
    files = []
    for k in kinds:
        for path in ([o for o, _ in srt_outputs(p, t[k])] if k == "srt" else [t[k]]):
            files.append({"kind": k, "file": os.path.basename(path), "exists": os.path.exists(path)})
    return jsonify(ok=True, name=name, dir=out_dir, files=files)


@app.post("/api/export")
def export():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    body = request.json
    kinds = body.get("kinds", [])
    name, out_dir, W, H, targets = export_targets(p, body)
    p["out_w"], p["out_h"] = W, H
    p["export_name"], p["export_dir"] = body.get("name", ""), body.get("dir", "")
    if body.get("burnin_fmt") in BURNIN_FORMATS:
        p["burnin_fmt"] = body["burnin_fmt"]
    save_project()
    info = p["info"]
    fps, dur = info["fps"] or 25.0, info["duration"]
    cues = [c for c in p["cues"] if c.get("text", "").strip()]
    style = p["style"]
    tracks = project_tracks(p)

    def job():
        os.makedirs(out_dir, exist_ok=True)
        outs = []
        n = len(kinds)
        for i, k in enumerate(kinds):
            def prog(x, i=i):
                JOB["progress"] = (i + x) / n
            path = targets[k]
            if k == "srt":
                for sp, tid in srt_outputs(p, path):
                    part = cues if tid is None else [c for c in cues if (c.get("track") or tracks[0]["id"]) == tid]
                    outs.append(export_srt(part, sp, fps, style))
                    if sp != srt_outputs(p, path)[-1][0]:
                        log("Đã xuất: " + sp)
            elif k == "fcpxml":
                outs.append(export_fcpxml(cues, path, fps, W, H, dur, name, style, tracks=tracks))
            elif k == "fcpxml_card":
                outs.append(export_fcpxml(cues, path, fps, W, H, dur, name + " card", style, with_card=True, log=log,
                                          tracks=tracks))
            elif k == "prores":
                outs.append(export_prores(cues, path, fps, W, H, dur, style, prog, log))
            elif k == "burnin":
                bw, bh = info["width"] or W, info["height"] or H
                outs.append(export_burnin(cues, p["clip"], path, fps, bw, bh, dur, style, prog, log,
                                         fmt_key=p.get("burnin_fmt")))
            log("Đã xuất: " + outs[-1])
            JOB["progress"] = (i + 1) / n
        return {"outputs": outs, "dir": out_dir}

    if not run_job("export", job):
        return jsonify(ok=False, error="Đang có tác vụ khác chạy")
    return jsonify(ok=True)


@app.post("/api/one_line")
def one_line():
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    body = request.json or {}
    if "cues" in body:
        p["cues"] = body["cues"]
    res = split_one_line(p["cues"], one_line_fits(p), max_dur=ONE_LINE_MAX_DUR if body.get("dur") else None)
    p["cues"] = res["cues"]
    save_project()
    if res["split"]:
        log(f"Ép 1 dòng: tách {res['split']} sub" + (f", bỏ qua {res['skipped']} sub (có định dạng từng chữ / từ quá dài)" if res["skipped"] else ""))
    return jsonify(ok=True, cues=p["cues"], split=res["split"], skipped=res["skipped"])


# ---------------- bảng dịch (CSV mở bằng Excel / Numbers / Google Sheets) ----------------
TR_COLS = ["STT", "ID", "Track", "Bắt đầu", "Kết thúc", "Lời gốc", "Bản dịch"]


@app.post("/api/translation_export")
def translation_export():
    import csv
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    fps = p["info"]["fps"] or 25.0
    stem = os.path.splitext(os.path.basename(p["clip"]))[0]
    out_dir = os.path.join(os.path.dirname(p["clip"]), f"{stem}_SUB")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{stem}_bang_dich.csv")
    labels = {t["id"]: t["label"] for t in (p.get("tracks") or [])}

    def tc(t):
        f = int(round(t * fps)); r = int(round(fps))
        return f"{f // r // 3600:02d}:{f // r // 60 % 60:02d}:{f // r % 60:02d}:{f % r:02d}"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(TR_COLS)
        for i, c in enumerate(p["cues"], 1):
            src = c.get("src") or c.get("text", "")
            done = c.get("text", "") if c.get("text", "") != src else ""
            w.writerow([i, c.get("id", i), labels.get(c.get("track"), c.get("track") or ""),
                        tc(c["start"]), tc(c["end"]), src, done])
    if platform.system() == "Darwin":
        subprocess.run(["open", "-R", path])
    return jsonify(ok=True, path=path, n=len(p["cues"]))


@app.post("/api/translation_import")
def translation_import():
    import csv
    p = STATE["project"]
    if not p:
        return jsonify(ok=False, error="Chưa mở clip")
    path = (request.json or {}).get("path", "")
    if not path:
        if platform.system() != "Darwin":
            return jsonify(ok=False, error="Hãy dán đường dẫn file CSV.")
        r = subprocess.run(["osascript", "-e", 'POSIX path of (choose file with prompt "Chọn bảng dịch (.csv)" '
                            'of type {"public.comma-separated-values-text", "public.plain-text"})'],
                           capture_output=True, text=True)
        path = r.stdout.strip()
        if not path:
            return jsonify(ok=False, error="Đã huỷ")
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=",;\t") if text else csv.excel
    rows = list(csv.DictReader(text.splitlines(), dialect=dialect))
    by_id = {str(c.get("id")): c for c in p["cues"]}
    by_label = {t["label"].strip().upper(): t["id"] for t in (p.get("tracks") or [])}
    n_text = n_track = 0
    for i, row in enumerate(rows):
        row = {(k or "").strip(): (v or "") for k, v in row.items()}
        c = by_id.get(row.get("ID", "").strip())
        if c is None:
            try:
                c = p["cues"][int(row.get("STT", "")) - 1]
            except (ValueError, IndexError):
                continue
        tr = row.get("Bản dịch", "").strip()
        if tr:
            if "src" not in c:
                c["src"] = c.get("text", "")
            if tr != c.get("text"):
                c["text"] = tr
                n_text += 1
        tid = by_label.get(row.get("Track", "").strip().upper())
        if tid and tid != c.get("track"):
            c["track"] = tid
            n_track += 1
    save_project()
    log(f"Nhập bảng dịch: cập nhật chữ {n_text} sub, đổi track {n_track} sub ({os.path.basename(path)}).")
    return jsonify(ok=True, cues=p["cues"], n_text=n_text, n_track=n_track)


@app.post("/api/open_url")
def open_url():
    url = (request.json or {}).get("url", "")
    if not url.startswith("https://"):
        return jsonify(ok=False)
    webbrowser.open(url)
    return jsonify(ok=True)


@app.post("/api/reveal")
def reveal():
    path = request.json.get("path", "")
    if platform.system() == "Darwin" and os.path.exists(path):
        subprocess.run(["open", "-R", path])
    return jsonify(ok=True)


# ---------------- cập nhật từ GitHub ----------------
REPO = "nguyenanhnawork-blip/SubSync"
BRANCH = "main"
RAW = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/"
UPDATE_CACHE = {"t": 0.0, "data": None}
KEEP_ON_UPDATE = {"projects", ".venv", ".git"}


def local_version() -> str:
    try:
        with open(os.path.join(APP_DIR, "VERSION"), encoding="utf-8") as f:
            return f.read().strip() or "0.0.0"
    except OSError:
        return "0.0.0"


def vtuple(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def fetch(url: str, out: str | None = None, timeout: int = 8) -> str:
    """Dùng curl có sẵn trên macOS: tránh lỗi chứng chỉ SSL của một số bản Python."""
    cmd = ["curl", "-fsSL", "--max-time", str(timeout), "-H", "Cache-Control: no-cache", url]
    if out:
        cmd += ["-o", out]
    r = subprocess.run(cmd, capture_output=True, text=out is None)
    if r.returncode != 0:
        raise RuntimeError(f"Không tải được {url} (curl {r.returncode})")
    return r.stdout if out is None else out


def changelog_since(text: str, current: str) -> list:
    """Các mục '## x.y.z' mới hơn bản đang dùng: [{version, items}]."""
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r"^##\s+v?(\d+\.\d+(?:\.\d+)?)", line)
        if m:
            cur = {"version": m.group(1), "items": []}
            if vtuple(cur["version"]) > vtuple(current):
                out.append(cur)
            continue
        if cur is not None and line.strip().startswith(("-", "*")):
            cur["items"].append(line.strip()[1:].strip())
    return out


def is_git_install() -> bool:
    return os.path.isdir(os.path.join(APP_DIR, ".git"))


@app.get("/api/update")
def update_check():
    current = local_version()
    if request.args.get("force") or not UPDATE_CACHE["data"] or time.time() - UPDATE_CACHE["t"] > 3600:
        try:
            latest = fetch(RAW + "VERSION").strip()
            try:
                notes = changelog_since(fetch(RAW + "CHANGELOG.md"), current)
            except Exception:
                notes = []
            UPDATE_CACHE.update(t=time.time(), data={"latest": latest, "notes": notes})
        except Exception as e:
            return jsonify(ok=False, current=current, error=str(e))
    d = UPDATE_CACHE["data"]
    return jsonify(ok=True, current=current, latest=d["latest"],
                   newer=vtuple(d["latest"]) > vtuple(current), notes=d["notes"],
                   url=f"https://github.com/{REPO}", git=is_git_install())


def update_from_zip():
    import shutil
    import tempfile
    import zipfile
    tmp = tempfile.mkdtemp(prefix="subsync_update_")
    try:
        z = fetch(f"https://github.com/{REPO}/archive/refs/heads/{BRANCH}.zip",
                  out=os.path.join(tmp, "src.zip"), timeout=120)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(tmp)
        roots = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
        if len(roots) != 1 or not os.path.isfile(os.path.join(tmp, roots[0], "server.py")):
            raise RuntimeError("File tải về không đúng cấu trúc SubSync")
        src = os.path.join(tmp, roots[0])
        for name in os.listdir(src):
            if name in KEEP_ON_UPDATE:
                continue
            a, b = os.path.join(src, name), os.path.join(APP_DIR, name)
            if os.path.isdir(a):
                shutil.copytree(a, b, dirs_exist_ok=True)
            else:
                shutil.copy2(a, b)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def restart_server():
    """Chạy lại server.py trong cùng tiến trình (cùng cửa sổ Terminal).
    Phải đóng socket đang nghe cổng trước, nếu không bản mới báo 'Address already in use'."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.closerange(3, 65536)
    os.execv(sys.executable, [sys.executable, os.path.join(APP_DIR, "server.py"), "--no-browser"])


@app.post("/api/update/apply")
def update_apply():
    if os.environ.get("SUBSYNC_BUNDLE"):
        # bản SubSync.app: mở trang Release để tải file .dmg mới, project nằm ngoài app nên giữ nguyên
        if platform.system() == "Darwin":
            subprocess.run(["open", f"https://github.com/{REPO}/releases/latest"])
        return jsonify(ok=True, opened=True, version=local_version())
    if JOB["running"]:
        return jsonify(ok=False, error="Đang có tác vụ chạy, đợi xong rồi cập nhật")
    with open(os.path.join(APP_DIR, "requirements.txt"), "rb") as f:
        req_before = f.read()
    try:
        if is_git_install():
            r = subprocess.run(["git", "-C", APP_DIR, "pull", "--ff-only", "origin", BRANCH],
                               capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                return jsonify(ok=False, error="git pull lỗi:\n" + (r.stderr or r.stdout).strip())
        else:
            update_from_zip()
    except Exception as e:
        return jsonify(ok=False, error=str(e))
    with open(os.path.join(APP_DIR, "requirements.txt"), "rb") as f:
        needs_deps = f.read() != req_before
    UPDATE_CACHE.update(t=0.0, data=None)
    log(f"Đã cập nhật lên {local_version()}")
    if not needs_deps:
        # Khởi động lại server với code mới; trang web tự tải lại.
        threading.Timer(0.8, restart_server).start()
    return jsonify(ok=True, version=local_version(), restart=not needs_deps, needs_deps=needs_deps)


if __name__ == "__main__":
    url = f"http://127.0.0.1:{PORT}/"
    print(f"SubSync đang chạy: {url}  (đóng cửa sổ Terminal để tắt)")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)
