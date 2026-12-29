// SubSync front-end: timeline sub, preview style B, chỉnh sửa và xuất.
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const video = $("#video"), canvas = $("#tl"), ctx = canvas.getContext("2d");

const S = {
  project: null, cues: [], sel: -1, fps: 25, dur: 0,
  pxPerSec: 40, scroll: 0, wave: [], style: {},
  undo: [], redo: [], drag: null, follow: true, matches: [],
};
const REF_H = 2160;
const RULER = 22, THUMB_Y = RULER, THUMB_H = 54, WAVE_Y = THUMB_Y + THUMB_H + 2, WAVE_H = 56,
  TRACK_Y = WAVE_Y + WAVE_H + 6;
let TRACK_H = 56;   // tự giãn theo chiều cao timeline

// ---------- utils ----------
async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  return r.json();
}
const snap = (t) => Math.max(0, Math.round(t * S.fps) / S.fps);
function tc(t) {
  const f = Math.round(t * S.fps), fps = Math.round(S.fps);
  const ff = f % fps, s = Math.floor(f / fps);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(Math.floor(s / 3600))}:${p(Math.floor(s / 60) % 60)}:${p(s % 60)}:${p(ff)}`;
}
function status(text, prog) {
  $("#statusText").textContent = text;
  if (prog !== undefined) $("#progress").style.width = `${Math.round(prog * 100)}%`;
}
const snapState = () => JSON.stringify({ c: S.cues, r: S.regions || [] });
function restoreState(j) {
  const o = JSON.parse(j);
  if (Array.isArray(o)) S.cues = o; else { S.cues = o.c; S.regions = o.r || []; }
}
function pushUndo() {
  S.undo.push(snapState());
  if (S.undo.length > 200) S.undo.shift();
  S.redo = [];
}
let saveT = null;
function scheduleSave() {
  clearTimeout(saveT);
  $("#savedTag").textContent = "● Đang lưu…"; $("#savedTag").classList.remove("hidden", "ok");
  saveT = setTimeout(async () => {
    await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
    await autoOneLine();
    $("#savedTag").textContent = "● Đã lưu"; $("#savedTag").classList.add("ok");
  }, 600);
}
// Luôn giữ mọi sub trên 1 dòng (và không dài quá 5s): sau mỗi lần sửa, sub nào tràn thì tự tách.
// Không chạy khi đang gõ chữ / đang kéo trên timeline; gõ xong (rời ô chữ) mới tách.
let fitBusy = false;
function editingText() {
  const a = document.activeElement;
  return !!(a && (a.tagName === "TEXTAREA" || a.isContentEditable));
}
async function autoOneLine() {
  if (!S.project || !S.cues.length || fitBusy || S.drag || editingText()) return;
  fitBusy = true;
  try {
    const before = JSON.stringify(S.cues);
    const r = await api("/api/one_line", { cues: S.cues });
    if (!r.ok || !r.split || JSON.stringify(S.cues) !== before) return;   // có sửa mới trong lúc chờ: để lần sau
    const selId = S.sel >= 0 ? S.cues[S.sel].id : null;
    S.cues = r.cues;
    if (selId !== null) S.sel = S.cues.findIndex((c) => c.id === selId);
    if (isDual()) applyRegions();
    renderList(); draw(); updateOverlay(true);
    status(`Tự tách ${r.split} sub cho nằm 1 dòng.`);
  } finally { fitBusy = false; }
}
document.addEventListener("focusout", (e) => {
  if (S.project && (e.target.tagName === "TEXTAREA" || e.target.isContentEditable)) setTimeout(scheduleSave, 0);
});
function changed() {
  if (S.multi.size) for (const c of [...S.multi]) if (!S.cues.includes(c)) S.multi.delete(c); if (isDual()) applyRegions(); renderList(); draw(); updateOverlay(true); scheduleSave(); }

// ---------- font & wrap (giống engine/render.py) ----------
const mctx = document.createElement("canvas").getContext("2d");
// font xem trước: mỗi (font_path, weight) nạp 1 lần
S.fontCache = {};
let fontSeq = 0;
function fontFor(st) {
  const key = (st.font_path || "bundled:montserrat") + "|" + (st.weight || 500);
  let f = S.fontCache[key];
  if (!f) {
    const name = "SubFont" + ++fontSeq;
    f = S.fontCache[key] = { name, ready: false };
    const url = `/api/font?p=${encodeURIComponent(st.font_path || "bundled:montserrat")}&w=${st.weight || 500}&v=${Date.now()}`;
    new FontFace(name, `url(${url})`, { weight: "100 900" }).load()
      .then((ff) => { document.fonts.add(ff); f.ready = true; updateOverlay(true); })
      .catch((e) => status("Không tải được font xem trước: " + e));
  }
  return f.ready ? f.name : "sans-serif";
}
function loadPreviewFont() { fontFor(S.style); syncFontSel(); updateOverlay(true); draw(); }
function setMeasureFont(size, st) { st = st || S.style; mctx.font = `${st.weight || 500} ${size}px ${fontFor(st)}`; }
const WEAK_END = new Set(["the","a","an","of","to","and","or","in","on","at","for","with","by","from","its","their","this","that","is","are","be","as","–","-"]);
function breakCost(a) {
  const size = parseFloat(mctx.font.match(/(\d+(?:\.\d+)?)px/)[1]);
  if (/[,;:.!?]$/.test(a)) return -6 * size;
  if (WEAK_END.has(a.split(" ").pop().toLowerCase())) return 2 * size;
  return 0;
}
function wrap(text, maxW) {
  const out = [];
  for (let para of text.split("\n")) {
    para = para.trim();
    if (!para) continue;
    if (mctx.measureText(para).width <= maxW) { out.push(para); continue; }
    const words = para.split(" ");
    let best = null;
    for (let i = 1; i < words.length; i++) {
      const a = words.slice(0, i).join(" "), b = words.slice(i).join(" ");
      const wa = mctx.measureText(a).width, wb = mctx.measureText(b).width;
      if (wa <= maxW && wb <= maxW) {
        const score = Math.max(wa, wb) + (wa <= wb * 1.05 ? 0 : 0.15 * (wa - wb)) + breakCost(a);
        if (!best || score < best[0]) best = [score, [a, b]];
      }
    }
    if (best) { out.push(...best[1]); continue; }
    let line = "";
    for (const w of words) {
      const t = (line + " " + w).trim();
      if (mctx.measureText(t).width <= maxW || !line) line = t; else { out.push(line); line = w; }
    }
    if (line) out.push(line);
  }
  return out;
}


// ---------- định dạng từng chữ: {c=#hex s=1.3 b hl=#hex|chữ} ----------
const SPAN_RE = /\{([^|{}]*)\|([^{}]*)\}/g;
function parseAttrs(str) {
  const o = {};
  for (const tok of (str || "").split(/\s+/)) {
    if (!tok) continue;
    if (tok === "b") o.b = true;
    else if (tok.includes("=")) {
      const [k, v] = tok.split("=");
      if (k === "s" && !isNaN(parseFloat(v))) o.s = Math.max(0.3, Math.min(4, parseFloat(v)));
      else if ((k === "c" || k === "hl") && /^#[0-9a-fA-F]{6}$/.test(v)) o[k] = v.toLowerCase();
    }
  }
  return o;
}
function attrKey(o) {
  const parts = [];
  if (o.b) parts.push("b");
  if (o.c) parts.push("c=" + o.c);
  if (o.hl) parts.push("hl=" + o.hl);
  if (o.s && Math.abs(o.s - 1) > 1e-3) parts.push("s=" + (+o.s.toFixed(2)));
  return parts.join(" ");
}
function runsOf(text) {
  const out = []; let pos = 0, m;
  SPAN_RE.lastIndex = 0;
  while ((m = SPAN_RE.exec(text))) {
    if (m.index > pos) out.push([text.slice(pos, m.index), {}]);
    out.push([m[2], parseAttrs(m[1])]);
    pos = SPAN_RE.lastIndex;
  }
  if (pos < text.length) out.push([text.slice(pos), {}]);
  return out.filter((r) => r[0]);
}
const plainOf = (text) => runsOf(text || "").map((r) => r[0]).join("");
function charModel(text) {
  let p = ""; const a = [];
  for (const [t, at] of runsOf(text || "")) { const k = attrKey(at); p += t; for (let i = 0; i < t.length; i++) a.push(k); }
  return { p, a };
}
function serialize(p, a) {
  let out = "", i = 0;
  while (i < p.length) {
    let j = i; while (j < p.length && a[j] === a[i]) j++;
    const seg = p.slice(i, j).replace(/[{}|]/g, "");
    out += a[i] ? `{${a[i]}|${seg}}` : seg.replace(/[{}]/g, "");
    i = j;
  }
  return out;
}
function wordsOf(text) {
  const out = []; let cur = [];
  for (const [t, at] of runsOf(text || "")) {
    let buf = "";
    for (const ch of t) {
      if (ch === " " || ch === "\t" || ch === "\n") {
        if (buf) { cur.push([buf, at]); buf = ""; }
        if (cur.length) { out.push(cur); cur = []; }
        if (ch === "\n") out.push("\n");
      } else buf += ch;
    }
    if (buf) cur.push([buf, at]);
  }
  if (cur.length) out.push(cur);
  return out;
}
const escHtml = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
function spanCss(at, forEditor) {
  const css = [];
  if (at.c) css.push(`color:${at.c}`);
  if (at.b) css.push("font-weight:700");
  if (at.s && at.s !== 1) css.push(`font-size:${forEditor ? Math.min(1.6, Math.max(0.7, at.s)) : at.s}em`);
  if (at.hl) css.push(`background:${at.hl};border-radius:.18em;padding:0 .14em;margin:0 -.14em;-webkit-box-decoration-break:clone;box-decoration-break:clone`);
  return css.join(";");
}
function richHtml(text, forEditor) {
  return runsOf(text || "").map(([t, at]) => {
    const k = attrKey(at);
    return k ? `<span data-a="${k}" style="${spanCss(at, forEditor)}">${escHtml(t)}</span>` : escHtml(t);
  }).join("");
}
// layout giống engine/render.py (đơn vị px khung tham chiếu)
function pieceFont(st, at) {
  const size = st.font_size * (at.s || 1);
  const pst = at.b ? { ...st, weight: 700 } : st;
  return { css: `${pst.weight || 500} ${size}px ${fontFor(pst)}`, size };
}
function balanced(items, spaceW, maxW, size) {
  const out = []; let para = [];
  const flush = (idx) => {
    if (!idx.length) return;
    const ws = idx.map((i) => items[i][1]);
    const total = ws.reduce((a, b) => a + b, 0) + spaceW * (idx.length - 1);
    if (total <= maxW) { out.push(idx); return; }
    let best = null;
    for (let j = 1; j < idx.length; j++) {
      const wa = ws.slice(0, j).reduce((a, b) => a + b, 0) + spaceW * (j - 1);
      const wb = ws.slice(j).reduce((a, b) => a + b, 0) + spaceW * (idx.length - j - 1);
      if (wa <= maxW && wb <= maxW) {
        const first = idx.slice(0, j).map((i) => items[i][0]).join(" ");
        let bc = 0;
        if (/[,;:.!?]$/.test(first)) bc = -6 * size; else if (WEAK_END.has(first.split(" ").pop().toLowerCase())) bc = 2 * size;
        const score = Math.max(wa, wb) + (wa <= wb * 1.05 ? 0 : 0.15 * (wa - wb)) + bc;
        if (!best || score < best[0]) best = [score, j];
      }
    }
    if (best) { out.push(idx.slice(0, best[1]), idx.slice(best[1])); return; }
    let line = [], lw = 0;
    for (const i of idx) {
      const w = items[i][1], add = line.length ? lw + spaceW + w : w;
      if (add <= maxW || !line.length) { line.push(i); lw = add; } else { out.push(line); line = [i]; lw = w; }
    }
    if (line.length) out.push(line);
  };
  items.forEach((it, i) => { if (it[0] === "\n") { flush(para); para = []; } else para.push(i); });
  flush(para);
  return out;
}
function layoutRich(text, st) {
  mctx.font = `${st.weight || 500} ${st.font_size}px ${fontFor(st)}`;
  const spaceW = mctx.measureText(" ").width;
  const ws = wordsOf(text).map((w) => {
    if (w === "\n") return { text: "\n", w: 0, pieces: [] };
    const pieces = w.map(([t, at]) => { const f = pieceFont(st, at); mctx.font = f.css; return { t, at, w: mctx.measureText(t).width }; });
    return { text: w.map((p) => p[0]).join(""), w: pieces.reduce((a, p) => a + p.w, 0), pieces };
  });
  const lines = balanced(ws.map((w) => [w.text, w.w]), spaceW, st.max_width, st.font_size).map((l) => l.map((i) => ws[i]));
  const widths = lines.map((l) => l.reduce((a, w) => a + w.w, 0) + spaceW * (l.length - 1));
  const scales = lines.map((l) => Math.max(1, ...l.flatMap((w) => w.pieces.map((p) => p.at.s || 1))));
  return { lines, widths, scales, spaceW };
}

// ---------- overlay preview ----------
function videoRect() {
  const v = $("#viewer").getBoundingClientRect();
  const vw = video.videoWidth || 16, vh = video.videoHeight || 9;
  const sc = Math.min(v.width / vw, v.height / vh);
  const w = vw * sc, h = vh * sc;
  return { x: (v.width - w) / 2, y: (v.height - h) / 2, w, h };
}
let lastOv = null;
function activeIndex(t) {
  for (let i = 0; i < S.cues.length; i++) if (t >= S.cues[i].start && t < S.cues[i].end) return i;
  return -1;
}
const CUE_KEYS = ["font_path","font_family","font_face","font_size","weight","line_height","text_color","box_color","box_opacity","pad_x","pad_y","radius","bottom","max_width","align","margin_x","offset_x","offset_y","box_on","shadow_on","shadow_color","shadow_opacity","shadow_blur","shadow_x","shadow_y"];
const STYLE_DEFAULTS = { align: "center", margin_x: 200, offset_x: 0, offset_y: 0, box_on: true, shadow_on: false,
  shadow_color: "#000000", shadow_opacity: 0.75, shadow_blur: 10, shadow_x: 0, shadow_y: 4 };
function hasOverride(c) { return c && c.style && Object.keys(c.style).some((k) => CUE_KEYS.includes(k)); }
const trackStyle = (id) => (S.style && S.style.track_styles && S.style.track_styles[id]) || null;
function baseStyle(trackId) {               // style chung + style riêng của loại sub (ENG / VIE)
  const st = { ...STYLE_DEFAULTS, ...S.style };
  delete st.track_styles;
  const ts = isDual() && trackId ? trackStyle(trackId) : null;
  if (ts) for (const k of CUE_KEYS) if (ts[k] !== undefined && ts[k] !== null && ts[k] !== "") st[k] = ts[k];
  return st;
}
function effStyle(c) {
  const st = baseStyle(c && trackOf(c));
  if (c && c.style) for (const k of CUE_KEYS) if (c.style[k] !== undefined && c.style[k] !== null && c.style[k] !== "") st[k] = c.style[k];
  return st;
}
function updateOverlay(force) {
  const t = video.currentTime;
  const i = activeIndex(t);
  const c = S.cues[i];
  const key = i + "|" + (c ? c.text + JSON.stringify(c.style || {}) : "") + "|" + $("#viewer").clientWidth + "x" + $("#viewer").clientHeight + "|" + (i === S.sel);
  if (!force && key === lastOv) return;
  lastOv = key;
  const ov = $("#overlay");
  const r = videoRect();
  Object.assign(ov.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" });
  ov.innerHTML = "";
  $$(".cue.active").forEach((e) => e.classList.remove("active"));
  if (i < 0) return;
  const el = document.querySelector(`.cue[data-i="${i}"]`);
  if (el) el.classList.add("active");
  const st = effStyle(c), k = r.h / REF_H, refW = r.w / k;
  const Lr = layoutRich(c.text, st);
  const textW = Math.max(0, ...Lr.widths);
  const boxW = textW + 2 * st.pad_x;
  let x0 = st.align === "left" ? st.margin_x : st.align === "right" ? refW - st.margin_x - boxW : (refW - boxW) / 2;
  x0 += +st.offset_x || 0;
  const box = document.createElement("div");
  box.className = "box" + (i === S.sel ? " selbox" : "");
  box.dataset.i = i;
  box.title = "Kéo để dời sub này · ⇧ khoá dọc · double-click về vị trí chuẩn";
  const rgb = st.box_color.match(/\w\w/g).map((h) => parseInt(h, 16));
  Object.assign(box.style, {
    left: x0 * k + "px",
    width: boxW * k + "px",
    bottom: (st.bottom + (+st.offset_y || 0)) * k + "px",
    padding: `${st.pad_y * k}px ${st.pad_x * k}px`,
    borderRadius: st.radius * k + "px",
    background: st.box_on === false ? "transparent" : `rgba(${rgb.join(",")},${st.box_opacity})`,
    color: st.text_color,
    textShadow: st.shadow_on ? (() => {
      const sc = (st.shadow_color || "#000000").match(/\w\w/g).map((h) => parseInt(h, 16));
      return `${(+st.shadow_x || 0) * k}px ${(+st.shadow_y || 0) * k}px ${(+st.shadow_blur || 0) * k}px rgba(${sc.join(",")},${st.shadow_opacity ?? 0.75})`;
    })() : "none",
    fontSize: st.font_size * k + "px",
    lineHeight: st.font_size * st.line_height * k + "px",
    fontWeight: st.weight,
    fontFamily: fontFor(st),
    textAlign: st.align,
  });
  Lr.lines.forEach((l, li) => {
    const d = document.createElement("div");
    d.style.lineHeight = st.font_size * st.line_height * Lr.scales[li] * k + "px";
    // gom các mảnh liền nhau cùng định dạng (kể cả khoảng trắng giữa 2 từ cùng định dạng)
    const segs = [];
    l.forEach((w, wi) => {
      if (wi) {
        const pa = l[wi - 1].pieces.at(-1)?.at || {}, na = w.pieces[0]?.at || {};
        segs.push([" ", attrKey(pa) === attrKey(na) ? pa : {}]);
      }
      for (const p of w.pieces) segs.push([p.t, p.at]);
    });
    const merged = [];
    for (const [t, at] of segs) {
      const kk = attrKey(at);
      if (merged.length && merged.at(-1)[2] === kk) merged.at(-1)[0] += t; else merged.push([t, at, kk]);
    }
    d.innerHTML = merged.map(([t, at, kk]) => (kk ? `<span style="${spanCss(at, false)}">${escHtml(t)}</span>` : escHtml(t))).join("");
    box.appendChild(d);
  });
  ov.appendChild(box);
}

// kéo sub trên màn hình -> chỉnh riêng offset của sub đó
$("#overlay").addEventListener("mousedown", (e) => {
  const box = e.target.closest(".box");
  if (!box || e.button !== 0) return;
  e.preventDefault();
  const i = +box.dataset.i, c = S.cues[i], st = effStyle(c);
  if (S.sel !== i) select(i, false);
  pushUndo();
  const k = videoRect().h / REF_H * S.vz.s;
  S.ovDrag = { i, x: e.clientX, y: e.clientY, ox: +st.offset_x || 0, oy: +st.offset_y || 0, k, moved: false };
});
window.addEventListener("mousemove", (e) => {
  const d = S.ovDrag;
  if (!d) return;
  let dx = e.clientX - d.x, dy = e.clientY - d.y;
  if (!d.moved && Math.hypot(dx, dy) < 3) return;
  d.moved = true;
  if (e.shiftKey) dx = 0;
  const c = S.cues[d.i];
  c.style = { ...(c.style || {}), offset_x: Math.round(d.ox + dx / d.k), offset_y: Math.round(d.oy - dy / d.k) };
  updateOverlay(true);
  if (S.scope === "cue") fillStyleDlg();
});
window.addEventListener("mouseup", () => {
  const d = S.ovDrag;
  S.ovDrag = null;
  if (!d) return;
  if (!d.moved) S.undo.pop(); else changed();
});
$("#overlay").addEventListener("dblclick", (e) => {
  const box = e.target.closest(".box");
  if (!box) return;
  const c = S.cues[+box.dataset.i];
  if (!c.style || (c.style.offset_x === undefined && c.style.offset_y === undefined)) return;
  pushUndo();
  delete c.style.offset_x; delete c.style.offset_y;
  if (!Object.keys(c.style).length) delete c.style;
  changed(); if (S.scope === "cue") fillStyleDlg();
});

// ---------- cue list ----------
function renderList() {
  const list = $("#cueList");
  const keep = list.scrollTop;
  list.innerHTML = "";
  let warn = 0;
  S.cues.forEach((c, i) => {
    const row = document.createElement("div");
    row.className = "cue" + (i === S.sel ? " sel" : isSel(i) ? " msel" : "") + (hasOverride(c) ? " ovr" : "");
    row.dataset.i = i;
    const low = c.conf !== undefined && c.conf < 0.45;
    if (low) warn++;
    const k = laneOf(c);
    const trk = isDual() ? `<button class="trk t${k}" title="Đổi track (T)">${trackLabel(c)}</button>` : "";
    row.innerHTML = `<div class="num">${i + 1}${trk}</div><div class="tcs">${tc(c.start)} → ${tc(c.end)}
      <span>${(c.end - c.start).toFixed(1)}s</span>${low ? '<span class="warn">● khớp kém</span>' : ""}${hasOverride(c) ? '<span class="ovtag">◆ riêng</span>' : ""}</div>`;
    if (i === S.sel) {
      row.appendChild(makeEditor(c));
      row.appendChild(makeToolbar(c));
    } else {
      const d = document.createElement("div");
      d.className = "txt"; d.innerHTML = richHtml(c.text, true);
      row.appendChild(d);
    }
    if (c.src && c.src.trim() !== plainOf(c.text).trim()) {
      const o = document.createElement("div");
      o.className = "src"; o.textContent = c.src; o.title = "Lời gốc (giọng nói)";
      row.appendChild(o);
    }
    const tb = row.querySelector(".trk");
    if (tb) tb.addEventListener("mousedown", (e) => { e.stopPropagation(); e.preventDefault(); cycleTrack(i); });
    row.addEventListener("mousedown", (e) => {
      if (e.shiftKey && S.sel >= 0) {          // ⇧-click: chọn cả dải từ sub đang chọn tới sub này
        const [a, b] = [Math.min(S.sel, i), Math.max(S.sel, i)];
        for (let k = a; k <= b; k++) S.multi.add(S.cues[k]);
        select(i, false, true);
      } else if (e.metaKey || e.ctrlKey) {     // ⌘-click: thêm / bớt 1 sub
        toggleSel(i);
      } else select(i, true);
    });
    list.appendChild(row);
  });
  list.scrollTop = keep;
  $("#cueCount").textContent = S.cues.length;
  applySearch();
  $("#btnReview").textContent = `Cần soát (${warn})`;
  $("#btnExport").disabled = !S.cues.length;
}

// ---------- ô soạn chữ có định dạng ----------
function editorText(ed) {
  // DOM -> markup
  let p = ""; const a = [];
  const walk = (node, key) => {
    for (const n of node.childNodes) {
      if (n.nodeType === 3) { p += n.nodeValue; for (let i = 0; i < n.nodeValue.length; i++) a.push(key); }
      else if (n.nodeName === "BR") { p += "\n"; a.push(""); }
      else {
        const isBlock = n.nodeName === "DIV" || n.nodeName === "P";
        if (isBlock && p.length && !p.endsWith("\n")) { p += "\n"; a.push(""); }
        walk(n, n.dataset && n.dataset.a !== undefined ? n.dataset.a : key);
      }
    }
  };
  walk(ed, "");
  const p2 = p.replace(/ /g, " ");
  return serialize(p2, a);
}
function selOffsets(ed) {
  const sel = window.getSelection();
  if (!sel.rangeCount || !ed.contains(sel.anchorNode)) return null;
  const r = sel.getRangeAt(0), pre = document.createRange();
  pre.selectNodeContents(ed); pre.setEnd(r.startContainer, r.startOffset);
  const start = pre.toString().length;
  return { start, end: start + r.toString().length };
}
function setSel(ed, start, end) {
  const pos = (off) => {
    const it = document.createTreeWalker(ed, NodeFilter.SHOW_TEXT); let n, acc = 0;
    while ((n = it.nextNode())) { if (acc + n.nodeValue.length >= off) return [n, off - acc]; acc += n.nodeValue.length; }
    return [ed, ed.childNodes.length];
  };
  const [sn, so] = pos(start), [en, eo] = pos(end);
  const r = document.createRange(); r.setStart(sn, so); r.setEnd(en, eo);
  const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
}
function makeEditor(c) {
  const ed = document.createElement("div");
  ed.className = "editor"; ed.contentEditable = "true"; ed.spellcheck = false;
  ed.innerHTML = richHtml(c.text, true);
  let snap0 = null;
  ed.addEventListener("focus", () => { snap0 = JSON.stringify(S.cues); });
  ed.addEventListener("beforeinput", () => { if (snap0) { S.undo.push(snap0); S.redo = []; snap0 = null; } });
  ed.addEventListener("input", () => { c.text = editorText(ed); draw(); updateOverlay(true); scheduleSave(); });
  ed.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); document.execCommand("insertText", false, "\n"); }
    if (e.key === "Escape") ed.blur();
  });
  ed.addEventListener("paste", (e) => { e.preventDefault(); document.execCommand("insertText", false, (e.clipboardData.getData("text/plain") || "").replace(/[{}|]/g, "")); });
  ed.addEventListener("mousedown", (e) => e.stopPropagation());
  ed.addEventListener("mouseup", () => (S.lastSel = selOffsets(ed)));
  ed.addEventListener("keyup", () => (S.lastSel = selOffsets(ed)));
  return ed;
}
function applyFmt(c, fn) {
  const ed = document.querySelector(".cue.sel .editor");
  if (!ed) return;
  let r = selOffsets(ed) || S.lastSel;
  const m = charModel(c.text);
  if (!r) return status("Bôi chọn chữ cần định dạng trước.");
  let { start, end } = r;
  if (start === end) { // chưa bôi: lấy nguyên từ tại con trỏ
    while (start > 0 && !/\s/.test(m.p[start - 1])) start--;
    while (end < m.p.length && !/\s/.test(m.p[end])) end++;
  }
  if (start === end) return;
  pushUndo();
  for (let i = start; i < end; i++) m.a[i] = attrKey(fn(parseAttrs(m.a[i])));
  c.text = serialize(m.p, m.a);
  ed.innerHTML = richHtml(c.text, true);
  setSel(ed, start, end); S.lastSel = { start, end };
  draw(); updateOverlay(true); scheduleSave();
  const row = ed.closest(".cue"); const tcs = row && row.querySelector(".tcs");
}
function makeToolbar(c) {
  const tb = document.createElement("div");
  tb.className = "fmtbar";
  tb.innerHTML = `
    <button data-f="c" data-v="#f4c430" title="Chữ vàng"><i style="background:#f4c430"></i></button>
    <button data-f="c" data-v="#ff5a5f" title="Chữ đỏ"><i style="background:#ff5a5f"></i></button>
    <button data-f="c" data-v="#4fb3ff" title="Chữ xanh"><i style="background:#4fb3ff"></i></button>
    <label class="pick" title="Màu chữ khác"><input type="color" data-f="cpick" value="#f4c430">🎨</label>
    <button data-f="b" title="Đậm"><b>B</b></button>
    <button data-f="s-" title="Nhỏ hơn">A−</button>
    <button data-f="s+" title="To hơn">A+</button>
    <button data-f="hl" title="Highlight (nền sau chữ)">▌HL</button>
    <label class="pick" title="Màu highlight"><input type="color" data-f="hlpick" value="${S.hlColor || "#e63946"}">▾</label>
    <button data-f="clear" title="Xoá định dạng">✕</button>
    <span class="spacer"></span>
    <button data-act="cuestyle" class="wide" title="Mở Style chỉ cho sub này">Style riêng…</button>`;
  tb.addEventListener("mousedown", (e) => { if (e.target.tagName !== "INPUT") e.preventDefault(); e.stopPropagation(); });
  tb.querySelector('[data-act="cuestyle"]').onclick = () => { S.scope = "cue"; showTab("style"); };
  tb.querySelectorAll("button[data-f]").forEach((b) => (b.onclick = () => {
    const f = b.dataset.f, v = b.dataset.v;
    applyFmt(c, (at) => {
      if (f === "c") { if (at.c === v) delete at.c; else at.c = v; }
      else if (f === "b") { if (at.b) delete at.b; else at.b = true; }
      else if (f === "s+") at.s = Math.min(3, +((at.s || 1) + 0.1).toFixed(2));
      else if (f === "s-") at.s = Math.max(0.5, +((at.s || 1) - 0.1).toFixed(2));
      else if (f === "hl") { if (at.hl) delete at.hl; else at.hl = S.hlColor || "#e63946"; }
      else if (f === "clear") return {};
      return at;
    });
  }));
  tb.querySelector('[data-f="cpick"]').addEventListener("change", (e) => applyFmt(c, (at) => ({ ...at, c: e.target.value })));
  tb.querySelector('[data-f="hlpick"]').addEventListener("change", (e) => { S.hlColor = e.target.value; applyFmt(c, (at) => ({ ...at, hl: e.target.value })); });
  return tb;
}

// ---------- chọn nhiều sub: kéo khung trên timeline, ⇧/⌘-click, ⌘A ----------
S.multi = new Set();                         // các sub đang chọn thêm (giữ object sub, không giữ số thứ tự)
const isSel = (i) => i === S.sel || S.multi.has(S.cues[i]);
function selIdx() {                          // số thứ tự các sub đang chọn, tăng dần
  const out = [];
  S.cues.forEach((c, i) => { if (isSel(i)) out.push(i); });
  return out;
}
const multiOn = () => selIdx().length > 1;
function clearMulti() { S.multi.clear(); }
function toggleSel(i) {
  if (S.sel >= 0) S.multi.add(S.cues[S.sel]);
  const c = S.cues[i];
  if (S.multi.has(c) && S.multi.size > 1) {
    S.multi.delete(c);
    const rest = selIdx();
    S.sel = rest.length ? rest[0] : -1;
    renderList(); draw(); updateOverlay(true);
    if (!$("#paneStyle").classList.contains("hidden")) fillStyleDlg();
  } else { S.multi.add(c); select(i, false, true); }
  status(`Đang chọn ${selIdx().length} sub.`);
}
function select(i, seek, keepMulti) {
  if (!keepMulti) clearMulti();
  if (i === S.sel && !seek && !keepMulti) { renderList(); draw(); return; }
  S.sel = i;
  renderList();
  if (!$("#paneStyle").classList.contains("hidden")) fillStyleDlg();
  updateOverlay(true);
  if (i >= 0) {
    if (seek) video.currentTime = S.cues[i].start + 0.001;
    const el = document.querySelector(`.cue[data-i="${i}"]`);
    if (el) el.scrollIntoView({ block: "nearest" });
    ensureVisible(S.cues[i].start);
  }
  draw();
}

// ---------- sub song ngữ: dải toggle ENG / VIE trên timeline ----------
// Dải mỏng phía trên hàng sub cho biết đoạn nào hiện sub tiếng Anh (ENG, mặc định) và đoạn nào
// bật sang sub tiếng Việt (VIE, thường là khúc người nước ngoài nói). Sub tự theo dải.
const DUAL_TRACKS = [{ id: "en", label: "ENG" }, { id: "vi", label: "VIE" }];
const TRACK_COLORS = [
  { fill: "#1d3354", line: "#3a6bb0", num: "#7fa6d9" },
  { fill: "#163b30", line: "#2f9b78", num: "#6fd0ad" },
];
const STRIP_H = 24, STRIP_GAP = 4;
S.regions = [];
const isDual = () => !!(S.tracks && S.tracks.length > 1);
function laneOf(c) {
  if (!isDual()) return 0;
  const k = S.tracks.findIndex((t) => t.id === c.track);
  return k < 0 ? 0 : k;
}
function laneGeom() {                       // hàng sub (nằm dưới dải VIE/ENG khi bật)
  const o = isDual() ? STRIP_H + STRIP_GAP : 0;
  return { y: TRACK_Y + o, h: Math.max(20, TRACK_H - o) };
}
function laneAt(y) { const g = laneGeom(); return y >= g.y && y <= g.y + g.h ? 0 : -1; }
const inStrip = (y) => isDual() && y >= TRACK_Y - 2 && y < TRACK_Y + STRIP_H + STRIP_GAP / 2;
const trackOf = (c) => (isDual() ? (S.tracks[laneOf(c)] || S.tracks[0]).id : undefined);
const trackLabel = (c) => (isDual() ? (S.tracks[laneOf(c)] || S.tracks[0]).label : "");
const regionAt = (t) => S.regions.findIndex((r) => t >= r.s && t <= r.e);
const subLangAt = (t) => (regionAt(t) >= 0 ? "VIE" : "ENG");
function applyRegions() {
  if (!isDual()) return;
  S.cues.forEach((c) => {
    const t = regionAt((c.start + c.end) / 2) >= 0 ? S.tracks[1].id : S.tracks[0].id;
    if (c.track && c.track !== t && c.alt) [c.text, c.alt] = [c.alt, c.text];   // đổi ENG ⇄ VIE: đổi luôn chữ
    c.track = t;
  });
}
function normRegions(join = 0.05) {
  S.regions.sort((a, b) => a.s - b.s);
  const out = [];
  for (const r of S.regions) {
    const last = out[out.length - 1];
    if (last && r.s - last.e <= join) last.e = Math.max(last.e, r.e);
    else out.push({ ...r });
  }
  S.regions = out.filter((r) => r.e - r.s >= 0.2).map((r) => ({ ...r, s: snap(r.s), e: snap(r.e) }));
}
function flipCueRegion(i) {                 // đổi ENG ⇄ VIE đúng bằng thời gian của 1 sub
  const c = S.cues[i], k = regionAt((c.start + c.end) / 2);
  if (k >= 0) {
    const r = S.regions[k], parts = [];
    if (c.start - r.s > 0.2) parts.push({ ...r, e: c.start });
    if (r.e - c.end > 0.2) parts.push({ ...r, s: c.end });
    S.regions.splice(k, 1, ...parts);
  } else {
    S.regions.push({ s: c.start, e: c.end, lang: "en" });
    normRegions(1.0);
  }
}
function cycleTrack(i = S.sel) {
  if (i < 0 || !isDual()) return;
  pushUndo();
  flipCueRegion(i);
  changed();
  const c = S.cues[i];
  status(`Sub #${i + 1} → ${subLangAt((c.start + c.end) / 2)}`);
}
function setDual(on) {
  if (on === isDual()) return;
  pushUndo();
  if (on) {
    S.tracks = DUAL_TRACKS.map((t) => ({ ...t }));
    status("Bật toggle ENG / VIE: kéo trên dải để bật VIE cho khúc cần sub tiếng Việt, còn lại là ENG.");
  } else {
    if (S.regions.length && !confirm(`Đang có ${S.regions.length} khúc VIE. Tắt toggle thì mọi sub về 1 loại (khúc vẫn được giữ nếu bật lại). Tiếp tục?`)) { S.undo.pop(); return; }
    S.tracks = null;
    status("Đã tắt toggle ENG / VIE.");
  }
  syncDualBtn(); fillStyleDlg();
  resizeCanvas(); changed();
}
function syncDualBtn() {
  const b = $("#btnDual");
  if (b) { b.classList.toggle("on", isDual()); b.innerHTML = isDual() ? "ENG ⇄ VIE <b>BẬT</b>" : "ENG ⇄ VIE"; }
}
function snapEdge(t) {                      // mép khúc tự hít vào mép sub gần nhất (8px)
  let best = snap(t), bd = 8;
  for (const c of S.cues) for (const v of [c.start, c.end]) {
    const d = Math.abs(t2x(v) - t2x(t));
    if (d < bd) { bd = d; best = v; }
  }
  return best;
}
function hitStrip(x, y) {
  if (!inStrip(y)) return null;
  for (let k = 0; k < S.regions.length; k++) {
    const r = S.regions[k], x0 = t2x(r.s), x1 = t2x(r.e);
    if (Math.abs(x - x0) <= 6) return { r: k, mode: "rin" };
    if (Math.abs(x - x1) <= 6) return { r: k, mode: "rout" };
    if (x > x0 && x < x1) return { r: k, mode: "rbody" };
  }
  return { mode: "rempty" };
}
function stripDrag(d, x) {
  if (!d.moved && Math.abs(x - d.x0) < 4) return;
  d.moved = true;
  const t = Math.max(0, Math.min(S.dur || 1e9, snapEdge(x2t(x))));
  if (d.mode === "rnew") {
    if (d.r === undefined) { S.regions.push({ s: d.t0, e: d.t0, lang: "en" }); d.r = S.regions.length - 1; }
    const r = S.regions[d.r];
    r.s = Math.min(d.t0, t); r.e = Math.max(d.t0, t);
  } else if (d.mode === "rin" || d.mode === "rout") {
    const r = S.regions[d.r], prev = S.regions[d.r - 1], next = S.regions[d.r + 1];
    if (d.mode === "rin") r.s = Math.max(prev ? prev.e : 0, Math.min(r.e - 0.2, t));
    else r.e = Math.min(next ? next.s : S.dur || 1e9, Math.max(r.s + 0.2, t));
  }
  applyRegions(); draw(); updateOverlay(true);
}
function drawStrip(W) {
  const y = TRACK_Y, h = STRIP_H;
  ctx.fillStyle = "#101a2c"; ctx.fillRect(0, y, W, h);           // nền = ENG (mặc định)
  ctx.font = "600 10.5px -apple-system, Inter, sans-serif"; ctx.textBaseline = "middle";
  // nhãn ENG ở các khoảng giữa khúc VIE
  const edges = [0, ...S.regions.flatMap((r) => [r.s, r.e]), S.dur || x2t(W)];
  for (let k = 0; k < edges.length; k += 2) {
    const x0 = Math.max(0, t2x(edges[k])), x1 = Math.min(W, t2x(edges[k + 1]));
    if (x1 - x0 < 34) continue;
    ctx.fillStyle = "#6f8fc0";
    ctx.fillText("ENG", x0 + 8, y + h / 2 + 1);
  }
  S.regions.forEach((r, k) => {
    const x0 = t2x(r.s), x1 = t2x(r.e);
    if (x1 < 0 || x0 > W) return;
    const sel = k === S.selRegion;
    rr(x0, y + 1, Math.max(3, x1 - x0), h - 2, 5);
    ctx.fillStyle = sel ? "#2c8c6b" : "#1f6f55"; ctx.fill();
    ctx.lineWidth = sel ? 2 : 1; ctx.strokeStyle = sel ? "#f4c430" : "#46c79a"; ctx.stroke();
    ctx.fillStyle = "#e9fff6";
    if (x1 - x0 > 30) { ctx.save(); ctx.beginPath(); ctx.rect(x0, y, x1 - x0, h); ctx.clip();
      ctx.fillText("VIE", Math.max(x0, 0) + 8, y + h / 2 + 1); ctx.restore(); }
    ctx.fillStyle = "#46c79a"; ctx.fillRect(x0, y + 4, 2, h - 8); ctx.fillRect(x1 - 2, y + 4, 2, h - 8);  // tay nắm mép
  });
  ctx.textBaseline = "alphabetic";
}

