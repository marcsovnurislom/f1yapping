/* F(1Y)apping — season dynamics: a bump chart of places (or points) after every round.
   D3 is loaded only when a chart is on the screen. Hover or focus a line or a name to follow
   one season; click to pin it. Works for F1, F1.5 and any F1.X world. */
(() => {
  "use strict";
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ROW = 28;       // one place = one row, the legend uses the same height
  const TOP = 34;       // round codes above the plot
  const STEP = 40;      // the narrowest a round gets before the chart scrolls sideways
  const LEFT = 18;
  const RIGHT = 58;     // room for the code at the end of each line
  let d3Ready = null;

  const loadD3 = (src) => {
    if (window.d3) return Promise.resolve(window.d3);
    d3Ready ||= new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = () => resolve(window.d3);
      s.onerror = reject;
      document.head.append(s);
    });
    return d3Ready;
  };

  const fmt = (v) => (v == null ? "—" : String(v));

  function chart(box, d3) {
    const data = JSON.parse(box.querySelector("#dynamics-data").textContent);
    const text = JSON.parse(box.querySelector(".dyn-text").textContent);
    const scroll = box.querySelector(".dyn-scroll");
    const legend = box.querySelector(".dyn-legend");
    const svg = d3.select(box.querySelector("svg"));
    const back = svg.append("g").attr("class", "back");     // stripes, guides, rounds
    const front = svg.append("g").attr("class", "front");   // the lines, always on top
    const state = { mode: "places", set: "drivers", pinned: new Set(), hover: null };
    const rounds = data.rounds;

    const values = (s) => (state.mode === "places"
      ? s.places
      : s.totals.map((v, i) => (s.places[i] == null ? null : v)));

    function paint() {
      const on = new Set(state.pinned);
      if (state.hover) on.add(state.hover);
      svg.classed("focus", on.size > 0);
      front.selectAll("g.series").classed("on", (s) => on.has(s.id)).filter((s) => on.has(s.id)).raise();
      legend.querySelectorAll("button").forEach((b) => {
        b.classList.toggle("on", on.has(b.dataset.id));
        b.setAttribute("aria-pressed", state.pinned.has(b.dataset.id));
      });
    }
    const hover = (id) => { state.hover = id; paint(); };
    const pin = (id) => {
      if (state.pinned.has(id)) state.pinned.delete(id); else state.pinned.add(id);
      paint();
    };

    function drawLegend(series) {
      legend.replaceChildren(...series.map((s) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.dataset.id = s.id;
        b.style.setProperty("--team", s.color);
        b.innerHTML = `<span class="pos"></span><span class="nm"></span><span class="cd"></span><span class="pt"></span>`;
        b.querySelector(".pos").textContent = s.position;
        b.querySelector(".nm").textContent = s.label;
        b.querySelector(".cd").textContent = s.code;
        b.querySelector(".pt").textContent = fmt(s.points);
        b.title = `${s.label}${s.team && s.team !== s.label ? ` (${s.team})` : ""}: ${fmt(s.points)} ${text.pts}`;
        b.addEventListener("pointerenter", () => hover(s.id));
        b.addEventListener("pointerleave", () => hover(null));
        b.addEventListener("focus", () => hover(s.id));
        b.addEventListener("blur", () => hover(null));
        b.addEventListener("click", () => pin(s.id));
        li.append(b);
        return li;
      }));
    }

    function draw(animate) {
      const series = data[state.set];
      const n = series.length;
      const height = TOP + n * ROW + 8;
      const width = Math.max(scroll.clientWidth, LEFT + RIGHT + rounds.length * STEP);
      const x = d3.scalePoint().domain(rounds.map((r) => r.round)).range([LEFT, width - RIGHT]);
      const top = TOP + ROW / 2;
      const bottom = TOP + ROW * (n - 0.5);
      const most = d3.max(series, (s) => d3.max(s.totals)) || 1;
      const y = state.mode === "places"
        ? d3.scaleLinear().domain([1, n]).range([top, bottom])
        : d3.scaleLinear().domain([0, most]).range([bottom, top]).nice();
      const line = d3.line()
        .defined((v) => v != null)
        .x((v, i) => x(rounds[i].round))
        .y((v) => y(v))
        .curve(state.mode === "places" ? d3.curveBumpX : d3.curveMonotoneX);
      const t = svg.transition().duration(animate && !calm ? 450 : 0).ease(d3.easeCubicOut);

      svg.attr("width", width).attr("height", height).attr("viewBox", `0 0 ${width} ${height}`)
        .attr("aria-label", state.mode === "places" ? text.places : text.points);
      box.querySelector(".dyn-body").style.setProperty("--rows", n);

      // stripes: one per place, like the rows of a timing tower
      back.selectAll("rect.stripe").data(state.mode === "places" ? d3.range(n) : [], (d) => d)
        .join("rect").attr("class", "stripe")
        .attr("x", 0).attr("width", width).attr("y", (d) => TOP + d * ROW).attr("height", ROW)
        .attr("opacity", (d) => (d % 2 ? 0 : 1));

      // points mode: a few horizontal guides with their values
      const ticks = state.mode === "points" ? y.ticks(5) : [];
      back.selectAll("g.guide").data(ticks, (d) => d).join(
        (enter) => {
          const g = enter.append("g").attr("class", "guide");
          g.append("line");
          g.append("text");
          return g;
        },
      ).call((g) => {
        g.select("line").attr("x1", 0).attr("x2", width).attr("y1", (d) => y(d)).attr("y2", (d) => y(d));
        g.select("text").attr("x", 4).attr("y", (d) => y(d) - 4).attr("text-anchor", "start").text((d) => d);
      });

      // round codes on top, in mono
      back.selectAll("g.round").data(rounds, (r) => r.round).join((enter) => {
        const g = enter.append("g").attr("class", "round");
        g.append("line");
        g.append("title");
        g.append("text");
        return g;
      }).call((g) => {
        g.select("line").attr("x1", (r) => x(r.round)).attr("x2", (r) => x(r.round)).attr("y1", TOP).attr("y2", height - 8);
        g.select("title").text((r) => `${r.round}. ${r.name}`);
        g.select("text").attr("x", (r) => x(r.round)).attr("y", 20).attr("text-anchor", "middle").text((r) => r.code);
      });

      const groups = front.selectAll("g.series").data(series, (s) => s.id).join((enter) => {
        const g = enter.append("g").attr("class", "series");
        g.append("path").attr("class", "line");
        g.append("path").attr("class", "hit");
        g.append("text").attr("class", "end");
        g.on("pointerenter", (e, s) => hover(s.id))
          .on("pointerleave", () => hover(null))
          .on("click", (e, s) => pin(s.id));
        return g;
      });
      groups.style("--team", (s) => s.color);
      groups.select("path.line")
        .attr("stroke", (s) => s.color)
        .attr("stroke-dasharray", (s) => (s.dashed ? "7 5" : null))
        .transition(t).attr("d", (s) => line(values(s)));
      groups.select("path.hit").attr("d", (s) => line(values(s)));

      groups.each(function (s) {
        const vs = values(s);
        const pts = vs.map((v, i) => ({ v, i })).filter((p) => p.v != null);
        const g = d3.select(this);
        g.selectAll("circle").data(pts, (p) => p.i).join((enter) => {
          const c = enter.append("circle").attr("r", 3.5);
          c.append("title");
          return c;
        }).attr("fill", s.color)
          .call((c) => c.select("title").text((p) => {
            const r = rounds[p.i];
            return `${s.label}, ${r.code}: ${s.places[p.i]} ${text.place}, ${fmt(s.totals[p.i])} ${text.pts}`;
          }))
          .transition(t).attr("cx", (p) => x(rounds[p.i].round)).attr("cy", (p) => y(p.v));
        const last = pts[pts.length - 1];
        g.select("text.end").text(s.code)
          .transition(t)
          .attr("x", last ? x(rounds[last.i].round) + 9 : -99)
          .attr("y", last ? y(last.v) + 4 : -99);
      });

      drawLegend(series);
      paint();
    }

    box.querySelectorAll("[data-mode]").forEach((b) => b.addEventListener("click", () => {
      state.mode = b.dataset.mode;
      box.querySelectorAll("[data-mode]").forEach((o) => o.setAttribute("aria-pressed", o === b));
      box.classList.toggle("points", state.mode === "points");
      draw(true);
    }));
    box.querySelectorAll("[data-set]").forEach((b) => b.addEventListener("click", () => {
      state.set = b.dataset.set;
      state.pinned.clear();
      state.hover = null;
      box.querySelectorAll("[data-set]").forEach((o) => o.setAttribute("aria-pressed", o === b));
      front.selectAll("g.series").remove();
      draw(false);
    }));

    let lastWidth = 0;
    new ResizeObserver(() => {
      if (Math.abs(scroll.clientWidth - lastWidth) < 2) return;
      lastWidth = scroll.clientWidth;
      draw(false);
    }).observe(scroll);
    box.classList.add("ready");
  }

  function init(root) {
    root.querySelectorAll("[data-dynamics]:not([data-ready])").forEach((box) => {
      box.dataset.ready = "1";
      loadD3(box.dataset.d3).then((d3) => chart(box, d3)).catch(() => box.classList.add("failed"));
    });
  }

  document.addEventListener("htmx:load", (e) => init(e.detail.elt));
  init(document);
})();
