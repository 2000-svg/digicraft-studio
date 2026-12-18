/* מכחול תבליט: כל קו מוסיף גובה למפת גבהים, והמסך מצויר ממנה עם אור וצל.
   מפת הגבהים היא גם מה שנשלח לשרת כדי לבנות STL. הכול רץ בדפדפן. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const cv = $("cv"), ctx = cv.getContext("2d"), paper = $("paper"), guide = $("guide");
  const MATS = { clay: 1, plastic: 2, metal: 3, ink: 4 };
  const SWATCHES = ["#B0173A", "#321E2A", "#A1716E", "#EADAD1", "#FFFFFF", "#F2A7B6", "#E8B04A",
    "#C0C4C8", "#B87333", "#2F6F6A", "#1F3A93", "#6B8F3A", "#F07B2B"];

  let W, H, N, Hh, Col, Mat, S, H0, C0, M0, img;
  let undo = [], redo = [], dirty = false;

  // ---------- הגדרות מהפאנל ----------
  const opt = {
    material: "clay", profile: "round", mode: "fuse", mirror: "none",
    color: [176, 23, 58], size: 26, puff: 0.7, rough: 0.15, segments: 8, light: 135,
  };
  function hexToRgb(h) { return [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16)); }
  function bindRange(id, key, after) {
    const el = $(id);
    el.addEventListener("input", () => { opt[key] = parseFloat(el.value); el.nextElementSibling.value = el.value; after && after(); });
    opt[key] = parseFloat(el.value);
  }
  bindRange("size", "size", drawCursorSize);
  bindRange("puff", "puff");
  bindRange("rough", "rough");
  bindRange("segments", "segments", drawGuide);
  bindRange("light", "light", () => renderAll());
  document.querySelectorAll(".seg[data-k] input").forEach((el) => {
    el.addEventListener("change", () => {
      const k = el.closest(".seg").dataset.k;
      opt[k] = el.value;
      if (k === "mirror") { $("radial-row").hidden = el.value !== "radial"; drawGuide(); }
    });
  });
  const sw = $("swatches"), colorIn = $("color");
  function pickColor(hex) {
    opt.color = hexToRgb(hex);
    colorIn.value = hex;
    sw.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b.dataset.c === hex ? "true" : "false"));
  }
  SWATCHES.forEach((c) => {
    const b = document.createElement("button");
    b.type = "button"; b.style.background = c; b.dataset.c = c; b.title = c; b.setAttribute("aria-label", c);
    b.addEventListener("click", () => pickColor(c));
    sw.insertBefore(b, colorIn);
  });
  colorIn.addEventListener("input", () => pickColor(colorIn.value.toUpperCase()));
  pickColor("#B0173A");
  $("bg").addEventListener("input", () => { paper.style.background = $("bg").value; });
  paper.style.background = $("bg").value;

  // ---------- קנבס ----------
  function setup(w, h) {
    W = w; H = h; N = W * H;
    cv.width = W; cv.height = H;
    Hh = new Float32Array(N); S = new Float32Array(N); H0 = new Float32Array(N);
    Col = new Uint8ClampedArray(N * 3); C0 = new Uint8ClampedArray(N * 3);
    Mat = new Uint8Array(N); M0 = new Uint8Array(N);
    img = ctx.createImageData(W, H);
    undo = []; redo = []; dirty = false;
    guide.setAttribute("viewBox", `0 0 ${W} ${H}`);
    guide.setAttribute("preserveAspectRatio", "none");
    ctx.clearRect(0, 0, W, H);
    drawGuide(); updateButtons();
  }

  // ---------- רעש (לשוליים מחוספסים ולגרגר של פלסטלינה) ----------
  function hash(x, y) {
    let n = (Math.imul(x | 0, 374761393) + Math.imul(y | 0, 668265263)) | 0;
    n = Math.imul(n ^ (n >>> 13), 1274126177);
    return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
  }
  function vnoise(x, y) {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash(xi, yi), b = hash(xi + 1, yi), c = hash(xi, yi + 1), d = hash(xi + 1, yi + 1);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  }

  // ---------- משיכת מכחול ----------
  let stroke = null;   // {bbox, start, last, k, brushCol, brushMat, mode}

  function profile(u) {
    if (opt.profile === "soft") return 0.5 * (1 + Math.cos(Math.PI * u));
    if (opt.profile === "flat") return u < 0.6 ? 1 : Math.sqrt(Math.max(0, 1 - ((u - 0.6) / 0.4) ** 2));
    return Math.sqrt(Math.max(0, 1 - u * u));
  }

  function heightScale(r) {
    if (opt.material === "ink") return Math.min(r * 0.12, 2.5);
    return r * opt.puff * (opt.profile === "flat" ? 0.6 : 1);
  }

  // קטע אחד: לכל פיקסל, המרחק מהקטע קובע את הגובה (צינור עגול, בלי "חרוזים")
  function addSegment(ax, ay, bx, by, ra, rb) {
    const R = Math.max(ra, rb) * (1 + opt.rough * 0.4) + 2;
    const x0 = Math.max(0, Math.floor(Math.min(ax, bx) - R)), x1 = Math.min(W - 1, Math.ceil(Math.max(ax, bx) + R));
    const y0 = Math.max(0, Math.floor(Math.min(ay, by) - R)), y1 = Math.min(H - 1, Math.ceil(Math.max(ay, by) + R));
    if (x0 > x1 || y0 > y1) return null;
    const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
    const rough = opt.rough, nf = 0.06;
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        let t = L2 > 0 ? ((x - ax) * dx + (y - ay) * dy) / L2 : 0;
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const px = ax + dx * t - x, py = ay + dy * t - y;
        let r = ra + (rb - ra) * t;
        if (rough > 0) r *= 1 + rough * 0.4 * (vnoise(x * nf, y * nf) * 2 - 1);
        const d2 = px * px + py * py;
        if (d2 >= r * r) continue;
        const z = profile(Math.sqrt(d2) / r) * heightScale(r);
        const i = y * W + x;
        if (z > S[i]) S[i] = z;
      }
    }
    return [x0, y0, x1, y1];
  }

  function compose(b) {
    const [x0, y0, x1, y1] = b;
    const mode = stroke.mode, k = stroke.k, bc = stroke.brushCol, bm = stroke.brushMat;
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const i = y * W + x, s = S[i], a = H0[i], j = i * 3;
        let h = a, cw = 0;
        if (s > 0) {
          if (mode === "fuse") {
            const m = Math.max(a, s), q = Math.max(k - Math.abs(a - s), 0) / k;
            const v = m + q * q * k * 0.25, w = Math.min(1, s / (0.15 * k + 0.01));
            h = a + (v - a) * w;
            cw = a < 0.05 ? 1 : Math.min(1, Math.max(0, (s - a) / 1.5 + 0.5));
          } else if (mode === "stack") {
            h = a + s; cw = a < 0.05 ? 1 : Math.min(1, s / 1.2);
          } else if (mode === "press") {
            h = Math.max(0, a - s);
          } else {
            h = a * (1 - Math.min(1, s / 2));
          }
        }
        Hh[i] = h;
        if (cw > 0) {
          Col[j] = C0[j] + (bc[0] - C0[j]) * cw; Col[j + 1] = C0[j + 1] + (bc[1] - C0[j + 1]) * cw; Col[j + 2] = C0[j + 2] + (bc[2] - C0[j + 2]) * cw;
          Mat[i] = cw >= 0.5 ? bm : M0[i];
        } else {
          Col[j] = C0[j]; Col[j + 1] = C0[j + 1]; Col[j + 2] = C0[j + 2]; Mat[i] = M0[i];
        }
      }
    }
  }

  // ---------- ציור למסך ----------
  function render(x0, y0, x1, y1) {
    x0 = Math.max(0, x0 - 1); y0 = Math.max(0, y0 - 1); x1 = Math.min(W - 1, x1 + 1); y1 = Math.min(H - 1, y1 + 1);
    const az = opt.light * Math.PI / 180, el = 0.75;
    const Lx = Math.cos(az) * Math.cos(el), Ly = -Math.sin(az) * Math.cos(el), Lz = Math.sin(el);
    let Hx = Lx, Hy = Ly, Hz = Lz + 1; const hl = Math.hypot(Hx, Hy, Hz); Hx /= hl; Hy /= hl; Hz /= hl;
    const d = img.data;
    for (let y = y0; y <= y1; y++) {
      const yu = y > 0 ? y - 1 : y, yd = y < H - 1 ? y + 1 : y;
      for (let x = x0; x <= x1; x++) {
        const i = y * W + x, h = Hh[i], o = i * 4;
        if (h <= 0.02) { d[o + 3] = 0; continue; }
        const xl = x > 0 ? x - 1 : x, xr = x < W - 1 ? x + 1 : x;
        let nx = -(Hh[y * W + xr] - Hh[y * W + xl]) * 0.5, ny = -(Hh[yd * W + x] - Hh[yu * W + x]) * 0.5, nz = 1;
        const m = Mat[i], j = i * 3;
        if (m === 1) { nx += (hash(x, y) - 0.5) * 0.35; ny += (hash(y, x) - 0.5) * 0.35; }
        else if (m === 2) { nx += (hash(x, y) - 0.5) * 0.03; }
        const nl = Math.hypot(nx, ny, nz); nx /= nl; ny /= nl; nz /= nl;
        const diff = Math.max(0, nx * Lx + ny * Ly + nz * Lz);
        const nh = Math.max(0, nx * Hx + ny * Hy + nz * Hz);
        const r0 = Col[j] / 255, g0 = Col[j + 1] / 255, b0 = Col[j + 2] / 255;
        let r, g, b;
        if (m === 4) {                                    // דיו: צבע שטוח
          r = r0; g = g0; b = b0;
        } else if (m === 3) {                             // מתכת: השתקפות של "שמיים" ואופק
          const ry = 2 * nz * ny, t = 0.5 - 0.5 * ry;
          const s = Math.min(1, Math.max(0, (t - 0.38) / 0.24)), env = 0.12 + 0.95 * s * s * (3 - 2 * s);
          const sp = Math.pow(nh, 90) * 0.9, k = 0.25 * diff + env;
          r = r0 * k + sp; g = g0 * k + sp; b = b0 * k + sp;
        } else if (m === 2) {                             // פלסטיק מבריק
          const sp = Math.pow(nh, 60) * 0.55, k = 0.3 + 0.72 * diff;
          r = r0 * k + sp; g = g0 * k + sp; b = b0 * k + sp;
        } else {                                          // פלסטלינה: מט
          const sp = Math.pow(nh, 8) * 0.06, k = 0.34 + 0.76 * diff;
          r = r0 * k + sp; g = g0 * k + sp; b = b0 * k + sp;
        }
        d[o] = r * 255; d[o + 1] = g * 255; d[o + 2] = b * 255;
        d[o + 3] = Math.min(255, h / 0.6 * 255);
      }
    }
    ctx.putImageData(img, 0, 0, x0, y0, x1 - x0 + 1, y1 - y0 + 1);
  }
  function renderAll() { render(0, 0, W - 1, H - 1); }

  // ---------- מראה ----------
  function mirrored(x, y) {
    const cx = W / 2, cy = H / 2, m = opt.mirror, out = [[x, y]];
    if (m === "x" || m === "xy") out.push([W - x, y]);
    if (m === "y" || m === "xy") out.push([x, H - y]);
    if (m === "xy") out.push([W - x, H - y]);
    if (m === "radial") {
      const n = opt.segments;
      for (let k = 1; k < n; k++) {
        const a = 2 * Math.PI * k / n, c = Math.cos(a), s = Math.sin(a);
        out.push([cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c]);
      }
    }
    return out;
  }

  function drawGuide() {
    if (!W) return;
    let s = "";
    const st = 'stroke="#A1716E" stroke-width="2" stroke-dasharray="10 10" opacity=".5"';
    if (opt.mirror === "x" || opt.mirror === "xy") s += `<line x1="${W / 2}" y1="0" x2="${W / 2}" y2="${H}" ${st}/>`;
    if (opt.mirror === "y" || opt.mirror === "xy") s += `<line x1="0" y1="${H / 2}" x2="${W}" y2="${H / 2}" ${st}/>`;
    if (opt.mirror === "radial") {
      const R = Math.hypot(W, H);
      for (let k = 0; k < opt.segments; k++) {
        const a = 2 * Math.PI * k / opt.segments - Math.PI / 2;
        s += `<line x1="${W / 2}" y1="${H / 2}" x2="${W / 2 + Math.cos(a) * R}" y2="${H / 2 + Math.sin(a) * R}" ${st}/>`;
      }
    }
    s += '<circle id="cursor" r="0" fill="none" stroke="#321E2A" stroke-width="1.5" opacity=".6"/>';
    guide.innerHTML = s;
  }
  function drawCursorSize() { const c = $("cursor"); if (c) c.setAttribute("r", opt.size / 2); }

  // ---------- עכבר, עט ומגע ----------
  function toGrid(e) {
    const r = cv.getBoundingClientRect();
    return [(e.clientX - r.left) * W / r.width, (e.clientY - r.top) * H / r.height];
  }
  function radiusFor(e) {
    const base = opt.size / 2;
    return e.pointerType === "pen" && e.pressure > 0 ? base * (0.25 + 0.75 * e.pressure) : base;
  }
  function grow(b, a) {
    if (!a) return b;
    if (!b) return a.slice();
    return [Math.min(b[0], a[0]), Math.min(b[1], a[1]), Math.max(b[2], a[2]), Math.max(b[3], a[3])];
  }
  function paintSegment(a, b, ra, rb) {
    const ma = mirrored(a[0], a[1]), mb = mirrored(b[0], b[1]);
    for (let k = 0; k < ma.length; k++) {
      const bb = addSegment(ma[k][0], ma[k][1], mb[k][0], mb[k][1], ra, rb);
      if (!bb) continue;
      compose(bb); render(...bb);
      stroke.bbox = grow(stroke.bbox, bb);
    }
  }
  function clearStrokeLayer(b) {
    if (!b) return;
    for (let y = b[1]; y <= b[3]; y++) S.fill(0, y * W + b[0], y * W + b[2] + 1);
  }

  cv.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 && e.pointerType === "mouse") return;
    cv.setPointerCapture(e.pointerId);
    H0.set(Hh); C0.set(Col); M0.set(Mat);
    const p = toGrid(e), r = radiusFor(e);
    stroke = {
      bbox: null, start: p, last: p, lastR: r, mode: opt.mode, brushCol: opt.color.slice(),
      brushMat: MATS[opt.material], k: Math.max(2, heightScale(opt.size / 2) * 0.6),
    };
    paintSegment(p, p, r, r);
    e.preventDefault();
  });
  cv.addEventListener("pointermove", (e) => {
    moveCursor(e);
    if (!stroke) return;
    const evs = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
    if (e.shiftKey) {                       // קו ישר מנקודת ההתחלה
      const p = toGrid(e), b = stroke.bbox;
      clearStrokeLayer(b);
      if (b) { compose(b); render(...b); }
      paintSegment(stroke.start, p, stroke.lastR, stroke.lastR);
      return;
    }
    for (const ev of (evs.length ? evs : [e])) {
      const p = toGrid(ev), r = radiusFor(ev);
      if (Math.hypot(p[0] - stroke.last[0], p[1] - stroke.last[1]) < 0.75) continue;
      paintSegment(stroke.last, p, stroke.lastR, r);
      stroke.last = p; stroke.lastR = r;
    }
  });
  function endStroke() {
    if (!stroke) return;
    const b = stroke.bbox;
    if (b) {
      undo.push({ b, before: grab(b, H0, C0, M0), after: grab(b, Hh, Col, Mat) });
      if (undo.length > 30) undo.shift();
      redo = [];
      clearStrokeLayer(b);
      dirty = true;
    }
    stroke = null;
    updateButtons();
  }
  cv.addEventListener("pointerup", endStroke);
  cv.addEventListener("pointercancel", endStroke);
  cv.addEventListener("pointerleave", () => { const c = $("cursor"); if (c) c.setAttribute("r", 0); });
  function moveCursor(e) {
    const c = $("cursor"); if (!c || e.pointerType === "touch") return;
    const p = toGrid(e);
    c.setAttribute("cx", p[0]); c.setAttribute("cy", p[1]); c.setAttribute("r", opt.size / 2);
  }

  // ---------- ביטול וחזרה ----------
  function grab(b, h, c, m) {
    const [x0, y0, x1, y1] = b, w = x1 - x0 + 1, hh = y1 - y0 + 1;
    const H2 = new Float32Array(w * hh), C2 = new Uint8ClampedArray(w * hh * 3), M2 = new Uint8Array(w * hh);
    for (let y = 0; y < hh; y++) {
      const s = (y0 + y) * W + x0;
      H2.set(h.subarray(s, s + w), y * w);
      C2.set(c.subarray(s * 3, (s + w) * 3), y * w * 3);
      M2.set(m.subarray(s, s + w), y * w);
    }
    return { H2, C2, M2 };
  }
  function put(b, snap) {
    const [x0, y0, x1, y1] = b, w = x1 - x0 + 1, hh = y1 - y0 + 1;
    for (let y = 0; y < hh; y++) {
      const s = (y0 + y) * W + x0;
      Hh.set(snap.H2.subarray(y * w, (y + 1) * w), s);
      Col.set(snap.C2.subarray(y * w * 3, (y + 1) * w * 3), s * 3);
      Mat.set(snap.M2.subarray(y * w, (y + 1) * w), s);
    }
    render(x0, y0, x1, y1);
  }
  function doUndo() { const u = undo.pop(); if (!u) return; put(u.b, u.before); redo.push(u); updateButtons(); }
  function doRedo() { const u = redo.pop(); if (!u) return; put(u.b, u.after); undo.push(u); updateButtons(); }
  function updateButtons() { $("undo").disabled = !undo.length; $("redo").disabled = !redo.length; }
  $("undo").addEventListener("click", doUndo);
  $("redo").addEventListener("click", doRedo);
  $("clear").addEventListener("click", () => {
    const b = [0, 0, W - 1, H - 1];
    undo.push({ b, before: grab(b, Hh, Col, Mat), after: { H2: new Float32Array(N), C2: new Uint8ClampedArray(N * 3), M2: new Uint8Array(N) } });
    redo = []; Hh.fill(0); Col.fill(0); Mat.fill(0); renderAll(); updateButtons();
  });
  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input,select,textarea")) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z" && !e.shiftKey) { doUndo(); e.preventDefault(); }
    else if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey))) { doRedo(); e.preventDefault(); }
    else if (e.key === "[" || e.key === "]") {
      const el = $("size"); el.value = Math.max(2, Math.min(140, +el.value + (e.key === "]" ? 4 : -4)));
      el.dispatchEvent(new Event("input"));
    }
  });

  // ---------- קנבס חדש, סקיצה ----------
  $("shape").addEventListener("change", () => {
    if (dirty && !confirm("קנבס חדש ימחק את הציור. להמשיך?")) return;
    const [w, h] = $("shape").value.split("x").map(Number); setup(w, h);
  });
  $("under-file").addEventListener("change", (e) => {
    const f = e.target.files[0], u = $("under");
    if (!f) return;
    u.src = URL.createObjectURL(f); u.hidden = false; u.style.opacity = $("under-op").value;
  });
  $("under-op").addEventListener("input", (e) => { $("under").style.opacity = e.target.value; e.target.nextElementSibling.value = e.target.value; });

  // ---------- שמירה ----------
  function download(blob, name) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  function stamp() { return new Date().toISOString().slice(0, 16).replace(/[-:T]/g, ""); }
  function pngBlob(withBg) {
    return new Promise((ok) => {
      if (!withBg) return cv.toBlob(ok, "image/png");
      const t = document.createElement("canvas"); t.width = W; t.height = H;
      const c = t.getContext("2d"); c.fillStyle = $("bg").value; c.fillRect(0, 0, W, H); c.drawImage(cv, 0, 0);
      t.toBlob(ok, "image/png");
    });
  }
  $("save-png").addEventListener("click", async () => download(await pngBlob($("png-bg").checked), `relief_${stamp()}.png`));

  // קובץ ציור: כותרת JSON ואחריה הגבהים, הצבעים והחומרים
  $("save-proj").addEventListener("click", () => {
    const head = new TextEncoder().encode(JSON.stringify({ v: 1, w: W, h: H, bg: $("bg").value }));
    const len = new Uint32Array([head.length]);
    download(new Blob([new TextEncoder().encode("DCRB"), len, head, Hh.buffer, Col.buffer, Mat.buffer]), `relief_${stamp()}.dcrelief`);
    dirty = false;
  });
  $("open-proj").addEventListener("change", async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try {
      const buf = await f.arrayBuffer();
      if (new TextDecoder().decode(buf.slice(0, 4)) !== "DCRB") throw 0;
      const len = new Uint32Array(buf.slice(4, 8))[0];
      const head = JSON.parse(new TextDecoder().decode(buf.slice(8, 8 + len)));
      let o = 8 + len;
      setup(head.w, head.h);
      Hh.set(new Float32Array(buf.slice(o, o + N * 4))); o += N * 4;
      Col.set(new Uint8ClampedArray(buf.slice(o, o + N * 3))); o += N * 3;
      Mat.set(new Uint8Array(buf.slice(o, o + N)));
      $("bg").value = head.bg || "#F9F4F1"; paper.style.background = $("bg").value;
      renderAll();
    } catch (_) { alert("לא הצלחתי לפתוח את הקובץ. צריך קובץ ‎.dcrelief ששמרת מכאן."); }
    e.target.value = "";
  });

  // ---------- STL בשרת ----------
  $("make-stl").addEventListener("click", async () => {
    const btn = $("make-stl"), err = $("stl-error"), res = $("stl-result");
    err.hidden = true; res.hidden = true;
    let max = 0;
    for (let i = 0; i < N; i++) if (Hh[i] > max) max = Hh[i];
    if (max <= 0.05) { err.textContent = "הקנבס ריק. קודם מציירים משהו."; err.hidden = false; return; }
    const u16 = new Uint16Array(N);
    for (let i = 0; i < N; i++) u16[i] = Hh[i] <= 0.05 ? 0 : Math.round(Hh[i] / max * 65535);
    const fd = new FormData($("stl-form"));
    fd.append("w", W); fd.append("h", H);
    fd.append("heights", new Blob([u16.buffer]), "heights.bin");
    fd.append("png", await pngBlob(false), "relief.png");
    btn.classList.add("busy"); btn.textContent = "יוצר…";
    try {
      const r = await fetch("/tool/relief-brush/export", { method: "POST", body: fd, credentials: "same-origin" });
      const j = await r.json().catch(() => ({ error: "משהו השתבש בשרת. נסי שוב." }));
      if (!r.ok || j.error) throw new Error(j.error || "משהו השתבש.");
      $("stl-links").innerHTML =
        `<a class="dl" href="/files/${j.stl}?download=1">הורדת STL</a><a class="dl" href="/files/${j.png}?download=1">הורדת PNG</a>`;
      const mail = $("relief-mail");
      if (mail) {
        mail.querySelectorAll("input[name=f]").forEach((i) => i.remove());
        for (const n of [j.stl, j.png]) {
          const i = document.createElement("input"); i.type = "hidden"; i.name = "f"; i.value = n; mail.prepend(i);
        }
        mail.querySelector(".mail-msg").textContent = "";
        mail.hidden = false;
      }
      $("stl-notes").innerHTML = j.notes.map((n) => `<li>${n.replace(/</g, "&lt;")}</li>`).join("");
      res.hidden = false;
    } catch (ex) {
      err.textContent = ex.message; err.hidden = false;
    } finally {
      btn.classList.remove("busy"); btn.textContent = "יצירת STL";
    }
  });

  window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  setup(1200, 1200);
  window.__relief = { get W() { return W; }, get H() { return H; }, heights: () => Hh, opt };   // לבדיקות
})();
