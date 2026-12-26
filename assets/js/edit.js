/* Режим разработки: правка прямо на странице. Загружается только вошедшим сотрудникам с правом «Сайт и контент». */
(() => {
  "use strict";
  const A = window.AVED, root = document.documentElement, host = document.createElement("div"), sh = host.attachShadow({ mode: "open" });
  root.append(host);
  const IC = { x: "M6 6l12 12M18 6 6 18", up: "m6 15 6-6 6 6", down: "m6 9 6 6 6-6", left: "m15 6-6 6 6 6", right: "m9 6 6 6-6 6", copy: "M8 8h12v12H8zM4 16V4h12", del: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13", gear: "M4 7h10M18 7h2M4 17h2M10 17h10M14 7a2 2 0 1 0 4 0 2 2 0 0 0-4 0ZM6 17a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z", off: "M3 3l18 18M10 5.2A10 10 0 0 1 22 12a16 16 0 0 1-3 3.8M6 7.500A15 15 0 0 0 2 12s4 7 10 7a9 9 0 0 0 4-.9", plus: "M12 5v14M5 12h14", undo: "M9 7 4 12l5 5M4 12h10a6 6 0 0 1 0 12h-2", link: "M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1", img: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4", pen: "M4 20h4L19 9l-4-4L4 16z", ok: "m5 12.500 4.500 4.500L19 7.500", page: "M6 3h8l4 4v14H6zM14 3v4h4", exit: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9" };
  const ic = (n) => `<svg viewBox="0 0 24 24"><path d="${IC[n]}"/></svg>`;
  const h = (t, p, ...k) => { const e = document.createElement(t); for (const a in p || {}) a.startsWith("on") ? e.addEventListener(a.slice(2), p[a]) : a in e ? (e[a] = p[a]) : e.setAttribute(a, p[a]); e.append(...k.flat().filter((x) => x != null && x !== false)); return e; };
  const b = (icon, text, on, cls = "") => { const e = h("button", { type: "button", className: cls + (text ? "" : " ico"), onclick: (ev) => { ev.stopPropagation(); on(ev); } }); e.innerHTML = icon ? ic(icon) : ""; if (text) e.append(text); return e; };
  const tb = (icon, label, on, cls) => { const e = b(icon, "", on, cls); e.title = label; e.setAttribute("aria-label", label); return e; };
  sh.innerHTML = `<style>
:host{all:initial}*{box-sizing:border-box;font:500 14px/1.3 "Inter Web",system-ui,sans-serif;letter-spacing:-.01em}[hidden]{display:none!important}
button{border:0;background:none;color:inherit;cursor:pointer;display:inline-flex;align-items:center;gap:8px;height:38px;padding:0 14px;border-radius:19px;white-space:nowrap}button:hover{background:#ffffff22}button:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid #7aa2ff}button.ico{width:38px;padding:0;justify-content:center}button.p{background:#caff01;color:#0c0a1f}button.p:hover{background:#fff}button:disabled{opacity:.35;pointer-events:none}
svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.bar,.pop,.bt,.ts,.go{position:fixed;background:#0c0a1f;color:#fff;box-shadow:0 12px 40px #0c0a1f66;border:1px solid #ffffff26}
.bar{z-index:30;left:50%;bottom:16px;transform:translateX(-50%);display:flex;align-items:center;gap:2px;padding:6px;border-radius:26px;max-width:calc(100vw - 16px);overflow-x:auto;scrollbar-width:none}.bar .st{display:flex;align-items:center;gap:8px;padding:0 10px 0 14px;white-space:nowrap}.bar .st:before{content:"";width:9px;height:9px;border-radius:50%;background:#caff01}.bar .st.busy:before{background:#ffb454}
.go{z-index:30;left:16px;bottom:16px;border-radius:24px;padding:4px}
.hov{position:fixed;z-index:5;pointer-events:none;border:2px solid #2f6bff;border-radius:8px}.hov.im{border-style:dashed}.hov i{position:absolute;left:-2px;bottom:100%;background:#2f6bff;color:#fff;font-style:normal;font-size:12px;padding:3px 8px;border-radius:7px 7px 0 0;white-space:nowrap}.hov.low i{bottom:auto;top:0;border-radius:6px 0 7px 0}
.blk{position:fixed;z-index:4;pointer-events:none;border:2px solid #caff01;border-radius:20px}
.bt{z-index:12;display:flex;align-items:center;border-radius:20px;padding:2px}.bt b{padding:0 6px 0 14px;font-weight:500;max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.bt button{height:34px}.bt button.ico{width:34px}
.pop{z-index:20;border-radius:22px;padding:6px;display:flex;flex-wrap:wrap;align-items:center;gap:2px;max-width:min(560px,calc(100vw - 16px))}.pop .sep{width:1px;height:22px;background:#ffffff33;margin:0 4px}.pop .lb{padding:0 10px;color:#ffffffa6;font-size:13px}.pop .full{flex:1 0 100%;padding:6px}.pop input[type=text],.pop textarea{width:100%;background:#ffffff1c;color:#fff;border:0;border-radius:14px;padding:11px 14px}.pop textarea{min-height:84px;resize:vertical;min-width:280px}.pop label{display:flex;gap:8px;align-items:center;padding:0 10px;font-size:13px;cursor:pointer}.pop button.on{background:#ffffff30}
.side{position:fixed;z-index:40;inset:0 0 0 auto;width:min(520px,100vw);box-shadow:-20px 0 60px #0c0a1f55;background:#fff}.side.w{inset:0;width:auto;background:none;box-shadow:none}.side iframe{width:100%;height:100%;border:0;display:block;color-scheme:normal}.sh{position:fixed;inset:0;z-index:39;background:#0c0a1f59}
.ts{z-index:50;left:50%;bottom:84px;transform:translateX(-50%);border-radius:18px;padding:12px 18px;max-width:calc(100vw - 32px)}.ts.err{background:#b3261e}
.md{position:fixed;z-index:45;inset:0;background:#0c0a1f73;display:grid;place-items:center;padding:16px}.md>div{background:#fff;color:#0c0a1f;border-radius:32px;padding:26px;width:min(680px,100%);max-height:88vh;overflow:auto}.md h2{font-size:24px;letter-spacing:-.04em;margin:0 0 16px}.md p{margin:0 0 18px;color:#676879}.md .g{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px}.md .g button{background:#eaedf1;height:auto;min-height:52px;white-space:normal;text-align:left;border-radius:16px;padding:10px 16px}.md .g button:hover{background:#caff01}.md .f{display:flex;gap:8px}.md .f button:not(.p){background:#eaedf1}.md .f button.p:hover{background:#0c0a1f;color:#fff}.md h3{margin:20px 0 8px;font-size:15px}
@media(max-width:700px){.bar button:not(.ico):not(.p){font-size:0;gap:0;width:38px;padding:0;justify-content:center}.bar .st{font-size:0;padding:0 6px 0 12px}.bt b{max-width:110px}}
@media(prefers-reduced-motion:no-preference){.pop,.ts{animation:in .14s}}@keyframes in{from{opacity:0}}
</style>`;
  const ui = (cls, ...k) => { const e = h("div", { className: cls }, ...k); sh.append(e); return e; };
  const cookie = (v) => { document.cookie = `aved=${v};path=/;max-age=${v ? 2592000 : 0};samesite=lax`; };
  let keepY = () => { try { sessionStorage.setItem("av-y", scrollY + "|" + location.pathname); } catch {} };
  const reload = () => { keepY(); location.reload(); };
  if (!A.on) { ui("go", b("pen", "Редактировать страницу", () => { cookie(1); reload(); }, "p")); restore(); return; }
  function restore() { try { const [y, p] = (sessionStorage.getItem("av-y") || "").split("|"); sessionStorage.removeItem("av-y"); if (p === location.pathname) { const go = () => scrollTo({ top: +y, behavior: "instant" }); go(); addEventListener("load", go); setTimeout(go, 350); } } catch {} }
  restore();

  /* ---- связь ---- */
  let tst; const toast = (t, err) => { tst?.remove(); tst = ui("ts" + (err ? " err" : ""), t); const x = tst; x.setAttribute("role", "status"); setTimeout(() => x.remove(), err ? 6000 : 2500); };
  const st = h("span", { className: "st" }, "Режим разработки");
  async function api(m, p, d, raw) {
    st.classList.add("busy");
    try {
      const r = await fetch("/api/" + p, { method: m, headers: { "X-AV": "1", ...(d ? { "Content-Type": "application/json" } : {}) }, body: raw || (d ? JSON.stringify(d) : undefined) }), j = await r.json().catch(() => ({}));
      if (r.status === 401) throw new Error("Вход устарел. Войдите в админку заново");
      if (!r.ok) throw new Error(j.error || "Не получилось сохранить"); return j;
    } catch (e) { toast(e.message === "Failed to fetch" ? "Нет связи с сервером" : e.message, 1); throw e; } finally { st.classList.remove("busy"); }
  }
  let D = null; api("GET", "boot").then((x) => { D = x; }).catch(() => {});
  let hist = []; try { hist = JSON.parse(sessionStorage.getItem("av-h") || "[]"); } catch {}
  const remember = (p, v) => { hist.push({ p, v }); hist = hist.slice(-40); try { sessionStorage.setItem("av-h", JSON.stringify(hist)); } catch {} undoB.disabled = false; };
  async function setField(p, v, was) { const r = await api("POST", "x", { p, v, ...(was !== undefined ? { was } : {}) }); remember(p, r.old); toast("Сохранено"); return r; }

  /* ---- описание полей ---- */
  const split = (p) => { const [src, id, ...r] = p.split(":"); return { src, id, path: r.join(":").split(".") }; };
  function field(p) {
    if (!D || !p) return null; const { src, id, path } = split(p); let fs;
    if (src === "s") fs = D.sets[id]?.fields; else if (src === "b") { const e = blocks.find((x) => x.id === +id); fs = e && D.blocks[e.type].fields; } else fs = D.ent[src]?.fields;
    let f = fs?.find((x) => x.k === path[0]); for (const s of path.slice(1)) if (!/^\d+$/.test(s)) f = f?.fields?.find((x) => x.k === s); return f;
  }
  const label = (p) => field(p)?.l || "", item = (p) => (p.match(/^(.+\.\d+)\.[^.]+$/) || [])[1], target = (p) => { const { src, id } = split(p); return src === "s" ? "set/" + id : src === "b" ? "block/" + id : `card/${src}/${id}`; };
  let blocks = []; const loadBlocks = () => (A.pid ? api("GET", "e/blocks?page_id=" + A.pid) : api("GET", "e/blocks")).then((x) => { blocks = x; }).catch(() => {}); loadBlocks();

  /* ---- панели ---- */
  let side = null;
  function panel(hash, wide, onPick) { closeText(true); hidePop(); side?.forEach((x) => x.remove()); const s = ui("sh"), f = ui("side" + (wide ? " w" : ""), h("iframe", { src: "/admin?embed=1#/" + hash, title: "Настройки", allowTransparency: true })); if (wide) s.style.display = "none"; side = [s, f]; side.pick = onPick; s.onclick = () => f.querySelector("iframe").contentWindow.closeDrawer?.(); }
  addEventListener("message", (e) => { if (e.origin !== location.origin || !side || e.source !== side[1].querySelector("iframe").contentWindow) return; const m = e.data || {}, pk = side.pick; if (m.av === "pick") { const s = side; side = null; s.forEach((x) => x.remove()); pk?.(m.url); } else if (m.av === "close") { side.forEach((x) => x.remove()); side = null; if (m.saved) reload(); } });
  const modal = (title, ...k) => { const m = ui("md", h("div", { onclick: (e) => e.stopPropagation() }, h("h2", {}, title), ...k)); m.onclick = () => m.remove(); return m; };
  const ask = (t, s, ok) => new Promise((r) => { const m = modal(t, h("p", {}, s), h("div", { className: "f" }, b("", ok, () => { m.remove(); r(true); }, "p"), b("", "Отмена", () => { m.remove(); r(false); }))); });

  /* ---- подсветка ---- */
  const hov = ui("hov", h("i")), blk = ui("blk"), bt = ui("bt"); hov.hidden = blk.hidden = bt.hidden = true; let curB = null, editing = null, pop = null, sel = null;
  function hit(x, y) {
    const els = document.elementsFromPoint(x, y); if (els[0] === host) return { ui: 1 };
    let text = null; const im = [], seen = new Set();
    for (const e of els) {
      const t = e.closest?.("av-e,[data-er]"); if (!text && t && !im.length) text = t;
      let i = e.closest?.("picture[data-ei]") || (e.matches?.("picture *") ? e.closest("picture") : null); if (i && !i.dataset.ei) i = null; if (!i && e.matches?.("[data-ei]")) i = e;
      const reel = e.closest?.("[data-p].reel__item"); if (reel && reel.classList.contains("is-current") && !text) text = reel;
      if (i && !seen.has(i.dataset.ei)) { const r = i.closest(".reel__item"); if (!r) { seen.add(i.dataset.ei); im.push(i); } }
    }
    const bl = els.map((e) => e.closest?.("[data-block]")).find(Boolean) || null;
    return { text, im, bl, top: els[0], link: els[0]?.closest?.("a[href]") };
  }
  const box = (e) => { const r = (e.tagName === "PICTURE" ? e.closest(".media") || e.querySelector("img") : e).getBoundingClientRect(); return r; };
  function place(o, r, pad = 0) { o.style.cssText = `left:${r.left - pad}px;top:${r.top - pad}px;width:${r.width + pad * 2}px;height:${r.height + pad * 2}px`; }
  let mx = 0, my = 0, raf = 0;
  function paint() {
    raf = 0; if (side) { hov.hidden = blk.hidden = bt.hidden = true; return; }
    const t = hit(mx, my); if (t.ui) return; const e = t.text || t.im?.[0];
    hov.hidden = !e || editing === e; if (e && !hov.hidden) { const r = box(e); place(hov, r, 3); hov.className = "hov" + (t.text ? "" : " im") + (r.top < 30 ? " low" : ""); hov.firstChild.textContent = t.text ? (e.dataset.p ? "Открыть настройки" : label(e.dataset.e || e.dataset.er) || "Текст") : label(e.dataset.ei) || "Картинка"; }
    showBlock(t.bl);
  }
  function showBlock(bl) {
    curB = bl; blk.hidden = bt.hidden = !bl; if (!bl) return; const r = bl.getBoundingClientRect(); place(blk, r); const id = +bl.dataset.block;
    if (bt._id !== id || bt._n !== blocks.length) { bt._id = id; bt._n = blocks.length; const x = blocks.find((q) => q.id === id), i = blocks.indexOf(x), own = A.pid && x; bt.replaceChildren(h("b", {}, x?.title || D?.blocks[x?.type]?.label || "Блок"), tb("gear", "Все настройки блока", () => panel("block/" + id)), ...(own ? [tb("up", "Выше", () => move(i, -1)), tb("down", "Ниже", () => move(i, 1)), tb("copy", "Дублировать", () => dup(x)), tb("off", "Скрыть блок", () => hide(x)), tb("del", "Удалить блок", () => del(x)), tb("plus", "Добавить блок ниже", () => add(i + 1), "p")] : [])); }
    bt.style.left = Math.max(8, Math.min(innerWidth - bt.offsetWidth - 8, r.right - bt.offsetWidth - 16)) + "px"; bt.style.top = Math.max(8, Math.min(innerHeight - 130, r.top + 10)) + "px";
  }
  addEventListener("pointermove", (e) => { mx = e.clientX; my = e.clientY; raf = raf || requestAnimationFrame(paint); }, { passive: true });
  addEventListener("scroll", () => { raf = raf || requestAnimationFrame(paint); if (pop && sel) posPop(sel); }, { passive: true, capture: true });

  /* ---- блоки ---- */
  const order = async (ids) => { await api("POST", "e/blocks/reorder", { ids }); reload(); };
  const move = (i, d) => { let j = i + d; while (blocks[j] && !blocks[j].enabled) j += d; if (!blocks[j]) return toast("Дальше двигать некуда"); const a = blocks.map((x) => x.id); const [x] = a.splice(i, 1); a.splice(j, 0, x); order(a); };
  const dup = async (x) => { const r = await api("POST", "e/blocks", { page_id: A.pid, type: x.type, title: x.title + " (копия)", enabled: 1, data: x.data }), a = blocks.map((q) => q.id); a.splice(a.indexOf(x.id) + 1, 0, r.id); order(a); };
  const hide = async (x) => { await api("PUT", "e/blocks/" + x.id, { enabled: 0 }); reload(); };
  const del = async (x) => { if (await ask("Удалить блок?", "Его можно вернуть из корзины: админка, раздел «Журнал».", "Удалить")) { await api("DELETE", "e/blocks/" + x.id); reload(); } };
  async function add(pos) {
    if (!A.pid) return toast("На эту страницу блоки не добавляются"); await loadBlocks(); if (pos == null) pos = blocks.length; const off = blocks.filter((x) => !x.enabled);
    const m = modal("Добавить блок", off.length ? h("h3", {}, "Скрытые блоки — вернуть на страницу") : "", off.length ? h("div", { className: "g" }, off.map((x) => b("", x.title || D.blocks[x.type].label, async () => { await api("PUT", "e/blocks/" + x.id, { enabled: 1 }); reload(); }))) : "", off.length ? h("h3", {}, "Новый блок") : "", h("div", { className: "g" }, Object.entries(D.blocks).map(([k, B]) => b("", B.label, async () => { m.remove(); const r = await api("POST", "e/blocks", { page_id: A.pid, type: k, title: B.label, enabled: 1 }), a = blocks.map((x) => x.id); a.splice(pos, 0, r.id); order(a); }))));
  }

  /* ---- всплывающая панель элемента ---- */
  const hidePop = () => { pop?.remove(); pop = null; sel = null; };
  function posPop(e) { const r = box(e), w = pop.offsetWidth, ht = pop.offsetHeight; let top = r.top - ht - 14; if (top < 8) top = Math.min(innerHeight - ht - 84, r.bottom + 14); if (r.height > innerHeight * .6) top = Math.max(8, Math.min(innerHeight - ht - 90, r.top + 60)); pop.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + "px"; pop.style.top = Math.max(8, top) + "px"; }
  function showPop(e, ...k) { pop?.remove(); sel = e; pop = ui("pop", ...k); pop.addEventListener("pointerdown", (ev) => { if (!ev.target.closest("input,textarea,label")) ev.preventDefault(); }); posPop(e); }
  const sep = () => h("span", { className: "sep" });
  function ops(p, e) {
    const it = item(p), { src, id } = split(p), out = [], f = it && field(it);
    if (it && f && !f.fixed) { const go = (op) => async () => { await done(true); await api("POST", "x", { p: it, op }); reload(); }; out.push(sep(), tb("left", "Передвинуть назад", go("up")), tb("right", "Передвинуть вперёд", go("down")), tb("copy", "Дублировать элемент", go("dup")), tb("del", "Удалить элемент", async () => { if (await ask("Удалить элемент?", "Он пропадёт с сайта. Вернуть можно через прошлые версии блока в конструкторе.", "Удалить")) go("del")(); })); }
    else if (!["s", "b", "pages"].includes(src) && e.closest("li,a")) { const mv = (d) => async () => { await done(true); const rs = await api("GET", "e/" + src), a = rs.map((x) => x.id), i = a.indexOf(+id), j = i + d; if (j < 0 || j >= a.length) return toast("Дальше двигать некуда"); [a[i], a[j]] = [a[j], a[i]]; await api("POST", `e/${src}/reorder`, { ids: a }); reload(); }; out.push(sep(), tb("left", "Передвинуть назад", mv(-1)), tb("right", "Передвинуть вперёд", mv(1)), tb("off", "Скрыть с сайта", async () => { await api("PUT", `e/${src}/${id}`, { published: 0 }); reload(); }), tb("plus", "Добавить ещё", () => panel(`card/${src}/0`))); }
    out.push(sep(), tb("gear", "Все настройки", () => panel(target(p)))); return out;
  }
  function linkBtn(e) {
    const a = e.closest("[data-el]"); if (!a) return []; return [b("link", "Ссылка", async () => { const p = a.dataset.el, was = a.dataset.lv || ""; await done(true); const inp = h("input", { type: "text", value: was, placeholder: "https://, /uslugi или #contact", onkeydown: (ev) => { if (ev.key === "Enter") ok(); if (ev.key === "Escape") hidePop(); } }), ok = async () => { const r = await setField(p, inp.value.trim(), was); document.querySelectorAll(`[data-el="${CSS.escape(p)}"]`).forEach((x) => { x.dataset.lv = r.v; x.href = r.v || "#contact"; }); hidePop(); }; showPop(a, h("span", { className: "lb" }, "Куда ведёт ссылка"), h("div", { className: "full" }, inp), b("ok", "Сохранить", ok, "p"), b("", "Отмена", hidePop), b("", "Перейти", () => { location.href = a.href; })); inp.focus(); })];
  }

  /* ---- текст ---- */
  let commit = null;
  async function done(save) { if (commit) { const c = commit; commit = null; await c(save); } }
  function closeText(save) { return done(save).catch(() => {}); }
  function applyText(p, r) { document.querySelectorAll(`av-e[data-e="${CSS.escape(p)}"]`).forEach((x) => { x.dataset.r = r.v; x.innerHTML = r.html; }); }
  function editText(e, x, y) {
    const p = e.dataset.e, raw = e.dataset.r, multi = !["text"].includes(field(p)?.t || "textarea");
    if (e.closest("button,summary,[role=button],label")) {
      const orig = e.innerHTML, ta = h("textarea", { value: raw, oninput: () => { e.textContent = ta.value || " "; }, onkeydown: (ev) => { ev.stopPropagation(); if (ev.key === "Escape") done(false); if (ev.key === "Enter" && !ev.shiftKey && !multi || ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); done(true); } } });
      showPop(e, h("div", { className: "full" }, ta), b("ok", "Сохранить", () => done(true), "p"), b("", "Отмена", () => done(false)), ...linkBtn(e), ...ops(p, e)); ta.focus(); ta.select(); editing = e;
      commit = async (s) => { editing = null; hidePop(); if (!s || ta.value === raw) { e.innerHTML = orig; return; } try { applyText(p, await setField(p, ta.value, raw)); } catch (er) { e.innerHTML = orig; throw er; } }; return;
    }
    const orig = e.innerHTML; e.textContent = raw; e.classList.add("av-editing"); try { e.contentEditable = "plaintext-only"; } catch { e.contentEditable = "true"; } editing = e; e.spellcheck = false; e.focus({ preventScroll: true });
    try { const c = document.caretRangeFromPoint ? document.caretRangeFromPoint(x, y) : (() => { const q = document.caretPositionFromPoint(x, y), r = document.createRange(); r.setStart(q.offsetNode, q.offset); return r; })(); if (c && e.contains(c.startContainer)) { const s = getSelection(); s.removeAllRanges(); s.addRange(c); } } catch {}
    const stop = (ev) => ev.stopPropagation(), key = (ev) => { ev.stopPropagation(); if (ev.key === "Escape") { ev.preventDefault(); done(false); } else if (ev.key === "Enter") { ev.preventDefault(); if ((multi || ev.shiftKey) && !ev.ctrlKey && !ev.metaKey) document.execCommand("insertText", false, "\n"); else done(true); } else if ((ev.ctrlKey || ev.metaKey) && ev.code === "KeyS") { ev.preventDefault(); done(true); } }, paste = (ev) => { ev.preventDefault(); document.execCommand("insertText", false, ev.clipboardData.getData("text/plain")); }, inp = () => pop && sel === e && posPop(e);
    e.addEventListener("pointerdown", stop); e.addEventListener("keydown", key); e.addEventListener("paste", paste); e.addEventListener("input", inp);
    showPop(e, b("ok", "Готово", () => done(true), "p"), b("", "Отмена", () => done(false)), ...linkBtn(e), ...ops(p, e));
    commit = async (s) => { const v = e.innerText.replace(/ /g, " ").replace(/\n$/, ""); e.removeEventListener("pointerdown", stop); e.removeEventListener("keydown", key); e.removeEventListener("paste", paste); e.removeEventListener("input", inp); e.contentEditable = "false"; e.removeAttribute("contenteditable"); e.classList.remove("av-editing"); editing = null; hidePop(); if (!s || v === raw.replace(/ /g, " ")) { e.innerHTML = orig; return; } try { applyText(p, await setField(p, v, raw)); if (!v) reload(); } catch (er) { e.innerHTML = orig; throw er; } };
  }
  function editRich(e) {
    const p = e.dataset.er, orig = e.innerHTML; e.contentEditable = "true"; e.classList.add("av-editing"); editing = e; e.focus({ preventScroll: true }); const x = (c, a) => () => { document.execCommand(c, false, a); }, stop = (ev) => ev.stopPropagation(), key = (ev) => { ev.stopPropagation(); if (ev.key === "Escape") done(false); if ((ev.ctrlKey || ev.metaKey) && ev.code === "KeyS") { ev.preventDefault(); done(true); } }; e.addEventListener("keydown", key); e.addEventListener("pointerdown", stop);
    const paste = (ev) => { ev.preventDefault(); document.execCommand("insertText", false, ev.clipboardData.getData("text/plain")); }; e.addEventListener("paste", paste);
    showPop(e, b("ok", "Готово", () => done(true), "p"), b("", "Отмена", () => done(false)), sep(), b("", "Ж", x("bold")), b("", "К", x("italic")), b("", "Заголовок", x("formatBlock", "H2")), b("", "Абзац", x("formatBlock", "P")), b("", "Список", x("insertUnorderedList")), b("link", "", () => { const s = getSelection(), r = s.rangeCount && s.getRangeAt(0).cloneRange(); const i = h("input", { type: "text", placeholder: "https://", onkeydown: (ev) => { if (ev.key === "Enter") { w.remove(); e.focus(); s.removeAllRanges(); r && s.addRange(r); document.execCommand(i.value ? "createLink" : "unlink", false, i.value); } } }), w = h("div", { className: "full" }, i); pop.append(w); i.focus(); }), ...ops(p, e));
    commit = async (s) => { const v = e.innerHTML; e.removeAttribute("contenteditable"); e.classList.remove("av-editing"); e.removeEventListener("keydown", key); e.removeEventListener("pointerdown", stop); e.removeEventListener("paste", paste); editing = null; hidePop(); if (!s || v === orig) { e.innerHTML = orig; return; } try { const r = await setField(p, v); document.querySelectorAll(`[data-er="${CSS.escape(p)}"]`).forEach((q) => { q.innerHTML = r.v; }); } catch (er) { e.innerHTML = orig; throw er; } };
  }

  /* ---- картинки ---- */
  async function up(file) { const fd = new FormData(); fd.append("f", file); toast("Загружаем…"); return (await api("POST", "media", null, fd))[0].url; }
  async function putImg(e, url, both) {
    const w = +e.dataset.w || 0, desk = !w || innerWidth >= w || !e.dataset.em, ps = both && e.dataset.em ? [e.dataset.ei, e.dataset.em] : [desk ? e.dataset.ei : e.dataset.em]; let tag;
    for (const p of new Set(ps)) await setField(p, url);
    hidePop(); tag = e.tagName; if (!url || !["IMG", "PICTURE"].includes(tag)) return reload();
    const same = document.querySelectorAll(`[data-ei="${CSS.escape(e.dataset.ei)}"]`); same.forEach((q) => { if (q.tagName === "IMG") q.src = url; if (q.tagName === "PICTURE") { const s = q.querySelector("source"), i = q.querySelector("img"); if (both || desk) s && (s.srcset = url); if (both || !desk) i.src = url; } });
  }
  function editImg(list, n = 0) {
    const e = list[n]; let both = true; const inp = h("input", { type: "file", accept: "image/*", hidden: true, onchange: async () => { if (inp.files[0]) putImg(e, await up(inp.files[0]), both); } });
    const phone = e.dataset.em && e.dataset.em !== e.dataset.ei, v = list.length > 1 ? list.map((x, i) => { const q = b("", label(x.dataset.ei).replace(/\s*\(.*\)/, "") || "Картинка " + (i + 1), () => editImg(list, i)); if (i === n) q.className = "on"; return q; }) : [h("span", { className: "lb" }, label(e.dataset.ei) || "Картинка")];
    showPop(e, ...v, sep(), b("img", "Загрузить", () => inp.click(), "p"), b("", "Из медиатеки", () => { hidePop(); panel("pick", true, (u) => putImg(e, u, both)); }), b("", "Убрать", async () => { if (await ask("Убрать картинку?", "Место останется пустым, пока не загрузите другую.", "Убрать")) putImg(e, "", both); }), phone ? h("label", {}, h("input", { type: "checkbox", checked: true, onchange: (ev) => { both = ev.target.checked; } }), "и на телефоне") : "", inp, ...linkBtn(e), ...ops(e.dataset.ei, e));
    hov.hidden = true;
  }
  addEventListener("dragover", (e) => { if (![...e.dataTransfer.types].includes("Files")) return; const t = hit(e.clientX, e.clientY); if (t.im?.length) { e.preventDefault(); place(hov, box(t.im[0]), 3); hov.hidden = false; hov.className = "hov im"; hov.firstChild.textContent = "Отпустите — заменим картинку"; } else e.preventDefault(); });
  addEventListener("drop", async (e) => { if (!e.dataTransfer.files.length) return; e.preventDefault(); const t = hit(e.clientX, e.clientY); if (t.im?.length) putImg(t.im[0], await up(e.dataTransfer.files[0]), true); });

  /* ---- клики ---- */
  const PASS = ".round-btn,.burger,[data-menu-close],.faq__toggle,.reel__item:not(.is-current),.quiz-opt,.quiz-card button,input,textarea,select";
  let skip = false;
  document.addEventListener("click", async (e) => {
    if (e.composedPath().includes(host) || skip) return; if (editing && editing.contains(e.target)) { e.preventDefault(); e.stopPropagation(); return; }
    if ((e.ctrlKey || e.metaKey) && e.target.closest("a[href]")) { e.preventDefault(); location.href = e.target.closest("a").href; return; }
    const t = hit(e.clientX, e.clientY), x = e.clientX, y = e.clientY; if (t.ui) return;
    if (e.target.closest(PASS) || !e.isTrusted && !e.clientX) { closeText(true); return; }
    const step = e.target.closest(".story-item"); if (!step) { const nav = t.link && !t.text && !t.im.length; if (!nav) { e.preventDefault(); e.stopImmediatePropagation(); } }
    try { await done(true); } catch { return; } hidePop();
    if (t.text?.dataset.p) panel(target(t.text.dataset.p)); else if (t.text?.dataset.er) editRich(t.text); else if (t.text) editText(t.text, x, y); else if (t.im.length) editImg(t.im);
  }, true);
  document.addEventListener("submit", (e) => { e.preventDefault(); e.stopImmediatePropagation(); toast("В режиме разработки формы не отправляются"); }, true);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !editing) { hidePop(); sh.querySelector(".md")?.remove(); } if ((e.ctrlKey || e.metaKey) && e.code === "KeyZ" && !editing && !sh.activeElement?.matches?.("input,textarea")) { e.preventDefault(); undo(); } });
  addEventListener("beforeunload", keepY);

  /* ---- нижняя панель ---- */
  async function undo() { const x = hist.pop(); if (!x) return; try { sessionStorage.setItem("av-h", JSON.stringify(hist)); } catch {} try { await api("POST", "x", { p: x.p, v: x.v }); reload(); } catch {} }
  const undoB = b("undo", "Отменить", undo); undoB.disabled = !hist.length;
  ui("bar", st, undoB, A.pid ? b("plus", "Добавить блок", () => add(blocks.findIndex((x) => x.id === +(curB?.dataset.block || 0)) + 1 || null)) : "", b("gear", "Меню и подвал", () => { const m = modal("Что настроить?", h("div", { className: "g" }, [["menu", "Меню сайта"], ["footer", "Подвал сайта"], ["company", "Контакты и реквизиты"], ["brand", "Логотип и цвета"], ["forms", "Тексты форм"], ["seo", "SEO главной"]].filter(([k]) => D?.sets[k]).map(([k, t]) => b("", t, () => { m.remove(); panel("set/" + k); })))); }), A.page ? b("page", "Настройки страницы", () => panel(`card/${A.page[0]}/${A.page[1]}`)) : "", b("pen", "Админка", () => { location.href = "/admin"; }), b("exit", "Выключить", async () => { await closeText(true); cookie(""); reload(); }, "p"));
  document.querySelectorAll("details.faq__item").forEach((d) => { d.removeAttribute("name"); d.open = true; });
  document.querySelectorAll("summary").forEach((s) => s.addEventListener("keydown", (e) => editing && e.stopPropagation()));
  if (!hist.length && !localStorage.getItem("av-hint")) { toast("Нажмите на любой текст или картинку, чтобы изменить"); try { localStorage.setItem("av-hint", 1); } catch {} }
})();