// ---------- timeline ----------
function resizeCanvas() {
  const dpr = window.devicePixelRatio || 1;
  canvas.width = canvas.clientWidth * dpr;
  canvas.height = canvas.clientHeight * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  TRACK_H = Math.max(40, canvas.clientHeight - TRACK_Y - 10);
  draw();
}
const x2t = (x) => S.scroll + x / S.pxPerSec;
const t2x = (t) => (t - S.scroll) * S.pxPerSec;
function ensureVisible(t) {
  const w = canvas.clientWidth;
  if (t2x(t) < 40 || t2x(t) > w - 80) S.scroll = Math.max(0, t - (w * 0.25) / S.pxPerSec);
}
function niceStep() {
  const target = 90 / S.pxPerSec;
  for (const s of [0.04, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300]) if (s >= target) return s;
  return 600;
}
function rr(x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}
function draw() {
  const W = canvas.clientWidth, H = canvas.clientHeight;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#0d1017"; ctx.fillRect(0, 0, W, H);
  // ruler
  ctx.fillStyle = "#12151d"; ctx.fillRect(0, 0, W, RULER);
  const step = niceStep();
  ctx.font = "10px ui-monospace, Menlo, monospace"; ctx.fillStyle = "#6b7182"; ctx.strokeStyle = "#2a3040";
  for (let t = Math.floor(S.scroll / step) * step; t < x2t(W); t += step) {
    const x = Math.round(t2x(t)) + 0.5;
    ctx.beginPath(); ctx.moveTo(x, RULER - 7); ctx.lineTo(x, H); ctx.stroke();
    ctx.fillText(tc(t).slice(3), x + 3, 13);
  }
  // thumbnails
  drawThumbs(W);
  // waveform
  if (S.wave.length) {
    ctx.fillStyle = "#33415e";
    const mid = WAVE_Y + WAVE_H / 2;
    for (let x = 0; x < W; x++) {
      const a = Math.floor(x2t(x) * 100), b = Math.max(a + 1, Math.floor(x2t(x + 1) * 100));
      let m = 0;
      for (let k = a; k < b && k < S.wave.length; k++) m = Math.max(m, S.wave[k] || 0);
      const h = m * (WAVE_H / 2 - 2);
      if (h > 0.3) ctx.fillRect(x, mid - h, 1, h * 2);
    }
  }
  // end of clip
  if (S.dur) { const xe = t2x(S.dur); if (xe < W) { ctx.fillStyle = "rgba(0,0,0,.55)"; ctx.fillRect(xe, 0, W - xe, H); } }
  // dải toggle VIE / ENG
  if (isDual()) drawStrip(W);
  // cues
  ctx.font = "12px -apple-system, Inter, sans-serif";
  S.cues.forEach((c, i) => {
    const x0 = t2x(c.start), x1 = t2x(c.end);
    if (x1 < 0 || x0 > W) return;
    const k = laneOf(c), g = laneGeom(k), col = TRACK_COLORS[k % TRACK_COLORS.length];
    const TY = g.y, TH = g.h;
    const sel = isSel(i), low = c.conf !== undefined && c.conf < 0.45;
    rr(x0 + 0.5, TY, Math.max(2, x1 - x0 - 1), TH, 5);
    const ovr = hasOverride(c);
    if (S.matches.includes(i) && !sel) { ctx.save(); rr(x0 - 1.5, TY - 1.5, Math.max(2, x1 - x0 + 2), TH + 3, 6); ctx.strokeStyle = "#ffffff"; ctx.lineWidth = 1.5; ctx.stroke(); ctx.restore(); rr(x0 + 0.5, TY, Math.max(2, x1 - x0 - 1), TH, 5); }
    ctx.fillStyle = sel ? (ovr ? "#45254f" : "#3b3210") : ovr ? "#3a2152" : col.fill; ctx.fill();
    ctx.lineWidth = sel ? 2 : 1;
    ctx.strokeStyle = sel ? "#f4c430" : low ? "#ff9d3a" : ovr ? "#b072ff" : col.line; ctx.stroke();
    ctx.save(); ctx.beginPath(); ctx.rect(x0 + 4, TY, Math.max(0, x1 - x0 - 8), TH); ctx.clip();
    const numTxt = String(i + 1) + (ovr ? " ◆" : "");
    ctx.fillStyle = sel ? "#f4c430" : ovr ? "#c9a2ff" : col.num; ctx.fillText(numTxt, x0 + 6, TY + 15);
    ctx.fillStyle = "#dfe6f3";
    const words = plainOf(c.text).replace(/\n/g, " ").split(" ");
    if (TH < 38) {                       // track thấp: chữ nằm cùng dòng với số thứ tự
      ctx.fillText(words.join(" "), x0 + 12 + ctx.measureText(numTxt).width, TY + 15);
    } else {
      let line = "", y = TY + 31;
      for (const w of words) {
        const t = line ? line + " " + w : w;
        if (ctx.measureText(t).width > x1 - x0 - 12 && line) { ctx.fillText(line, x0 + 6, y); y += 15; line = w; if (y > TY + TH) break; }
        else line = t;
      }
      if (y <= TY + TH) ctx.fillText(line, x0 + 6, y);
    }
    ctx.restore();
  });
  if (S.drag && S.drag.mode === "box" && S.drag.moved) {    // khung kéo chọn
    const g = laneGeom(), a = Math.min(S.drag.x0, S.drag.x1), b = Math.max(S.drag.x0, S.drag.x1);
    ctx.fillStyle = "rgba(244,196,48,.12)"; ctx.fillRect(a, g.y - 4, b - a, g.h + 8);
    ctx.strokeStyle = "#f4c430"; ctx.lineWidth = 1; ctx.setLineDash([4, 3]); ctx.strokeRect(a + 0.5, g.y - 3.5, b - a, g.h + 7); ctx.setLineDash([]);
  }
  // playhead
  const px = t2x(video.currentTime || 0);
  ctx.strokeStyle = "#f4c430"; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, H); ctx.stroke();
  ctx.fillStyle = "#f4c430"; ctx.beginPath(); ctx.moveTo(px - 5, 0); ctx.lineTo(px + 5, 0); ctx.lineTo(px, 7); ctx.fill();
}

