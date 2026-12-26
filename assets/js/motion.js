/* Блок «Анимационные сайты»: появление текста, 3D-наклон ролика при прокрутке, видео играет только в зоне видимости */
(() => {
  "use strict";
  const sec = document.getElementById("motion");
  if (!sec) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const video = sec.querySelector(".motion__video");
  const stage = sec.querySelector("[data-motion-stage]");

  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (e.isIntersecting) { e.target.classList.add("is-in"); io.unobserve(e.target); }
  }), { threshold: 0.2 });
  sec.querySelectorAll(".motion-rv").forEach((el) => io.observe(el));

  new IntersectionObserver(([e]) => {
    if (!video) return;
    if (e.isIntersecting) { const p = video.play(); if (p && p.catch) p.catch(() => {}); } else video.pause();
  }, { threshold: 0.15 }).observe(video);

  if (reduce || !stage) { stage && stage.style.setProperty("--p", 1); return; }
  let raf = 0;
  const update = () => {
    raf = 0;
    const r = stage.getBoundingClientRect(), vh = window.innerHeight;
    const p = Math.min(1, Math.max(0, (vh - r.top) / (vh * 0.75)));
    stage.style.setProperty("--p", p.toFixed(3));
  };
  window.addEventListener("scroll", () => { if (!raf) raf = requestAnimationFrame(update); }, { passive: true });
  window.addEventListener("resize", update);
  update();
})();
