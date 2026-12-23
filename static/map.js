// Trend map: a root, five branches and their items, drawn in SVG from the JSON
// that build_site embeds. Stars and done marks live in localStorage.
(function () {
  const ITEMS = JSON.parse(document.getElementById("map-data").textContent);
  const BRANCHES = [
    { id: "behavior", label: "Behaviors I'm watching", color: "#c8410f" },
    { id: "design", label: "Design trends", color: "#1f6feb" },
    { id: "interest", label: "What I'm into", color: "#6941c6" },
    { id: "headline", label: "Headlines to make", color: "#1a7f37" },
    { id: "reflect", label: "Reflect and do", color: "#b54708" },
  ];
  const STORE = "trend-map-marks";
  const marks = JSON.parse(localStorage.getItem(STORE) || "{}"); // key -> {starred, done}
  const save = () => localStorage.setItem(STORE, JSON.stringify(marks));
  const mark = (k) => marks[k] || {};

  const $ = (id) => document.getElementById(id);
  const canvas = $("map-canvas"), detail = $("map-detail");
  const search = $("map-search"), weekSel = $("map-week"), showSel = $("map-show");
  const short = (w) => w.replace(/^\d{4}-/, "");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  const host = (u) => { try { return new URL(u, location.href).hostname.replace(/^www\./, ""); } catch { return u; } };

  const weeks = [...new Set(ITEMS.flatMap((i) => i.weeks))].sort().reverse();
  weekSel.innerHTML = `<option value="all">All weeks</option>` + weeks.map((w) => `<option value="${w}">${short(w)}</option>`).join("");
  weekSel.value = weeks[0] || "all";

  const collapsed = new Set();
  let selected = null;

  const ROW = 34, GAP = 8, BGAP = 22, ROOT_X = 8, ROOT_W = 120, BR_X = 180, BR_W = 196, LEAF_X = 430, LEAF_W = 330;
  const W = LEAF_X + LEAF_W + 8;
  const curve = (x1, y1, x2, y2) => { const m = (x1 + x2) / 2; return `M${x1},${y1} C${m},${y1} ${m},${y2} ${x2},${y2}`; };

  function visible() {
    const q = search.value.toLowerCase(), wk = weekSel.value, show = showSel.value;
    return (i) =>
      (wk === "all" || i.weeks.includes(wk)) &&
      (show === "all" || (show === "recurring" ? i.weeks.length > 1 : show === "starred" ? mark(i.key).starred : !mark(i.key).done)) &&
      (!q || (i.title + " " + i.detail).toLowerCase().includes(q));
  }
  const order = (a, b) =>
    (mark(b.key).starred ? 1 : 0) - (mark(a.key).starred ? 1 : 0) ||
    (b.weeks.at(-1) || "").localeCompare(a.weeks.at(-1) || "") || b.weeks.length - a.weeks.length;

  function draw() {
    const fits = visible();
    let y = 12, paths = "", nodes = "";
    const laid = BRANCHES.map((br) => {
      const all = ITEMS.filter((i) => i.branch === br.id);
      const items = all.filter(fits).sort(order);
      const open = !collapsed.has(br.id);
      const n = open ? Math.max(items.length, 1) : 1;
      const top = y, h = n * ROW + (n - 1) * GAP;
      y += h + BGAP;
      return { br, all, items, open, top, mid: top + h / 2 };
    });
    if (canvas.clientWidth < 700) {
      // Narrow screens: the same tree as folding lists.
      canvas.innerHTML = laid.map((g) => `<section class="map-list" style="--c:${g.br.color}">
        <button class="map-list-head" data-branch="${g.br.id}" aria-expanded="${g.open}">${esc(g.br.label)}<span class="muted">${g.open ? g.items.length : g.all.length + " +"}</span></button>
        ${g.open ? (g.items.length ? g.items.map((it) => { const m = mark(it.key);
          return `<button class="map-list-item${it.key === selected ? " is-selected" : ""}${m.done ? " is-done" : ""}" data-key="${esc(it.key)}">${esc((m.starred ? "★ " : "") + it.title)}<span class="muted">${it.weeks.length > 1 ? it.weeks.length + " weeks" : it.weeks.map(short).join(", ")}</span></button>`; }).join("") : `<p class="muted">Nothing for this filter</p>`) : ""}
      </section>`).join("");
      return;
    }
    const H = Math.max(y - BGAP + 12, 200), rootY = H / 2;
    for (const g of laid) {
      paths += `<path d="${curve(ROOT_X + ROOT_W, rootY, BR_X, g.mid)}" class="map-edge"/>`;
      nodes += `<g class="map-branch" data-branch="${g.br.id}" tabindex="0" role="button" aria-expanded="${g.open}">
        <rect x="${BR_X}" y="${g.mid - 17}" width="${BR_W}" height="34" rx="8" fill="${g.br.color}" fill-opacity="0.12" stroke="${g.br.color}"/>
        <text x="${BR_X + 12}" y="${g.mid + 5}" class="map-label strong">${esc(g.br.label)}</text>
        <text x="${BR_X + BR_W - 12}" y="${g.mid + 5}" text-anchor="end" class="map-meta">${g.open ? g.items.length : g.all.length + " +"}</text></g>`;
      if (!g.open) continue;
      if (!g.items.length) nodes += `<text x="${LEAF_X}" y="${g.top + 22}" class="map-meta">Nothing for this filter</text>`;
      g.items.forEach((it, j) => {
        const ly = g.top + j * (ROW + GAP), m = mark(it.key), sel = it.key === selected, rec = it.weeks.length > 1;
        paths += `<path d="${curve(BR_X + BR_W, g.mid, LEAF_X, ly + ROW / 2)}" class="map-edge" stroke="${g.br.color}" stroke-opacity="0.45"/>`;
        nodes += `<g class="map-leaf${sel ? " is-selected" : ""}${m.done ? " is-done" : ""}" data-key="${esc(it.key)}" tabindex="0" role="button">
          <title>${esc(it.title)} (${it.weeks.map(short).join(", ")})</title>
          <rect x="${LEAF_X}" y="${ly}" width="${LEAF_W}" height="${ROW}" rx="8" class="map-leaf-box" ${sel ? `stroke="${g.br.color}"` : ""}/>
          <rect x="${LEAF_X}" y="${ly + 8}" width="3" height="${ROW - 16}" rx="1.5" fill="${g.br.color}"/>
          <text x="${LEAF_X + 12}" y="${ly + 22}" class="map-label">${esc((m.starred ? "★ " : "") + clip(it.title, rec ? 34 : 40))}</text>
          <text x="${LEAF_X + LEAF_W - 10}" y="${ly + 22}" text-anchor="end" class="map-meta${rec ? " strong" : ""}">${rec ? it.weeks.length + " weeks" : it.weeks.map(short).join(", ")}</text></g>`;
      });
    }
    canvas.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" aria-label="Trend map">${paths}
      <rect x="${ROOT_X}" y="${rootY - 22}" width="${ROOT_W}" height="44" rx="22" class="map-root"/>
      <text x="${ROOT_X + ROOT_W / 2}" y="${rootY + 5}" text-anchor="middle" class="map-label strong">My trend map</text>${nodes}</svg>`;
  }

  function showDetail() {
    const it = ITEMS.find((i) => i.key === selected);
    if (!it) { detail.hidden = true; return; }
    const br = BRANCHES.find((b) => b.id === it.branch), m = mark(it.key);
    detail.hidden = false;
    detail.innerHTML = `
      <button class="map-close" aria-label="Close">×</button>
      <p class="map-kicker"><span class="map-dot" style="background:${br.color}"></span>${esc(br.label)}${it.tag ? " · " + esc(it.tag) : ""}</p>
      <h2>${esc(it.title)}</h2>
      <p class="muted">${it.weeks.length > 1 ? "Seen " + it.weeks.length + " weeks: " : "Seen "}${it.weeks.map(short).join(", ")}</p>
      ${it.detail ? `<p class="map-body">${esc(it.detail).replace(/\n\n/g, "</p><p class='map-body'>")}</p>` : ""}
      <div class="map-actions">
        <button data-act="starred">${m.starred ? "★ Starred" : "☆ Star"}</button>
        <button data-act="done">${m.done ? "✓ Done" : "Mark done"}</button>
      </div>
      <h3>Links <span class="muted">${it.links.length}</span></h3>
      ${it.links.length ? `<ul class="map-links">${it.links.map((l) => `<li><a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.label || host(l.url))}</a><span class="muted">${esc(host(l.url))}</span></li>`).join("")}</ul>` : `<p class="muted">No links yet</p>`}`;
  }

  canvas.addEventListener("click", (e) => {
    const leaf = e.target.closest(".map-leaf, .map-list-item"), branch = e.target.closest(".map-branch, .map-list-head");
    if (leaf) { selected = leaf.dataset.key; draw(); showDetail(); detail.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
    else if (branch) { const b = branch.dataset.branch; collapsed.has(b) ? collapsed.delete(b) : collapsed.add(b); draw(); }
  });
  canvas.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.closest(".map-leaf, .map-branch")) { e.preventDefault(); e.target.dispatchEvent(new MouseEvent("click", { bubbles: true })); }
  });
  detail.addEventListener("click", (e) => {
    if (e.target.closest(".map-close")) { selected = null; detail.hidden = true; draw(); return; }
    const act = e.target.closest("[data-act]")?.dataset.act;
    if (!act || !selected) return;
    marks[selected] = { ...mark(selected), [act]: !mark(selected)[act] };
    save(); draw(); showDetail();
  });
  for (const el of [search, weekSel, showSel]) el.addEventListener("input", draw);
  let lastWide = canvas.clientWidth >= 700;
  addEventListener("resize", () => { const wide = canvas.clientWidth >= 700; if (wide !== lastWide) { lastWide = wide; draw(); } });
  draw();
})();
