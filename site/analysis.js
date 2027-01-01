/* Berner Chorgerichtsmanuale — Auswertung: what is handed down, what the entries are about, when,
   who stands before the court, how it ends. Loaded by app.js on #/auswertung.
   Data: data/analysis.json (scripts/build_site.py, write_analysis). Counted are entries, not cases or
   persons: one matter can run over many entries. Everything was labelled by a language model on a
   machine reading. One hue for amounts; every chart is a table. */
window.TBAnalysis = (() => {
  "use strict";
  const BIN = 25, MIN = 20;     // years per period; below MIN entries no share is coloured
  let data = null;
  const step = (p) => (p <= 0 ? 0 : p < .02 ? 1 : p < .05 ? 2 : p < .1 ? 3 : p < .2 ? 4 : p < .4 ? 5 : 6);

  async function show(app, ctx, qs) {
    const { t, esc, num, json } = ctx;
    app.innerHTML = `<p class="loading">${esc(t("loading"))}</p>`;
    let A;
    try { if (!data) data = json("data/analysis.json"); A = await data; }
    catch (e) { data = null; app.innerHTML = `<p>${esc(t("error.load"))}: ${esc(e.message)}</p>`; return; }
    const pct = (x, d = 0) => (100 * x).toLocaleString(t("locale"), { minimumFractionDigits: d, maximumFractionDigits: d }) + " %";
    const years = A.totals.map((x) => x[0]), lo = Math.min(...years), hi = Math.max(...years);
    const q = new URLSearchParams(qs || "");
    const ui = { von: +q.get("von") || lo, bis: +q.get("bis") || hi, art: q.get("art") || "" };
    const none = A.sanctions.findIndex((s) => s.id === "unbekannt"), dim = A.offences.findIndex((o) => o.id === "unklar");

    app.innerHTML = `<div class="tban">
      <section class="intro"><h1>${esc(t("an.h1"))} <span class="badge proto">${esc(t("proto"))}</span></h1>
        <p>${esc(t("an.intro", { entries: num(A.entries.length) }))}</p>
        <details class="caveat"><summary>${esc(t("an.caveat.short"))}</summary><p>${esc(t("an.caveat"))}</p></details></section>
      <div class="anbar an-filters" role="group" aria-label="${esc(t("an.filters"))}">
        <label>${esc(t("an.from"))} <input type="number" id="an-von" min="${lo}" max="${hi}" value="${ui.von}"></label>
        <label>${esc(t("an.to"))} <input type="number" id="an-bis" min="${lo}" max="${hi}" value="${ui.bis}"></label>
        <label>${esc(t("an.kind"))} <select id="an-art"><option value="">${esc(t("an.all"))}</option>${A.kinds.map((k) => `<option value="${esc(k)}" ${k === ui.art ? "selected" : ""}>${esc(t("kind." + k))}</option>`).join("")}</select></label>
        <button type="button" class="linkish" id="an-reset">${esc(t("an.reset"))}</button>
        <button type="button" class="linkish" id="an-csv">${esc(t("an.csv"))}</button>
        <span class="muted small" id="an-n"></span>
      </div>
      <div id="an-body"></div></div>`;
    const $ = (id) => document.getElementById(id);
    let sets = new Map();       // number of a cell -> its entries
    const cell = (es) => { const i = sets.size; sets.set(i, es); return i; };

    function heat(rows, cols) {        // rows: [label, base entries]; cols: [label, test]
      return `<div class="scroll"><table class="mx"><thead><tr><th></th><th>${esc(t("an.n.col"))}</th>${cols.map((c) => `<th><span>${esc(c[0])}</span></th>`).join("")}</tr></thead>
        <tbody>${rows.map(([label, base]) => `<tr><th scope="row">${esc(label)}</th><td class="n">${num(base.length)}</td>${cols.map(([cl, test]) => {
          const b = base, es = b.filter(test), p = b.length ? es.length / b.length : 0;
          if (b.length < MIN) return `<td><button type="button" disabled title="${esc(t("an.few"))}">·</button></td>`;
          return `<td class="h${step(p)}"><button type="button" ${es.length ? `data-c="${cell(es)}"` : "disabled"} title="${esc(`${label}, ${cl}: ${pct(p, 1)} (${t("an.of", { k: num(es.length), n: num(b.length) })})`)}">${es.length ? Math.max(1, Math.round(100 * p)) : ""}</button></td>`;
        }).join("")}</tr>`).join("")}</tbody></table></div>`;
    }
    const bars = (rows, max, share) => `<div class="scroll"><table class="zrev"><tbody>${rows.map(([label, es, n]) => `<tr><th scope="row"><button type="button" class="linkish" data-c="${cell(es)}">${esc(label)}</button></th>
      <td title="${esc(label)}: ${num(es.length)}" style="width:62%"><span class="zbar"><i style="width:${(100 * es.length / max).toFixed(1)}%"></i></span> <span class="zval">${num(es.length)}</span></td>${share ? `<td class="muted" style="width:auto">${pct(es.length / n, 1)}</td>` : ""}</tr>`).join("")}</tbody></table></div>`;
    const card = (id, body) => `<section class="an-card" id="an-${id}"><h2>${esc(t(`an.${id}.h2`))}</h2><p class="small muted">${esc(t(`an.${id}.note`))}</p>${body}<div class="pick"></div></section>`;

    function draw() {
      sets = new Map();
      const all = A.entries.filter((e) => e[1] >= ui.von && e[1] <= ui.bis && (!ui.art || A.kinds[e[4]] === ui.art));
      $("an-n").textContent = t("an.n", { n: num(all.length) });
      const u = new URLSearchParams();
      if (ui.von !== lo) u.set("von", ui.von); if (ui.bis !== hi) u.set("bis", ui.bis); if (ui.art) u.set("art", ui.art);
      history.replaceState(null, "", location.pathname + location.search + "#/auswertung" + (u.toString() ? "?" + u : ""));
      if (!all.length) { $("an-body").innerHTML = `<p class="empty">${esc(t("an.none"))}</p>`; return; }
      const by = (list, f) => { const m = new Map(); for (const e of list) for (const k of [].concat(f(e))) { if (!m.has(k)) m.set(k, []); m.get(k).push(e); } return m; };
      const dec = [...by(all, (e) => Math.floor(e[1] / 10) * 10).entries()].sort((a, b) => a[0] - b[0]);
      const off = [...by(all, (e) => e[2]).entries()].filter(([o]) => o !== dim).sort((a, b) => b[1].length - a[1].length);
      const per = [...new Set(all.map((e) => Math.floor(e[1] / BIN) * BIN))].sort();
      const inPer = by(all, (e) => Math.floor(e[1] / BIN) * BIN);
      const known = all.filter((e) => !(e[3].length === 1 && e[3][0] === none));
      const knownSet = new Set(known);
      const san = [...by(known, (e) => e[3]).entries()].filter(([s]) => s !== none).sort((a, b) => b[1].length - a[1].length);
      const top = off.slice(0, 18), label = (o) => A.offences[o].label;
      const people = (es) => { const c = { k: [0, 0], b: [0, 0] }; for (const e of es) for (const [r, s] of e[8]) if (s !== "u") c[r ? "b" : "k"][+(s === "w")] += 1; return c; };
      const share = ([m, w]) => (m + w < MIN ? `<td class="muted">${esc(t("an.few"))}</td>` : `<td title="${esc(t("an.of", { k: num(w), n: num(m + w) }))}"><span class="zbar"><i style="width:${(100 * w / (m + w)).toFixed(1)}%"></i></span> <span class="zval">${pct(w / (m + w))}</span></td>`);
      // the share of a matter among all entries of the period (columns are the base)
      const zeit = `<div class="scroll"><table class="mx"><thead><tr><th></th>${per.map((p) => `<th><span>${p}–${p + BIN - 1}</span></th>`).join("")}</tr></thead><tbody>
        <tr><th scope="row" class="muted">${esc(t("an.n.col"))}</th>${per.map((p) => `<td class="n" style="text-align:center;padding:0">${num(inPer.get(p).length)}</td>`).join("")}</tr>
        ${top.map(([o]) => `<tr><th scope="row">${esc(label(o))}</th>${per.map((p) => {
          const b = inPer.get(p), es = b.filter((e) => e[2].includes(o)), s = es.length / b.length;
          if (b.length < MIN) return `<td><button type="button" disabled title="${esc(t("an.few"))}">·</button></td>`;
          return `<td class="h${step(s)}"><button type="button" ${es.length ? `data-c="${cell(es)}"` : "disabled"} title="${esc(`${label(o)}, ${p}–${p + BIN - 1}: ${pct(s, 1)} (${t("an.of", { k: num(es.length), n: num(b.length) })})`)}">${es.length ? Math.max(1, Math.round(100 * s)) : ""}</button></td>`;
        }).join("")}</tr>`).join("")}</tbody></table></div>`;
      $("an-body").innerHTML =
        card("ueb", bars(dec.map(([d, es]) => [t("facet.dec.label", { v: d }), es, all.length]), Math.max(...dec.map((x) => x[1].length)), false)) +
        card("was", bars(off.map(([o, es]) => [label(o), es, all.length]), off.length ? off[0][1].length : 1, true)) +
        card("zeit", zeit) +
        card("aus", heat([[t("an.aus.all"), known], ...top.map(([o, es]) => [label(o), es.filter((e) => knownSet.has(e))])], san.map(([s]) => [A.sanctions[s].label, (e) => e[3].includes(s)]))) +
        card("wer", `<div class="scroll"><table class="zrev"><thead><tr><th>${esc(t("an.col.off"))}</th><th>${esc(t("an.wer.k"))}</th><th>${esc(t("an.wer.b"))}</th></tr></thead><tbody>
          ${[[t("an.aus.all"), all], ...top.map(([o, es]) => [label(o), es])].map(([l, es]) => { const c = people(es); return `<tr><th scope="row">${esc(l)}</th>${share(c.k)}${share(c.b)}</tr>`; }).join("")}</tbody></table></div>`);
    }
    $("an-body").addEventListener("click", (ev) => {
      if (ev.target.closest("[data-close]")) { ev.target.closest(".pick").innerHTML = ""; return; }
      const b = ev.target.closest("[data-c]");
      if (!b) return;
      const es = sets.get(+b.dataset.c), box = b.closest(".an-card").querySelector(".pick");
      box.innerHTML = `<div class="an-picked"><h3>${esc(b.title || b.textContent)} <span class="muted small">${num(es.length)} ${esc(t("entry", null, es.length))}</span> <button type="button" class="linkish" data-close>${esc(t("an.close"))}</button></h3>
        <ul>${es.slice(0, 80).map((e) => `<li><a href="#/e/${encodeURIComponent(e[0])}/1">${esc(e[6] || e[0])}</a> <span class="muted small">${e[1]} · ${esc(A.volumes[e[5]])}</span></li>`).join("")}</ul>
        ${es.length > 80 ? `<p class="small muted">${esc(t("an.more", { n: num(es.length - 80) }))}</p>` : ""}</div>`;
      box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    const take = () => {
      const c = (v, d) => (v === "" || !Number.isFinite(+v) ? d : Math.min(hi, Math.max(lo, +v)));
      ui.von = c($("an-von").value, lo); ui.bis = Math.max(ui.von, c($("an-bis").value, hi)); ui.art = $("an-art").value;
      $("an-von").value = ui.von; $("an-bis").value = ui.bis; draw();
    };
    for (const id of ["an-von", "an-bis", "an-art"]) $(id).addEventListener("change", take);
    $("an-reset").addEventListener("click", () => { $("an-von").value = lo; $("an-bis").value = hi; $("an-art").value = ""; take(); });
    $("an-csv").addEventListener("click", () => {
      const f = (s) => `"${String(s ?? "").replace(/"/g, '""')}"`;
      const rows = A.entries.filter((e) => e[1] >= ui.von && e[1] <= ui.bis && (!ui.art || A.kinds[e[4]] === ui.art));
      const csv = "\ufeff" + ["id;jahr;band;titel;art;gegenstand;verfahren;ausgang", ...rows.map((e) => [e[0], e[1], A.volumes[e[5]], e[6], A.kinds[e[4]], e[2].map((o) => A.offences[o].id).join(","), e[7].map((o) => A.procedures[o].id).join(","), e[3].map((s) => A.sanctions[s].id).join(",")].map(f).join(";"))].join("\r\n");
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" })); a.download = "chorgericht_auswahl.csv"; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    });
    draw();
  }
  return { show };
})();
