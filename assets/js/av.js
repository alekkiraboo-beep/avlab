(() => {
  "use strict";
  const qs = new URLSearchParams(location.search), UTM = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "yclid"];
  let utm = {};
  try { utm = JSON.parse(sessionStorage.getItem("av-utm") || "{}"); } catch {}
  UTM.forEach((k) => qs.get(k) && (utm[k] = qs.get(k)));
  if (!utm.ref && document.referrer && !document.referrer.startsWith(location.origin)) utm.ref = document.referrer.slice(0, 200);
  try { sessionStorage.setItem("av-utm", JSON.stringify(utm)); } catch {}

  document.querySelectorAll("form.lead-form").forEach((form) => {
    const tel = form.elements.phone, err = form.querySelector(".lead-error"), btn = form.querySelector("[type=submit]");
    tel.addEventListener("input", (e) => {
      if (e.inputType && e.inputType.startsWith("delete")) return;
      if (/^\+(?!7)/.test(tel.value)) return;
      let d = tel.value.replace(/\D/g, ""); if (!d) return;
      if (d[0] === "8" || d[0] === "7") d = d.slice(1);
      d = d.slice(0, 10);
      tel.value = "+7" + (d ? " (" + d.slice(0, 3) : "") + (d.length > 3 ? ") " + d.slice(3, 6) : "") + (d.length > 6 ? "-" + d.slice(6, 8) : "") + (d.length > 8 ? "-" + d.slice(8) : "");
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault(); err.hidden = true;
      const fail = (t) => { err.textContent = t; err.hidden = false; };
      if (!form.elements.name.value.trim()) { form.elements.name.focus(); return fail("Напишите, как к вам обращаться"); }
      if (tel.value.replace(/\D/g, "").length < 11) { tel.focus(); return fail("Введите номер телефона полностью"); }
      if (form.elements.email && !form.elements.email.checkValidity()) { form.elements.email.focus(); return fail("Проверьте адрес почты"); }
      if (!form.elements.policy.checked) return fail("Отметьте согласие на обработку персональных данных");
      const data = Object.fromEntries(new FormData(form));
      data.page = location.pathname; data.utm = utm;
      try { data.quiz = sessionStorage.getItem("avlab-quiz-result"); } catch {}
      btn.disabled = true;
      try {
        const r = await fetch("/api/lead", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.error || "");
        if (window.ym && window.YMID) ym(window.YMID, "reachGoal", "lead");
        location.href = "/thanks";
      } catch (x) { fail(x.message || "Заявка не ушла. Проверьте интернет и попробуйте ещё раз"); btn.disabled = false; }
    });
  });
  if (qs.has("preview") || navigator.webdriver && !qs.has("t")) return;
  let pv = 0;
  const hit = () => fetch("/api/t", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ p: location.pathname, w: innerWidth, utm, pv: pv++ }) }).catch(() => {});
  hit(); setInterval(() => document.visibilityState === "visible" && hit(), 30000);
})();