// ---------- thumbnails ----------
S.thumbs = null; S.sheetImgs = [];
async function loadThumbs() {
  for (let k = 0; k < 600; k++) {
    if (!S.project) return;
    const r = await api("/api/thumbs");
    if (r.state === "ready" && r.meta) {
      S.thumbs = r.meta;
      S.sheetImgs = r.meta.sheets.map((n) => { const im = new Image(); im.onload = draw; im.src = "/api/thumbs/" + n + "?v=" + Date.now(); return im; });
      return draw();
    }
    if (r.state === "error") return;
    await new Promise((res) => setTimeout(res, 1500));
  }
}
function drawThumbs(W) {
  ctx.fillStyle = "#0a0c11"; ctx.fillRect(0, THUMB_Y, W, THUMB_H);
  const m = S.thumbs;
  if (!m) return;
  const tw = THUMB_H * m.w / m.h, per = m.cols * m.rows;
  const end = S.dur ? Math.min(W, t2x(S.dur)) : W;
  for (let x = Math.floor(-(t2x(0) % tw)) - tw; x < end; x += tw) {
    if (x + tw < 0) continue;
    const t = Math.max(0, x2t(x + tw / 2));
    const idx = Math.min(m.count - 1, Math.floor(t / m.interval));
    const im = S.sheetImgs[Math.floor(idx / per)];
    if (!im || !im.complete || !im.naturalWidth) continue;
    const k = idx % per, sx = (k % m.cols) * m.w, sy = Math.floor(k / m.cols) * m.h;
    ctx.drawImage(im, sx, sy, m.w, m.h, x, THUMB_Y, Math.min(tw, end - x), THUMB_H);
  }
  ctx.fillStyle = "rgba(0,0,0,.25)"; ctx.fillRect(0, THUMB_Y, W, THUMB_H);
}

