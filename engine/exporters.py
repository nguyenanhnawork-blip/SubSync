"""Xuất SRT, FCPXML (Basic Title), ProRes 4444 alpha, burn-in MP4."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from typing import Callable, List
from xml.sax.saxutils import escape

from .media import encoders, ffmpeg_bin, fps_frac, probe
from .render import REF_H, cue_style, layout, merged, render_cue, wrap, sfont, font_file, font_names


def quantize(cues: List[dict], fps: float, total_frames: int | None = None, style: dict | None = None) -> List[dict]:
    out, prev_end = [], 0
    for c in sorted(cues, key=lambda x: x["start"]):
        if not c.get("text", "").strip():
            continue
        s = max(int(round(c["start"] * fps)), prev_end)
        e = int(round(c["end"] * fps))
        if total_frames is not None:
            e = min(e, total_frames)
        if e <= s:
            continue
        out.append({"text": c["text"], "s": s, "e": e, "st": cue_style(style, c), "track": c.get("track")})
        prev_end = e
    return out


def _tc(frames: int, fps: float) -> str:
    ms = int(round(frames / fps * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def export_srt(cues, path, fps, style=None):
    q = quantize(cues, fps, None, style)
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(q, 1):
            st = c["st"]
            lines = wrap(c["text"], sfont(st, st["font_size"]), st["max_width"])
            f.write(f"{i}\n{_tc(c['s'], fps)} --> {_tc(c['e'], fps)}\n" + "\n".join(lines) + "\n\n")
    return path


def _rt(frames: int, fps: float) -> str:
    # thời gian hữu tỉ cho FCPXML
    if abs(fps - round(fps)) < 1e-6:
        return f"{frames * 100}/{int(round(fps)) * 100}s"
    f = fps_frac(fps)
    return f"{frames * f.denominator}/{f.numerator}s"


def export_fcpxml(cues, path, fps, W, H, duration, name="SUB EN", style=None, with_card=False, log=print, tracks=None):
    """FCPXML: mỗi sub là 1 Basic Title sửa được. with_card=True: thêm card nền (PNG trong suốt) nằm ngay dưới chữ.
    tracks=[{id, label}, …] (sub nhiều ngôn ngữ): mỗi track nằm ở lane riêng và có role riêng ("SUB EN", "SUB VI"…)
    để bật/tắt từng ngôn ngữ trong Final Cut Pro."""
    tracks = tracks if tracks and len(tracks) > 1 else None
    tidx = {t["id"]: k for k, t in enumerate(tracks or [])}
    from pathlib import Path
    s = merged(style)
    total = int(round(duration * fps))
    q = quantize(cues, fps, total, style)
    fr = _rt(1, fps)
    ifps = int(round(fps))
    fmt_name = f"FFVideoFormat{W}x{H}p{ifps}" if abs(fps - ifps) < 1e-6 else ""
    # Basic Title (Motion template) đo Position và cỡ chữ theo khung chuẩn 1080, bất kể độ phân giải project
    k = 1080 / REF_H
    cards_dir = os.path.splitext(path)[0] + "_cards"
    if with_card:
        os.makedirs(cards_dir, exist_ok=True)
        log(f"Vẽ {len(q)} card nền {W}x{H}…")
    assets, items = [], []
    for i, c in enumerate(q, 1):
        st = c["st"]
        ref_w = REF_H * W / H
        L = layout(c["text"], int(ref_w), REF_H, st)
        lines = L["lines"]
        bx0, by0, bx1, by1 = L["box"]
        pos_x = ((bx0 + bx1) / 2 - ref_w / 2) * k
        pos_y = -((by0 + by1) / 2 - REF_H / 2) * k
        al = st.get("align", "center")
        al_param = {"left": "0 (Left)", "right": "2 (Right)"}.get(al, "1 (Center)")
        fam, face = st.get("font_family") or "Montserrat", st.get("font_face") or "Medium"
        shadow = ""
        if st.get("shadow_on"):
            import math
            sc = st.get("shadow_color", "#000000").lstrip("#")
            srgb = " ".join(f"{int(sc[j:j + 2], 16) / 255:.3f}" for j in (0, 2, 4))
            sx, sy = float(st.get("shadow_x", 0)) * k, float(st.get("shadow_y", 4)) * k
            dist = math.hypot(sx, sy)
            ang = math.degrees(math.atan2(-sy, sx)) % 360
            shadow = (f' shadowColor="{srgb} {float(st.get("shadow_opacity", 0.75)):.2f}" shadowOffset="{dist:.1f} {ang:.0f}"'
                      f' shadowBlurRadius="{float(st.get("shadow_blur", 10)) * k:.1f}"')
        col = st["text_color"].lstrip("#")
        rgb = " ".join(f"{int(col[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4))
        # chia thành các đoạn chữ theo định dạng từng chữ
        segs = []
        for li, wl in enumerate(L["wlines"]):
            if li:
                segs.append(("\n", {}))
            for wi, w in enumerate(wl):
                if wi:
                    prev_a = wl[wi - 1]["pieces"][-1]["a"] if wl[wi - 1]["pieces"] else {}
                    next_a = w["pieces"][0]["a"] if w["pieces"] else {}
                    segs.append((" ", prev_a if prev_a == next_a else {}))
                for pc in w["pieces"]:
                    segs.append((pc["t"], pc["a"]))
        merged_segs = []
        for t, a in segs:
            a = {kk: vv for kk, vv in a.items() if kk != "hl"}  # highlight nằm trong card, không có trong title
            if merged_segs and merged_segs[-1][1] == a:
                merged_segs[-1][0] += t
            else:
                merged_segs.append([t, a])
        style_ids, defs, runs_xml = {}, [], []
        for t, a in merged_segs:
            key = repr(sorted(a.items()))
            if key not in style_ids:
                sid = f"ts{i}_{len(style_ids)}"
                style_ids[key] = sid
                c2 = (a.get("c") or st["text_color"]).lstrip("#")
                rgb2 = " ".join(f"{int(c2[j:j + 2], 16) / 255:.3f}" for j in (0, 2, 4))
                fs = st["font_size"] * k * float(a.get("s", 1.0))
                face2 = "Bold" if a.get("b") else face
                defs.append(f"""
                <text-style-def id="{sid}">
                  <text-style font="{escape(fam)}" fontSize="{fs:.0f}" fontFace="{escape(face2)}" fontColor="{rgb2} 1" alignment="{al}" lineSpacing="{(st['line_height'] - 1.2) * st['font_size'] * k:.0f}"{shadow}/>
                </text-style-def>""")
            runs_xml.append(f'<text-style ref="{style_ids[key]}">{escape(t)}</text-style>')
        off, dur = _rt(c["s"], fps), _rt(c["e"] - c["s"], fps)
        k_tr = tidx.get(c.get("track"), 0)
        base_lane = 1 + k_tr * (2 if with_card else 1)
        role_name = f'SUB {tracks[k_tr]["label"]}' if tracks else ""
        title_role = f' role="{escape(role_name)}"' if tracks else ""
        card_role = f' role="{escape(role_name)} card"' if tracks else ""
        title_lane = base_lane
        if with_card:
            png = os.path.join(cards_dir, f"card_{i:03d}.png")
            render_cue(c["text"], W, H, st, draw_text=False).save(png, optimize=True)
            aid = f"c{i}"
            assets.append(f'''
    <asset id="{aid}" name="card_{i:03d}" start="0s" duration="0s" hasVideo="1" format="r3" videoSources="1">
      <media-rep kind="original-media" src="{escape(Path(png).resolve().as_uri())}"/>
    </asset>''')
            items.append(f'''
              <video ref="{aid}" lane="{base_lane}" offset="{off}" name="CARD {i:03d}" start="0s" duration="{dur}"{card_role}/>''')
            title_lane = base_lane + 1
        items.append(f"""
              <title ref="r2" lane="{title_lane}" offset="{off}" name="{escape(role_name + ' ') if tracks else 'SUB '}{i:03d}" start="0s" duration="{dur}"{title_role}>
                <param name="Position" key="9999/999166631/999166633/1/100/101" value="{pos_x:.1f} {pos_y:.1f}"/>
                <param name="Alignment" key="9999/999166631/999166633/2/354/999169573/401" value="{al_param}"/>
                <text>
                  {''.join(runs_xml)}
                </text>{''.join(defs)}
              </title>""")
    still_fmt = f'''
    <format id="r3" name="FFVideoFormatRateUndefined" width="{W}" height="{H}" colorSpace="1-13-1"/>''' if with_card else ""
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.10">
  <resources>
    <format id="r1" name="{fmt_name}" frameDuration="{fr}" width="{W}" height="{H}" colorSpace="1-1-1 (Rec. 709)"/>
    <effect id="r2" name="Basic Title" uid=".../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti"/>{still_fmt}{''.join(assets)}
  </resources>
  <library>
    <event name="{escape(name)}">
      <project name="{escape(name)}">
        <sequence format="r1" duration="{_rt(total, fps)}" tcStart="0s" tcFormat="NDF">
          <spine>
            <gap name="Gap" offset="0s" start="0s" duration="{_rt(total, fps)}">{''.join(items)}
            </gap>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    return path


def _concat_list(q, total, fps, W, H, style, tmp) -> str:
    blank = os.path.join(tmp, "blank.png")
    render_cue("", W, H, style).save(blank)
    lines, cur = [], 0
    for i, c in enumerate(q):
        if c["s"] > cur:
            lines += [f"file '{blank}'", f"duration {(c['s'] - cur) / fps:.6f}"]
        png = os.path.join(tmp, f"cue_{i:04d}.png")
        render_cue(c["text"], W, H, c["st"]).save(png, compress_level=1)
        lines += [f"file '{png}'", f"duration {(c['e'] - c['s']) / fps:.6f}"]
        cur = c["e"]
    last = blank
    if total > cur:
        lines += [f"file '{blank}'", f"duration {(total - cur) / fps:.6f}"]
    else:
        last = os.path.join(tmp, f"cue_{len(q) - 1:04d}.png") if q else blank
    lines.append(f"file '{last}'")  # quirk của concat demuxer
    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        f.write("\n".join(lines) + "\n")
    return lst


def _run_ffmpeg(cmd, total_sec, progress: Callable[[float], None] | None):
    p = subprocess.Popen(cmd + ["-progress", "pipe:1", "-nostats"], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    for line in p.stdout:
        m = re.match(r"out_time_(?:us|ms)=(\d+)", line.strip())
        if m and progress and total_sec > 0:
            progress(min(0.999, int(m[1]) / 1e6 / total_sec))
    err = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError("ffmpeg lỗi:\n" + err[-2000:])
    if progress:
        progress(1.0)


def _encode_still(png: str, mov: str, fps: float):
    subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-i", png, "-frames:v", "1",
                    "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                    "-alpha_bits", "8", "-vendor", "apl0", "-r", str(fps_frac(fps)), mov], check=True)


def _first_packet(mov: str) -> bytes:
    import av
    c = av.open(mov)
    try:
        for p in c.demux(c.streams.video[0]):
            if p.size:
                return bytes(p)
    finally:
        c.close()
    raise RuntimeError("Không đọc được frame ProRes: " + mov)


def export_prores(cues, path, fps, W, H, duration, style=None, progress=None, log=print):
    """Mỗi sub chỉ encode ProRes 1 lần, rồi ghép packet lặp lại -> nhanh và đúng từng frame."""
    from concurrent.futures import ThreadPoolExecutor
    import av

    total = int(round(duration * fps))
    q = quantize(cues, fps, total, style)
    tmp = tempfile.mkdtemp(prefix="subsync_")
    try:
        log(f"Vẽ và encode {len(q)} sub {W}x{H}…")
        jobs = [("", os.path.join(tmp, "blank"), style)] + [(c["text"], os.path.join(tmp, f"c{i:04d}"), c["st"]) for i, c in enumerate(q)]
        done = [0]

        def work(job):
            text, base, st = job
            render_cue(text, W, H, st).save(base + ".png", compress_level=1)
            _encode_still(base + ".png", base + ".mov", fps)
            done[0] += 1
            if progress:
                progress(0.6 * done[0] / len(jobs))

        with ThreadPoolExecutor(max_workers=max(2, (os.cpu_count() or 4) // 2)) as ex:
            list(ex.map(work, jobs))
        blank = _first_packet(jobs[0][1] + ".mov")
        frames = [_first_packet(b + ".mov") for _, b, _st in jobs[1:]]
        log("Ghép ProRes 4444 alpha…")
        tb = 1 / fps_frac(fps)
        src = av.open(jobs[0][1] + ".mov")
        out = av.open(path, "w", format="mov")
        # opaque=True: chỉ chép packet; mặc định PyAV 15 sẽ mở encoder ProRes và báo lỗi.
        st = out.add_stream_from_template(src.streams.video[0], opaque=True)
        st.time_base = tb
        st.codec_context.codec_tag = "ap4h"
        timeline = [None] * total
        for i, c in enumerate(q):
            for f in range(c["s"], c["e"]):
                timeline[f] = i
        for f in range(total):
            idx = timeline[f]
            pkt = av.Packet(blank if idx is None else frames[idx])
            pkt.stream = st
            pkt.pts = pkt.dts = f
            pkt.duration = 1
            pkt.time_base = tb
            pkt.is_keyframe = True
            out.mux(pkt)
            if progress and f % 250 == 0:
                progress(0.6 + 0.4 * f / total)
        out.close()
        src.close()
        if progress:
            progress(1.0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return path


# Định dạng file burn-in: (đuôi file, hậu tố tên file, codec, profile ProRes)
BURNIN_FORMATS = {
    "mp4_h264":          {"ext": ".mp4", "suffix": "",                 "codec": "h264",   "label": "MP4 · H.264"},
    "mov_h264":          {"ext": ".mov", "suffix": "_H264",            "codec": "h264",   "label": "MOV · H.264"},
    "mov_prores_proxy":  {"ext": ".mov", "suffix": "_ProRes422Proxy",  "codec": "prores", "profile": "proxy",    "label": "MOV · ProRes 422 Proxy"},
    "mov_prores_lt":     {"ext": ".mov", "suffix": "_ProRes422LT",     "codec": "prores", "profile": "lt",       "label": "MOV · ProRes 422 LT"},
    "mov_prores":        {"ext": ".mov", "suffix": "_ProRes422",       "codec": "prores", "profile": "standard", "label": "MOV · ProRes 422"},
    "mov_prores_hq":     {"ext": ".mov", "suffix": "_ProRes422HQ",     "codec": "prores", "profile": "hq",       "label": "MOV · ProRes 422 HQ"},
}
DEFAULT_BURNIN = "mp4_h264"
PRORES_KS_PROFILE = {"proxy": "0", "lt": "1", "standard": "2", "hq": "3"}


def burnin_format(key: str | None) -> dict:
    return BURNIN_FORMATS.get(key or "", BURNIN_FORMATS[DEFAULT_BURNIN])


def h264_mbps(src: dict, W: int, H: int, fps: float) -> int:
    """Bitrate H.264 khi burn-in: theo sát clip gốc để không mất chi tiết."""
    kbps, codec = src.get("vkbps") or 0, src.get("vcodec")
    if kbps and codec in ("h264", "hevc"):
        want = kbps / 1000 * (1.5 if codec == "hevc" else 1)   # HEVC nén tốt hơn nên H.264 cần nhiều hơn
    else:                                                      # ProRes… : tính theo số điểm ảnh, 4K25 ≈ 50 Mbps
        want = W * H * fps * 0.24 / 1e6
    return int(round(min(100, max(16 if W * H > 1920 * 1200 else 10, want))))


def _burnin_codec_args(fmt: dict, mbps: int, enc: str, hw: bool = True):
    """(pixel format cuối filter, tham số video, tham số audio, tham số container)."""
    if fmt["codec"] == "prores":
        prof = fmt["profile"]
        if hw and "prores_videotoolbox" in enc:
            v = ["-c:v", "prores_videotoolbox", "-profile:v", prof]
            pix = "p210le"
        else:
            v = ["-c:v", "prores_ks", "-profile:v", PRORES_KS_PROFILE[prof], "-vendor", "apl0"]
            pix = "yuv422p10le"
        return pix, v, ["-c:a", "pcm_s24le"], []
    if hw and "h264_videotoolbox" in enc:
        v = ["-c:v", "h264_videotoolbox", "-b:v", f"{mbps}M", "-allow_sw", "1"]
    else:
        v = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    if fmt["ext"] == ".mov":
        v += ["-tag:v", "avc1"]
    return "yuv420p", v, ["-c:a", "aac", "-b:a", "256k"], ["-movflags", "+faststart"]


def export_burnin(cues, clip, path, fps, W, H, duration, style=None, progress=None, log=print, fmt_key=None):
    fmt = burnin_format(fmt_key)
    total = int(round(duration * fps))
    q = quantize(cues, fps, total, style)
    tmp = tempfile.mkdtemp(prefix="subsync_")
    try:
        log(f"Vẽ {len(q)} sub {W}x{H}…")
        lst = _concat_list(q, total, fps, W, H, style, tmp)
        enc = encoders()
        mbps = h264_mbps(probe(clip), W, H, fps)
        # ProRes là 10-bit: phải ghép sub ở 10-bit, "auto" sẽ hạ hình về 8-bit (sọc màu ở bầu trời, nền chuyển).
        ov = "yuv422p10" if fmt["codec"] == "prores" else "auto"

        def run(hw):
            pix, venc, aenc, mux = _burnin_codec_args(fmt, mbps, enc, hw)
            log(f"Encode burn-in {fmt['label']} ({venc[1]}{f', {mbps} Mbps' if '-b:v' in venc else ''})…")
            cmd = [ffmpeg_bin(), "-v", "error", "-y", "-i", clip, "-f", "concat", "-safe", "0", "-i", lst,
                   "-filter_complex", f"[1:v]fps={fps_frac(fps)},format=rgba[s];[0:v][s]overlay=0:0:eof_action=pass:format={ov},format={pix}[v]",
                   "-map", "[v]", "-map", "0:a?", *venc, *aenc, *mux, path]
            _run_ffmpeg(cmd, duration, progress)

        try:
            run(hw=True)
        except RuntimeError as e:
            # Encoder phần cứng có lúc từ chối (độ phân giải lạ, máy cũ): thử lại bằng encoder phần mềm.
            log(f"Encoder phần cứng lỗi, chuyển sang phần mềm: {str(e).splitlines()[-1] if str(e) else e}")
            run(hw=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return path
