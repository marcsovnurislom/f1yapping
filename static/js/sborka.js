/* F(1Y)apping — «Сборка» behaviour: sticky nav, phone menu, standings tabs, team radio.
   Everything degrades: without JS the nav simply scrolls, the menu is a list of links. */
(() => {
  "use strict";
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Sticky nav: once the masthead leaves the screen, a small logo slides into the bar
  const bar = document.querySelector("[data-nav]");
  const mast = document.querySelector(".masthead");
  if (bar && mast && "IntersectionObserver" in window) {
    new IntersectionObserver(([e]) => bar.classList.toggle("stuck", !e.isIntersecting)).observe(mast);
  }

  // Phone menu: a yellow sheet that wipes in from the button
  const menu = document.getElementById("menu");
  const openBtn = document.querySelector(".menu-btn");
  if (menu && openBtn) {
    const closeBtn = menu.querySelector(".menu-close");
    const closeMenu = () => {
      menu.classList.remove("open");
      openBtn.setAttribute("aria-expanded", "false");
      document.body.style.overflow = "";
      setTimeout(() => { menu.hidden = true; openBtn.focus(); }, calm ? 0 : 450);
    };
    openBtn.addEventListener("click", () => {
      menu.hidden = false;
      openBtn.setAttribute("aria-expanded", "true");
      document.body.style.overflow = "hidden";
      requestAnimationFrame(() => requestAnimationFrame(() => menu.classList.add("open")));
      closeBtn.focus();
    });
    closeBtn.addEventListener("click", closeMenu);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) closeMenu(); });
  }

  // Standings tabs (drivers / constructors): each switch relaunches the bars
  document.querySelectorAll("[data-champ]").forEach((champ) => {
    const tabs = [...champ.querySelectorAll('[role="tab"]')];
    const select = (tab) => tabs.forEach((t) => {
      const on = t === tab;
      const panel = document.getElementById(t.getAttribute("aria-controls"));
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      panel.hidden = !on;
      if (on) { panel.classList.remove("go"); void panel.offsetWidth; panel.classList.add("go"); }
    });
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => select(t));
      t.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const next = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
        select(next);
        next.focus();
      });
    });
  });

  // Drag-race bars start when the standings scroll into view
  const lanes = document.querySelectorAll(".lanes");
  const tables = document.querySelector(".tables");
  if (lanes.length) {
    if (calm || !tables || !("IntersectionObserver" in window)) lanes.forEach((l) => l.classList.add("go"));
    else {
      const io = new IntersectionObserver((entries) => entries.forEach((e) => {
        if (e.isIntersecting) { lanes.forEach((l) => l.classList.add("go")); io.disconnect(); }
      }), { threshold: 0.3 });
      io.observe(tables);
    }
  }

  // Filters that apply as soon as a choice is made (the button stays for keyboards and no-JS)
  document.querySelectorAll("form[data-autosubmit] select").forEach((sel) => {
    sel.addEventListener("change", () => sel.form.requestSubmit());
  });

  // Forms that ask first ("archive this article?")
  document.addEventListener("submit", (e) => {
    const f = e.target.closest("form[data-confirm]");
    if (f && !confirm(f.dataset.confirm)) e.preventDefault();
  }, true);

  // Times printed in UTC by the server, shown in the reader's own zone
  document.querySelectorAll("time[data-local]").forEach((t) => {
    const d = new Date(t.getAttribute("datetime"));
    if (!isNaN(d)) t.textContent = d.toLocaleString(document.documentElement.lang, { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
  });

  // "Copy link" buttons (Лаборатория): delegated, so they work after HTMX swaps too
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-copy]");
    if (!btn) return;
    const field = document.querySelector(btn.dataset.copy);
    if (!field) return;
    const done = () => {
      const was = btn.textContent;
      btn.textContent = btn.dataset.done;
      setTimeout(() => { btn.textContent = was; }, 1800);
    };
    if (navigator.clipboard) navigator.clipboard.writeText(field.value).then(done, () => field.select());
    else { field.select(); done(); }
  });

  // Team radio: a new bubble every few seconds, the oldest drops off
  const box = document.getElementById("bubbles");
  const data = document.getElementById("radio-data");
  if (calm || !box || !data) return;
  const msgs = JSON.parse(data.textContent);
  let n = 2;
  setInterval(() => {
    const [who, text] = msgs[n % msgs.length];
    const q = document.createElement("blockquote");
    q.className = "bubble new" + (n % 2 ? " pit" : "");
    const c = document.createElement("cite");
    c.textContent = who;
    q.append(c, text);
    box.append(q);
    if (box.children.length > 2) box.firstElementChild.remove();
    n++;
  }, 3600);
})();