function hit(x, y) {
  const lane = laneAt(y);
  if (lane < 0) return null;
  // 1) sub chứa đúng vị trí chuột: chỉ bắt mép NẰM BÊN TRONG sub đó, không lấn sang sub bên cạnh
  for (let i = 0; i < S.cues.length; i++) {
    const x0 = t2x(S.cues[i].start), x1 = t2x(S.cues[i].end);
    if (x >= x0 && x <= x1) {
      const edge = Math.max(2, Math.min(8, (x1 - x0) / 4));
      if (x - x0 <= edge) return { i, mode: "in" };
      if (x1 - x <= edge) return { i, mode: "out" };
      return { i, mode: "move" };
    }
  }
  // 2) đang ở khoảng trống: bắt mép gần nhất trong 6px
  let best = null;
  S.cues.forEach((c, i) => {
    for (const [mode, t] of [["in", c.start], ["out", c.end]]) {
      const d = Math.abs(x - t2x(t));
      if (d <= 6 && (!best || d < best.d)) best = { i, mode, d };
    }
  });
  return best ? { i: best.i, mode: best.mode } : null;
}
canvas.addEventListener("mousemove", (e) => {
  if (S.drag) return;
  const hs = hitStrip(e.offsetX, e.offsetY);
  if (hs) { canvas.style.cursor = hs.mode === "rempty" ? "crosshair" : hs.mode === "rbody" ? "pointer" : "ew-resize"; return; }
  const h = hit(e.offsetX, e.offsetY);
  canvas.style.cursor = h ? (h.mode === "move" ? "grab" : "ew-resize") : "default";
});
canvas.addEventListener("mousedown", (e) => {
  if (e.button === 1) {                      // chuột giữa: kéo để cuộn timeline
    e.preventDefault();
    S.drag = { mode: "pan", x0: e.clientX, scroll0: S.scroll };
    S.follow = false;
    canvas.style.cursor = "grabbing";
    return;
  }
  if (e.button !== 0) return;
  const x = e.offsetX, y = e.offsetY;
  const hs = hitStrip(x, y);
  if (hs) {
    pushUndo();
    S.selRegion = hs.r ?? -1;
    S.drag = hs.mode === "rempty" ? { mode: "rnew", t0: snapEdge(x2t(x)), x0: x, moved: false }
                                  : { mode: hs.mode === "rbody" ? "rbody" : hs.mode, r: hs.r, x0: x, moved: false };
    if (hs.mode === "rbody") video.currentTime = Math.max(0, Math.min(S.dur, x2t(x)));
    draw(); e.preventDefault(); return;
  }
  const h = hit(x, y);
  const modKey = e.shiftKey || e.metaKey || e.ctrlKey;
  if (modKey || (!h && laneAt(y) >= 0)) {
    // giữ ⇧ / ⌘ rồi kéo ở bất kỳ đâu, hoặc kéo trên chỗ trống của hàng sub: khung chọn nhiều sub
    // (⇧ / ⌘-click không kéo lên 1 sub: thêm / bớt sub đó vào nhóm)
    S.drag = { mode: "box", x0: x, x1: x, moved: false, add: modKey, base: new Set(S.multi), baseSel: S.sel, clickIdx: h ? h.i : -1 };
    e.preventDefault(); return;
  }
  if (h && h.mode === "move" && multiOn() && isSel(h.i)) {   // kéo thân 1 sub trong nhóm: dời cả nhóm
    pushUndo();
    const idx = selIdx(), set = new Set(idx);
    let lo = -1e9, hi = 1e9;
    for (const k of idx) {
      const c = S.cues[k];
      if (!set.has(k - 1)) lo = Math.max(lo, (S.cues[k - 1] ? S.cues[k - 1].end : 0) - c.start);
      if (!set.has(k + 1)) hi = Math.min(hi, (S.cues[k + 1] ? S.cues[k + 1].start : S.dur || 1e9) - c.end);
    }
    S.drag = { mode: "gmove", x0: x, moved: false, lo, hi, items: idx.map((k) => ({ c: S.cues[k], s0: S.cues[k].start, e0: S.cues[k].end })) };
    e.preventDefault(); return;
  }
  if (h) {
    clearMulti();
    pushUndo();
    const c = S.cues[h.i];
    const nb = h.mode === "in" ? S.cues[h.i - 1] : h.mode === "out" ? S.cues[h.i + 1] : null;
    const touching = nb && Math.abs((h.mode === "in" ? nb.end : nb.start) - (h.mode === "in" ? c.start : c.end)) < 1.5 / S.fps;
    const pv = S.cues[h.i - 1], nx = S.cues[h.i + 1];
    S.drag = { ...h, x0: x, s0: c.start, e0: c.end, moved: false, roll: e.altKey && touching,
               nb, nbS: nb && nb.start, nbE: nb && nb.end,
               pvE: pv && pv.end, pvS: pv && pv.start, nxS: nx && nx.start, nxE: nx && nx.end };
    select(h.i, false);
  } else {
    S.drag = { mode: "scrub" };
    video.currentTime = Math.max(0, Math.min(S.dur, x2t(x)));
  }
  e.preventDefault();
});
window.addEventListener("mousemove", (e) => {
  const d = S.drag;
  if (!d) return;
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  if (d.mode === "pan") {
    S.scroll = Math.max(0, d.scroll0 - (e.clientX - d.x0) / S.pxPerSec);
    draw(); return;
  }
  if (d.mode === "scrub") { video.currentTime = Math.max(0, Math.min(S.dur, x2t(x))); draw(); return; }
  if (d.mode[0] === "r") { stripDrag(d, x); return; }
  if (d.mode === "box") {
    if (!d.moved && Math.abs(x - d.x0) < 4) return;
    d.moved = true; d.x1 = x;
    const t0 = x2t(Math.min(d.x0, x)), t1 = x2t(Math.max(d.x0, x));
    S.multi = d.add ? new Set(d.base) : new Set();
    if (d.add && d.baseSel >= 0 && S.cues[d.baseSel]) S.multi.add(S.cues[d.baseSel]);
    let first = -1;
    S.cues.forEach((c, i) => { if (c.end > t0 && c.start < t1) { S.multi.add(c); if (first < 0) first = i; } });
    const idx = selIdx();
    S.sel = first >= 0 ? first : idx.length ? idx[0] : -1;
    if (S.multi.size === 1 && S.cues[S.sel] && S.multi.has(S.cues[S.sel])) S.multi.clear();
    draw(); return;
  }
  if (d.mode === "gmove") {
    if (!d.moved && Math.abs(x - d.x0) < 4) return;
    d.moved = true;
    const dt = Math.max(d.lo, Math.min(d.hi, snap((x - d.x0) / S.pxPerSec)));
    for (const it of d.items) { it.c.start = it.s0 + dt; it.c.end = it.e0 + dt; }
    draw(); updateOverlay(true); return;
  }
  const c = S.cues[d.i], prev = S.cues[d.i - 1], next = S.cues[d.i + 1];
  if (!d.moved && Math.abs(x - d.x0) < 4) return; // chống lỡ tay: phải kéo quá 4px mới tính
  const dt = (x - d.x0) / S.pxPerSec, minD = 2 / S.fps;
  const lo = prev ? prev.end : 0, hi = next ? next.start : S.dur || 1e9;
  d.moved = true;
  if (d.roll && d.mode === "in") {          // ⌥ kéo mép chung: dời cả 2 sub
    const t = Math.max(d.nbS + minD, Math.min(c.end - minD, snap(d.s0 + dt)));
    c.start = t; d.nb.end = t;
  } else if (d.roll && d.mode === "out") {
    const t = Math.max(c.start + minD, Math.min(d.nbE - minD, snap(d.e0 + dt)));
    c.end = t; d.nb.start = t;
  } else if (d.mode === "move") {
    const len = d.e0 - d.s0;
    let s = snap(d.s0 + dt);
    s = Math.max(lo, Math.min(hi - len, s));
    c.start = s; c.end = snap(s + len);
  } else if (d.mode === "in") {
    // kéo mép trái lấn sang sub trước: cắt bớt đuôi sub trước (giữ tối thiểu 2 frame), kéo lùi lại thì trả về như cũ
    const floor = prev ? d.pvS + minD : 0;
    c.start = Math.max(floor, Math.min(c.end - minD, snap(d.s0 + dt)));
    if (prev) prev.end = Math.min(d.pvE, c.start);
  } else {
    // kéo mép phải lấn sang sub sau: cắt bớt đầu sub sau
    const ceil = next ? d.nxE - minD : S.dur || 1e9;
    c.end = Math.min(ceil, Math.max(c.start + minD, snap(d.e0 + dt)));
    if (next) next.start = Math.max(d.nxS, c.end);
  }
  draw(); updateOverlay(true);
});
window.addEventListener("mouseup", () => {
  const d = S.drag;
  S.drag = null;
  if (!d) return;
  if (d.mode === "pan") { canvas.style.cursor = "default"; return; }
  if (d.mode[0] === "r") {
    if (!d.moved || d.mode === "rbody") { S.undo.pop(); return; }
    normRegions(); S.selRegion = -1; changed();
    status(`Có ${S.regions.length} khúc VIE, còn lại là ENG.`);
    return;
  }
  if (d.mode === "box") {
    if (!d.moved && d.clickIdx >= 0) { toggleSel(d.clickIdx); return; }
    if (!d.moved) {                          // chỉ bấm, không kéo: bỏ chọn nhóm, dời playhead tới đó
      if (!d.add) clearMulti();
      video.currentTime = Math.max(0, Math.min(S.dur, x2t(d.x0)));
    } else status(`Đang chọn ${selIdx().length} sub · kéo 1 sub trong nhóm để dời cả nhóm · Delete xoá · M gộp`);
    renderList(); draw(); updateOverlay(true);
    if (!$("#paneStyle").classList.contains("hidden")) fillStyleDlg();
    return;
  }
  if (d.mode === "gmove") { if (!d.moved) S.undo.pop(); else changed(); return; }
  if (d.mode !== "scrub") { if (!d.moved) S.undo.pop(); else changed(); }
});
canvas.addEventListener("auxclick", (e) => { if (e.button === 1) e.preventDefault(); });
canvas.addEventListener("dblclick", (e) => {
  const hs = hitStrip(e.offsetX, e.offsetY);
  if (hs) {
    const t = x2t(e.offsetX);
    pushUndo();
    if (hs.mode === "rbody") { S.regions.splice(hs.r, 1); status("Đã tắt khúc VIE: sub trong khúc về ENG."); }
    else if (hs.mode === "rempty") {
      const i = activeIndex(t);
      if (i >= 0) flipCueRegion(i);
      else { S.regions.push({ s: Math.max(0, t - 1.5), e: Math.min(S.dur, t + 1.5), lang: "en" }); normRegions(); }
      status("Đã bật khúc VIE: kéo 2 mép để chỉnh.");
    } else { S.undo.pop(); return; }
    S.selRegion = -1; changed(); return;
  }
  if (hit(e.offsetX, e.offsetY)) return;
  if (laneAt(e.offsetY) < 0) return;
  addCue(x2t(e.offsetX));
});
canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  if (e.ctrlKey || e.metaKey) {
    const t = x2t(e.offsetX);
    S.pxPerSec = Math.max(4, Math.min(400, S.pxPerSec * Math.exp(-e.deltaY * 0.004)));
    S.scroll = Math.max(0, t - e.offsetX / S.pxPerSec);
    $("#zoom").value = S.pxPerSec;
  } else {
    S.scroll = Math.max(0, S.scroll + (e.deltaX || e.deltaY) / S.pxPerSec);
    S.follow = false;
  }
  draw();
}, { passive: false });
$("#zoom").addEventListener("input", (e) => {
  const t = video.currentTime;
  S.pxPerSec = +e.target.value;
  S.scroll = Math.max(0, t - canvas.clientWidth * 0.3 / S.pxPerSec);
  draw();
});

