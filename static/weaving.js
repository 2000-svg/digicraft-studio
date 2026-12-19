/* חדר אריגה: מחשבון חוטים, מתכנן פסים ומשבצות, ומתמונה לדוגמת אריגה.
   הכול רץ בדפדפן. ההגדרות (מסרק, מידות) נשמרות ב-localStorage, כדי שעוברים בין הכלים בלי להקליד שוב. */
(() => {
  "use strict";
  const root = document.getElementById("wv");
  const MODE = root.dataset.mode;
  const KEY = "dc_weave_v1";
  const PAL_KEY = "dc_palette_v1";
  const SITE = ["#F9F4F1", "#EADAD1", "#A1716E", "#B0173A", "#321E2A"];
  const $ = (id) => document.getElementById(id);
  const num = (id, def = 0) => { const v = parseFloat($(id) && $(id).value); return Number.isFinite(v) ? v : def; };
  const fmt = (v, d = 0) => Number(v).toLocaleString("he-IL", { maximumFractionDigits: d, minimumFractionDigits: 0 });
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const LRI = "\u2066", PDI = "\u2069";   // קטע באנגלית בתוך שורה בעברית

  // ---------------------------------------------------------------
  // הגדרות משותפות
  // ---------------------------------------------------------------
  let S = {};
  try { S = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { S = {}; }
  function save(patch) {
    Object.assign(S, patch);
    try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* מצב פרטי */ }
  }
  function restoreInputs(ids) {
    ids.forEach((id) => { if (S[id] !== undefined && $(id)) $(id).value = S[id]; });
  }
  function keepInputs(ids) {
    const p = {};
    ids.forEach((id) => { if ($(id)) p[id] = $(id).value; });
    save(p);
  }

  // המסרק
  function radios(name) { return [...document.querySelectorAll(`input[name="${name}"]`)]; }
  function radioVal(name) { const r = radios(name).find((x) => x.checked); return r ? r.value : ""; }
  function setRadio(name, v) { const r = radios(name).find((x) => x.value === String(v)); if (r) r.checked = true; return !!r; }
  if (S.dpi) {
    if (!setRadio("dpi", S.dpi)) { setRadio("dpi", "custom"); $("dpi-custom").value = S.dpi; }
  }
  restoreInputs(["per-dent", "ppi"]);
  function reed() {
    const r = radioVal("dpi");
    const dpi = r === "custom" ? Math.min(40, Math.max(1, num("dpi-custom", 6))) : parseFloat(r);
    const perDent = parseInt($("per-dent").value, 10) || 1;
    const epi = dpi * perDent;
    const ppiIn = num("ppi", 0);
    return { dpi, perDent, epi, ppi: ppiIn > 0 ? ppiIn : epi, ppiSet: ppiIn > 0 };
  }
  function showReed() {
    $("dpi-custom-wrap").hidden = radioVal("dpi") !== "custom";
    const r = reed();
    save({ dpi: r.dpi, "per-dent": $("per-dent").value, ppi: $("ppi").value });
    $("sett").innerHTML = `מסרק ${fmt(r.dpi, 1)} DPI = <b>${fmt(r.epi, 1)} חוטי שתי לאינץ'</b> (${fmt(r.epi / 2.54, 1)} לס"מ). `
      + `ערב: ${fmt(r.ppi, 1)} מעברים לאינץ' (${fmt(r.ppi / 2.54, 1)} לס"מ). `
      + `מתאים לחוט של בערך ${fmt(r.epi * 2, 0)} ליפופים באינץ' (WPI).`;
    return r;
  }
  root.addEventListener("change", (e) => { if (e.target.name === "dpi") update(); });
  ["dpi-custom", "per-dent", "ppi"].forEach((id) => $(id).addEventListener("input", () => update()));

  // ---------------------------------------------------------------
  // צבע: OKLab, כדי שמרחק בין צבעים יהיה כמו שהעין מרגישה
  // ---------------------------------------------------------------
  const toLin = (c) => (c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));
  const toSrgb = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055);
  function hexToRgb(h) { h = h.replace("#", ""); return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)); }
  const rgbToHex = (r, g, b) => "#" + [r, g, b].map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, "0")).join("").toUpperCase();
  function rgbToLab(r, g, b) {
    r = toLin(r / 255); g = toLin(g / 255); b = toLin(b / 255);
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
  }
  function labToRgb(L, A, B) {
    const l = Math.pow(L + 0.3963377774 * A + 0.2158037573 * B, 3);
    const m = Math.pow(L - 0.1055613458 * A - 0.0638541728 * B, 3);
    const s = Math.pow(L - 0.0894841775 * A - 1.291485548 * B, 3);
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
      -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
      -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s].map((c) => toSrgb(Math.min(1, Math.max(0, c))) * 255);
  }
  const dist2 = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;
  const inkOn = (hex) => (rgbToLab(...hexToRgb(hex))[0] > 0.62 ? "#321E2A" : "#FFFFFF");
  function shade(hex, f) { const [r, g, b] = hexToRgb(hex); return rgbToHex(r * f, g * f, b * f); }

  function activePalette() {
    try {
      const s = JSON.parse(localStorage.getItem(PAL_KEY));
      const list = (s && s.colors || []).map((c) => c.hex).filter((h) => /^#[0-9A-F]{6}$/i.test(h));
      if (list.length) return { colors: list.map((h) => h.toUpperCase()), name: s.name || "" };
    } catch (e) { /* */ }
    return { colors: SITE.slice(), name: "" };
  }
  let saved = [];
  async function loadSaved(select) {
    try {
      const r = await fetch("/api/palettes", { credentials: "same-origin" });
      const data = await r.json();
      saved = (data.palettes || []).filter((p) => (p.colors || []).length);
      saved.forEach((p, i) => {
        const o = document.createElement("option");
        o.value = "saved:" + i;
        o.textContent = "שמורה: " + (p.name || "בלי שם");
        select.appendChild(o);
      });
      if (S[select.id] && [...select.options].some((o) => o.value === S[select.id])) select.value = S[select.id];
    } catch (e) { /* בלי ספרייה: נשארים עם הפלטה הפעילה */ }
  }
  function paletteFrom(src) {
    if (src === "site") return SITE.slice();
    if (src && src.startsWith("saved:")) { const p = saved[+src.slice(6)]; if (p) return p.colors.map((h) => h.toUpperCase()); }
    return activePalette().colors;
  }

  function download(id, blob) {
    const a = $(id);
    if (a.dataset.url) URL.revokeObjectURL(a.dataset.url);
    a.dataset.url = URL.createObjectURL(blob);
    a.href = a.dataset.url;
  }
  const txtBlob = (s) => new Blob(["\ufeff" + s], { type: "text/plain;charset=utf-8" });

  // ---------------------------------------------------------------
  // 1. מחשבון חוטים
  // ---------------------------------------------------------------
  const CALC_IDS = ["width", "length", "pieces", "fringe", "waste", "takeup", "drawin", "shrink", "loom", "skein-m", "skein-g", "wpi"];
  const DPIS = [2.5, 5, 7.5, 8, 10, 12, 12.5, 15];

  function calc(r) {
    const pct = (id, d) => Math.min(0.4, Math.max(0, num(id, d) / 100));
    const W = Math.max(1, num("width", 25)), L = Math.max(1, num("length", 180));
    const pieces = Math.max(1, Math.round(num("pieces", 1))), fringe = Math.max(0, num("fringe", 0));
    const waste = Math.max(0, num("waste", 60));
    const takeup = pct("takeup", 10), drawin = pct("drawin", 10), shrink = pct("shrink", 10);
    const wantReed = W / ((1 - drawin) * (1 - shrink));
    // הכנת שתי ישירה: כל לולאה = 2 חוטים, אז מספר זוגי
    const ends = Math.max(2, 2 * Math.round(wantReed / 2.54 * r.epi / 2));
    const reedW = ends / r.epi * 2.54;
    const pieceLoom = L / ((1 - takeup) * (1 - shrink));
    const warpLen = pieces * (pieceLoom + 2 * fringe) + waste;          // ס"מ לכל חוט
    const warpM = ends * warpLen / 100;
    const woven = pieces * pieceLoom;
    const picks = woven / 2.54 * r.ppi;
    const weftM = picks * reedW / 100 * 1.1;                             // 10% על הגלים של הערב
    const skeinM = Math.max(1, num("skein-m", 100)), skeinG = Math.max(1, num("skein-g", 50));
    const buy = (m) => ({ m: m * 1.1, skeins: Math.ceil(m * 1.1 / skeinM), g: m * 1.1 / skeinM * skeinG });
    return { W, L, pieces, fringe, waste, takeup, drawin, shrink, ends, reedW, pieceLoom, warpLen, warpM, woven,
      picks, weftM, loops: ends / 2, warp: buy(warpM), weft: buy(weftM), all: buy(warpM + weftM),
      loom: num("loom", 40), finishedW: reedW * (1 - drawin) * (1 - shrink) };
  }

  function drawDiagram(c) {
    const svg = $("diagram");
    const total = c.warpLen, x0 = 20, w = 600, y = 70, h = 70;
    const sx = (cm) => cm / total * w;
    const parts = [{ cm: c.waste / 2, label: "קשור לקורה", kind: "waste" }];
    for (let i = 0; i < c.pieces; i++) {
      if (c.fringe) parts.push({ cm: c.fringe, label: "פרנזים", kind: "fringe" });
      parts.push({ cm: c.pieceLoom, label: c.pieces > 1 ? `חתיכה ${i + 1}` : "הבד", kind: "cloth" });
      if (c.fringe) parts.push({ cm: c.fringe, label: "פרנזים", kind: "fringe" });
    }
    parts.push({ cm: c.waste / 2, label: "קשור לקורה", kind: "waste" });
    const fill = { waste: "#EADAD1", fringe: "#F9F4F1", cloth: "#A1716E" };
    let out = "", x = x0 + w;   // מימין לשמאל
    parts.forEach((p, i) => {
      const pw = sx(p.cm);
      x -= pw;
      out += `<rect x="${x.toFixed(1)}" y="${y}" width="${pw.toFixed(1)}" height="${h}" fill="${fill[p.kind]}" stroke="#321E2A" stroke-width=".6"/>`;
      if (p.kind === "fringe") {
        for (let k = x + 3; k < x + pw - 1; k += 4) out += `<line x1="${k.toFixed(1)}" y1="${y + 4}" x2="${k.toFixed(1)}" y2="${y + h - 4}" stroke="#A1716E" stroke-width=".8"/>`;
      }
      if (pw > 34) {
        const ty = i % 2 ? y + h + 22 : y - 12;
        out += `<text x="${(x + pw / 2).toFixed(1)}" y="${ty}" text-anchor="middle" font-size="13" fill="#321E2A">${p.label}</text>`;
        out += `<text x="${(x + pw / 2).toFixed(1)}" y="${ty + (i % 2 ? 16 : -16)}" text-anchor="middle" font-size="12" fill="#6E5560">${fmt(p.cm, 0)} ס"מ</text>`;
      }
    });
    out += `<text x="${x0 + w / 2}" y="${y + h / 2 + 5}" text-anchor="middle" font-size="14" font-weight="700" fill="#fff">${fmt(c.warpLen / 100, 2)} מטר לכל חוט</text>`;
    svg.innerHTML = out;
  }

  function updateCalc(r) {
    keepInputs(CALC_IDS);
    const c = calc(r);
    save({ ends: c.ends, warpLenM: +(c.warpLen / 100).toFixed(2), reedW: +c.reedW.toFixed(1), wovenCm: +c.woven.toFixed(0) });
    const warn = [];
    if (c.reedW > c.loom) warn.push(`הרוחב במסרק (${fmt(c.reedW, 1)} ס"מ) גדול מהנול (${fmt(c.loom)} ס"מ). אפשר לארוג צר יותר, או שתי חתיכות ולתפור.`);
    if (c.ends > 1200) warn.push("יותר מ-1,200 חוטים: זה הרבה מאוד לנול רידג'יד הדל.");
    $("warn").hidden = !warn.length;
    $("warn").innerHTML = warn.map(esc).join("<br>");
    const big = [
      [fmt(c.ends), "חוטי שתי"],
      [fmt(c.reedW, 1) + " ס\"מ", "רוחב במסרק"],
      [fmt(c.warpLen / 100, 2) + " מ'", "אורך כל חוט שתי"],
      [fmt(c.all.m, 0) + " מ'", "חוט בסך הכול (עם 10% רזרבה)"],
      [fmt(c.all.skeins), `פקעות (${fmt(c.all.g, 0)} גרם)`],
      [fmt(c.loops), "לולאות סביב היתד"],
    ];
    $("big").innerHTML = big.map(([b, s]) => `<div><b>${b}</b><span>${s}</span></div>`).join("");
    drawDiagram(c);
    $("table").innerHTML = `<tr><th></th><th>מטר (נטו)</th><th>לקנות (עם 10%)</th><th>פקעות</th><th>גרם</th></tr>`
      + [["שתי", c.warpM, c.warp], ["ערב", c.weftM, c.weft]].map(([n, m, b]) =>
        `<tr><td>${n}</td><td>${fmt(m, 0)}</td><td>${fmt(b.m, 0)}</td><td>${fmt(b.skeins)}</td><td>${fmt(b.g, 0)}</td></tr>`).join("")
      + `<tr><td><b>סך הכול</b></td><td><b>${fmt(c.warpM + c.weftM, 0)}</b></td><td><b>${fmt(c.all.m, 0)}</b></td><td><b>${fmt(c.all.skeins)}</b></td><td><b>${fmt(c.all.g, 0)}</b></td></tr>`;
    const lines = [
      "תוכנית אריגה · DigiCraft Studio",
      `מסרק: ${fmt(r.dpi, 1)} DPI, ${r.perDent} חוט בכל חריץ וחור = ${fmt(r.epi, 1)} EPI. ערב: ${fmt(r.ppi, 1)} PPI.`,
      `בד מוגמר: ${fmt(c.W, 1)} × ${fmt(c.L)} ס"מ, ${c.pieces} חתיכות, פרנזים ${fmt(c.fringe, 1)} ס"מ בכל קצה.`,
      `חוטי שתי: ${c.ends} (${c.loops} לולאות סביב היתד בהכנת שתי ישירה).`,
      `רוחב במסרק: ${fmt(c.reedW, 1)} ס"מ. מרכזים את השתי במסרק: משאירים ${fmt(Math.max(0, (c.loom - c.reedW) / 2), 1)} ס"מ ריקים בכל צד.`,
      `אורך כל חוט שתי: ${fmt(c.warpLen / 100, 2)} מטר (כולל ${fmt(c.waste)} ס"מ בזבוז נול).`,
      `אורך האריגה על הנול: ${fmt(c.woven / 100, 2)} מטר, בערך ${fmt(c.picks)} מעברי ערב.`,
      `שתי: ${fmt(c.warpM, 0)} מטר. ערב: ${fmt(c.weftM, 0)} מטר.`,
      `לקנות: ${fmt(c.all.m, 0)} מטר = ${c.all.skeins} פקעות של ${fmt(num("skein-m", 100))} מטר (${fmt(c.all.g, 0)} גרם).`,
      `הבד יצא בערך ${fmt(c.finishedW, 1)} ס"מ רוחב אחרי האריגה והכביסה.`,
    ];
    $("copy").onclick = () => { navigator.clipboard && navigator.clipboard.writeText(lines.join("\n")); $("copy").textContent = "הועתק ✓"; setTimeout(() => { $("copy").textContent = "העתקת הסיכום"; }, 1500); };
    download("dl-txt", txtBlob(lines.join("\r\n")));
    // WPI
    const wpi = num("wpi", 0);
    if (wpi > 0) {
      const plain = wpi / 2, twill = wpi * 2 / 3;
      const near = DPIS.reduce((a, b) => (Math.abs(b - plain) < Math.abs(a - plain) ? b : a));
      $("wpi-out").innerHTML = `לאריגה פשוטה: בערך <b>${fmt(plain, 1)} EPI</b>, כלומר <b>מסרק ${near}</b>. לטוויל: ${fmt(twill, 1)} EPI. `
        + (Math.abs(r.epi - plain) <= 1 ? "המסרק שבחרת למעלה מתאים ✓" : `המסרק שבחרת (${fmt(r.epi, 1)} EPI) ${r.epi > plain ? "צפוף מדי, הבד ייצא קשה" : "דליל מדי, הבד ייצא רופף"}.`);
    } else $("wpi-out").textContent = "";
  }

  if (MODE === "calc") {
    restoreInputs(CALC_IDS);
    CALC_IDS.forEach((id) => $(id).addEventListener("input", () => update()));
    $("presets").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      $("width").value = b.dataset.w; $("length").value = b.dataset.l; $("pieces").value = b.dataset.n; $("fringe").value = b.dataset.f;
      update();
    });
  }

  // ---------------------------------------------------------------
  // 2. מתכנן פסים ומשבצות
  // ---------------------------------------------------------------
  let pal = [];
  let warpSeq = Array.isArray(S.warpSeq) && S.warpSeq.length ? S.warpSeq : null;
  let weftSeq = Array.isArray(S.weftSeq) && S.weftSeq.length ? S.weftSeq : null;
  let rnd = 7;
  const rand = () => { rnd = (rnd * 16807) % 2147483647; return rnd / 2147483647; };
  const PRESETS = {
    stripes: (n) => [{ c: 0, n: 16 }, { c: 1 % n, n: 4 }, { c: 2 % n, n: 8 }, { c: 1 % n, n: 4 }],
    gingham: (n) => [{ c: 0, n: 8 }, { c: (n > 3 ? 3 : n - 1), n: 8 }],
    tartan: (n) => [{ c: 0, n: 24 }, { c: 4 % n, n: 4 }, { c: 0, n: 4 }, { c: 2 % n, n: 16 }, { c: 3 % n, n: 2 }, { c: 2 % n, n: 4 }, { c: 1 % n, n: 8 }],
    windowpane: (n) => [{ c: 0, n: 30 }, { c: (n > 3 ? 3 : n - 1), n: 2 }],
    gradient: (n) => Array.from({ length: Math.min(n, 8) }, (_, i) => ({ c: i, n: 6 })),
    random: (n) => Array.from({ length: 3 + Math.floor(rand() * 4) }, () => ({ c: Math.floor(rand() * n), n: 2 * (1 + Math.floor(rand() * 8)) })),
  };

  function seqEditor(box, seq, onChange) {
    box.textContent = "";
    seq.forEach((st, i) => {
      const row = document.createElement("div");
      row.className = "wv-stripe";
      row.innerHTML = `<span class="dots">${pal.map((h, k) => `<button type="button" style="background:${h}" aria-label="צבע ${k + 1} ${h}" aria-pressed="${k === st.c}" data-k="${k}"></button>`).join("")}</span>
        <input type="number" min="1" max="400" step="1" value="${st.n}" aria-label="כמה חוטים"> <span class="small">חוטים</span>
        <button type="button" class="x" aria-label="מחיקת הפס" title="מחיקה">×</button>`;
      row.querySelectorAll(".dots button").forEach((b) => b.addEventListener("click", () => { st.c = +b.dataset.k; onChange(true); }));
      row.querySelector("input").addEventListener("input", (e) => { st.n = Math.max(1, Math.min(400, parseInt(e.target.value, 10) || 1)); onChange(false); });
      row.querySelector(".x").addEventListener("click", () => { if (seq.length > 1) { seq.splice(i, 1); onChange(true); } });
      box.appendChild(row);
    });
  }
  function expand(seq, mirror) {
    const t = [];
    seq.forEach((s) => { for (let k = 0; k < s.n; k++) t.push(s.c); });
    return mirror && t.length > 1 ? t.concat(t.slice().reverse()) : t;
  }
  function interlace(kind, i, j) {          // true = השתי למעלה
    if (kind === "basket") return (((i >> 1) + (j >> 1)) & 1) === 0;
    if (kind === "twill") return ((i + j) % 4) < 2;
    return ((i + j) & 1) === 0;
  }

  function renderPal() {
    $("pal").innerHTML = pal.map((h, k) => `<span style="background:${h};color:${inkOn(h)}" title="${h}">${k + 1}</span>`).join("");
  }
  function plaidEditors() {
    const fix = (seq) => seq.forEach((s) => { if (s.c >= pal.length) s.c = s.c % pal.length; });
    fix(warpSeq); fix(weftSeq);
    seqEditor($("warp-seq"), warpSeq, (re) => { if (re) plaidEditors(); else update(); });
    const same = $("weft-same").checked, solid = $("weft-solid").checked;
    $("weft-seq").hidden = same; $("weft-add").hidden = same;
    if (solid && !same) weftSeq.splice(1);
    if (!same) seqEditor($("weft-seq"), weftSeq, (re) => { if (re) plaidEditors(); else update(); });
    update();
  }

  function updatePlaid(r) {
    keepInputs(["ends", "picks", "warp-m", "reed-w", "zoom", "pal-src"]);
    save({ warpSeq, weftSeq, weftSame: $("weft-same").checked, weftSolid: $("weft-solid").checked, mirror: $("mirror").checked, weave: radioVal("weave") });
    const mirror = $("mirror").checked, kind = radioVal("weave");
    const wr = expand(warpSeq, mirror);
    const fr = $("weft-same").checked ? wr : expand(weftSeq, mirror && !$("weft-solid").checked);
    let ends = Math.round(num("ends", 0));
    const autoEnds = ends < 4;
    if (autoEnds) ends = S.ends || Math.max(wr.length * 3, 96);
    ends = Math.min(1200, ends);
    $("ends-hint").textContent = autoEnds ? (S.ends ? `0 = מהמחשבון (${S.ends})` : "0 = אוטומטי") : "";
    let picks = Math.round(num("picks", 0));
    if (picks < 4) picks = Math.round(ends / r.epi * r.ppi);
    picks = Math.min(1500, picks);
    const zoom = num("zoom", 4);
    $("zoom").nextElementSibling.textContent = zoom;
    const cw = zoom, ch = zoom * r.epi / r.ppi;
    const cv = $("cloth");
    cv.width = Math.round(ends * cw); cv.height = Math.round(picks * ch);
    const g = cv.getContext("2d");
    const warpC = (i) => pal[wr[i % wr.length]], weftC = (j) => pal[fr[j % fr.length]];
    for (let j = 0; j < picks; j++) {
      const y0 = Math.round(j * ch), y1 = Math.round((j + 1) * ch);
      for (let i = 0; i < ends; i++) {
        const up = interlace(kind, i, j);
        g.fillStyle = up ? warpC(i) : weftC(j);
        const x0 = Math.round(i * cw), x1 = Math.round((i + 1) * cw);
        g.fillRect(x0, y0, x1 - x0, y1 - y0);
        if (zoom >= 4) {                       // צל קטן: רואים מי למעלה
          g.fillStyle = "rgba(0,0,0,.14)";
          if (up) g.fillRect(x0, y0, 1, y1 - y0); else g.fillRect(x0, y1 - 1, x1 - x0, 1);
        }
      }
    }
    // כמה חוט מכל צבע
    const warpM = num("warp-m", S.warpLenM || 2.6), reedW = num("reed-w", S.reedW || 28);
    const wovenCm = S.wovenCm || Math.max(10, warpM * 100 - 60);
    const totalPicks = wovenCm / 2.54 * r.ppi;
    const rows = pal.map((h, k) => {
      let we = 0; for (let i = 0; i < ends; i++) if (wr[i % wr.length] === k) we++;
      const share = fr.filter((x) => x === k).length / fr.length;
      return { h, k, we, warp: we * warpM, weft: share * totalPicks * reedW / 100 * 1.1 };
    }).filter((x) => x.we || x.weft > 0.01);
    $("table").innerHTML = `<tr><th>צבע</th><th>חוטי שתי</th><th>שתי (מ')</th><th>ערב (מ')</th><th>סך הכול + 10%</th></tr>`
      + rows.map((x) => `<tr><td><span class="chip-c" style="background:${x.h}"></span>${x.k + 1} <span class="hex">${x.h}</span></td><td>${x.we}</td><td>${fmt(x.warp, 1)}</td><td>${fmt(x.weft, 1)}</td><td><b>${fmt((x.warp + x.weft) * 1.1, 0)}</b></td></tr>`).join("");
    // סדר החוטים
    const runs = (t) => { const o = []; t.forEach((c) => { if (o.length && o[o.length - 1].c === c) o[o.length - 1].n++; else o.push({ c, n: 1 }); }); return o; };
    const line = (t) => runs(t).map((s) => `${s.n} × צבע ${s.c + 1} (${LRI}${pal[s.c]}${PDI})`).join(", ");
    const reps = Math.floor(ends / wr.length), rest = ends % wr.length;
    const order = [
      `שתי, חזרה אחת = ${wr.length} חוטים: ${line(wr)}`,
      `ברוחב של ${ends} חוטים: ${reps} חזרות מלאות${rest ? ` ועוד ${rest} חוטים מתחילת החזרה` : ""}.${rest ? " טיפ: כדי שהשוליים ייראו אותו דבר, אפשר לחלק את השארית לשני הצדדים." : ""}`,
      $("weft-same").checked ? "ערב: אותו סדר כמו השתי (כך יוצאות משבצות)." : `ערב, חזרה אחת = ${fr.length} מעברים: ${line(fr)}`,
      kind === "basket" ? "סלסלה בנול רידג'יד הדל: מעבירים 2 חוטים יחד בכל חריץ וחור, ומעבירים ערב כפול." :
        kind === "twill" ? "טוויל בנול רידג'יד הדל: צריך מקל איסוף (pick-up stick) או 2 מסרקים." : "",
    ].filter(Boolean);
    $("order").textContent = order.join("\n\n");
    cv.toBlob((b) => b && download("dl-png", b), "image/png");
    // SVG של חזרה אחת (עד 300 על 300 משבצות)
    const RW = Math.min(300, wr.length * (wr.length < 40 ? 2 : 1)), RH = Math.min(300, Math.round(RW * r.epi / r.ppi * (fr.length / wr.length)) || fr.length);
    const ph = r.epi / r.ppi;
    let svg = "";
    for (let j = 0; j < RH; j++) {
      let i = 0;
      while (i < RW) {
        const col = interlace(kind, i, j) ? warpC(i) : weftC(j);
        let k = i + 1;
        while (k < RW && (interlace(kind, k, j) ? warpC(k) : weftC(j)) === col) k++;
        svg += `<rect x="${i}" y="${(j * ph).toFixed(3)}" width="${k - i}" height="${ph.toFixed(3)}" fill="${col}"/>`;
        i = k;
      }
    }
    const mmW = RW / r.epi * 25.4, mmH = RH / r.ppi * 25.4;
    download("dl-svg", new Blob([`<svg xmlns="http://www.w3.org/2000/svg" width="${mmW.toFixed(1)}mm" height="${mmH.toFixed(1)}mm" viewBox="0 0 ${RW} ${(RH * ph).toFixed(3)}" shape-rendering="crispEdges">${svg}</svg>`], { type: "image/svg+xml" }));
    const txt = ["תכנון פסים · DigiCraft Studio", `מסרק ${fmt(r.dpi, 1)} DPI · ${fmt(r.epi, 1)} EPI · ${fmt(r.ppi, 1)} PPI`, ...order, "",
      "כמה חוט מכל צבע:", ...rows.map((x) => `צבע ${x.k + 1} ${LRI}${x.h}${PDI}: ${x.we} חוטי שתי, שתי ${fmt(x.warp, 1)} מ', ערב ${fmt(x.weft, 1)} מ', לקנות ${fmt((x.warp + x.weft) * 1.1, 0)} מ'`)];
    download("dl-txt", txtBlob(txt.join("\r\n")));
  }

  if (MODE === "plaid") {
    const src = $("pal-src");
    restoreInputs(["ends", "picks", "zoom"]);
    $("warp-m").value = S.warpLenM || $("warp-m").value;
    $("reed-w").value = S.reedW || $("reed-w").value;
    if (S.weftSame === false) $("weft-same").checked = false;
    if (S.weftSolid) $("weft-solid").checked = true;
    if (S.mirror) $("mirror").checked = true;
    if (S.weave) setRadio("weave", S.weave);
    const setPal = () => { pal = paletteFrom(src.value); renderPal(); };
    setPal();
    if (!warpSeq) warpSeq = PRESETS.tartan(pal.length);
    if (!weftSeq) weftSeq = PRESETS.stripes(pal.length);
    loadSaved(src).then(() => { setPal(); plaidEditors(); });
    src.addEventListener("change", () => { setPal(); plaidEditors(); });
    $("presets").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      warpSeq = PRESETS[b.dataset.p](pal.length);
      weftSeq = b.dataset.p === "random" ? PRESETS.random(pal.length) : warpSeq.map((s) => ({ ...s }));
      $("mirror").checked = b.dataset.p === "tartan";
      $("weft-same").checked = b.dataset.p !== "stripes";
      $("weft-solid").checked = false;
      if (b.dataset.p === "stripes") { $("weft-same").checked = false; $("weft-solid").checked = true; weftSeq = [{ c: 0, n: 1 }]; }
      plaidEditors();
    });
    $("warp-add").addEventListener("click", () => { warpSeq.push({ c: (warpSeq.length) % pal.length, n: 6 }); plaidEditors(); });
    $("weft-add").addEventListener("click", () => { weftSeq.push({ c: (weftSeq.length) % pal.length, n: 6 }); $("weft-solid").checked = false; plaidEditors(); });
    ["weft-same", "weft-solid"].forEach((id) => $(id).addEventListener("change", () => {
      if (id === "weft-solid" && $("weft-solid").checked) $("weft-same").checked = false;
      if (id === "weft-same" && $("weft-same").checked) $("weft-solid").checked = false;
      plaidEditors();
    }));
    $("mirror").addEventListener("change", () => update());
    radios("weave").forEach((x) => x.addEventListener("change", () => update()));
    ["ends", "picks", "zoom", "warp-m", "reed-w"].forEach((id) => $(id).addEventListener("input", () => update()));
  }

  // ---------------------------------------------------------------
  // 3. מתמונה לדוגמת אריגה
  // ---------------------------------------------------------------
  let img = null;
  const MAX_COLS = 300, MAX_ROWS = 400;

  function kmeans(labs, k) {
    // k-means++ עם זרע קבוע: אותה תמונה = אותה תוצאה
    let seed = 11;
    const rr = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    const n = labs.length, cents = [labs[Math.floor(rr() * n)].slice()];
    const d = new Float64Array(n).fill(Infinity);
    while (cents.length < k) {
      let sum = 0;
      const c = cents[cents.length - 1];
      for (let i = 0; i < n; i++) { d[i] = Math.min(d[i], dist2(labs[i], c)); sum += d[i]; }
      if (sum === 0) break;
      let t = rr() * sum, i = 0;
      for (; i < n - 1; i++) { t -= d[i]; if (t <= 0) break; }
      cents.push(labs[i].slice());
    }
    const lab = new Int32Array(n);
    for (let it = 0; it < 14; it++) {
      const acc = cents.map(() => [0, 0, 0, 0]);
      for (let i = 0; i < n; i++) {
        let best = 0, bd = Infinity;
        for (let c = 0; c < cents.length; c++) { const dd = dist2(labs[i], cents[c]); if (dd < bd) { bd = dd; best = c; } }
        lab[i] = best; const a = acc[best]; a[0] += labs[i][0]; a[1] += labs[i][1]; a[2] += labs[i][2]; a[3]++;
      }
      acc.forEach((a, c) => { if (a[3]) cents[c] = [a[0] / a[3], a[1] / a[3], a[2] / a[3]]; });
    }
    return cents;
  }

  function nearestAll(labs, cents) {
    const out = new Int32Array(labs.length);
    for (let i = 0; i < labs.length; i++) {
      let best = 0, bd = Infinity;
      for (let c = 0; c < cents.length; c++) { const dd = dist2(labs[i], cents[c]); if (dd < bd) { bd = dd; best = c; } }
      out[i] = best;
    }
    return out;
  }

  function sample(cols, rows) {
    // מקטינים בהדרגה (חצי בכל פעם), כדי שהצבעים יהיו ממוצע אמיתי ולא נקודות מקריות
    let c = document.createElement("canvas");
    c.width = img.naturalWidth; c.height = img.naturalHeight;
    let g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
    g.drawImage(img, 0, 0);
    while (c.width / 2 > cols && c.height / 2 > rows) {
      const n = document.createElement("canvas");
      n.width = Math.round(c.width / 2); n.height = Math.round(c.height / 2);
      const ng = n.getContext("2d"); ng.imageSmoothingQuality = "high";
      ng.drawImage(c, 0, 0, n.width, n.height);
      c = n;
    }
    const o = document.createElement("canvas");
    o.width = cols; o.height = rows;
    g = o.getContext("2d"); g.imageSmoothingQuality = "high";
    g.drawImage(c, 0, 0, cols, rows);
    return g.getImageData(0, 0, cols, rows).data;
  }

  function updatePicture(r) {
    keepInputs(["pic-w", "ncol", "col-src"]);
    save({ kind: radioVal("kind"), clean: $("clean").checked, numbers: $("numbers").checked });
    const ncol = Math.round(num("ncol", 5));
    $("ncol").nextElementSibling.textContent = ncol;
    const kind = radioVal("kind");
    const passes = r.ppiSet ? r.ppi / r.epi : 3;
    $("kind-note").textContent = kind === "tapestry"
      ? `בטפסטרי הערב נדחס חזק ומכסה את השתי לגמרי. משבצת = חוט שתי אחד, וכל שורה בדוגמה היא בערך ${fmt(passes, 1)} מעברי ערב. מסרק דליל (5 או 7.5) עם שתי חזק מכותנה מתאים.`
      : "בבד מאוזן כל משבצת היא מפגש של חוט שתי אחד ומעבר ערב אחד. אורגים את הצבעים באזורים (Inlay או ערב משולב).";
    if (!img) return;
    const Wcm = Math.max(1, num("pic-w", 20));
    let cols = Math.round(Wcm / 2.54 * r.epi);
    const aspect = img.naturalHeight / img.naturalWidth;
    const cellRatio = kind === "tapestry" ? 1 : r.epi / r.ppi;          // גובה משבצת ביחס לרוחב
    let rows = Math.round(cols * aspect / cellRatio);
    const capped = cols > MAX_COLS || rows > MAX_ROWS;
    if (capped) { const f = Math.min(MAX_COLS / cols, MAX_ROWS / rows); cols = Math.round(cols * f); rows = Math.round(rows * f); }
    cols = Math.max(4, cols); rows = Math.max(4, rows);
    const px = sample(cols, rows);
    const labs = [];
    for (let i = 0; i < cols * rows; i++) labs.push(rgbToLab(px[i * 4], px[i * 4 + 1], px[i * 4 + 2]));
    let colors, idx;
    const src = $("col-src").value;
    if (src === "image") {
      const step = Math.max(1, Math.floor(labs.length / 6000));
      const cents = kmeans(labs.filter((_, i) => i % step === 0), ncol);
      idx = nearestAll(labs, cents);
      colors = cents.map((c) => rgbToHex(...labToRgb(...c)));
    } else {
      const p = paletteFrom(src);
      const pl = p.map((h) => rgbToLab(...hexToRgb(h)));
      let use = pl.map((_, i) => i);
      idx = nearestAll(labs, pl);
      if (use.length > ncol) {           // יותר צבעים בפלטה ממה שביקשת: שומרים את הנפוצים
        const cnt = pl.map(() => 0); idx.forEach((v) => cnt[v]++);
        use = use.sort((a, b) => cnt[b] - cnt[a]).slice(0, ncol);
        const sub = use.map((i) => pl[i]);
        idx = nearestAll(labs, sub);
        colors = use.map((i) => p[i]);
      } else colors = p.slice();
    }
    if ($("clean").checked) {
      const nx = idx.slice();
      for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
        const v = idx[y * cols + x], nb = [];
        if (x > 0) nb.push(idx[y * cols + x - 1]); if (x < cols - 1) nb.push(idx[y * cols + x + 1]);
        if (y > 0) nb.push(idx[(y - 1) * cols + x]); if (y < rows - 1) nb.push(idx[(y + 1) * cols + x]);
        if (nb.length && nb.every((n) => n !== v)) {
          const cnt = {}; nb.forEach((n) => { cnt[n] = (cnt[n] || 0) + 1; });
          nx[y * cols + x] = +Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a])[0];
        }
      }
      idx = nx;
    }
    // ממיינים מהכהה לבהיר, ומשאירים רק צבעים שבשימוש
    const cnt = colors.map(() => 0); idx.forEach((v) => cnt[v]++);
    const order = colors.map((_, i) => i).filter((i) => cnt[i]).sort((a, b) => rgbToLab(...hexToRgb(colors[a]))[0] - rgbToLab(...hexToRgb(colors[b]))[0]);
    const remap = new Int32Array(colors.length); order.forEach((o, n) => { remap[o] = n; });
    colors = order.map((o) => colors[o]);
    const counts = order.map((o) => cnt[o]);
    idx = idx.map((v) => remap[v]);
    drawChart(r, idx, cols, rows, colors, counts, cellRatio, kind, passes, capped);
  }

  function drawChart(r, idx, cols, rows, colors, counts, cellRatio, kind, passes, capped) {
    $("pic-out").hidden = false;
    const room = Math.max(300, $("pic-out").clientWidth - 90);
    const cw = Math.max(5, Math.min(18, Math.floor(room / cols))), ch = cw * cellRatio;
    const M = 28;                                       // שוליים למספרים
    const cv = $("chart");
    cv.width = Math.round(cols * cw + M * 2); cv.height = Math.round(rows * ch + M * 2);
    const g = cv.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height);
    for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
      g.fillStyle = colors[idx[y * cols + x]];
      g.fillRect(M + x * cw, M + y * ch, Math.ceil(cw), Math.ceil(ch));
    }
    if ($("numbers").checked && cw >= 11 && ch >= 11) {
      g.font = `${Math.floor(Math.min(cw, ch) * 0.6)}px Assistant, sans-serif`; g.textAlign = "center"; g.textBaseline = "middle";
      for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
        const v = idx[y * cols + x]; g.fillStyle = inkOn(colors[v]);
        g.fillText(String(v + 1), M + (x + 0.5) * cw, M + (y + 0.5) * ch);
      }
    }
    const line = (x0, y0, x1, y1, w, c) => { g.strokeStyle = c; g.lineWidth = w; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); };
    if (cw >= 6) for (let x = 0; x <= cols; x++) if (x % 10) line(M + x * cw + .5, M, M + x * cw + .5, M + rows * ch, 1, "rgba(0,0,0,.18)");
    if (ch >= 6) for (let y = 0; y <= rows; y++) if ((rows - y) % 10) line(M, M + y * ch + .5, M + cols * cw, M + y * ch + .5, 1, "rgba(0,0,0,.18)");
    g.font = "11px Assistant, sans-serif"; g.fillStyle = "#321E2A"; g.textAlign = "center"; g.textBaseline = "middle";
    for (let x = 0; x <= cols; x += 10) { line(M + x * cw, M, M + x * cw, M + rows * ch, 1.6, "#321E2A"); if (x) g.fillText(String(x), M + x * cw, M + rows * ch + 12); }
    for (let n = 0; n <= rows; n += 10) { const y = M + (rows - n) * ch; line(M, y, M + cols * cw, y, 1.6, "#321E2A"); if (n) { g.fillText(String(n), M - 13, y); g.fillText(String(n), M + cols * cw + 13, y); } }
    line(M + cols * cw, M, M + cols * cw, M + rows * ch, 1.6, "#321E2A"); line(M, M, M + cols * cw, M, 1.6, "#321E2A");
    const cellCm = 2.54 / r.epi;
    const perCell = kind === "tapestry" ? cellCm * passes * 1.3 : cellCm * 1.15;   // ס"מ ערב למשבצת
    const total = counts.reduce((a, b) => a + b, 0);
    const Wcm = cols * cellCm, Hcm = kind === "tapestry" ? rows * cellCm : rows * 2.54 / r.ppi;
    $("grid-size").textContent = `${cols} חוטי שתי × ${rows} שורות · בערך ${fmt(Wcm, 1)} × ${fmt(Hcm, 1)} ס"מ${capped ? " · הוקטן לגודל המקסימלי" : ""}`;
    $("legend").innerHTML = `<tr><th>צבע</th><th>משבצות</th><th>%</th><th>ערב (מ', בערך)</th></tr>`
      + colors.map((h, i) => `<tr><td><span class="chip-c" style="background:${h}"></span>${i + 1} <span class="hex">${h}</span></td><td>${counts[i]}</td><td>${fmt(counts[i] / total * 100, 1)}</td><td>${fmt(counts[i] * perCell / 100 * 1.1, 1)}</td></tr>`).join("")
      + `<tr><td colspan="4" class="small">שתי: ${cols} חוטים. את אורך השתי מחשבים במחשבון (רוחב ${fmt(Wcm, 1)} ס"מ, אורך ${fmt(Hcm, 1)} ס"מ).</td></tr>`;
    cv.toBlob((b) => b && download("dl-png", b), "image/png");
    // SVG: מלבן לכל רצף של אותו צבע בשורה
    let s = "";
    for (let y = 0; y < rows; y++) {
      let x = 0;
      while (x < cols) {
        const v = idx[y * cols + x]; let k = x + 1;
        while (k < cols && idx[y * cols + k] === v) k++;
        s += `<rect x="${x}" y="${(y * cellRatio).toFixed(3)}" width="${k - x}" height="${cellRatio.toFixed(3)}" fill="${colors[v]}"/>`;
        x = k;
      }
    }
    let grid = "";
    for (let x = 0; x <= cols; x += 10) grid += `<line x1="${x}" y1="0" x2="${x}" y2="${(rows * cellRatio).toFixed(3)}"/>`;
    for (let n = 0; n <= rows; n += 10) { const y = ((rows - n) * cellRatio).toFixed(3); grid += `<line x1="0" y1="${y}" x2="${cols}" y2="${y}"/>`; }
    download("dl-svg", new Blob([`<svg xmlns="http://www.w3.org/2000/svg" width="${(Wcm * 10).toFixed(1)}mm" height="${(Hcm * 10).toFixed(1)}mm" viewBox="0 0 ${cols} ${(rows * cellRatio).toFixed(3)}" shape-rendering="crispEdges"><g id="cells">${s}</g><g id="grid" stroke="#321E2A" stroke-width=".12" fill="none">${grid}</g></svg>`], { type: "image/svg+xml" }));
    // הוראות: מלמטה למעלה, משמאל לימין
    const txt = ["דוגמת אריגה · DigiCraft Studio", `${cols} חוטי שתי × ${rows} שורות · מסרק ${fmt(r.dpi, 1)} DPI (${fmt(r.epi, 1)} EPI)`,
      kind === "tapestry" ? `טפסטרי: כל שורה ≈ ${fmt(passes, 1)} מעברי ערב.` : "בד מאוזן: כל שורה = מעבר ערב אחד.",
      "", "צבעים:", ...colors.map((h, i) => `${i + 1} = ${LRI}${h}${PDI} (${counts[i]} משבצות)`), "",
      "שורה 1 היא התחתונה. בכל שורה הספירה משמאל לימין, כמו בתמונה.", ""];
    for (let n = 1; n <= rows; n++) {
      const y = rows - n, parts = [];
      let x = 0;
      while (x < cols) { const v = idx[y * cols + x]; let k = x + 1; while (k < cols && idx[y * cols + k] === v) k++; parts.push(`${k - x}×${v + 1}`); x = k; }
      txt.push(`שורה ${n}: ${LRI}${parts.join("  ")}${PDI}`);
    }
    download("dl-txt", txtBlob(txt.join("\r\n")));
    const csv = [];
    for (let y = 0; y < rows; y++) csv.push(Array.from(idx.slice(y * cols, (y + 1) * cols), (v) => v + 1).join(","));
    download("dl-csv", new Blob([csv.join("\r\n")], { type: "text/csv" }));
  }

  if (MODE === "picture") {
    restoreInputs(["pic-w", "ncol"]);
    if (S.kind) setRadio("kind", S.kind);
    if (S.clean === false) $("clean").checked = false;
    if (S.numbers) $("numbers").checked = true;
    const src = $("col-src");
    if (S["col-src"] && [...src.options].some((o) => o.value === S["col-src"])) src.value = S["col-src"];
    loadSaved(src);
    $("img").addEventListener("change", () => {
      const f = $("img").files[0]; if (!f) return;
      const im = new Image();
      im.onload = () => { img = im; update(); };
      im.onerror = () => alertBox("לא הצלחתי לקרוא את התמונה. נסי PNG או JPG.");
      im.src = URL.createObjectURL(f);
    });
    ["pic-w", "ncol"].forEach((id) => $(id).addEventListener("input", () => update(true)));
    [src, $("clean"), $("numbers")].forEach((el) => el.addEventListener("change", () => update()));
    radios("kind").forEach((x) => x.addEventListener("change", () => update()));
  }
  function alertBox(msg) {
    const p = document.createElement("p"); p.className = "alert"; p.textContent = msg;
    root.prepend(p); setTimeout(() => p.remove(), 6000);
  }

  // ---------------------------------------------------------------
  let timer = 0;
  function update(slow) {
    clearTimeout(timer);
    const run = () => {
      const r = showReed();
      if (MODE === "calc") updateCalc(r);
      else if (MODE === "plaid") updatePlaid(r);
      else if (MODE === "picture") updatePicture(r);
    };
    if (slow || MODE !== "calc") timer = setTimeout(run, slow ? 250 : 60); else run();
  }
  update();
})();
