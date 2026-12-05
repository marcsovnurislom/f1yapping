/* F(1Y)apping — tiny progressive enhancements. The page works without JS:
   times fall back to UTC text rendered by the server. */
(() => {
  "use strict";

  const lang = document.documentElement.lang || "ru";
  const pad = (n) => String(n).padStart(2, "0");

  // <time data-local-time datetime="ISO"> → "06.12, 17:00" in the visitor's zone
  function localizeTimes(root) {
    const fmt = new Intl.DateTimeFormat(lang, {
      day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
    });
    root.querySelectorAll("[data-local-time]").forEach((el) => {
      const d = new Date(el.getAttribute("datetime"));
      if (!Number.isNaN(d.getTime())) el.textContent = fmt.format(d);
    });
    // <time data-local-range data-start data-end> → "04–06 DEC"
    const day = new Intl.DateTimeFormat(lang, { day: "2-digit" });
    const dayMonth = new Intl.DateTimeFormat(lang, { day: "2-digit", month: "short" });
    root.querySelectorAll("[data-local-range]").forEach((el) => {
      const s = new Date(el.dataset.start);
      const e = new Date(el.dataset.end);
      if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return;
      el.textContent = s.getMonth() === e.getMonth()
        ? `${day.format(s)}–${dayMonth.format(e)}`
        : `${dayMonth.format(s)} – ${dayMonth.format(e)}`;
    });
  }

  // [data-countdown="ISO"] with children [data-cd="d|h|m|s"]
  function tickCountdowns() {
    const now = Date.now();
    document.querySelectorAll("[data-countdown]").forEach((el) => {
      const target = Date.parse(el.dataset.countdown);
      if (Number.isNaN(target)) return;
      let left = Math.max(0, Math.floor((target - now) / 1000));
      const parts = { d: Math.floor(left / 86400) };
      left %= 86400;
      parts.h = Math.floor(left / 3600);
      left %= 3600;
      parts.m = Math.floor(left / 60);
      parts.s = left % 60;
      for (const [k, v] of Object.entries(parts)) {
        const slot = el.querySelector(`[data-cd="${k}"]`);
        const text = pad(v);
        if (slot && slot.textContent !== text) slot.textContent = text;
      }
    });
  }

  function init(root = document) {
    localizeTimes(root);
    tickCountdowns();
  }

  document.addEventListener("DOMContentLoaded", () => {
    init();
    if (document.querySelector("[data-countdown]")) setInterval(tickCountdowns, 1000);
  });
  // Content swapped in by HTMX gets the same treatment.
  document.addEventListener("htmx:afterSwap", (e) => init(e.target));
})();