// ---------- editing ops ----------
function insertSorted(c) {
  S.cues.push(c);
  S.cues.sort((a, b) => a.start - b.start);
  return S.cues.indexOf(c);
}
function addCue(t, track) {
  t = snap(t ?? video.currentTime);
  if (isDual()) track = regionAt(t + 0.5) >= 0 ? S.tracks[1].id : S.tracks[0].id;
  if (activeIndex(t) >= 0) return status("Playhead đang nằm trong 1 sub, không thêm được.");
  const next = S.cues.find((c) => c.start > t);
  const end = Math.min(t + 2, next ? next.start : S.dur || t + 2);
  if (end - t < 0.2) return;
  pushUndo();
  const nc = { id: Date.now(), start: t, end: snap(end), text: "…", conf: 1 };
  if (isDual()) nc.track = track;
  const i = insertSorted(nc);
  S.sel = i; changed();
  setTimeout(() => { const ta = document.querySelector(".cue.sel textarea"); if (ta) { ta.focus(); ta.select(); } }, 30);
}
function splitCue() {
  const i = S.sel >= 0 ? S.sel : activeIndex(video.currentTime);
  if (i < 0) return;
  const c = S.cues[i], t = snap(video.currentTime);
  if (t <= c.start + 0.1 || t >= c.end - 0.1) return status("Đặt playhead vào giữa sub cần tách.");
  pushUndo();
  const m = charModel(c.text);
  const starts = []; for (let j = 0; j < m.p.length; j++) if (!/\s/.test(m.p[j]) && (j === 0 || /\s/.test(m.p[j - 1]))) starts.push(j);
  const frac = (t - c.start) / (c.end - c.start);
  const k = Math.max(1, Math.min(starts.length - 1, Math.round(starts.length * frac)));
  const cut = starts.length >= 2 ? starts[k] : m.p.length;
  const left = serialize(m.p.slice(0, cut).replace(/\s+$/, ""), m.a.slice(0, cut));
  const right = serialize(m.p.slice(cut), m.a.slice(cut));
  const a = { ...c, end: t, text: left || c.text, style: c.style ? { ...c.style } : undefined };
  const b = { ...c, id: Date.now(), start: t, text: right || "…", style: c.style ? { ...c.style } : undefined };
  if (c.alt) {                               // bản ngôn ngữ còn lại: cắt theo cùng tỉ lệ
    const aw = c.alt.split(/\s+/), n = Math.round(aw.length * (starts.length >= 2 ? k / starts.length : 1));
    a.alt = aw.slice(0, n).join(" "); b.alt = aw.slice(n).join(" ");
  }
  S.cues.splice(i, 1, a, b);
  S.sel = i + 1; changed();
}
function mergeCue() {
  if (multiOn()) {                           // chọn nhiều sub: gộp hết vào sub đầu
    const idx = selIdx();
    pushUndo();
    const a = S.cues[idx[0]];
    for (const k of idx.slice(1)) {
      const b = S.cues[k];
      if (isDual() && a.track !== b.track && b.alt) [b.text, b.alt] = [b.alt, b.text];
      a.text = (a.text.trim() + " " + b.text.trim()).trim();
      if (a.src || b.src) a.src = ((a.src || "") + " " + (b.src || "")).trim();
      if (a.alt || b.alt) a.alt = ((a.alt || "") + " " + (b.alt || "")).trim();
      a.end = Math.max(a.end, b.end);
      a.conf = Math.min(a.conf ?? 1, b.conf ?? 1);
    }
    for (const k of idx.slice(1).reverse()) S.cues.splice(k, 1);
    clearMulti(); S.sel = idx[0];
    changed(); status(`Đã gộp ${idx.length} sub.`);
    return;
  }
  const i = S.sel;
  if (i < 0 || i >= S.cues.length - 1) return;
  pushUndo();
  const a = S.cues[i], b = S.cues[i + 1];
  if (isDual() && a.track !== b.track && b.alt) [b.text, b.alt] = [b.alt, b.text];   // khác ENG/VIE: lấy bản cùng ngôn ngữ với sub đầu
  a.text = (a.text.trim() + " " + b.text.trim()).trim();
  if (a.src || b.src) a.src = ((a.src || "") + " " + (b.src || "")).trim();
  if (a.alt || b.alt) a.alt = ((a.alt || "") + " " + (b.alt || "")).trim();
  a.end = b.end;
  a.conf = Math.min(a.conf ?? 1, b.conf ?? 1);
  S.cues.splice(i + 1, 1);
  changed();
}
function deleteCue() {
  if (multiOn()) {
    const idx = selIdx();
    pushUndo();
    for (const k of idx.reverse()) S.cues.splice(k, 1);
    clearMulti();
    S.sel = Math.min(idx[idx.length - 1], S.cues.length - 1);
    changed(); status(`Đã xoá ${idx.length} sub.`);
    return;
  }
  if (S.sel < 0) return;
  pushUndo();
  S.cues.splice(S.sel, 1);
  S.sel = Math.min(S.sel, S.cues.length - 1);
  changed();
}
function setInOut(which) {
  if (S.sel < 0) return;
  const c = S.cues[S.sel], t = snap(video.currentTime);
  const prev = S.cues[S.sel - 1], next = S.cues[S.sel + 1];
  pushUndo();
  if (which === "in") c.start = Math.max(prev ? prev.end : 0, Math.min(c.end - 2 / S.fps, t));
  else c.end = Math.min(next ? next.start : S.dur, Math.max(c.start + 2 / S.fps, t));
  c.conf = 1;
  changed();
}
function undo() { if (!S.undo.length) return; S.redo.push(snapState()); restoreState(S.undo.pop()); S.sel = Math.min(S.sel, S.cues.length - 1); changed(); }
function redo() { if (!S.redo.length) return; S.undo.push(snapState()); restoreState(S.redo.pop()); changed(); }

$("#btnAdd").onclick = () => addCue();
$("#btnSplit").onclick = splitCue;
$("#btnMerge").onclick = mergeCue;
$("#btnDel").onclick = deleteCue;
$("#btnIn").onclick = () => setInOut("in");
$("#btnOut").onclick = () => setInOut("out");
$("#btnUndo").onclick = undo;
$("#btnRedo").onclick = redo;
$("#btnPlay").onclick = () => (video.paused ? video.play() : video.pause());
$("#btnReview").onclick = () => {
  const n = S.cues.length;
  for (let k = 1; k <= n; k++) {
    const i = (Math.max(S.sel, -1) + k) % n;
    if (S.cues[i].conf !== undefined && S.cues[i].conf < 0.45) return select(i, true);
  }
};

// Undo / Redo: Ctrl/⌘+Z, Ctrl/⌘+Shift+Z, Ctrl+Y — chạy cả khi đang gõ trong ô chữ sub
document.addEventListener("keydown", (e) => {
  const mod = e.metaKey || e.ctrlKey;
  if (!mod || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === "s") { e.preventDefault(); e.stopImmediatePropagation(); saveProjectFile(e.shiftKey); return; }
  const isUndo = k === "z" && !e.shiftKey;
  const isRedo = (k === "z" && e.shiftKey) || (k === "y" && !e.shiftKey);
  if (!isUndo && !isRedo) return;
  const el = document.activeElement;
  if (el && el.tagName === "INPUT" && el.closest(".setup")) return; // ô đường dẫn: giữ undo gốc
  e.preventDefault();
  e.stopImmediatePropagation();
  if (el && (el.tagName === "TEXTAREA" || el.tagName === "INPUT" || el.isContentEditable)) el.blur();
  isUndo ? undo() : redo();
  status(isUndo ? "Hoàn tác" : "Làm lại");
}, true);

document.addEventListener("keydown", (e) => {
  const tag = document.activeElement?.tagName;
  if (tag === "TEXTAREA" || tag === "INPUT" || tag === "SELECT" || document.activeElement?.isContentEditable) {
    if (e.key === "Escape") document.activeElement.blur();
    return;
  }
  const mod = e.metaKey || e.ctrlKey, f = 1 / S.fps;
  if (e.code === "Space") { e.preventDefault(); video.paused ? video.play() : video.pause(); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); video.currentTime = Math.max(0, video.currentTime - (e.shiftKey ? 1 : f)); }
  else if (e.key === "ArrowRight") { e.preventDefault(); video.currentTime = Math.min(S.dur, video.currentTime + (e.shiftKey ? 1 : f)); }
  else if (e.key === "ArrowUp") { e.preventDefault(); select(Math.max(0, S.sel - 1), true); }
  else if (e.key === "ArrowDown") { e.preventDefault(); select(Math.min(S.cues.length - 1, S.sel + 1), true); }
  else if (mod && e.key.toLowerCase() === "a") { e.preventDefault(); S.cues.forEach((c) => S.multi.add(c)); if (S.sel < 0) S.sel = 0; renderList(); draw(); status(`Đang chọn ${S.cues.length} sub.`); }
  else if (mod && e.key.toLowerCase() === "f") { e.preventDefault(); showTab("subs"); $("#search").focus(); $("#search").select(); }
  else if (mod) return;
  else if (e.key === "s" || e.key === "S") splitCue();
  else if (e.key === "m" || e.key === "M") mergeCue();
  else if (e.key === "a" || e.key === "A") addCue();
  else if (e.key === "i" || e.key === "I") setInOut("in");
  else if (e.key === "o" || e.key === "O") setInOut("out");
  else if (e.key === "t" || e.key === "T") cycleTrack();
  else if (e.key === "Delete" || e.key === "Backspace") deleteCue();
  else if (e.key === "?") $("#btnHelp").click();
  else if (e.key === "1" || e.key === "2" || e.code === "Digit1" || e.code === "Digit2") zoomHovered(e.key === "2" || e.code === "Digit2" ? 1 : -1);
  else if (e.key === "f" || e.key === "F") resetView();
  else if (e.key === "Escape" && S.multi.size) { clearMulti(); renderList(); draw(); }
  else if (e.key === "Escape") { $$(".dlg").forEach((d) => d.classList.add("hidden")); document.body.classList.remove("setupopen"); }
  else if (e.key === "Enter" && S.sel >= 0) { const ta = document.querySelector(".cue.sel textarea"); if (ta) ta.focus(); }
  else return;
  e.preventDefault();   // phím đã dùng: chặn tiếng "bíp" của macOS trong cửa sổ app
});

// ---------- bảng dịch CSV ----------
async function exportTranslation() {
  if (!S.project) return;
  await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
  const r = await api("/api/translation_export", {});
  if (r.ok) toast(`✓ Đã xuất bảng dịch ${r.n} sub. Điền cột "Bản dịch" rồi Nhập bảng dịch.`);
  else status("Lỗi: " + (r.error || "không xuất được"));
}
async function importTranslation() {
  if (!S.project) return;
  await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
  const r = await api("/api/translation_import", {});
  if (!r.ok) { if (r.error !== "Đã huỷ") status("Lỗi: " + r.error); return; }
  pushUndo();
  S.cues = r.cues; S.sel = Math.min(S.sel, S.cues.length - 1);
  if (isDual()) S.cues.forEach((c, i) => {          // cột Track trong bảng dịch → đổi khúc ENG/VIE
    const want = c.track;
    if (want && want !== (regionAt((c.start + c.end) / 2) >= 0 ? S.tracks[1].id : S.tracks[0].id)) flipCueRegion(i);
  });
  changed();
  toast(`✓ Nhập bảng dịch: ${r.n_text} sub đổi chữ, ${r.n_track} sub đổi track.`);
}
$("#btnDual").onclick = () => setDual(!isDual());
async function oneLine() { await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] }); await autoOneLine(); }

// ---------- playback loop ----------
function loop() {
  const t = video.currentTime || 0;
  $("#tc").textContent = tc(t);
  if (!video.paused && S.follow && !S.drag) {
    const x = t2x(t), W = canvas.clientWidth;
    if (x > W * 0.85 || x < 0) S.scroll = Math.max(0, t - W * 0.15 / S.pxPerSec);
  }
  if (!S.drag) draw();
  updateOverlay(false);
  requestAnimationFrame(loop);
}
video.addEventListener("play", () => { S.follow = true; $("#btnPlay").textContent = "❚❚"; });
video.addEventListener("pause", () => ($("#btnPlay").textContent = "▶"));
new ResizeObserver(() => { resizeCanvas(); updateOverlay(true); }).observe(document.body);

