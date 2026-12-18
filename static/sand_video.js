/* סרטון חול: עד 4 תמונות הופכות לגרגרים, נושבות ומתאספות לתמונה הבאה.
   הכול קורה בדפדפן: דגימת התמונות, האנימציה וההקלטה (MediaRecorder). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const cv = $("cv"), ctx = cv.getContext("2d");
  const MAX_PICS = 4;
  const LIGHTS = [
    ["#F9F4F1", "שמנת"], ["#EADAD1", "ורוד אבקה"], ["#B0173A", "אדום שפתון"], ["#ffe9c4", "עצם"],
    ["#cfe3ff", "קרח"], ["#ffb347", "ענבר"], ["#5ad6b0", "ירקן"], ["#a78bfa", "סגול"],
  ];

  const S = {
    pics: [],          // {name, img, url}
    sets: [],          // לכל תמונה: {x, y, z: Float32Array, c: Uint8Array(rgb), pairs: Uint32Array}
    n: 0, W: 1080, H: 1920,
    light: "#F9F4F1", useImage: false,
    playing: true, t: 0, last: 0,
    toggles: { links: true, marks: true, trails: false, sway: true },
    view: { yaw: 0, pitch: 0, zoom: 1 },   // הזווית שגוררים בעכבר
    rnd: null, trackers: [],
    recording: false,
  };
  const ZD = 260;                                  // כמה עמוק הענן (בפיקסלים) כשהעומק במקסימום
  const val = (id) => parseFloat($(id).value);
  const radio = (k) => document.querySelector(`input[name=${k}]:checked`).value;

  // ---------- תמונות לדוגמה ----------
  function demoPics() {
    const mk = (draw) => {
      const c = document.createElement("canvas");
      c.width = 900; c.height = 900;
      const g = c.getContext("2d");
      g.fillStyle = "#fff"; g.fillRect(0, 0, 900, 900);
      g.fillStyle = "#000"; g.strokeStyle = "#000";
      draw(g);
      return c;
    };
    const a = mk((g) => {
      g.font = "800 420px Heebo, Assistant, sans-serif";
      g.textAlign = "center"; g.textBaseline = "middle";
      g.fillText("חול", 450, 470);
    });
    const b = mk((g) => {
      for (let r = 400; r > 20; r -= 34) {
        g.lineWidth = 12 + (400 - r) / 30;
        g.beginPath(); g.arc(450, 450, r, 0, Math.PI * 2); g.stroke();
      }
    });
    return [{ name: "דוגמה 1", img: a }, { name: "דוגמה 2", img: b }];
  }

  // ---------- דגימה ----------
  let seed = 7;
  const rand = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };

  function sample(img, n) {
    const paperBlack = radio("paper") === "black";
    const sc = 3;                                   // דוגמים ברזולוציה נמוכה, מהר
    const w = Math.round(S.W / sc), h = Math.round(S.H / sc);
    const off = document.createElement("canvas");
    off.width = w; off.height = h;
    const g = off.getContext("2d", { willReadFrequently: true });
    g.fillStyle = paperBlack ? "#000" : "#fff"; g.fillRect(0, 0, w, h);
    const iw = img.naturalWidth || img.width, ih = img.naturalHeight || img.height;
    const pad = 0.08, k = Math.min(w * (1 - 2 * pad) / iw, h * (1 - 2 * pad) / ih);
    const dw = iw * k, dh = ih * k;
    // על נייר שחור, תמונה עם רקע לבן: הופכים כדי שהנושא (הכהה) יהיה החול
    g.drawImage(img, (w - dw) / 2, (h - dh) / 2, dw, dh);
    const d = g.getImageData(0, 0, w, h).data;
    const dens = new Float32Array(w * h);
    let bgLum = 0, cnt = 0;
    const edge = (i) => { bgLum += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]; cnt++; };
    const x0 = Math.floor((w - dw) / 2) + 1, y0 = Math.floor((h - dh) / 2) + 1;
    for (let x = x0; x < x0 + dw - 2; x += 3) { edge((y0 * w + x) * 4); edge(((y0 + Math.floor(dh) - 3) * w + x) * 4); }
    const imgBgLight = bgLum / Math.max(cnt, 1) > 128;   // לתמונה יש רקע בהיר?
    const wantDark = imgBgLight;                          // החול הוא מה שלא דומה לרקע
    for (let i = 0, p = 0; i < dens.length; i++, p += 4) {
      const L = (0.299 * d[p] + 0.587 * d[p + 1] + 0.114 * d[p + 2]) / 255;
      const ix = i % w, iy = (i / w) | 0;
      const inside = ix >= x0 + 1 && ix < x0 + dw - 4 && iy >= y0 + 1 && iy < y0 + dh - 4;   // בלי שולי התמונה
      let v = inside ? (wantDark ? 1 - L : L) : 0;
      v = v < 0.06 ? 0 : v;
      dens[i] = v * v;
    }
    // CDF ודגימה
    const cdf = new Float64Array(dens.length);
    let s = 0;
    for (let i = 0; i < dens.length; i++) { s += dens[i]; cdf[i] = s; }
    const x = new Float32Array(n), y = new Float32Array(n), z = new Float32Array(n), c = new Uint8Array(n * 3);
    for (let j = 0; j < n; j++) {
      let i;
      if (s <= 0) i = Math.floor(rand() * dens.length);
      else {
        const r = rand() * s;
        let lo = 0, hi = cdf.length - 1;
        while (lo < hi) { const m = (lo + hi) >> 1; if (cdf[m] < r) lo = m + 1; else hi = m; }
        i = lo;
      }
      const px = i % w, py = (i / w) | 0;
      x[j] = (px + rand()) * sc; y[j] = (py + rand()) * sc;
      z[j] = (Math.sqrt(dens[i]) - 0.5) * 2;       // בהיר/כהה = קרוב/רחוק
      let r = d[i * 4], gg = d[i * 4 + 1], b = d[i * 4 + 2];
      {                                              // צבע שנבלע בנייר מקבל גוון שרואים
        const L = 0.299 * r + 0.587 * gg + 0.114 * b;
        const t = paperBlack ? Math.max(0, (110 - L) / 110) * 0.8 : Math.max(0, (L - 170) / 85) * 0.8;
        const tR = paperBlack ? 249 : 50, tG = paperBlack ? 244 : 30, tB = paperBlack ? 241 : 42;
        r += (tR - r) * t; gg += (tG - gg) * t; b += (tB - b) * t;
      }
      c[j * 3] = r; c[j * 3 + 1] = gg; c[j * 3 + 2] = b;
    }
    return { x, y, z, c, pairs: neighbours(x, y, n) };
  }

  function neighbours(x, y, n) {
    // רשת חיפוש: לכל גרגר חמישי, הגרגר הקרוב אליו (קווי ה"קישור")
    const cell = 24, gw = Math.ceil(S.W / cell) + 1, gh = Math.ceil(S.H / cell) + 1;
    const head = new Int32Array(gw * gh).fill(-1), nxt = new Int32Array(n);
    for (let i = 0; i < n; i++) {
      const k = Math.min(gh - 1, Math.max(0, (y[i] / cell) | 0)) * gw + Math.min(gw - 1, Math.max(0, (x[i] / cell) | 0));
      nxt[i] = head[k]; head[k] = i;
    }
    const out = [];
    for (let i = 0; i < n; i += 5) {
      const cx = (x[i] / cell) | 0, cy = (y[i] / cell) | 0;
      let best = -1, bd = 1e9, second = -1, sd = 1e9;
      for (let yy = cy - 1; yy <= cy + 1; yy++) for (let xx = cx - 1; xx <= cx + 1; xx++) {
        if (xx < 0 || yy < 0 || xx >= gw || yy >= gh) continue;
        for (let j = head[yy * gw + xx]; j >= 0; j = nxt[j]) {
          if (j === i) continue;
          const dd = (x[j] - x[i]) ** 2 + (y[j] - y[i]) ** 2;
          if (dd < 9) continue;                         // צמודים מדי: לא רואים את הקו
          if (dd < bd) { second = best; sd = bd; best = j; bd = dd; }
          else if (dd < sd) { second = j; sd = dd; }
        }
      }
      if (best >= 0) out.push(i, best);
      if (second >= 0 && i % 10 === 0) out.push(i, second);
    }
    return Uint32Array.from(out);
  }

  function resample() {
    const [W, H] = radio("format").split("x").map(Number);
    S.W = W; S.H = H; cv.width = W; cv.height = H;
    S.n = Math.round(val("grains"));
    seed = 7;
    const list = S.pics.length ? S.pics : demoPics();
    S.sets = list.map((p) => sample(p.img, S.n));
    // לכל גרגר: מספר אקראי קבוע (לפיזור), ומי מהם "במעקב"
    S.rnd = new Float32Array(S.n * 3);
    for (let i = 0; i < S.rnd.length; i++) S.rnd[i] = rand();
    S.trackers = [];
    for (let k = 0; k < 14; k++) S.trackers.push(Math.floor(rand() * S.n));
    sortForTravel();
    updateLength();
  }

  // במצב "נמס" מסדרים את הגרגרים לפי כיוון הרוח, כך שכל גרגר זורם למקום מקביל בתמונה הבאה
  function sortForTravel() {
    if (radio("travel") !== "melt") return;
    const a = (val("dir") * Math.PI) / 180, nx = -Math.cos(a), ny = -Math.sin(a);
    S.sets = S.sets.map((s) => {
      const idx = Array.from({ length: S.n }, (_, i) => i);
      const key = new Float32Array(S.n);
      for (let i = 0; i < S.n; i++) key[i] = s.x[i] * nx + s.y[i] * ny + (s.x[i] * ny - s.y[i] * nx) * 0.002;
      idx.sort((p, q) => key[p] - key[q]);
      const o = { x: new Float32Array(S.n), y: new Float32Array(S.n), z: new Float32Array(S.n), c: new Uint8Array(S.n * 3) };
      const inv = new Uint32Array(S.n);
      idx.forEach((src, dst) => {
        o.x[dst] = s.x[src]; o.y[dst] = s.y[src]; o.z[dst] = s.z[src]; inv[src] = dst;
        o.c[dst * 3] = s.c[src * 3]; o.c[dst * 3 + 1] = s.c[src * 3 + 1]; o.c[dst * 3 + 2] = s.c[src * 3 + 2];
      });
      o.pairs = s.pairs.map((i) => inv[i]);
      return o;
    });
  }

  // ---------- זמן ----------
  const cycle = () => val("hold") + val("trans");
  const loopLen = () => cycle() * Math.max(1, S.sets.length);
  function updateLength() {
    const n = S.sets.length;
    $("length").textContent = `אורך הסרטון: ${loopLen().toFixed(1)} שניות (${n} ${n === 1 ? "תמונה" : "תמונות"})`;
  }

  const easeOut = (t) => 1 - (1 - t) ** 3;
  const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2);
  const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

  // ---------- ציור ----------
  let px = new Float32Array(0), py = new Float32Array(0), pz = new Float32Array(0), pg = new Float32Array(0);

  function frame(t) {
    const n = S.n, sets = S.sets, m = sets.length;
    if (px.length !== n) { px = new Float32Array(n); py = new Float32Array(n); pz = new Float32Array(n); pg = new Float32Array(n); }
    const cyc = cycle(), hold = val("hold");
    const k = Math.floor(t / cyc) % m, local = t - Math.floor(t / cyc) * cyc;
    const A = sets[k], B = sets[(k + 1) % m];
    const u = local < hold ? -1 : (local - hold) / val("trans");
    const melt = radio("travel") === "melt";
    const drift = val("drift"), splash = val("splash"), gather = val("gather"), depth = val("depth");
    const a = (val("dir") * Math.PI) / 180, dx = -Math.cos(a), dy = -Math.sin(a);   // 0 = שמאלה, 90 = למעלה
    const span = Math.abs(S.W * dx) + Math.abs(S.H * dy);
    const blowDur = 0.5 - 0.38 * splash;           // כמה זמן לוקח להתפוצץ
    const gatherDur = 0.75 - 0.5 * gather;          // כמה זמן לוקח להתאסף
    const R = S.rnd;
    for (let i = 0; i < n; i++) {
      const r1 = R[i * 3], r2 = R[i * 3 + 1], r3 = R[i * 3 + 2];
      let x = A.x[i], y = A.y[i], z = A.z[i] * ZD * depth, g = 0;
      if (u >= 0) {
        // הצד שמול הרוח עף ראשון
        const s = clamp01(((A.x[i] - S.W / 2) * dx + (A.y[i] - S.H / 2) * dy) / span + 0.5);
        const start = (1 - s) * 0.35 + r1 * 0.08;
        const total = start + Math.max(blowDur, 0.05) * 0.6 + gatherDur;
        const uu = u * Math.max(total, 1);
        const b = clamp01((uu - start) / Math.max(blowDur, 0.05));
        g = easeInOut(clamp01((uu - start - blowDur * 0.6) / gatherDur));
        if (melt) {
          const wob = Math.sin(r2 * 6.28 + uu * 7) * 18 * drift * (1 - g) * b;
          x += -dy * wob; y += dx * wob;
        } else {
          const dist = drift * S.W * (0.25 + 0.9 * r2) * easeOut(b);
          const side = (r3 - 0.5) * drift * S.W * 0.5 * easeOut(b);
          const swirl = Math.sin(uu * 5 + r1 * 12) * 30 * drift * b;
          x += dx * dist - dy * (side + swirl);
          y += dy * dist + dx * (side + swirl);
          z += (r1 - 0.5) * 500 * depth * b;
        }
        x += (B.x[i] - x) * g; y += (B.y[i] - y) * g; z += (B.z[i] * ZD * depth - z) * g;
      } else {
        // התמונה "נושמת" קצת כשהיא עומדת
        x += Math.sin(t * 1.7 + r1 * 40) * 0.7; y += Math.cos(t * 1.3 + r2 * 40) * 0.7;
      }
      px[i] = x; py[i] = y; pz[i] = z; pg[i] = g;
    }
    // מצלמה: סיבוב עדין סביב ציר אנכי, לפי העומק
    const sway = S.toggles.sway ? 1 : 0;
    const yaw = S.view.yaw + Math.sin(t * 0.45) * 0.35 * depth * sway;
    const pitch = S.view.pitch + Math.sin(t * 0.31) * 0.12 * depth * sway;
    const cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const f = S.W * 1.8, cx0 = S.W / 2, cy0 = S.H / 2, zoom = S.view.zoom;
    for (let i = 0; i < n; i++) {
      const X = px[i] - cx0, Y = py[i] - cy0, Z = pz[i];
      const x1 = X * cyw + Z * syw, z1 = -X * syw + Z * cyw;
      const y1 = Y * cp - z1 * sp, z2 = Y * sp + z1 * cp;
      const sc = (f / Math.max(f + z2, f * 0.15)) * zoom;
      px[i] = cx0 + x1 * sc; py[i] = cy0 + y1 * sc; pz[i] = sc;
    }
    draw(A, B, u);
  }

  function draw(A, B, u) {
    const black = radio("paper") === "black";
    const bg = black ? "#141417" : "#F9F4F1";
    ctx.globalAlpha = S.toggles.trails ? 0.22 : 1;
    ctx.fillStyle = bg; ctx.fillRect(0, 0, S.W, S.H);
    ctx.globalAlpha = 1;
    const n = S.n, size = val("grain") * (S.W / 1080);
    const lineCol = black ? "rgba(249,244,241,0.22)" : "rgba(50,30,42,0.25)";
    // קווים
    if (S.toggles.links) {
      const P = u >= 0.5 ? B.pairs : A.pairs;
      const maxLen2 = (S.W * 0.05) ** 2;
      ctx.strokeStyle = lineCol; ctx.lineWidth = Math.max(1, size * 0.45);
      ctx.beginPath();
      for (let j = 0; j < P.length; j += 2) {
        const a = P[j], b = P[j + 1];
        const ddx = px[a] - px[b], ddy = py[a] - py[b];
        if (ddx * ddx + ddy * ddy > maxLen2) continue;
        ctx.moveTo(px[a], py[a]); ctx.lineTo(px[b], py[b]);
      }
      ctx.stroke();
    }
    // גרגרים
    if (S.useImage) {
      for (let i = 0; i < n; i++) {
        const g = pg[i];
        const r = A.c[i * 3] + (B.c[i * 3] - A.c[i * 3]) * g;
        const gg = A.c[i * 3 + 1] + (B.c[i * 3 + 1] - A.c[i * 3 + 1]) * g;
        const b = A.c[i * 3 + 2] + (B.c[i * 3 + 2] - A.c[i * 3 + 2]) * g;
        ctx.fillStyle = `rgb(${r | 0},${gg | 0},${b | 0})`;
        const s = size * pz[i];
        ctx.fillRect(px[i] - s / 2, py[i] - s / 2, s, s);
      }
    } else {
      ctx.fillStyle = black ? S.light : (S.light === "#F9F4F1" || S.light === "#EADAD1" || S.light === "#ffe9c4" ? "#321E2A" : S.light);
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const s = size * pz[i];
        ctx.rect(px[i] - s / 2, py[i] - s / 2, s, s);
      }
      ctx.fill();
    }
    // סימוני מעקב
    if (S.toggles.marks) {
      const box = 22 * (S.W / 1080);
      ctx.strokeStyle = black ? "#F9F4F1" : "#321E2A"; ctx.lineWidth = Math.max(1.2, S.W / 900);
      ctx.fillStyle = ctx.strokeStyle;
      ctx.font = `600 ${Math.round(13 * S.W / 1080)}px Assistant, sans-serif`;
      ctx.direction = "ltr"; ctx.textAlign = "left"; ctx.textBaseline = "top";
      let prev = -1;
      S.trackers.forEach((i, k) => {
        const x = px[i], y = py[i];
        if (x < 0 || y < 0 || x > S.W || y > S.H) return;
        ctx.strokeRect(x - box / 2, y - box / 2, box, box);
        ctx.fillText(`${String(k + 1).padStart(2, "0")} ${Math.round(x)},${Math.round(y)}`, x + box / 2 + 4, y - box / 2);
        if (prev >= 0 && k % 3) {
          ctx.globalAlpha = 0.35; ctx.beginPath(); ctx.moveTo(px[prev], py[prev]); ctx.lineTo(x, y); ctx.stroke(); ctx.globalAlpha = 1;
        }
        prev = i;
      });
    }
  }

  function loop(now) {
    const dt = S.last ? Math.min(0.1, (now - S.last) / 1000) : 0;
    S.last = now;
    if (S.playing) S.t += dt;
    if (S.recording && S.t >= S.recEnd) stopRecording();
    if (S.sets.length) frame(S.t);
    requestAnimationFrame(loop);
  }

  // ---------- הקלטה ----------
  function pickMime() {
    const opts = ["video/mp4;codecs=avc1.42E01E", "video/mp4;codecs=avc1", "video/mp4", "video/webm;codecs=vp9", "video/webm"];
    return opts.find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || "";
  }
  function startRecording() {
    if (!window.MediaRecorder || !cv.captureStream) {
      $("status").textContent = "הדפדפן הזה לא יודע להקליט. נסי Chrome או Edge במחשב.";
      return;
    }
    const mime = pickMime();
    const stream = cv.captureStream(30);
    const rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: 10_000_000 } : {});
    const chunks = [];
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      const type = rec.mimeType || mime || "video/webm";
      const blob = new Blob(chunks, { type });
      const ext = type.includes("mp4") ? "mp4" : "webm";
      const a = $("download");
      if (a.href) URL.revokeObjectURL(a.href);
      a.href = URL.createObjectURL(blob);
      a.download = `sand-${Date.now()}.${ext}`;
      a.textContent = `הורדת הסרטון (${ext.toUpperCase()}, ${(blob.size / 1048576).toFixed(1)}MB)`;
      a.hidden = false;
      $("status").textContent = ext === "mp4" ? "מוכן. אפשר להעלות ישר לאינסטגרם."
        : "מוכן כ-WebM. אינסטגרם מעדיף MP4: ב-Chrome או Edge מעודכנים יוצא MP4, או להמיר ב-CapCut.";
      $("record").disabled = false; $("record").textContent = "● הקלטת סרטון";
    };
    S.rec = rec;
    S.t = 0; S.playing = true; $("play").textContent = "עצירה";
    S.recEnd = loopLen();
    S.recording = true;
    rec.start(250);
    $("record").disabled = true; $("record").textContent = "● מקליטה…";
    $("status").textContent = `מקליטה ${S.recEnd.toFixed(1)} שניות…`;
  }
  function stopRecording() {
    S.recording = false;
    if (S.rec && S.rec.state !== "inactive") S.rec.stop();
  }

  // ---------- ממשק ----------
  function renderThumbs() {
    const box = $("thumbs");
    box.innerHTML = "";
    S.pics.forEach((p, i) => {
      const f = document.createElement("figure");
      const im = document.createElement("img"); im.src = p.url; im.alt = p.name;
      const del = document.createElement("button"); del.type = "button"; del.textContent = "×"; del.title = "הסרה";
      del.onclick = () => { URL.revokeObjectURL(p.url); S.pics.splice(i, 1); renderThumbs(); resample(); S.t = 0; };
      const cap = document.createElement("figcaption"); cap.textContent = i + 1;
      f.append(im, del, cap); box.append(f);
    });
    $("thumbs-hint").textContent = S.pics.length
      ? (S.pics.length === 1 ? "תמונה אחת: היא תתפרק ותתאסף חזרה לעצמה." : `${S.pics.length} תמונות, לפי הסדר.`)
      : "בינתיים רצות שתי תמונות לדוגמה. תמונה עם רקע נקי ונושא ברור עובדת הכי טוב.";
  }

  $("files").addEventListener("change", async (e) => {
    const files = Array.from(e.target.files || []).slice(0, MAX_PICS - S.pics.length);
    if ((e.target.files || []).length > files.length) $("status").textContent = "אפשר עד 4 תמונות.";
    for (const file of files) {
      const url = URL.createObjectURL(file);
      const img = new Image();
      try {
        img.src = url; await img.decode();
        S.pics.push({ name: file.name, img, url });
      } catch { URL.revokeObjectURL(url); $("status").textContent = `לא הצלחתי לפתוח את ${file.name}.`; }
    }
    e.target.value = "";
    renderThumbs(); resample(); S.t = 0;
  });

  // צבעי האור
  const sw = $("swatches");
  const imgBtn = document.createElement("button");
  imgBtn.type = "button"; imgBtn.title = "הצבעים של התמונה"; imgBtn.textContent = "תמונה";
  imgBtn.style.cssText = "width:auto;border-radius:999px;padding:0 9px;background:conic-gradient(#B0173A,#ffb347,#5ad6b0,#a78bfa,#B0173A);color:#fff;text-shadow:0 0 2px #000";
  sw.append(imgBtn);
  LIGHTS.forEach(([hex, name]) => {
    const b = document.createElement("button");
    b.type = "button"; b.title = name; b.style.background = hex; b.dataset.hex = hex;
    sw.append(b);
  });
  const free = document.createElement("input");
  free.type = "color"; free.value = "#B0173A"; free.setAttribute("aria-label", "צבע חופשי");
  sw.append(free);
  function setLight(hex, useImage) {
    S.light = hex; S.useImage = useImage;
    sw.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", useImage ? String(b === imgBtn) : String(b.dataset.hex === hex)));
  }
  sw.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b === imgBtn) setLight(S.light, true); else setLight(b.dataset.hex, false);
  });
  free.addEventListener("input", () => setLight(free.value, false));
  setLight("#F9F4F1", false);

  $("toggles").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    S.toggles[b.dataset.k] = !S.toggles[b.dataset.k];
    b.setAttribute("aria-pressed", String(S.toggles[b.dataset.k]));
  });

  document.querySelectorAll("input[name=format],input[name=paper],input[name=travel]").forEach((el) =>
    el.addEventListener("change", () => { resample(); }));
  $("grains").addEventListener("change", resample);
  $("dir").addEventListener("change", () => { if (radio("travel") === "melt") resample(); });
  ["hold", "trans"].forEach((id) => $(id).addEventListener("input", updateLength));

  $("play").onclick = () => { S.playing = !S.playing; $("play").textContent = S.playing ? "עצירה" : "המשך"; };
  $("next").onclick = () => {
    const cyc = cycle();
    S.t = Math.floor(S.t / cyc) * cyc + val("hold");
    S.playing = true; $("play").textContent = "עצירה";
  };
  $("record").onclick = startRecording;

  // ---------- גרירה בעכבר / באצבע: מסובבים את הענן ורואים אותו מכל כיוון ----------
  let drag = null;
  cv.style.touchAction = "none"; cv.style.cursor = "grab";
  cv.addEventListener("pointerdown", (e) => {
    drag = { x: e.clientX, y: e.clientY, yaw: S.view.yaw, pitch: S.view.pitch };
    cv.setPointerCapture(e.pointerId); cv.style.cursor = "grabbing";
  });
  cv.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const k = 3.2 / cv.getBoundingClientRect().width;      // גרירה לרוחב כל המסך = כמעט סיבוב שלם
    S.view.yaw = drag.yaw + (e.clientX - drag.x) * k;
    S.view.pitch = Math.max(-1.3, Math.min(1.3, drag.pitch - (e.clientY - drag.y) * k));
  });
  const end = () => { drag = null; cv.style.cursor = "grab"; };
  cv.addEventListener("pointerup", end); cv.addEventListener("pointercancel", end);
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    S.view.zoom = Math.max(0.4, Math.min(3, S.view.zoom * Math.exp(-e.deltaY * 0.0012)));
  }, { passive: false });
  const resetView = () => { S.view.yaw = 0; S.view.pitch = 0; S.view.zoom = 1; };
  cv.addEventListener("dblclick", resetView);
  $("reset-view").onclick = resetView;

  const fontReady = document.fonts ? document.fonts.load("800 100px Heebo") : Promise.resolve();
  fontReady.catch(() => {}).finally(() => { resample(); requestAnimationFrame(loop); });
})();
