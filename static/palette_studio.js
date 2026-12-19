/* חדר פלטות צבעים: בנייה, בחינה על עיצובים, בדיקות וספרייה.
   ארבעת הדפים חולקים פלטה אחת ששמורה בדפדפן (localStorage), כך שעוברים בין הדפים בלי לאבד אותה. */
(() => {
  "use strict";
  const root = document.getElementById("ps");
  const MODE = root.dataset.mode;
  const CSRF = root.dataset.csrf;
  const MAX = +root.dataset.max || 16;
  const KEY = "dc_palette_v1";
  const DEFAULT = ["#F9F4F1", "#EADAD1", "#A1716E", "#B0173A", "#321E2A"];
  const $ = (id) => document.getElementById(id);

  // ---------------------------------------------------------------
  // חשבון צבע: sRGB, OKLab/OKLCH (מרחב שבו מרחק = מה שהעין מרגישה)
  // ---------------------------------------------------------------
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const toLin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  const toSrgb = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
  function hexToRgb(h) {
    h = h.replace("#", "");
    if (h.length === 3) h = h.split("").map((c) => c + c).join("");
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  }
  const rgbToHex = (rgb) => "#" + rgb.map((v) => clamp(Math.round(v), 0, 255).toString(16).padStart(2, "0")).join("").toUpperCase();
  const linOf = (hex) => hexToRgb(hex).map((v) => toLin(v / 255));
  const hexOfLin = (lin) => rgbToHex(lin.map((v) => toSrgb(clamp(v, 0, 1)) * 255));
  function linToOklab([r, g, b]) {
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
  }
  function oklabToLin([L, a, b]) {
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
  }
  const lab = (hex) => linToOklab(linOf(hex));
  function lch(hex) {
    const [L, a, b] = lab(hex);
    return [L, Math.hypot(a, b), ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360];
  }
  // OKLCH לצבע אמיתי: אם הצבע חזק מדי למסך, מורידים כרומה עד שהוא נכנס
  function fromLch(L, C, H) {
    L = clamp(L, 0, 1);
    const h = (H * Math.PI) / 180;
    const inGamut = (c) => oklabToLin([L, c * Math.cos(h), c * Math.sin(h)]).every((v) => v >= -0.0005 && v <= 1.0005);
    let lo = 0, hi = Math.max(0, C);
    if (!inGamut(hi)) {
      for (let i = 0; i < 18; i++) { const mid = (lo + hi) / 2; if (inGamut(mid)) lo = mid; else hi = mid; }
      hi = lo;
    }
    return hexOfLin(oklabToLin([L, hi * Math.cos(h), hi * Math.sin(h)]));
  }
  const dist = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
  const deltaE = (a, b) => dist(lab(a), lab(b)) * 100;    // ~2 בקושי רואים, ~5 קרוב
  const lightness = (hex) => lab(hex)[0] * 100;
  function luminance(hex) { const [r, g, b] = linOf(hex); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }
  function contrast(a, b) {
    const x = luminance(a), y = luminance(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }
  const inkOn = (hex) => (contrast(hex, "#FFFFFF") >= contrast(hex, "#1A1416") ? "#FFFFFF" : "#1A1416");
  function shade(hex, dL) { const [L, C, H] = lch(hex); return fromLch(L + dL, C, H); }

  // עיוורון צבעים: מטריצות Machado 2009 (חומרה מלאה), על RGB לינארי
  const CVD = {
    protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
    deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
    tritan: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.3039]],
  };
  function simulate(hex, kind) {
    const lin = linOf(hex);
    if (kind === "gray") { const y = luminance(hex); return hexOfLin([y, y, y]); }
    const m = CVD[kind];
    return hexOfLin(m.map((row) => row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2]));
  }

  function parseCodes(text) {
    const out = [];
    const re = /(?<![0-9a-fA-F#])#?([0-9a-fA-F]{6})(?![0-9a-fA-F])|#([0-9a-fA-F]{3})(?![0-9a-fA-F])/g;
    let m;
    while ((m = re.exec(text || ""))) {
      const h = rgbToHex(hexToRgb(m[1] || m[2]));
      if (!out.includes(h)) out.push(h);
      if (out.length >= MAX) break;
    }
    return out;
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ---------------------------------------------------------------
  // הפלטה המשותפת
  // ---------------------------------------------------------------
  let state = load();
  const history = [];
  function load() {
    const q = parseCodes(new URLSearchParams(location.search).get("codes") || "");
    if (q.length) return { colors: q.map((hex) => ({ hex, locked: false })), id: "", name: "" };
    try {
      const s = JSON.parse(localStorage.getItem(KEY));
      if (s && Array.isArray(s.colors) && s.colors.length) {
        s.colors = s.colors.filter((c) => /^#[0-9A-F]{6}$/i.test(c.hex)).slice(0, MAX);
        if (s.colors.length) return s;
      }
    } catch (e) { /* פלטה פגומה: מתחילים מחדש */ }
    return { colors: DEFAULT.map((hex) => ({ hex, locked: false })), id: "", name: "" };
  }
  const hexes = () => state.colors.map((c) => c.hex);
  function commit(next, keepHistory = true) {
    if (keepHistory) {
      history.push(JSON.stringify(state));
      if (history.length > 60) history.shift();
    }
    state = next;
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* מצב פרטי */ }
    render();
  }
  const clone = () => JSON.parse(JSON.stringify(state));
  function setColors(list, meta) {
    const s = clone();
    s.colors = list.slice(0, MAX).map((c) => (typeof c === "string" ? { hex: c, locked: false } : c));
    if (meta) Object.assign(s, meta);
    commit(s);
  }

  const ICON = {
    lock: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
    open: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/></svg>',
    del: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg>',
    right: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m9 6 6 6-6 6"/></svg>',
    left: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m15 6-6 6 6 6"/></svg>',
  };

  function renderStrip() {
    const strip = $("strip");
    strip.textContent = "";
    state.colors.forEach((c, i) => {
      const ink = inkOn(c.hex);
      const sw = document.createElement("div");
      sw.className = "sw" + (c.locked ? " locked" : "");
      sw.style.background = c.hex;
      sw.style.color = ink;
      sw.innerHTML = `<input type="color" value="${c.hex.toLowerCase()}" aria-label="שינוי צבע ${i + 1}">
        <span class="hex">${c.hex}</span>
        <span class="tools">
          <button type="button" data-a="right" title="הזזה ימינה" aria-label="הזזה ימינה">${ICON.right}</button>
          <button type="button" data-a="lock" class="${c.locked ? "on" : ""}" title="${c.locked ? "פתיחת הנעילה" : "נעילה (לא ישתנה בערבוב)"}" aria-pressed="${c.locked}">${c.locked ? ICON.lock : ICON.open}</button>
          <button type="button" data-a="del" title="מחיקה" aria-label="מחיקה">${ICON.del}</button>
          <button type="button" data-a="left" title="הזזה שמאלה" aria-label="הזזה שמאלה">${ICON.left}</button>
        </span>`;
      const pick = sw.querySelector("input");
      let before = null;
      pick.addEventListener("focus", () => { before = JSON.stringify(state); });
      pick.addEventListener("input", () => {
        // בזמן הגרירה בבוחר: מעדכנים בלי לשמור כל צעד בהיסטוריה
        state.colors[i].hex = pick.value.toUpperCase();
        sw.style.background = pick.value;
        sw.style.color = inkOn(pick.value);
        sw.querySelector(".hex").textContent = pick.value.toUpperCase();
        renderMode();
      });
      pick.addEventListener("change", () => {
        if (before) { history.push(before); before = null; }
        commit(clone(), false);
      });
      sw.querySelectorAll("button").forEach((b) => b.addEventListener("click", (e) => {
        e.stopPropagation();
        const s = clone(), a = b.dataset.a;
        if (a === "lock") s.colors[i].locked = !s.colors[i].locked;
        if (a === "del") { if (s.colors.length <= 1) return; s.colors.splice(i, 1); }
        // הפלטה מימין לשמאל: "ימינה" = מקום קודם ברשימה
        const j = a === "right" ? i - 1 : a === "left" ? i + 1 : -1;
        if (j >= 0 && j < s.colors.length) [s.colors[i], s.colors[j]] = [s.colors[j], s.colors[i]];
        commit(s);
      }));
      strip.appendChild(sw);
    });
    if (state.colors.length < MAX) {
      const add = document.createElement("button");
      add.type = "button"; add.className = "sw-add"; add.textContent = "+";
      add.title = "הוספת צבע"; add.setAttribute("aria-label", "הוספת צבע");
      add.addEventListener("click", () => {
        const s = clone();
        const last = s.colors[s.colors.length - 1].hex;
        const [L, C, H] = lch(last);
        s.colors.push({ hex: fromLch(L > 0.6 ? L - 0.25 : L + 0.25, C, H + 30), locked: false });
        commit(s);
      });
      strip.appendChild(add);
    }
    $("undo").disabled = !history.length;
    $("pal-name").textContent = state.name ? `· ${state.name}` : "";
    $("save-new").hidden = !state.id;
    $("save").textContent = state.id ? "עדכון בספרייה" : "שמירה בספרייה";
    if (state.name && document.activeElement !== $("save-name")) $("save-name").value = state.name;
    $("to-match").href = "/tool/palette?codes=" + hexes().map((h) => h.slice(1)).join("-");
  }

  function render() { renderStrip(); renderMode(); }
  let renderMode = () => {};

  $("undo").addEventListener("click", () => {
    if (!history.length) return;
    state = JSON.parse(history.pop());
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* */ }
    render();
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) {
      e.preventDefault(); $("undo").click();
    }
  });
  $("copy").addEventListener("click", async () => {
    const text = hexes().join(" ");
    try { await navigator.clipboard.writeText(text); flash($("copy"), "הועתק"); }
    catch (e) { $("codes").value = text; $("codes").select(); }
  });
  function flash(btn, txt) { const t = btn.textContent; btn.textContent = txt; setTimeout(() => { btn.textContent = t; }, 1200); }
  $("codes-go").addEventListener("click", () => {
    const list = parseCodes($("codes").value);
    if (!list.length) { $("codes").focus(); return; }
    setColors(list, { id: "", name: "" });
    $("codes").value = "";
  });
  $("codes").addEventListener("keydown", (e) => { if (e.key === "Enter") $("codes-go").click(); });

  // שמירה בספרייה
  async function api(path, body) {
    const opt = body ? { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF": CSRF }, body: JSON.stringify(body) } : {};
    const r = await fetch(path, Object.assign({ credentials: "same-origin" }, opt));
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "משהו השתבש. נסי שוב.");
    return data;
  }
  async function save(asNew) {
    const name = $("save-name").value.trim();
    const msg = $("save-msg");
    msg.textContent = "שומרת…";
    try {
      const data = await api("/api/palettes", { id: asNew ? "" : state.id, name, colors: hexes() });
      const s = clone(); s.id = data.palette.id; s.name = data.palette.name;
      commit(s, false);
      msg.textContent = `נשמר בספרייה ✓ (${data.palettes.length} פלטות)`;
      if (MODE === "library") showLib(data.palettes);
    } catch (e) { msg.textContent = e.message; }
  }
  $("save").addEventListener("click", () => save(false));
  $("save-new").addEventListener("click", () => save(true));

  // ---------------------------------------------------------------
  // 1. בניית פלטה
  // ---------------------------------------------------------------
  const HARMONY = {
    analog: [0, 30, -30, 55, -55],
    mono: [0],
    comp: [0, 180],
    split: [0, 150, -150],
    triad: [0, 120, -120],
    square: [0, 90, 180, 270],
    muted: [0, 40, -40, 180],
  };
  // לכל מקום בפלטה: כמה להבהיר או להכהות, כדי שתמיד יהיה טווח בהירויות
  const STEPS = [0, 0.22, -0.2, 0.36, -0.32, 0.1, -0.1, 0.3, -0.26, 0.16];
  function generate(base, kind, n, jitter) {
    const [L0, C0, H0] = lch(base);
    const offs = HARMONY[kind];
    const out = [];
    for (let i = 0; i < n; i++) {
      let L, C, H;
      if (kind === "mono") {
        // גוון אחד: מכהה לבהיר באופן שווה, הבסיס במקום שלו
        const t = n === 1 ? 0.5 : i / (n - 1);
        L = 0.22 + t * 0.74; H = H0 + (jitter ? (Math.random() - 0.5) * 10 : 0);
        C = C0 * (1 - Math.abs(t - 0.5) * 0.9);
      } else {
        H = H0 + offs[i % offs.length];
        L = L0 + STEPS[i % STEPS.length] * (i < offs.length && kind !== "analog" ? 0.4 : 1);
        if (L > 0.97 || L < 0.16) L = L0 - STEPS[i % STEPS.length];
        C = C0 * (kind === "muted" ? 0.38 : 1) * (1 - Math.abs(L - L0) * 0.8);
        if (jitter) { H += (Math.random() - 0.5) * 24; L += (Math.random() - 0.5) * 0.08; C *= 0.8 + Math.random() * 0.4; }
      }
      out.push(i === 0 && !jitter ? base.toUpperCase() : fromLch(clamp(L, 0.12, 0.98), Math.max(0, C), H));
    }
    if (kind === "mono") {
      // הבסיס עצמו נכנס במקום הקרוב לבהירות שלו
      let best = 0;
      out.forEach((h, i) => { if (Math.abs(lightness(h) - L0 * 100) < Math.abs(lightness(out[best]) - L0 * 100)) best = i; });
      if (!jitter) out[best] = base.toUpperCase();
    }
    return out;
  }
  function applyGenerated(list) {
    const s = clone();
    const n = list.length;
    const old = s.colors;
    s.colors = list.map((hex, i) => (old[i] && old[i].locked ? old[i] : { hex, locked: false }));
    // צבעים נעולים שמעבר לאורך החדש לא נזרקים
    old.slice(n).forEach((c) => { if (c.locked) s.colors.push(c); });
    s.id = ""; s.name = "";
    commit(s);
  }
  function harmonyKind() {
    const v = document.querySelector('input[name="harmony"]:checked').value;
    if (v !== "random") return v;
    const keys = Object.keys(HARMONY);
    return keys[Math.floor(Math.random() * keys.length)];
  }
  function setupBuild() {
    const base = $("base"), count = $("count");
    // צבע הבסיס ההתחלתי: הצבע הכי "צבעוני" בפלטה (לא הלבן או האפור)
    base.value = hexes().reduce((b, h) => (lch(h)[1] > lch(b)[1] ? h : b)).toLowerCase();
    count.value = clamp(state.colors.length, 2, 10);
    count.nextElementSibling.value = count.value;
    count.addEventListener("input", () => { count.nextElementSibling.value = count.value; });
    $("gen").addEventListener("click", () => applyGenerated(generate(base.value, harmonyKind(), +count.value, false)));
    const shuffle = () => {
      // אם הצבע הראשון נעול, הערבוב נשאר סביבו; אחרת גוון חדש לגמרי
      let b = state.colors[0].locked ? state.colors[0].hex : fromLch(0.45 + Math.random() * 0.35, 0.06 + Math.random() * 0.14, Math.random() * 360);
      if (!state.colors[0].locked) base.value = b.toLowerCase();
      applyGenerated(generate(b, harmonyKind(), +count.value, true).map((h, i) => (i === 0 && state.colors[0].locked ? state.colors[0].hex : h)));
    };
    $("shuffle").addEventListener("click", shuffle);
    document.addEventListener("keydown", (e) => {
      if (e.code === "Space" && !/INPUT|TEXTAREA|SELECT|BUTTON/.test(document.activeElement.tagName)) { e.preventDefault(); shuffle(); }
    });
    $("from-img").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      const img = await loadImage(URL.createObjectURL(f));
      setColors(extractColors(img, +count.value), { id: "", name: "" });
      e.target.value = "";
    });
    renderMode = drawWheel;
  }
  function drawWheel() {
    const svg = $("wheel");
    let s = "";
    for (let a = 0; a < 360; a += 6) {
      const r1 = (a * Math.PI) / 180, r2 = ((a + 6.5) * Math.PI) / 180;
      s += `<path d="M0 0L${100 * Math.cos(r1)} ${-100 * Math.sin(r1)}A100 100 0 0 0 ${100 * Math.cos(r2)} ${-100 * Math.sin(r2)}Z" fill="${fromLch(0.72, 0.13, a)}"/>`;
    }
    s += '<circle r="100" fill="url(#fade)"/><defs><radialGradient id="fade"><stop offset="0" stop-color="#B9B0B3"/><stop offset="1" stop-color="#B9B0B3" stop-opacity="0"/></radialGradient></defs>';
    const pts = state.colors.map((c) => { const [, C, H] = lch(c.hex); const r = Math.min(96, (C / 0.3) * 100); return [r * Math.cos((H * Math.PI) / 180), -r * Math.sin((H * Math.PI) / 180), c]; });
    s += `<polygon points="${pts.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ")}" fill="none" stroke="#321E2A" stroke-opacity=".35" stroke-dasharray="3 3"/>`;
    pts.forEach(([x, y, c]) => { s += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${c.locked ? 9 : 7.5}" fill="${c.hex}" stroke="#fff" stroke-width="2.5"/>`; });
    svg.innerHTML = s;
  }
  function loadImage(src) {
    return new Promise((ok, bad) => { const im = new Image(); im.onload = () => ok(im); im.onerror = bad; im.src = src; });
  }
  // k-means קטן ב-OKLab על תמונה מוקטנת: הצבעים הבולטים, מהנפוץ לנדיר
  function extractColors(img, k) {
    const W = 120, H = Math.max(1, Math.round((img.height / img.width) * W));
    const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d"); ctx.drawImage(img, 0, 0, W, H);
    const d = ctx.getImageData(0, 0, W, H).data, px = [];
    for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 128) px.push(linToOklab([toLin(d[i] / 255), toLin(d[i + 1] / 255), toLin(d[i + 2] / 255)]));
    if (!px.length) return hexes();
    let cent = [px[Math.floor(px.length / 2)]];
    while (cent.length < k) {          // k-means++: כל מרכז חדש רחוק מהקודמים
      let far = px[0], fd = -1;
      for (let i = 0; i < px.length; i += 7) { const dd = Math.min(...cent.map((c) => dist(c, px[i]))); if (dd > fd) { fd = dd; far = px[i]; } }
      cent.push(far);
    }
    let counts = [];
    for (let it = 0; it < 12; it++) {
      const sum = cent.map(() => [0, 0, 0]); counts = cent.map(() => 0);
      px.forEach((p) => { let b = 0, bd = 1e9; cent.forEach((c, j) => { const dd = dist(c, p); if (dd < bd) { bd = dd; b = j; } }); sum[b][0] += p[0]; sum[b][1] += p[1]; sum[b][2] += p[2]; counts[b]++; });
      cent = cent.map((c, j) => (counts[j] ? sum[j].map((v) => v / counts[j]) : c));
    }
    return cent.map((c, j) => [hexOfLin(oklabToLin(c)), counts[j]]).sort((a, b) => b[1] - a[1]).map((x) => x[0])
      .filter((h, i, arr) => arr.findIndex((o) => deltaE(o, h) < 3) === i);
  }

  // ---------------------------------------------------------------
  // 2. בחינה על עיצובים
  // ---------------------------------------------------------------
  let roles = null;      // סדר התפקידים (null = הסדר של הפלטה)
  function roleColors() {
    const h = hexes();
    if (!roles || roles.length !== h.length) return h;
    return roles.map((i) => h[i]);
  }
  const at = (c, i) => c[i % c.length];
  const MOCKS = [
    ["פוסטר", (c) => {
      const t = inkOrBest(c, at(c, 0));
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr"><rect width="300" height="400" fill="${at(c, 0)}"/>
        <circle cx="190" cy="150" r="105" fill="${at(c, 1)}"/><path d="M40 330a110 110 0 0 1 220 0Z" fill="${at(c, 2)}"/>
        <rect x="40" y="60" width="18" height="180" fill="${at(c, 3)}"/><rect x="66" y="60" width="10" height="180" fill="${at(c, 4)}"/>
        <circle cx="230" cy="250" r="34" fill="${at(c, 3)}"/>
        <text x="260" y="372" text-anchor="end" font-family="Heebo,Arial,sans-serif" font-weight="800" font-size="34" fill="${t}">סטודיו</text>
        <text x="40" y="372" font-family="Heebo,Arial,sans-serif" font-size="13" fill="${t}">2027</text></svg>`;
    }],
    ["דוגמת בד", (c) => {
      let s = "";
      const n = 6, sz = 50;
      for (let y = 0; y < n + 2; y++) for (let x = 0; x < n; x++) {
        const k = (x + y) % 4, X = x * sz, Y = y * sz;
        s += `<rect x="${X}" y="${Y}" width="${sz}" height="${sz}" fill="${at(c, (x + 2 * y) % 2)}"/>`;
        const col = at(c, 2 + ((x + y) % Math.max(1, c.length - 2)));
        const cx = k === 0 || k === 3 ? X : X + sz, cy = k < 2 ? Y : Y + sz;
        s += `<circle cx="${cx}" cy="${cy}" r="${sz * 0.62}" fill="${col}" clip-path="url(#t${x}_${y})"/>`;
        s += `<clipPath id="t${x}_${y}"><rect x="${X}" y="${Y}" width="${sz}" height="${sz}"/></clipPath>`;
        s += `<circle cx="${X + sz / 2}" cy="${Y + sz / 2}" r="4" fill="${at(c, 1 + (x % 2))}"/>`;
      }
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr">${s}</svg>`;
    }],
    ["סריגת ז'קארד", (c) => {
      // תרשים סריגה: פסים של מוטיבים, כל פס בצבע אחר על רקע הצבע הראשון
      const cols = 24, rows = 32, w = 300 / cols, h = 400 / rows;
      const star = ["...X...", "..XXX..", ".X.X.X.", "XXX.XXX", ".X.X.X.", "..XXX..", "...X..."];
      let s = `<rect width="300" height="400" fill="${at(c, 0)}"/>`;
      for (let r = 0; r < rows; r++) for (let q = 0; q < cols; q++) {
        const band = Math.floor(r / 8), rr = r % 8;
        let on = false;
        if (band % 2 === 0) on = rr === 7 ? false : star[rr] && star[rr][q % 8] === "X";
        else on = rr === 0 || rr === 7 ? q % 2 === 0 : Math.abs(((q + rr) % 6) - 3) === rr % 3;
        const col = on ? at(c, 1 + (band % Math.max(1, c.length - 1))) : at(c, 0);
        s += `<path d="M${q * w} ${r * h}l${w / 2} ${h * 0.75} ${w / 2} -${h * 0.75}v${h * 0.25}l-${w / 2} ${h * 0.75}-${w / 2} -${h * 0.75}Z" fill="${col}"/>`;
      }
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr">${s}</svg>`;
    }],
    ["טלאי רקמה", (c) => {
      let petals = "";
      for (let i = 0; i < 8; i++) petals += `<ellipse cx="150" cy="140" rx="22" ry="48" fill="${at(c, 2)}" transform="rotate(${i * 45} 150 200)"/>`;
      let satin = "";
      for (let a = 0; a < 360; a += 4) { const r = (a * Math.PI) / 180; satin += `<path d="M${150 + 112 * Math.cos(r)} ${200 + 112 * Math.sin(r)}L${150 + 128 * Math.cos(r + 0.05)} ${200 + 128 * Math.sin(r + 0.05)}" stroke="${shade(at(c, 1), -0.08)}" stroke-width="1.2"/>`; }
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr"><rect width="300" height="400" fill="#EFE9E4"/>
        <circle cx="150" cy="200" r="128" fill="${at(c, 1)}"/>${satin}<circle cx="150" cy="200" r="110" fill="${at(c, 0)}"/>
        <path d="M150 260c-30 20-60 20-80 5 25-5 50-15 80-5Z M150 260c30 20 60 20 80 5-25-5-50-15-80-5Z" fill="${at(c, 4)}"/>
        <path d="M150 230v80" stroke="${at(c, 4)}" stroke-width="5"/>${petals}
        <circle cx="150" cy="200" r="24" fill="${at(c, 3)}"/><circle cx="150" cy="200" r="24" fill="none" stroke="${shade(at(c, 3), -0.12)}" stroke-width="2" stroke-dasharray="2 3"/></svg>`;
    }],
    ["הדפסה בשכבות", (c) => {
      // תבליט טופוגרפי: שכבה מעל שכבה, כל שכבה בצבע אחר, עם דופן כהה יותר
      const n = Math.max(3, Math.min(c.length, 7));
      let s = `<rect width="300" height="400" fill="#F4F0ED"/>`;
      for (let i = 0; i < n; i++) {
        const R = 120 - i * (95 / n), cy = 250 - i * 16, pts = [];
        for (let a = 0; a <= 360; a += 10) {
          const r = (a * Math.PI) / 180, w = 1 + 0.12 * Math.sin(3 * r + i) + 0.07 * Math.cos(5 * r - i * 2);
          pts.push([150 + R * w * Math.cos(r), cy + R * w * 0.5 * Math.sin(r)]);
        }
        const d = "M" + pts.map((p) => p[0].toFixed(1) + " " + p[1].toFixed(1)).join("L") + "Z";
        s += `<path d="${d}" transform="translate(0 12)" fill="${shade(at(c, i), -0.14)}"/><path d="${d}" fill="${at(c, i)}" stroke="${shade(at(c, i), -0.2)}" stroke-width=".6"/>`;
      }
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr">${s}</svg>`;
    }],
    ["כרטיס באתר", (c) => {
      const bg = at(c, 0), head = at(c, 1), btn = at(c, 3), txt = inkOrBest(c, bg);
      return `<svg viewBox="0 0 300 400" xmlns="http://www.w3.org/2000/svg" style="direction:ltr"><rect width="300" height="400" fill="${shade(bg, -0.04)}"/>
        <rect x="24" y="30" width="252" height="340" rx="16" fill="${bg}"/><rect x="24" y="30" width="252" height="150" rx="16" fill="${head}"/>
        <rect x="24" y="150" width="252" height="30" fill="${head}"/><circle cx="214" cy="105" r="40" fill="${at(c, 2)}"/><circle cx="110" cy="120" r="26" fill="${at(c, 4)}"/>
        <text x="256" y="220" text-anchor="end" font-family="Heebo,Arial,sans-serif" font-weight="800" font-size="22" fill="${txt}">כותרת הכרטיס</text>
        <rect x="96" y="236" width="160" height="8" rx="4" fill="${txt}" opacity=".45"/><rect x="126" y="252" width="130" height="8" rx="4" fill="${txt}" opacity=".45"/>
        <rect x="116" y="300" width="140" height="44" rx="22" fill="${btn}"/>
        <text x="186" y="328" text-anchor="middle" font-family="Heebo,Arial,sans-serif" font-weight="700" font-size="16" fill="${inkOn(btn)}">להזמנה</text>
        <rect x="44" y="300" width="60" height="44" rx="22" fill="none" stroke="${at(c, 2)}" stroke-width="2"/></svg>`;
    }],
  ];
  // צבע טקסט: מהפלטה, זה עם הניגוד הכי גבוה מול הרקע
  function inkOrBest(c, bg) { return c.reduce((b, h) => (contrast(h, bg) > contrast(b, bg) ? h : b), c[0]); }
  function setupPreview() {
    $("roles").addEventListener("click", () => {
      const n = state.colors.length;
      roles = [...Array(n).keys()];
      for (let i = n - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [roles[i], roles[j]] = [roles[j], roles[i]]; }
      drawMocks();
    });
    $("roles-reset").addEventListener("click", () => { roles = null; drawMocks(); });
    setupRecolor();
    renderMode = () => { drawMocks(); recolorRefresh(); };
  }
  function drawMocks() {
    const box = $("mocks"), c = roleColors();
    box.textContent = "";
    MOCKS.forEach(([name, fn]) => {
      const fig = document.createElement("figure");
      fig.className = "ps-mock";
      fig.innerHTML = fn(c) + `<figcaption><span>${name}</span><button type="button" class="btn">PNG</button></figcaption>`;
      fig.querySelector("button").addEventListener("click", () => svgToPng(fig.querySelector("svg"), `palette-${name}.png`));
      box.appendChild(fig);
    });
  }
  async function svgToPng(svg, filename) {
    const xml = new XMLSerializer().serializeToString(svg);
    const img = await loadImage("data:image/svg+xml;charset=utf-8," + encodeURIComponent(xml));
    const cv = document.createElement("canvas"); cv.width = 1200; cv.height = 1600;
    cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
    cv.toBlob((b) => download(b, filename), "image/png");
  }
  function download(blob, filename) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  }

  // צביעה מחדש
  let rc = null;   // {kind:'svg'|'img', text|img, name, map:{src:dest}}
  const COLOR_RE = /#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+(?:\s*,\s*[\d.]+)?\s*\)|\b(?:black|white)\b/g;
  const NAMED = { black: "#000000", white: "#FFFFFF" };
  function normColor(s) {
    s = s.trim().toLowerCase();
    if (NAMED[s]) return NAMED[s];
    if (s[0] === "#") return rgbToHex(hexToRgb(s));
    const n = s.match(/\d+/g).slice(0, 3).map(Number);
    return rgbToHex(n);
  }
  function nearest(hex, pal) { return pal.reduce((b, p) => (deltaE(hex, p) < deltaE(hex, b) ? p : b), pal[0]); }
  function byLight(srcs, pal) {
    // הכי כהה במקור → הכי כהה בפלטה, וכן הלאה לפי הדירוג
    const sp = [...pal].sort((a, b) => lightness(a) - lightness(b));
    const ss = [...srcs].sort((a, b) => lightness(a) - lightness(b));
    const out = {};
    ss.forEach((h, i) => { out[h] = sp[ss.length === 1 ? sp.length - 1 : Math.round((i / (ss.length - 1)) * (sp.length - 1))]; });
    return out;
  }
  const method = () => document.querySelector('input[name="rc"]:checked').value;
  function setupRecolor() {
    $("rc-file").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 15e6) { alertBox("הקובץ גדול מ-15MB."); return; }
      const isSvg = /svg/.test(f.type) || /\.svg$/i.test(f.name);
      const base = f.name.replace(/\.[^.]+$/, "");
      if (isSvg) {
        const text = await f.text();
        rc = { kind: "svg", text, name: base, map: null };
        $("rc-before").src = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
      } else {
        const url = URL.createObjectURL(f);
        rc = { kind: "img", img: await loadImage(url), name: base };
        $("rc-before").src = url;
      }
      recolorRefresh(true);
    });
    document.querySelectorAll('input[name="rc"]').forEach((r) => r.addEventListener("change", () => recolorRefresh(true)));
  }
  function alertBox(t) { const m = $("rc-map"); m.hidden = false; m.innerHTML = `<p class="alert">${esc(t)}</p>`; }
  let rcTimer = 0;
  function recolorRefresh(remap) {
    if (!rc) return;
    clearTimeout(rcTimer);
    rcTimer = setTimeout(() => (rc.kind === "svg" ? recolorSvg(remap) : recolorImg()), 60);
  }
  function recolorSvg(remap) {
    const pal = hexes();
    const srcs = [...new Set((rc.text.match(COLOR_RE) || []).map(normColor))];
    if (!srcs.length) { alertBox("לא מצאתי צבעים בקובץ ה-SVG (אולי הכול שחור כברירת מחדל)."); return; }
    if (remap || !rc.map || srcs.some((s) => !rc.map[s] || !pal.includes(rc.map[s]))) {
      rc.map = method() === "light" ? byLight(srcs, pal) : Object.fromEntries(srcs.map((s) => [s, nearest(s, pal)]));
    }
    const box = $("rc-map");
    box.hidden = false; box.textContent = "";
    srcs.slice(0, 40).forEach((s) => {
      const pair = document.createElement("label");
      pair.className = "pair";
      const sel = document.createElement("select");
      sel.dir = "ltr";
      pal.forEach((p) => { const o = document.createElement("option"); o.value = p; o.textContent = p; o.style.background = p; o.style.color = inkOn(p); if (p === rc.map[s]) o.selected = true; sel.appendChild(o); });
      sel.style.background = rc.map[s]; sel.style.color = inkOn(rc.map[s]);
      sel.addEventListener("change", () => { rc.map[s] = sel.value; recolorSvg(false); });
      pair.innerHTML = `<span class="dot" style="background:${s}"></span><span dir="ltr">${s}</span> ←`;
      pair.appendChild(sel);
      box.appendChild(pair);
    });
    const out = rc.text.replace(COLOR_RE, (m) => rc.map[normColor(m)] || m);
    const blob = new Blob([out], { type: "image/svg+xml" });
    showResult(blob, `${rc.name}-palette.svg`);
  }
  function recolorImg() {
    const pal = hexes(), m = method();
    const im = rc.img, sc = Math.min(1, 1600 / Math.max(im.width, im.height));
    const W = Math.max(1, Math.round(im.width * sc)), H = Math.max(1, Math.round(im.height * sc));
    const cv = document.createElement("canvas"); cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d"); ctx.drawImage(im, 0, 0, W, H);
    const data = ctx.getImageData(0, 0, W, H), d = data.data;
    const palLab = pal.map(lab), palRgb = pal.map(hexToRgb);
    const sorted = pal.map((h, i) => [lightness(h), i]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);
    const cache = new Map();
    for (let i = 0; i < d.length; i += 4) {
      const key = ((d[i] >> 2) << 12) | ((d[i + 1] >> 2) << 6) | (d[i + 2] >> 2);
      let k = cache.get(key);
      if (k === undefined) {
        const p = linToOklab([toLin(d[i] / 255), toLin(d[i + 1] / 255), toLin(d[i + 2] / 255)]);
        if (m === "light") k = sorted[Math.min(sorted.length - 1, Math.floor(p[0] * sorted.length))];
        else { k = 0; let bd = 1e9; palLab.forEach((q, j) => { const dd = dist(p, q); if (dd < bd) { bd = dd; k = j; } }); }
        cache.set(key, k);
      }
      const c = palRgb[k];
      d[i] = c[0]; d[i + 1] = c[1]; d[i + 2] = c[2];
    }
    ctx.putImageData(data, 0, 0);
    $("rc-map").hidden = true;
    cv.toBlob((b) => showResult(b, `${rc.name}-palette.png`), "image/png");
  }
  function showResult(blob, filename) {
    const url = URL.createObjectURL(blob);
    const after = $("rc-after");
    if (after.dataset.url) URL.revokeObjectURL(after.dataset.url);
    after.src = url; after.dataset.url = url;
    $("rc-out").hidden = false; $("rc-dl").hidden = false;
    const a = $("rc-save");
    a.href = url; a.download = filename;
    a.textContent = `הורדת ${filename.endsWith(".svg") ? "SVG" : "PNG"}`;
  }

  // ---------------------------------------------------------------
  // 3. בדיקות
  // ---------------------------------------------------------------
  const VISION = [
    ["normal", "ראייה רגילה", ""],
    ["deutan", "דאוטרנופיה", "קושי בירוק, הנפוץ ביותר"],
    ["protan", "פרוטנופיה", "קושי באדום"],
    ["tritan", "טריטנופיה", "קושי בכחול־צהוב, נדיר"],
    ["gray", "שחור־לבן", "צילום, מכונת צילום, חריטה"],
  ];
  const CLOSE = 7;   // ΔE (OKLab×100) שמתחתיו קשה להבדיל בין שני צבעים קטנים
  function closePairs(list, limit) {
    const out = [];
    for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) if (deltaE(list[i], list[j]) < limit) out.push([i, j]);
    return out;
  }
  const label = (i) => `${i + 1}`;
  function setupCheck() { renderMode = drawCheck; }
  function drawCheck() {
    const h = hexes();
    // טבלת ניגודיות
    let t = `<tr><th></th>${h.map((x, i) => `<th><span class="dot" style="background:${x}"></span><br>${label(i)}</th>`).join("")}</tr>`;
    h.forEach((bg, r) => {
      t += `<tr><th><span class="dot" style="background:${bg}"></span> ${label(r)}</th>`;
      h.forEach((fg, q) => {
        if (q === r) { t += `<td class="same"></td>`; return; }
        const k = contrast(bg, fg);
        const word = k >= 7 ? "קריא מאוד" : k >= 4.5 ? "קריא" : k >= 3 ? "רק כותרת" : "לא קריא";
        t += `<td class="${k < 3 ? "bad" : ""}" style="background:${bg};color:${fg}" title="טקסט ${fg} על ${bg}"><b>אב</b><small>${k.toFixed(1)} · ${word}</small></td>`;
      });
      t += "</tr>";
    });
    $("contrast").innerHTML = t;

    // ראייה שונה
    const box = $("vision"), warnAll = {};
    box.innerHTML = VISION.map(([k, name, sub]) => {
      const sim = h.map((x) => (k === "normal" ? x : simulate(x, k)));
      const pairs = k === "normal" ? closePairs(sim, 3) : closePairs(sim, CLOSE).filter(([i, j]) => deltaE(h[i], h[j]) >= CLOSE);
      warnAll[k] = pairs;
      const warns = pairs.length
        ? `<p class="warns">${k === "normal" ? "כמעט זהים גם בראייה רגילה" : "קשה להבדיל"}: ${pairs.map(([i, j]) => `${label(i)} ו־${label(j)}`).join(" · ")}</p>` : "";
      return `<div class="ps-vrow"><div class="label">${name}${sub ? `<small>${sub}</small>` : ""}</div>
        <div class="strip">${sim.map((x) => `<span style="background:${x}"></span>`).join("")}</div>${warns}</div>`;
    }).join("");

    // סולם בהירות
    const Ls = h.map(lightness);
    let svg = `<defs><linearGradient id="lg"><stop offset="0" stop-color="#000"/><stop offset="1" stop-color="#fff"/></linearGradient></defs>
      <rect x="20" y="58" width="600" height="10" rx="5" fill="url(#lg)"/>
      <text x="20" y="92" font-size="12" fill="#6E5560">0 שחור</text><text x="620" y="92" font-size="12" fill="#6E5560" text-anchor="end">100 לבן</text>`;
    const order = Ls.map((L, i) => [L, i]).sort((a, b) => a[0] - b[0]);
    order.forEach(([L, i], n) => {
      const x = 20 + (L / 100) * 600, up = n % 2 === 0;
      svg += `<line x1="${x}" y1="${up ? 38 : 68}" x2="${x}" y2="${up ? 58 : 88}" stroke="#321E2A" stroke-opacity=".4"/>
        <circle cx="${x}" cy="${up ? 26 : 100}" r="13" fill="${h[i]}" stroke="#fff" stroke-width="2"/>
        <text x="${x}" y="${up ? 30 : 104}" font-size="11" font-weight="700" text-anchor="middle" fill="${inkOn(h[i])}">${label(i)}</text>`;
    });
    $("ladder").innerHTML = svg;
    const flat = [];
    for (let n = 1; n < order.length; n++) if (order[n][0] - order[n - 1][0] < 8) flat.push([order[n - 1][1], order[n][1]]);

    // סיכום
    const goodText = [];
    h.forEach((bg, r) => h.forEach((fg, q) => { if (q !== r && contrast(bg, fg) >= 4.5) goodText.push([r, q]); }));
    const items = [];
    const ok = (s) => items.push(`<li class="ok">✓ ${s}</li>`), warn = (s) => items.push(`<li class="warn">! ${s}</li>`);
    const pairs = (n) => (n === 1 ? "זוג אחד" : `${n} זוגות`);
    if (goodText.length) ok(`${pairs(Math.round(goodText.length / 2))} של צבעים מתאימים לטקסט רגיל (רקע וטקסט). הכי קריא: ${bestPair(h)}.`);
    else warn("אין אף זוג שמתאים לטקסט רגיל. אם הפלטה צריכה טקסט, כדאי להוסיף צבע כהה מאוד או בהיר מאוד.");
    const range = Math.max(...Ls) - Math.min(...Ls);
    if (range < 45) warn(`טווח הבהירות קטן (${Math.round(range)} מתוך 100). הפלטה תיראה שטוחה בשחור־לבן ובחריטה.`);
    else ok(`טווח בהירות טוב (${Math.round(range)} מתוך 100).`);
    if (flat.length) warn(`בשחור־לבן ובחריטה ייראו כמעט אותו דבר: ${flat.map(([i, j]) => `${label(i)} ו־${label(j)}`).join(" · ")}.`);
    if (warnAll.normal.length) warn(`צבעים כמעט זהים: ${warnAll.normal.map(([i, j]) => `${label(i)} ו־${label(j)}`).join(" · ")}. אולי למחוק אחד מהם.`);
    const cvd = new Set([...warnAll.deutan, ...warnAll.protan, ...warnAll.tritan].map((p) => p.join("-")));
    if (cvd.size) warn(`${pairs(cvd.size)} שקשה להבדיל ביניהם לעיוורי צבעים (פירוט למטה). בגרף, במפה או בהוראות סריגה כדאי להוסיף גם צורה או סימן, לא רק צבע.`);
    else ok("גם עיוורי צבעים יבדילו בין כל הצבעים.");
    $("summary").innerHTML = items.join("");
  }
  function bestPair(h) {
    let best = [0, 1], bk = 0;
    h.forEach((a, i) => h.forEach((b, j) => { if (i < j && contrast(a, b) > bk) { bk = contrast(a, b); best = [i, j]; } }));
    return `${label(best[0])} ו־${label(best[1])} (${bk.toFixed(1)})`;
  }

  // ---------------------------------------------------------------
  // 4. ספרייה
  // ---------------------------------------------------------------
  let lastDeleted = null;
  function setupLibrary() {
    api("/api/palettes").then((d) => showLib(d.palettes)).catch((e) => { $("lib-msg").textContent = e.message; });
    renderMode = () => document.querySelectorAll(".ps-item").forEach((el) => el.classList.toggle("current", el.dataset.id === state.id));
  }
  function showLib(list) {
    const box = $("lib");
    box.textContent = "";
    $("lib-empty").hidden = list.length > 0;
    list.forEach((p) => {
      const el = document.createElement("div");
      el.className = "ps-item" + (p.id === state.id ? " current" : "");
      el.dataset.id = p.id;
      el.innerHTML = `<div class="strip">${p.colors.map((c) => `<span style="background:${c}" title="${c}"></span>`).join("")}</div>
        <div class="meta"><b>${esc(p.name)}</b><small>${p.colors.length} צבעים · נשמרה ${esc(p.saved || "")}</small>
        <div class="row"><button type="button" class="btn" data-a="open">פתיחה</button>
        <a class="btn" href="/tool/palette-preview">בחינה</a><a class="btn" href="/tool/palette-check">בדיקה</a>
        <button type="button" class="btn" data-a="del">מחיקה</button></div></div>`;
      el.querySelector('[data-a="open"]').addEventListener("click", () => {
        setColors(p.colors, { id: p.id, name: p.name });
        $("save-name").value = p.name;
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
      // הקישורים "בחינה" ו"בדיקה" פותחים קודם את הפלטה הזאת
      el.querySelectorAll("a").forEach((a) => a.addEventListener("click", () => {
        state = { colors: p.colors.map((hex) => ({ hex, locked: false })), id: p.id, name: p.name };
        try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* */ }
      }));
      el.querySelector('[data-a="del"]').addEventListener("click", async () => {
        try {
          const d = await api("/api/palettes/delete", { id: p.id });
          lastDeleted = p;
          if (state.id === p.id) { const s = clone(); s.id = ""; commit(s, false); }
          showLib(d.palettes);
          const msg = $("lib-msg");
          msg.innerHTML = `"${esc(p.name)}" נמחקה. <button type="button" class="btn" id="restore">שחזור</button>`;
          $("restore").addEventListener("click", async () => {
            const r = await api("/api/palettes", { name: lastDeleted.name, colors: lastDeleted.colors });
            msg.textContent = "שוחזרה ✓";
            showLib(r.palettes);
          });
        } catch (e) { $("lib-msg").textContent = e.message; }
      });
      box.appendChild(el);
    });
  }

  ({ build: setupBuild, preview: setupPreview, check: setupCheck, library: setupLibrary })[MODE]();
  render();
})();