// ---------- setup / jobs ----------
$$("[data-pick]").forEach((b) => b.addEventListener("click", async () => {
  const kind = b.dataset.pick;
  const r = await api("/api/pick", { kind });
  if (!r.ok) return status(r.error);
  ({ clip: $("#inClip"), script: $("#inScript"), source: $("#inSource") })[kind].value = r.path;
  if (kind === "clip") openClip();   // chọn clip xong vào trang làm việc; clip chưa có sub thì bảng script + "Nghe & dựng sub" mở sẵn
}));
$("#btnOpen").onclick = () => openClip();
function refreshStartButtons() {
  if (!document.body.classList.contains("noproj")) return;
  const has = !!$("#inClip").value.trim();
  $("#btnAlign").disabled = !has;
  $("#btnOpen").disabled = !has;
}
$("#inClip").addEventListener("input", refreshStartButtons);
function syncScriptLabels() {}   // 2 ô script luôn là ENG / VIE
async function saveProjectFile(asNew) {
  if (!S.project) return;
  clearTimeout(saveT);
  const r = await api("/api/project_save", { cues: S.cues, style: S.style, as_new: !!asNew });
  if (!r.ok) return status(r.error);
  S.project.project_file = r.path;
  showProjFile();
  document.body.classList.remove("setupopen");
  toast("✓ Đã lưu " + r.path.split("/").pop()); status("Đã lưu project: " + r.path);
}
function showProjFile() {
  const f = S.project && S.project.project_file;
  $("#projFile").textContent = f ? "· " + f.split("/").pop() : "";
  $("#projFile").title = f || "";
}
$("#btnProjSave").onclick = () => saveProjectFile(false);
$("#btnProjSaveAs").onclick = () => saveProjectFile(true);
$("#btnProjOpen").onclick = async () => {
  const r = await api("/api/project_import", {});
  if (!r.ok) return status(r.error);
  $("#inClip").value = r.clip; openClip();
};
$("#btnReplaceTop").onclick = () => $("#btnReplace").click();
$("#btnReplace").onclick = async () => {
  const r = await api("/api/pick", { kind: "clip" });
  if (!r.ok) return status(r.error);
  S.replaceClip = r.path;
  $("#replaceFile").textContent = `${S.project.clip.split("/").pop()}  →  ${r.path.split("/").pop()}`;
  document.body.classList.remove("setupopen");
  $("#replaceDlg").classList.remove("hidden");
};
$$("#replaceDlg .choice").forEach((b) => (b.onclick = async () => {
  $("#replaceDlg").classList.add("hidden");
  await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
  const r = await api("/api/replace", { clip: S.replaceClip, mode: b.dataset.mode });
  if (!r.ok) return status(r.error);
  if (r.project) { loadProject(r.project); toast("✓ Đã thay clip, giữ nguyên sub"); }
  if (r.job) pollJob();
}));
async function goHome() {
  if (S.project) { clearTimeout(saveT); await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] }); }
  video.pause();
  S.project = null; S.cues = []; S.tracks = null; S.regions = []; syncDualBtn(); S.sel = -1; S.wave = []; S.thumbs = null; S.matches = [];
  video.removeAttribute("src"); video.load();
  $("#overlay").innerHTML = ""; $("#cueList").innerHTML = ""; $("#cueCount").textContent = "0";
  $("#clipName").textContent = "Chưa mở clip"; $("#savedTag").classList.add("hidden"); $("#projFile").textContent = "";
  $("#btnExport").disabled = true;
  $$(".dlg").forEach((d) => d.classList.add("hidden"));
  document.body.classList.remove("setupopen");
  document.body.classList.add("noproj");
  ["#inClip", "#inScript", "#inSource"].forEach((k) => ($(k).value = ""));
  $("#alignNote").textContent = "";
  refreshStartButtons(); loadRecent(); draw();
}
$("#btnHome").onclick = goHome;
$(".brand").onclick = () => { if (S.project) goHome(); };
$("#btnSetup").onclick = () => { if (S.project) document.body.classList.toggle("setupopen"); };
document.addEventListener("mousedown", (e) => {
  if (document.body.classList.contains("setupopen") && !e.target.closest("#setup") && !e.target.closest("#btnSetup"))
    document.body.classList.remove("setupopen");
});
async function loadRecent() {
  const r = await api("/api/recent");
  const box = $("#recentBox"), list = $("#recentList");
  if (!r.length) { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  list.innerHTML = r.map((p, i) => `<button class="recentitem" data-i="${i}" title="${escHtml(p.clip)}">
      <span class="rname">${escHtml(p.name)}</span><span class="note">${p.cues} sub · ${p.when}${p.exists ? "" : " · không thấy file"}</span></button>`).join("");
  list.querySelectorAll(".recentitem").forEach((b) => (b.onclick = () => { $("#inClip").value = r[+b.dataset.i].clip; openClip(); }));
}

async function openClip(opts = {}) {
  const clip = $("#inClip").value.trim();
  if (!clip) return false;
  status("Đang mở clip…");
  const r = await api("/api/open", { clip });
  if (!r.ok) { status(r.error); toast("⚠ " + r.error); return false; }
  loadProject(r.project);
  status(r.project.proxy ? "Đang tạo proxy xem trước…" : "Đã mở clip.");
  if (r.project.proxy && !opts.noPoll) pollJob();
  // clip mới chưa có sub: mở sẵn bảng thiết lập để bấm "Nghe & dựng sub"
  if (!S.cues.length && !opts.noPoll) { document.body.classList.add("setupopen"); $("#btnAlign").disabled = false; }
  return true;
}
function loadProject(p) {
  S.project = p;
  S.fps = p.info.fps || 25; S.dur = p.info.duration || 0;
  S.cues = p.cues || []; S.style = p.style; S.sel = -1; S.undo = []; S.redo = [];
  S.tracks = p.tracks && p.tracks.length > 1 ? p.tracks : null; S.regions = p.regions || []; S.selRegion = -1; syncDualBtn();
  $("#clipName").textContent = `${p.clip.split("/").pop()} · ${p.info.width}×${p.info.height} · ${+S.fps.toFixed(3)}p · ${tc(S.dur)}`;
  $("#inClip").value = p.clip;   // nếu vừa mở file .subsync thì ô clip đổi thành clip thật
  if (p.script) $("#inScript").value = p.script;
  if (p.source) $("#inSource").value = p.source;
  $("#inLang").value = p.vo_lang || "auto"; syncScriptLabels();
  $("#alignNote").textContent = p.align_note || "";
  $("#outRes").value = `${p.out_w || 3840}x${p.out_h || 2160}`;
  $("#burninFmt").value = p.burnin_fmt || LS.get("subsync.burninFmt") || "mp4_h264";
  syncBurninOpt();
  $("#btnAlign").disabled = false;
  $("#btnReplace").disabled = false;
  $("#emptyHint").classList.add("hidden");
  document.body.classList.remove("noproj", "setupopen");
  $("#btnOpen").disabled = false;
  resetView();
  setTimeout(resizeCanvas, 0);
  video.src = "/api/video?t=" + Date.now();
  fetch("/api/waveform").then((r) => r.json()).then((w) => { S.wave = w; draw(); });
  S.thumbs = null; S.sheetImgs = []; loadThumbs();
  S.pxPerSec = Math.max(4, Math.min(400, canvas.clientWidth / 60)); $("#zoom").value = S.pxPerSec; S.scroll = 0;
  S.fontCache = {}; fillStyleDlg(); renderList(); draw(); loadPreviewFont();
  showProjFile();
}

$("#btnAlign").onclick = async () => {
  const want = $("#inClip").value.trim();
  if (want && (!S.project || S.project.clip !== want || document.body.classList.contains("noproj"))) {
    if (!(await openClip({ noPoll: true }))) return;   // từ màn hình đầu: mở clip rồi dựng luôn
    for (let k = 0; k < 900; k++) {                     // chờ tạo proxy xem trước (clip ProRes…) xong
      const j = await api("/api/status");
      if (!j.running) break;
      status("⏳ Đang chuẩn bị clip… " + Math.round(j.elapsed) + "s");
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
  if (!S.project) return status("Chọn clip trước.");
  if (S.cues.length && !confirm("Dựng lại sẽ thay toàn bộ sub hiện tại (vẫn hoàn tác được bằng ⌘Z). Tiếp tục?")) return;
  const r = await api("/api/align", {
    script: $("#inScript").value, source: $("#inSource").value, vo_lang: $("#inLang").value, style: S.style,
  });
  if (!r.ok) return status(r.error);
  pushUndo();
  pollJob();
};

// ---------- tạo transcript ENG + VIE ----------
async function trRefreshKey(forceEdit) {
  const k = await api("/api/claude_key");
  const show = forceEdit || !k.has;
  $("#trKeyBox").classList.toggle("hidden", !show);
  $("#btnTrKeyEdit").classList.toggle("hidden", show);
  $("#trKeyState").textContent = k.has ? "đang dùng " + k.masked : "chưa có";
  return k.has;
}
async function trEnsureClip() {
  const want = $("#inClip").value.trim();
  if (want && (!S.project || S.project.clip !== want || document.body.classList.contains("noproj"))) {
    if (!(await openClip({ noPoll: true }))) return false;
    for (let k = 0; k < 900; k++) {
      const j = await api("/api/status");
      if (!j.running) break;
      status("⏳ Đang chuẩn bị clip… " + Math.round(j.elapsed) + "s");
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
  if (!S.project) { status("Chọn clip trước."); return false; }
  return true;
}
function trMsg(t, err) { $("#trMsg").textContent = t; $("#trMsg").classList.toggle("err", !!err); }
async function trShow() {
  const st = S.project && !document.body.classList.contains("noproj") ? await api("/api/tr_state") : { heard: false };
  $("#trHearState").textContent = st.heard ? `✓ Đã nghe: ${st.n} đoạn` : "";
  $("#btnTrHear").textContent = st.heard ? "Nghe lại" : "Nghe clip";
  $("#btnTrHear").classList.toggle("primary", !st.heard);
  $("#trStep2").classList.toggle("off", !st.heard);
  $("#trStep3").classList.toggle("off", !st.heard);
  $("#trDlg").classList.remove("hidden");
}
$("#btnMakeTr").onclick = async () => {
  if (!$("#inClip").value.trim() && !S.project) return status("Chọn clip trước.");
  trMsg(""); $("#trKey").value = "";
  await trRefreshKey(false);
  await trShow();
};
$("#btnTrHear").onclick = async () => {
  if (!(await trEnsureClip())) return;
  const r = await api("/api/tr_hear", { notes: $("#trNotes").value });
  if (!r.ok) return trMsg(r.error, true);
  $("#trDlg").classList.add("hidden");
  pollJob();
};
$("#btnTrCopy").onclick = async () => {
  const r = await api("/api/tr_copy", {});
  if (!r.ok) return trMsg(r.error, true);
  if (r.text) { try { await navigator.clipboard.writeText(r.text); } catch (e) { return trMsg("Không copy được: " + e, true); } }
  trMsg("✓ Đã copy. Dán vào khung chat Claude (⌘V) rồi gửi.");
};
$("#btnTrOpenClaude").onclick = () => api("/api/open_url", { url: "https://claude.ai/new" });
$("#btnTrPaste").onclick = async () => {
  const text = $("#trReply").value;
  if (!text.trim()) return trMsg("Dán kết quả của Claude vào ô trên trước.", true);
  const r = await api("/api/tr_paste", { text });
  if (!r.ok) return trMsg(r.error, true);
  $("#trDlg").classList.add("hidden"); $("#trReply").value = "";
  $("#inScript").value = r.script; $("#inSource").value = r.source; $("#inLang").value = "mixed";
  $("#alignNote").textContent = r.note;
  toast("✓ Đã tạo transcript, đang dựng sub…");
  const a = await api("/api/align", { script: r.script, source: r.source, vo_lang: "mixed", style: S.style });
  if (!a.ok) return status(a.error);
  if (S.cues.length) pushUndo();
  pollJob();
};
$("#btnTrKeyEdit").onclick = () => trRefreshKey(true);
$("#trKeyLink").onclick = (e) => { e.preventDefault(); api("/api/open_url", { url: e.currentTarget.href }).catch(() => window.open(e.currentTarget.href)); };
$("#btnTrKeySave").onclick = async () => {
  const key = $("#trKey").value.trim();
  if (!key) return;
  $("#trMsg").classList.remove("err"); $("#trMsg").textContent = "Đang kiểm tra key…";
  const r = await api("/api/claude_key", { key });
  if (!r.ok) { $("#trMsg").classList.add("err"); $("#trMsg").textContent = r.error; return; }
  $("#trKey").value = ""; $("#trMsg").textContent = "✓ Đã lưu key.";
  await trRefreshKey(false);
};
$("#btnTrGo").onclick = async () => {
  if ($("#trKey").value.trim()) { await $("#btnTrKeySave").onclick(); if ($("#trMsg").classList.contains("err")) return; }
  if (!(await trEnsureClip())) return;
  const r = await api("/api/make_transcript", { notes: $("#trNotes").value });
  if (!r.ok) {
    $("#trMsg").classList.add("err"); $("#trMsg").textContent = r.error;
    if (r.need_key) trRefreshKey(true);
    return;
  }
  $("#trDlg").classList.add("hidden");
  pollJob();
};

let polling = false;
async function pollJob() {
  if (polling) return;
  polling = true;
  $("#btnAlign").disabled = true;
  while (true) {
    const j = await api("/api/status");
    const last = j.log[j.log.length - 1] || "";
    status(`${j.running ? "⏳ " : ""}${last}  ${j.running ? "(" + Math.round(j.elapsed) + "s)" : ""}`, j.progress);
    const showBusy = j.running && ["align", "replace", "transcript", "hear"].includes(j.name);
    $("#busyTitle").textContent = j.name === "replace" ? "Đang so 2 bản clip…" : j.name === "transcript" ? "Đang tạo transcript ENG + VIE…" : "Đang nghe giọng đọc…";
    $("#busy").classList.toggle("hidden", !showBusy);
    if (showBusy) {
      $("#busyBar").style.width = Math.round((j.progress || 0) * 100) + "%";
      $("#busyText").textContent = `${last.replace(/^\d\d:\d\d:\d\d /, "")} · ${Math.round(j.elapsed)}s`;
    }
    $("#log").textContent = j.log.join("\n");
    if (!j.running) {
      polling = false;
      $("#busy").classList.add("hidden");
      $("#btnAlign").disabled = !S.project;
      if (j.error) { status("Lỗi: " + j.error); $("#log").classList.remove("hidden"); }
      else if (j.name === "align" && j.result) {
        S.cues = j.result.cues; S.sel = -1;
        if (j.result.tracks) { S.tracks = j.result.tracks; S.regions = j.result.regions || []; syncDualBtn(); }
        $("#alignNote").textContent = j.result.note;
        document.body.classList.remove("setupopen");
        setTimeout(resizeCanvas, 0);
        changed();
      } else if (j.name === "hear" && j.result) {
        await trShow(); trMsg("✓ Nghe xong. Bấm Copy cho Claude ở bước 2.");
      } else if (j.name === "transcript" && j.result) {
        $("#inScript").value = j.result.script; $("#inSource").value = j.result.source; $("#inLang").value = "mixed";
        $("#alignNote").textContent = j.result.note;
        toast("✓ Đã tạo transcript, đang dựng sub…");
        const r = await api("/api/align", { script: j.result.script, source: j.result.source, vo_lang: "mixed", style: S.style });
        if (r.ok) { if (S.cues.length) pushUndo(); setTimeout(pollJob, 0); }
      } else if (j.name === "replace" && j.result) {
        loadProject(j.result.project);
        $("#alignNote").textContent = j.result.note;
        toast("✓ " + j.result.note);
      } else if (j.name === "proxy") {
        const t = video.currentTime; video.src = "/api/video?t=" + Date.now(); video.currentTime = t;
      } else if (j.name === "export" && j.result) {
        $("#exportOut").innerHTML = j.result.outputs.map((p) => `<a data-path="${p}">📂 ${p.split("/").pop()}</a>`).join("");
        $$("#exportOut a").forEach((a) => (a.onclick = () => api("/api/reveal", { path: a.dataset.path })));
        status("✓ Xuất xong → " + j.result.dir, 1);
        toast("✓ Xuất xong " + j.result.outputs.length + " file");
      }
      return;
    }
    await new Promise((r) => setTimeout(r, 700));
  }
}
$("#btnLog").onclick = () => $("#log").classList.toggle("hidden");

// ---------- tìm sub ----------
const norm = (t) => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
S.matches = [];
function applySearch() {
  const q = norm($("#search").value.trim());
  S.matches = [];
  $$("#cueList .cue").forEach((row) => {
    const i = +row.dataset.i, hit = !q || norm(plainOf(S.cues[i].text)).includes(q);
    row.classList.toggle("hidden", !hit);
    if (q && hit) S.matches.push(i);
  });
  $("#searchCount").textContent = q ? `${S.matches.length} kết quả` : "";
  draw();
}
$("#search").addEventListener("input", () => applySearch());
$("#search").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && S.matches.length) {
    e.preventDefault();
    const cur = S.matches.indexOf(S.sel);
    const nx = e.shiftKey ? (cur <= 0 ? S.matches.length - 1 : cur - 1) : (cur + 1) % S.matches.length;
    select(S.matches[nx], true);
    $("#search").focus();
  } else if (e.key === "Escape") { $("#search").value = ""; applySearch(); $("#search").blur(); }
});

// ---------- phóng to / thu nhỏ khung xem ----------
S.vz = { s: 1, x: 0, y: 0 };
function applyView() {
  $("#stage").style.transform = `translate(${S.vz.x}px, ${S.vz.y}px) scale(${S.vz.s})`;
  const z = Math.abs(S.vz.s - 1) > 0.01 || Math.abs(S.vz.x) > 1 || Math.abs(S.vz.y) > 1;
  $("#zoomTag").classList.toggle("hidden", !z);
  $("#zoomPct").textContent = Math.round(S.vz.s * 100) + "%";
  $("#viewer").classList.toggle("zoomed", S.vz.s > 1.01);
}
function resetView() { S.vz = { s: 1, x: 0, y: 0 }; applyView(); }
function zoomAt(cx, cy, factor) {
  const s2 = Math.max(0.5, Math.min(8, S.vz.s * factor));
  const f = s2 / S.vz.s;
  S.vz.x = cx - (cx - S.vz.x) * f;
  S.vz.y = cy - (cy - S.vz.y) * f;
  S.vz.s = s2;
  if (s2 <= 1.001 && s2 >= 0.999) { S.vz.x = 0; S.vz.y = 0; }
  applyView();
}
$("#viewer").addEventListener("wheel", (e) => {
  if (!S.project) return;
  e.preventDefault();
  const r = $("#viewer").getBoundingClientRect(), cx = e.clientX - r.left, cy = e.clientY - r.top;
  const trackpadPan = !e.ctrlKey && e.deltaMode === 0 && (Math.abs(e.deltaX) > 0.5 || Math.abs(e.deltaY) < 30) && S.vz.s > 1.01;
  if (trackpadPan) { S.vz.x -= e.deltaX; S.vz.y -= e.deltaY; applyView(); return; }
  const k = e.ctrlKey ? 0.012 : 0.0025;           // pinch trackpad gửi wheel + ctrlKey
  zoomAt(cx, cy, Math.exp(-e.deltaY * k));
}, { passive: false });
$("#viewer").addEventListener("mousedown", (e) => {
  if (e.target.closest(".box") || e.target.closest("#zoomTag")) return;
  if (e.button === 1 || (e.button === 0 && S.vz.s > 1.01)) {
    e.preventDefault();
    S.vpan = { x: e.clientX, y: e.clientY, ox: S.vz.x, oy: S.vz.y };
    $("#viewer").classList.add("panning");
  }
});
window.addEventListener("mousemove", (e) => {
  if (!S.vpan) return;
  S.vz.x = S.vpan.ox + e.clientX - S.vpan.x; S.vz.y = S.vpan.oy + e.clientY - S.vpan.y; applyView();
});
window.addEventListener("mouseup", () => { if (S.vpan) { S.vpan = null; $("#viewer").classList.remove("panning"); } });
$("#viewer").addEventListener("dblclick", (e) => { if (!e.target.closest(".box") && !e.target.closest("#zoomTag")) resetView(); });
$("#btnFit").onclick = resetView;

// ---------- dialogs ----------
S.scope = "all";
const isTrackScope = () => isDual() && (S.scope === "en" || S.scope === "vi");
function scopeCue() { return S.scope === "cue" ? S.cues[S.sel] : null; }
function curStyle() {
  const c = scopeCue();
  if (c) return effStyle(c);
  return baseStyle(isTrackScope() ? S.scope : null);
}
function fillStyleDlg() {
  if ((S.scope === "en" || S.scope === "vi") && !isDual()) S.scope = "all";
  const cueMode = S.scope === "cue", c = scopeCue(), trMode = isTrackScope();
  const ts = trMode ? trackStyle(S.scope) : null;
  $$("#scopeSeg button").forEach((b) => {
    b.classList.toggle("on", b.dataset.scope === S.scope);
    if (b.dataset.scope === "en" || b.dataset.scope === "vi") b.classList.toggle("hidden", !isDual());
  });
  const nSel = selIdx().length;
  $("#scopeCueLbl").textContent = nSel > 1 ? `${nSel} sub đang chọn` : S.sel >= 0 ? `Chỉ sub #${S.sel + 1}` : "Chỉ sub đang chọn";
  $("#btnStyleReset").classList.toggle("hidden", !cueMode && !trMode);
  const trLab = S.scope === "en" ? "ENG" : "VIE";
  $("#styleHint").textContent = cueMode
    ? (c ? "Chỉ sub này đổi theo. Ô vàng = đang chỉnh riêng, còn lại theo style chung." : "Hãy chọn 1 sub trên timeline hoặc danh sách.")
    : trMode ? `Chỉ các sub ${trLab} đổi theo (đổi khúc ENG ⇄ VIE thì sub đổi style theo). Ô vàng = đang chỉnh riêng cho sub ${trLab}, còn lại theo style chung.`
    : "Áp dụng cho mọi sub (trừ thông số sub đã chỉnh riêng).";
  const st = curStyle(), dis = cueMode && !c;
  $$("[data-style]").forEach((inp) => {
    const key = inp.dataset.style, v = st[key];
    if (inp.type === "checkbox") inp.checked = v !== false && !!v;
    else inp.value = inp.type === "color" && typeof v === "string" ? v.toLowerCase() : v ?? "";
    inp.disabled = dis || (cueMode && key === "max_chars");
    const lab = inp.previousElementSibling;
    if (lab && lab.tagName === "LABEL") lab.classList.toggle("ov", !!((cueMode && c && c.style && c.style[key] !== undefined) || (trMode && ts && ts[key] !== undefined)));
  });
  $("#fontSel").disabled = dis;
  syncFontSel();
}
function setStyleValue(k, v) {
  const c = scopeCue();
  if (S.scope === "cue") {
    if (!c) return;
    if (S.styleArmed) { pushUndo(); S.styleArmed = false; }
    for (const i of selIdx()) S.cues[i].style = { ...(S.cues[i].style || {}), [k]: v };   // chọn nhiều sub: đổi cả nhóm
  } else if (isTrackScope()) {
    if (k === "max_chars") { S.style[k] = v; return; }
    if (S.styleArmed) { pushUndo(); S.styleArmed = false; }
    S.style.track_styles = { ...(S.style.track_styles || {}) };
    S.style.track_styles[S.scope] = { ...(S.style.track_styles[S.scope] || {}), [k]: v };
  } else {
    S.style[k] = v;
  }
}
$$("#scopeSeg button").forEach((b) => (b.onclick = () => { S.scope = b.dataset.scope; fillStyleDlg(); }));
$("#btnStyleReset").onclick = () => {
  if (isTrackScope()) {
    if (!trackStyle(S.scope)) return;
    pushUndo(); delete S.style.track_styles[S.scope]; changed(); fillStyleDlg(); loadPreviewFont(); return;
  }
  const c = scopeCue();
  if (!c || !c.style) return;
  pushUndo(); delete c.style; changed(); fillStyleDlg();
};
$$("[data-style]").forEach((inp) => {
  inp.addEventListener("focus", () => (S.styleArmed = true));
  inp.addEventListener(inp.tagName === "SELECT" || inp.type === "checkbox" ? "change" : "input", () => {
    const k = inp.dataset.style;
    if (inp.type === "checkbox") { S.styleArmed = true; setStyleValue(k, inp.checked); if (S.scope === "cue" || isTrackScope()) { renderList(); draw(); fillStyleDlg(); } updateOverlay(true); scheduleSave(); return; }
    const v = inp.type === "color" || inp.type === "text" || (inp.tagName === "SELECT" && k !== "weight") ? inp.value : parseFloat(inp.value);
    if (typeof v === "number" && isNaN(v)) return;
    setStyleValue(k, v);
    const st = curStyle();
    if (k === "weight") {
      const ws = S.weightCache[st.font_path || "bundled:montserrat"] || [];
      const nm = (ws.find((w) => w.w === +st.weight) || {}).name || faceName(st.weight);
      setStyleValue("font_face", nm);
      $('[data-style="font_face"]').value = nm;
      rememberFont();
    }
    if (S.scope === "cue" || isTrackScope()) { renderList(); draw(); fillStyleDlg(); }
    updateOverlay(true); scheduleSave();
  });
});
const WEIGHT_NAMES = { 100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black" };
const faceName = (w) => WEIGHT_NAMES[Object.keys(WEIGHT_NAMES).reduce((a, b) => (Math.abs(b - w) < Math.abs(a - w) ? b : a))];
S.fonts = [];
S.userFonts = [];
function fillFontSel() {
  const sel = $("#fontSel");
  const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  const userName = (f) => (f.font_family || f.font_path.split("/").pop()) + (f.font_face && !/^regular$/i.test(f.font_face) ? " " + f.font_face : "");
  sel.innerHTML = `<optgroup label="Có sẵn trong app">` +
    S.fonts.map((f) => `<option value="bundled:${f.id}">${f.name}</option>`).join("") + `</optgroup>` +
    (S.userFonts.length ? `<optgroup label="Font trên máy đã chọn">` +
      S.userFonts.map((f) => `<option value="${esc(f.font_path)}" title="${esc(f.font_path)}">${esc(userName(f))}</option>`).join("") + `</optgroup>` : "") +
    `<option value="custom" disabled>—</option><option value="pick">Font khác trong máy…</option>`;
  syncFontSel();
}
async function initFonts() {
  S.fonts = await api("/api/fonts");
  try { S.userFonts = (await api("/api/user_fonts")).fonts || []; } catch (e) { S.userFonts = []; }
  fillFontSel();
}
async function rememberFont() {             // font vừa chọn = font khởi động cho project mới
  if (S.scope === "cue") return;
  const st = curStyle();
  const r = await api("/api/font_pref", { font_path: st.font_path, font_family: st.font_family, font_face: st.font_face, weight: st.weight });
  if (r.ok) { S.userFonts = r.fonts || []; fillFontSel(); }
}
S.weightCache = {};
async function syncWeights() {
  const st = curStyle(), fp = st.font_path || "bundled:montserrat";
  let ws = S.weightCache[fp];
  if (!ws) ws = S.weightCache[fp] = await api("/api/font_weights?p=" + encodeURIComponent(fp));
  const sel = $("#weightSel");
  sel.innerHTML = ws.map((w) => `<option value="${w.w}">${w.name}</option>`).join("");
  const cur = +st.weight || 500;
  const best = ws.reduce((a, b) => (Math.abs(b.w - cur) < Math.abs(a.w - cur) ? b : a), ws[0]);
  sel.value = best.w;
  sel.disabled = ws.length < 2 || (S.scope === "cue" && !scopeCue());
  if (best.w !== cur) {                       // font mới không có độ đậm cũ -> lấy mức gần nhất
    S.styleArmed = false;
    setStyleValue("weight", best.w);
    if (fp.startsWith("bundled:") || ws.length > 1) setStyleValue("font_face", best.name);
    updateOverlay(true); scheduleSave();
  }
}
function syncFontSel() {
  syncWeights();
  const sel = $("#fontSel"), p = curStyle().font_path || "bundled:montserrat";
  if (!sel.options.length) return;
  const custom = !p.startsWith("bundled:") && !S.userFonts.some((f) => f.font_path === p);
  const opt = sel.querySelector('option[value="custom"]');
  opt.textContent = custom ? p.split("/").pop() : "—";
  sel.value = custom ? "custom" : p;
  $("#btnFontInstall").disabled = custom;
}
async function applyFont(path, family, face) {
  S.styleArmed = true;
  setStyleValue("font_path", path); setStyleValue("font_family", family); setStyleValue("font_face", face);
  fillStyleDlg(); renderList(); draw();
  await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
  loadPreviewFont();
  await rememberFont();
}
$("#fontSel").onchange = async (e) => {
  const v = e.target.value;
  if (v === "pick") {
    const r = await api("/api/pick", { kind: "font" });
    if (!r.ok) { syncFontSel(); return status(r.error); }
    return applyFont(r.path, r.family, r.face);
  }
  const f = S.fonts.find((x) => "bundled:" + x.id === v);
  if (f) return applyFont(v, f.family, faceName(curStyle().weight || 500));
  const u = S.userFonts.find((x) => x.font_path === v);
  if (u) applyFont(u.font_path, u.font_family, u.font_face);
};
$("#btnFontInstall").onclick = async () => {
  const p = curStyle().font_path || "bundled:montserrat";
  const r = await api("/api/install_font", { id: p.split(":")[1] });
  status(r.ok ? r.message : r.error);
};
function showTab(t) {
  $$(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  $("#paneSubs").classList.toggle("hidden", t !== "subs");
  $("#paneStyle").classList.toggle("hidden", t !== "style");
  if (t === "style") fillStyleDlg();
}
$$(".tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));
$("#btnExport").onclick = () => {
  $("#helpDlg").classList.add("hidden");
  const d = $("#exportDlg"); d.classList.toggle("hidden");
  if (!d.classList.contains("hidden")) {
    $("#expName").value = S.project.export_name || "";
    S.expDir = S.project.export_dir || "";
    previewExport();
  }
};
function exportBody() {
  const [w, h] = $("#outRes").value.split("x").map(Number);
  return { kinds: $$("#exportDlg input[type=checkbox]:checked").map((c) => c.value), out_w: w, out_h: h,
           name: $("#expName").value, dir: S.expDir || "", burnin_fmt: $("#burninFmt").value };
}
function syncBurninOpt() {
  const on = $('#exportDlg input[value="burnin"]').checked;
  $("#burninOpt").classList.toggle("off", !on);
  $("#burninFmt").disabled = !on;
}
$('#exportDlg input[value="burnin"]').addEventListener("change", syncBurninOpt);
$("#burninFmt").addEventListener("change", () => { LS.set("subsync.burninFmt", $("#burninFmt").value); previewExport(); });
syncBurninOpt();
let expT = null;
async function previewExport() {
  const r = await api("/api/export_preview", exportBody());
  if (!r.ok) return;
  $("#expName").placeholder = r.name;
  $("#expDir").textContent = r.dir.length > 48 ? "…" + r.dir.slice(-47) : r.dir; $("#expDir").title = r.dir;
  S.expExists = r.files.filter((f) => f.exists).length;
  $("#expPreview").innerHTML = r.files.map((f) => `<div class="${f.exists ? "exists" : ""}">${escHtml(f.file)}${f.exists ? " <b>· đã có, sẽ ghi đè</b>" : ""}</div>`).join("") || '<div class="note">Chưa chọn loại file.</div>';
}
$("#expName").addEventListener("input", () => { clearTimeout(expT); expT = setTimeout(previewExport, 200); });
$$("#exportDlg input[type=checkbox]").forEach((c) => c.addEventListener("change", previewExport));
$("#outRes").addEventListener("change", previewExport);
$("#btnExpDir").onclick = async () => { const r = await api("/api/pick", { kind: "folder" }); if (r.ok) { S.expDir = r.path; previewExport(); } };
$("#btnExpDirReset").onclick = () => { S.expDir = ""; previewExport(); };
$("#btnHelp").onclick = () => { $("#exportDlg").classList.add("hidden"); $("#helpDlg").classList.toggle("hidden"); };
function toast(msg) {
  const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.classList.add("show"), 10);
  setTimeout(() => { t.classList.remove("show"); setTimeout(() => t.remove(), 300); }, 2600);
}
$$("[data-close]").forEach((b) => (b.onclick = () => b.closest(".dlg").classList.add("hidden")));
$("#btnDoExport").onclick = async () => {
  const body = exportBody();
  if (!body.kinds.length) return;
  await previewExport();
  if (S.expExists && !confirm(`${S.expExists} file đã có sẵn và sẽ bị ghi đè. Tiếp tục?`)) return;
  await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] });
  S.project.export_name = body.name; S.project.export_dir = body.dir;
  const r = await api("/api/export", body);
  if (!r.ok) return status(r.error);
  $("#exportOut").innerHTML = "";
  pollJob();
};

// ---------- phím 1 / 2: zoom panel đang trỏ chuột ----------
S.mouse = { x: 0, y: 0, panel: "viewer" };
window.addEventListener("mousemove", (e) => {
  S.mouse.x = e.clientX; S.mouse.y = e.clientY;
  const el = document.elementFromPoint(e.clientX, e.clientY);
  if (!el) return;
  if (el.closest("#viewer")) S.mouse.panel = "viewer";
  else if (el.closest(".timeline")) S.mouse.panel = "timeline";
  else if (el.closest(".sidepanel")) S.mouse.panel = "side";
}, { passive: true });
S.sideZoom = +(LS0("subsync.sideZoom") || 1);
function LS0(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function applySideZoom() {
  document.documentElement.style.setProperty("--sideZoom", S.sideZoom);
  try { localStorage.setItem("subsync.sideZoom", S.sideZoom); } catch (e) {}
}
applySideZoom();
function zoomHovered(dir) {
  const f = dir > 0 ? 1.25 : 0.8;
  if (S.mouse.panel === "viewer") {
    if (!S.project) return;
    const r = $("#viewer").getBoundingClientRect();
    const inside = S.mouse.x >= r.left && S.mouse.x <= r.right && S.mouse.y >= r.top && S.mouse.y <= r.bottom;
    zoomAt(inside ? S.mouse.x - r.left : r.width / 2, inside ? S.mouse.y - r.top : r.height / 2, f);
  } else if (S.mouse.panel === "timeline") {
    const r = canvas.getBoundingClientRect();
    const mx = S.mouse.x >= r.left && S.mouse.x <= r.right ? S.mouse.x - r.left : t2x(video.currentTime || 0);
    const t = x2t(mx);
    S.pxPerSec = Math.max(4, Math.min(400, S.pxPerSec * f));
    S.scroll = Math.max(0, t - mx / S.pxPerSec);
    $("#zoom").value = S.pxPerSec;
    draw();
  } else if (S.mouse.panel === "side") {
    S.sideZoom = Math.max(0.75, Math.min(1.6, +(S.sideZoom * (dir > 0 ? 1.1 : 1 / 1.1)).toFixed(3)));
    applySideZoom();
    status(`Cỡ chữ panel: ${Math.round(S.sideZoom * 100)}%`);
  }
}

// ---------- kéo đổi kích thước panel ----------
const LS = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } },
             set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} } };
