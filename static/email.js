// שליחת תוצרים למייל: כל טופס עם data-mail נשלח ברקע, בלי לטעון את הדף מחדש
(function () {
  document.addEventListener("click", (e) => {
    const ch = e.target.closest("[data-change]");
    if (!ch) return;
    const form = ch.closest("form");
    form.querySelector(".mail-to").hidden = true;
    const inp = form.querySelector("input[name=email]");
    inp.hidden = false; inp.focus();
  });
  document.addEventListener("submit", async (e) => {
    const form = e.target.closest("form[data-mail]");
    if (!form) return;
    e.preventDefault();
    const btn = form.querySelector(".mail-btn"), msg = form.querySelector(".mail-msg");
    const label = btn.textContent;
    btn.disabled = true; btn.classList.add("busy"); btn.textContent = "שולחת…";
    msg.textContent = ""; msg.classList.remove("bad");
    try {
      const r = await fetch("/email", { method: "POST", body: new FormData(form), credentials: "same-origin" });
      const j = await r.json().catch(() => ({ error: "משהו השתבש בשרת. נסי שוב." }));
      if (!r.ok || j.error) {
        if (j.need_email) { const inp = form.querySelector("input[name=email]"); inp.hidden = false; inp.required = true; inp.focus(); }
        throw new Error(j.error || "משהו השתבש.");
      }
      msg.textContent = "נשלח אל " + j.to + " ✓";
      const inp = form.querySelector("input[name=email]");
      if (inp && inp.value) {
        inp.hidden = true;
        // עדכון הכתובת בכל טפסי המייל בדף
        document.querySelectorAll("form[data-mail] .mail-to").forEach((t) => { t.hidden = false; t.querySelector("b").textContent = j.to; });
        document.querySelectorAll("form[data-mail] input[name=email]").forEach((i) => { i.value = ""; i.hidden = true; i.required = false; });
      }
    } catch (ex) {
      msg.textContent = ex.message; msg.classList.add("bad");
    } finally {
      btn.disabled = false; btn.classList.remove("busy"); btn.textContent = label;
    }
  });
})();