function setSideW(w) {
  w = Math.max(300, Math.min(window.innerWidth * 0.6, w));
  $(".sidepanel").style.width = w + "px"; return w;
}
function setTlH(h) {
  h = Math.max(140, Math.min(window.innerHeight * 0.6, h));
  canvas.style.height = h + "px"; return h;
}
function afterResize() { resizeCanvas(); updateOverlay(true); }
if (LS.get("subsync.sideW")) setSideW(+LS.get("subsync.sideW"));
if (LS.get("subsync.tlH")) setTlH(+LS.get("subsync.tlH"));
function dragSplit(el, onMove, onEnd) {
  el.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const x0 = e.clientX, y0 = e.clientY;
    document.body.classList.add("resizing", el.classList.contains("v") ? "rcol" : "rrow");
    el.classList.add("on");
    const mv = (ev) => { onMove(ev.clientX - x0, ev.clientY - y0); afterResize(); };
    const up = () => {
      window.removeEventListener("mousemove", mv); window.removeEventListener("mouseup", up);
      document.body.classList.remove("resizing", "rcol", "rrow"); el.classList.remove("on"); onEnd();
    };
    window.addEventListener("mousemove", mv); window.addEventListener("mouseup", up);
  });
}
{
  let w0 = 0, h0 = 0, w = 0, h = 0;
  $("#splitV").addEventListener("mousedown", () => (w0 = $(".sidepanel").getBoundingClientRect().width), true);
  dragSplit($("#splitV"), (dx) => (w = setSideW(w0 - dx)), () => LS.set("subsync.sideW", w));
  $("#splitH").addEventListener("mousedown", () => (h0 = canvas.getBoundingClientRect().height), true);
  dragSplit($("#splitH"), (dx, dy) => (h = setTlH(h0 - dy)), () => LS.set("subsync.tlH", h));
  $("#splitV").addEventListener("dblclick", () => { setSideW(430); LS.set("subsync.sideW", 430); afterResize(); });
  $("#splitH").addEventListener("dblclick", () => { setTlH(210); LS.set("subsync.tlH", 210); afterResize(); });
}


// ---------- thanh menu (Tệp / Sửa / Xem / Trợ giúp) ----------
const isMac = /Mac/.test(navigator.platform);
const kb = (k) => (isMac ? k : k.replace(/⇧⌘/g, "Ctrl+Shift+").replace(/⌘/g, "Ctrl+").replace(/⇧/g, "Shift+"));
const hasProj = () => !!S.project;
const hasSel = () => !!S.project && S.sel >= 0;
const MENUS = [
  { name: "Tệp", items: [
    { label: "Trang chủ", key: "", act: () => goHome(), on: hasProj },
    "-",
    { label: "Mở clip…", act: () => { if (S.project) goHome().then(() => $('[data-pick="clip"]').click()); else $('[data-pick="clip"]').click(); } },
    { label: "Mở project từ file…", act: () => $("#btnProjOpen").click() },
    "-",
    { label: "Lưu project", key: "⌘S", act: () => saveProjectFile(false), on: hasProj },
    { label: "Lưu thành bản mới…", key: "⇧⌘S", act: () => saveProjectFile(true), on: hasProj },
    "-",
    { label: "Clip & script, dựng lại sub…", act: () => document.body.classList.add("setupopen"), on: hasProj },
    { label: "Thay clip, giữ sub…", act: () => $("#btnReplace").click(), on: hasProj },
    "-",
    { label: "Xuất file…", act: () => $("#btnExport").click(), on: () => hasProj() && S.cues.length > 0 },
    "-",
    { label: "Xuất bảng dịch (.csv)…", act: () => exportTranslation(), on: () => hasProj() && S.cues.length > 0 },
    { label: "Nhập bảng dịch (.csv)…", act: () => importTranslation(), on: () => hasProj() && S.cues.length > 0 },
  ]},
  { name: "Sửa", items: [
    { label: "Hoàn tác", key: "⌘Z", act: () => undo(), on: () => hasProj() && S.undo.length > 0 },
    { label: "Làm lại", key: "⇧⌘Z", act: () => redo(), on: () => hasProj() && S.redo.length > 0 },
    "-",
    { label: "Thêm sub tại playhead", key: "A", act: () => addCue(), on: hasProj },
    { label: "Tách sub tại playhead", key: "S", act: () => splitCue(), on: hasSel },
    { label: "Gộp với sub sau", key: "M", act: () => mergeCue(), on: hasSel },
    { label: "Đặt điểm vào", key: "I", act: () => setInOut("in"), on: hasSel },
    { label: "Đặt điểm ra", key: "O", act: () => setInOut("out"), on: hasSel },
    { label: "Xoá sub", key: "⌫", act: () => deleteCue(), on: hasSel },
    "-",
    { label: "Toggle ENG / VIE (sub 2 ngôn ngữ)", act: () => setDual(!isDual()), on: hasProj },
    { label: "Đổi ENG ⇄ VIE cho sub đang chọn", key: "T", act: () => cycleTrack(), on: () => hasSel() && isDual() },
    "-",
    { label: "Tìm sub…", key: "⌘F", act: () => { showTab("subs"); $("#search").focus(); }, on: hasProj },
    { label: "Sub cần soát tiếp theo", act: () => $("#btnReview").click(), on: hasProj },
  ]},
  { name: "Xem", items: [
    { label: "Tab Sub", act: () => showTab("subs"), on: hasProj },
    { label: "Tab Style", act: () => showTab("style"), on: hasProj },
    "-",
    { label: "Phóng to khung xem", key: "2", act: () => zoomAt($("#viewer").clientWidth / 2, $("#viewer").clientHeight / 2, 1.25), on: hasProj },
    { label: "Thu nhỏ khung xem", key: "1", act: () => zoomAt($("#viewer").clientWidth / 2, $("#viewer").clientHeight / 2, 0.8), on: hasProj },
    { label: "Vừa khung", key: "F", act: () => resetView(), on: hasProj },
    "-",
    { label: "Phóng to timeline", key: "⌘ cuộn", act: () => { S.mouse.panel = "timeline"; S.mouse.x = -1; zoomHovered(1); }, on: hasProj },
    { label: "Thu nhỏ timeline", act: () => { S.mouse.panel = "timeline"; S.mouse.x = -1; zoomHovered(-1); }, on: hasProj },
    "-",
    { label: "Kích thước panel mặc định", act: () => { $("#splitV").dispatchEvent(new MouseEvent("dblclick")); $("#splitH").dispatchEvent(new MouseEvent("dblclick")); } },
  ]},
  { name: "Trợ giúp", items: [
    { label: "Phím tắt", key: "?", act: () => $("#btnHelp").click() },
    { label: "Kiểm tra cập nhật", act: () => $("#btnUpdCheck").click() },
    { label: "Có gì mới", act: () => $("#btnUpdNotes").click() },
    "-",
    { label: "Xem log", act: () => $("#log").classList.toggle("hidden") },
  ]},
];
S.menuOpen = -1;
function buildMenubar() {
  const bar = $("#menubar");
  bar.innerHTML = MENUS.map((m, i) => `<div class="mtop" data-i="${i}"><button class="mbtn">${m.name}</button><div class="mdrop hidden"></div></div>`).join("");
  bar.querySelectorAll(".mtop").forEach((top) => {
    const i = +top.dataset.i;
    top.querySelector(".mbtn").addEventListener("mousedown", (e) => { e.preventDefault(); e.stopPropagation(); openMenu(S.menuOpen === i ? -1 : i); });
    top.addEventListener("mouseenter", () => { if (S.menuOpen >= 0 && S.menuOpen !== i) openMenu(i); });
  });
}
function openMenu(i) {
  S.menuOpen = i;
  $$("#menubar .mtop").forEach((top) => {
    const k = +top.dataset.i, drop = top.querySelector(".mdrop");
    top.classList.toggle("open", k === i);
    if (k !== i) { drop.classList.add("hidden"); return; }
    drop.innerHTML = "";
    MENUS[k].items.forEach((it) => {
      if (it === "-") { drop.insertAdjacentHTML("beforeend", '<div class="msep"></div>'); return; }
      const b = document.createElement("button");
      b.className = "mitem";
      const ok = !it.on || it.on();
      b.disabled = !ok;
      b.innerHTML = `<span>${it.label}</span><span class="mkey">${it.key ? kb(it.key) : ""}</span>`;
      b.addEventListener("mousedown", (e) => e.preventDefault());
      b.addEventListener("click", (e) => { e.stopPropagation(); openMenu(-1); if (ok) it.act(); });
      drop.appendChild(b);
    });
    drop.classList.remove("hidden");
  });
}
document.addEventListener("mousedown", (e) => { if (S.menuOpen >= 0 && !e.target.closest("#menubar")) openMenu(-1); });
document.addEventListener("keydown", (e) => { if (S.menuOpen >= 0 && e.key === "Escape") { e.stopImmediatePropagation(); openMenu(-1); } }, true);
buildMenubar();

window.SubSyncMenu = {
  home: () => goHome(),
  openClip: () => $('[data-pick="clip"]').click(),
  openProject: () => $("#btnProjOpen").click(),
  saveProject: () => saveProjectFile(false),
  saveProjectAs: () => saveProjectFile(true),
  replace: () => S.project && $("#btnReplace").click(),
  export: () => S.project && $("#btnExport").click(),
  undo: () => undo(), redo: () => redo(),
  find: () => { showTab("subs"); $("#search").focus(); },
  zoomIn: () => zoomAt($("#viewer").clientWidth / 2, $("#viewer").clientHeight / 2, 1.25),
  zoomOut: () => zoomAt($("#viewer").clientWidth / 2, $("#viewer").clientHeight / 2, 0.8),
  fit: () => resetView(),
  tabSubs: () => showTab("subs"), tabStyle: () => showTab("style"),
  help: () => $("#btnHelp").click(),
  checkUpdate: () => $("#btnUpdCheck").click(),
  whatsNew: () => $("#btnUpdNotes").click(),
  log: () => $("#log").classList.toggle("hidden"),
  exportTranslation: () => exportTranslation(),
  importTranslation: () => importTranslation(),
  dual: () => S.project && setDual(!isDual()),
  oneLine: () => oneLine(),
};
initFonts();
loadRecent();
refreshStartButtons();
$("#emptyHint").textContent = "";
resizeCanvas();
requestAnimationFrame(loop);

// ---------- thông báo bản cập nhật mới (GitHub) ----------
const UPD = { info: null, busy: false };
const mdInline = (t) => escHtml(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`(.+?)`/g, "<code>$1</code>");

function renderUpdate() {
  const u = UPD.info;
  if (!u) return;
  $("#appVer").textContent = "v" + u.current;
  $("#helpVer").textContent = `Phiên bản ${u.current}`;
  const show = u.ok && u.newer && LS.get("subsync.updSkip") !== u.latest;
  $("#updBar").classList.toggle("hidden", !show);
  if (u.ok && u.newer) $("#updText").innerHTML = `Có bản SubSync mới <b>${escHtml(u.latest)}</b> (bạn đang dùng ${escHtml(u.current)}).`;
  $("#updLink").href = u.url || "#";
  $("#updNotes").innerHTML = (u.notes || []).map((n) =>
    `<h4>${escHtml(n.version)}</h4><ul>${n.items.map((i) => `<li>${mdInline(i)}</li>`).join("")}</ul>`).join("")
    || `<p class="note">Không có ghi chú thay đổi.</p>`;
}

async function checkUpdate(force) {
  let u;
  try { u = await api("/api/update" + (force ? "?force=1" : "")); } catch (e) { return null; }
  UPD.info = u;
  renderUpdate();
  return u;
}

function openUpdDlg(msg, isErr) {
  const u = UPD.info || {};
  $("#updDlgTitle").textContent = u.newer ? `Bản mới ${u.latest}` : "SubSync đang là bản mới nhất";
  $("#updNotes").classList.toggle("hidden", !u.newer);
  $("#btnUpdApply2").classList.toggle("hidden", !u.newer);
  $("#updMsg").textContent = msg || "";
  $("#updMsg").classList.toggle("err", !!isErr);
  $("#helpDlg").classList.add("hidden");
  $("#updDlg").classList.remove("hidden");
}

async function applyUpdate() {
  if (UPD.busy) return;
  if (S.project) await api("/api/save", { cues: S.cues, style: S.style, tracks: S.tracks, regions: S.regions || [] }).catch(() => {});
  UPD.busy = true;
  ["#btnUpdApply", "#btnUpdApply2"].forEach((s) => ($(s).disabled = true));
  status("Đang tải bản cập nhật…");
  openUpdDlg("Đang tải bản cập nhật…");
  const r = await api("/api/update/apply", {}).catch((e) => ({ ok: false, error: String(e) }));
  UPD.busy = false;
  ["#btnUpdApply", "#btnUpdApply2"].forEach((s) => ($(s).disabled = false));
  if (!r.ok) { status("Cập nhật lỗi"); openUpdDlg(r.error || "Cập nhật lỗi", true); return; }
  if (r.opened) {
    openUpdDlg("Đã mở trang tải bản mới. Tải file SubSync_….dmg, mở ra rồi kéo SubSync vào Applications để thay bản cũ. Project của bạn vẫn giữ nguyên.");
    return;
  }
  $("#updBar").classList.add("hidden");
  if (r.needs_deps) {
    openUpdDlg(`Đã tải bản ${r.version}. Bản này cần cài thêm thư viện: đóng cửa sổ Terminal của SubSync rồi mở lại SubSync.command.`);
    return;
  }
  openUpdDlg(`Đã cập nhật lên ${r.version}. Đang khởi động lại app…`);
  const t0 = Date.now();
  const wait = async () => {
    await new Promise((res) => setTimeout(res, 1000));
    try {
      const v = await api("/api/update");
      if (v.current === r.version) return location.reload();
    } catch (e) {}
    if (Date.now() - t0 < 30000) return wait();
    openUpdDlg("App chưa tự khởi động lại. Hãy đóng cửa sổ Terminal và mở lại SubSync.command.", true);
  };
  wait();
}

$("#btnUpdNotes").onclick = () => openUpdDlg();
$("#btnUpdLater").onclick = () => { if (UPD.info) LS.set("subsync.updSkip", UPD.info.latest); $("#updBar").classList.add("hidden"); };
$("#btnUpdApply").onclick = applyUpdate;
$("#btnUpdApply2").onclick = applyUpdate;
$("#btnUpdCheck").onclick = async () => {
  $("#btnUpdCheck").disabled = true;
  const u = await checkUpdate(true);
  $("#btnUpdCheck").disabled = false;
  if (!u || !u.ok) openUpdDlg("Không kiểm tra được (mất mạng?). " + ((u && u.error) || ""), true);
  else openUpdDlg();
};
$("#updDlg [data-close]").onclick = () => $("#updDlg").classList.add("hidden");
checkUpdate(false);
setInterval(() => checkUpdate(false), 6 * 3600 * 1000);
