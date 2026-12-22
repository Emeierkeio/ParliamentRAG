/* Pannelli riservati (/statistiche, /sistema): testata, indice, periodo, formati, classifiche e grafici in comune.
   Il periodo sta nell'indirizzo (?dal=…&al=…), così passa da un pannello all'altro e resta dopo un ricarico. */
(function () {
  const P = (window.P = {});
  const $ = (P.$ = (s, r = document) => r.querySelector(s));
  P.esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  P.num = (n, c = 0) => Number(n || 0).toLocaleString("it-IT", { maximumFractionDigits: c, minimumFractionDigits: c, useGrouping: "always" });
  P.usd = (n, c = 2) => Number(n || 0).toLocaleString("it-IT", { style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", minimumFractionDigits: c, maximumFractionDigits: c });
  P.gb = (b) => `${P.num(b / 1e9, 1)} GB`;
  P.data = (d, anno) => d ? new Date(String(d).length === 10 ? d + "T12:00:00" : d).toLocaleDateString("it-IT", { day: "numeric", month: "short", ...(anno ? { year: "numeric" } : {}) }) : "–";
  P.quando = (t) => t ? new Date(typeof t === "number" ? t * 1000 : t).toLocaleString("it-IT", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
  P.perc = (a, b) => b ? `${P.num(100 * a / b)}%` : "–";
  P.plurale = (n, uno, piu) => `${P.num(n)} ${n === 1 ? uno : piu}`;
  P.maiuscola = (t) => t.replace(/^./, (c) => c.toUpperCase());
  P.giorniFa = (n) => n <= 0 ? "oggi" : n === 1 ? "ieri" : `${P.num(n)} giorni fa`;
  P.durata = (s) => s == null ? "–" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${P.num(s / 3600, 1)} ore`;
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const piu = (s, n) => { const d = new Date(s + "T12:00:00"); d.setDate(d.getDate() + n); return iso(d); };
  P.oggi = () => iso(new Date());
  P.giorni = (dal, al) => { const c = []; for (let g = dal; g <= al; g = piu(g, 1)) c.push(g); return c; };

  /* ---------- testata: marchio, pannelli, tema, esci ---------- */
  P.testata = (attiva) => {
    const el = $("[data-testata]"); if (!el) return;
    const q = location.search;
    el.className = "testata";
    el.innerHTML = `<div class="barra"><a class="marchio" href="/"><svg viewBox="15 15 194 153" aria-hidden="true"><path d="M 35.91 139.73 A 81 81 0 1 1 188.09 139.73" fill="none" stroke="currentColor" stroke-width="32" stroke-linecap="round"/><circle cx="112" cy="146" r="22"/></svg>ParliamentRAG</a>
      <nav class="nav" aria-label="Pannelli">${[["statistiche", "Statistiche"], ["sistema", "Sistema"]].map(([k, t]) => `<a href="/${k}${q}"${k === attiva ? ' aria-current="page"' : ""}>${t}</a>`).join("")}</nav>
      <div class="pn-destra barra__dx"><button type="button" id="pn-tema" aria-label="Cambia tema">${document.documentElement.dataset.tono === "scuro" ? "Chiaro" : "Scuro"}</button><a href="/esci">Esci</a></div></div>`;
    $("#pn-tema").onclick = () => {
      const scuro = document.documentElement.dataset.tono !== "scuro", r = document.documentElement;
      if (scuro) { r.dataset.scelta = "netto"; r.dataset.tono = "scuro"; } else { r.dataset.scelta = "chiaro"; delete r.dataset.tono; }
      try { localStorage.setItem("parliamentrag-scelta", scuro ? "scuro" : "chiaro"); } catch { /* resta per questa pagina */ }
      $("#pn-tema").textContent = scuro ? "Chiaro" : "Scuro";
      P.ridisegna && P.ridisegna();
    };
  };

  /* ---------- indice delle sezioni: segue lo scorrimento ---------- */
  P.indice = () => {
    const nav = $("#pn-indice"), xs = [...document.querySelectorAll("main [data-sez]")]; if (!nav) return;
    nav.innerHTML = xs.map((x) => `<a href="#${x.id}">${P.esc(x.dataset.sez)}</a>`).join("");
    const alto = (x) => x.getBoundingClientRect().top;
    const segna = () => {
      const soglia = nav.getBoundingClientRect().bottom + 40, fondo = innerHeight + scrollY >= document.documentElement.scrollHeight - 4;
      const vista = fondo ? xs.at(-1) : xs.filter((x) => alto(x) <= soglia).filter((x, i, y) => alto(x) >= alto(y.at(-1)) - 4)[0] || xs[0];   // due affiancate: la prima
      nav.querySelectorAll("a").forEach((a) => {
        const si = a.hash === `#${vista.id}`; if (si === a.hasAttribute("aria-current")) return;
        a.toggleAttribute("aria-current", si); if (si) nav.scrollTo({ left: a.offsetLeft - 16, behavior: "smooth" });
      });
    };
    addEventListener("scroll", segna, { passive: true }); segna();
  };
  // i dati si rileggono ogni minuto: si riscrive solo ciò che è cambiato, e i dettagli aperti restano aperti
  P.metti = (sel, html) => {
    const el = typeof sel === "string" ? $(sel) : sel; if (!el || el._html === html) return el;
    const aperti = [...el.querySelectorAll("details[open][data-k]")].map((d) => d.dataset.k);
    el.innerHTML = el._html = html;
    el.querySelectorAll("details[data-k]").forEach((d) => { if (aperti.includes(d.dataset.k)) d.open = true; });
    return el;
  };
  P.dettagli = (k, titolo, corpo) => `<details class="pn-det" data-k="${P.esc(k)}"><summary>${titolo}</summary><div>${corpo}</div></details>`;

  /* ---------- schede: un riquadro, più elenchi ---------- */
  // P.schede("#dove", [["Siti", html], ["Canali", html]]): la scheda scelta resta dopo ogni rilettura
  const scelte = {};
  P.schede = (sel, xs) => {
    const el = $(sel), n = Math.min(scelte[sel] || 0, xs.length - 1), id = sel.slice(1);
    P.metti(el, `<div class="pn-schede" role="tablist">${xs.map(([t], i) => `<button type="button" role="tab" id="${id}-t${i}" aria-controls="${id}-p" aria-selected="${i === n}" tabindex="${i === n ? 0 : -1}" data-i="${i}">${t}</button>`).join("")}</div>
      <div role="tabpanel" id="${id}-p" aria-labelledby="${id}-t${n}">${xs[n][1]}</div>`);
    const vai = (i) => { scelte[sel] = i; P.schede(sel, xs); el.querySelector(`[data-i="${i}"]`).focus(); };
    el.querySelectorAll("[role=tab]").forEach((b) => {
      b.onclick = () => vai(+b.dataset.i);
      b.onkeydown = (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { e.preventDefault(); vai((+b.dataset.i + d + xs.length) % xs.length); } };
    });
  };

  /* ---------- periodo ---------- */
  const RAPIDI = [["oggi", "Oggi", 0, 0], ["ieri", "Ieri", 1, 1], ["7", "7 giorni", 6, 0], ["30", "30 giorni", 29, 0], ["90", "90 giorni", 89, 0], ["365", "12 mesi", 364, 0]];
  P.periodo = (el, predefinito, cambia) => {
    const q = new URLSearchParams(location.search), oggi = P.oggi();
    let al = q.get("al") || oggi, dal = q.get("dal") || piu(al, -(predefinito - 1));
    el.className = "periodo";
    el.innerHTML = `<div class="periodo__rapidi" role="group" aria-label="Periodo">${RAPIDI.map(([k, t]) => `<button type="button" data-k="${k}">${t}</button>`).join("")}</div>
      <div class="periodo__date"><label><span class="vh">Dal</span><input type="date" id="pn-dal" max="${oggi}"></label><span>–</span><label><span class="vh">Al</span><input type="date" id="pn-al" max="${oggi}"></label></div>`;
    const segna = () => {
      $("#pn-dal").value = dal; $("#pn-al").value = al;
      el.querySelectorAll("[data-k]").forEach((b) => { const r = RAPIDI.find((x) => x[0] === b.dataset.k); b.setAttribute("aria-pressed", String(piu(oggi, -r[2]) === dal && piu(oggi, -r[3]) === al)); });
      const u = new URLSearchParams({ dal, al }); history.replaceState(null, "", `${location.pathname}?${u}${P.filtri ? P.filtri() : ""}${location.hash}`);
      document.querySelectorAll(".testata .nav a").forEach((a) => { a.href = `${a.pathname}?${u}`; });
    };
    const vai = () => { segna(); cambia(dal, al); };
    el.querySelectorAll("[data-k]").forEach((b) => b.addEventListener("click", () => { const r = RAPIDI.find((x) => x[0] === b.dataset.k); dal = piu(oggi, -r[2]); al = piu(oggi, -r[3]); vai(); }));
    $("#pn-dal").addEventListener("change", (e) => { if (!e.target.value) return; dal = e.target.value; if (dal > al) al = dal; vai(); });
    $("#pn-al").addEventListener("change", (e) => { if (!e.target.value) return; al = e.target.value; if (al < dal) dal = al; vai(); });
    vai();
    return { get: () => ({ dal, al }), segna };
  };
  // «dal 3 al 5 nov», «oggi», «il 4 nov»
  P.descrivi = (dal, al) => dal === al ? (al === P.oggi() ? "oggi" : `il ${P.data(al, true)}`) : `dal ${P.data(dal)} al ${P.data(al, true)}`;

  /* ---------- dati: chi ha perso l'accesso torna alla pagina di login ---------- */
  P.leggi = async (url) => {
    const r = await fetch(url, { credentials: "same-origin" });
    if (r.status === 401) { location.href = `/accedi?dopo=${encodeURIComponent(location.pathname)}`; throw new Error("accesso scaduto"); }
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
  };

  /* ---------- scheletri: la forma di ciò che sta per arrivare, mentre i dati si caricano ---------- */
  // P.scheletro({ "#cifre": ["cifre", 6], "#giri": ["tabella", 5], "#db": ["righe", 4], "#macchina": ["barre", 3] })
  const riga = (classi = "") => `<i class="skel ${classi}"></i>`;
  const FORME = {
    cifre: (n) => `<div class="cifra pn-sk-cifra">${riga("pn-sk-etichetta")}${riga("pn-sk-numero")}${riga("pn-sk-nota")}</div>`.repeat(n),
    avvisi: (n) => `<li class="pn-sk-avviso">${riga()}</li>`.repeat(n),
    righe: (n) => `<div class="carica">${"<i></i>".repeat(n)}</div>`,
    barre: (n) => `<div class="pn-sk-barra">${riga("pn-sk-etichetta")}${riga("pn-sk-linea")}</div>`.repeat(n),
    tabella: (n) => `<div class="pn-sk-tab">${`<div>${riga().repeat(4)}</div>`.repeat(n)}</div>`,
    grafico: () => riga("pn-sk-grafico"),
    elenco: (n) => `<div class="pn-sk-el">${riga().repeat(n)}</div>`,
  };
  P.scheletro = (dove) => {
    for (const [sel, [forma, n]] of Object.entries(dove)) {
      const el = P.$(sel); if (!el) continue;
      el.innerHTML = FORME[forma](n || 3); el.dataset.scheletro = "1"; el.setAttribute("aria-hidden", "true");
    }
    document.querySelector("main")?.setAttribute("aria-busy", "true");
  };
  // a dati arrivati ogni blocco si ridisegna da solo: qui si toglie il segno; con `svuota` (errore) si tolgono anche le forme
  P.fineScheletro = (svuota) => {
    document.querySelectorAll("[data-scheletro]").forEach((el) => { if (svuota) el.innerHTML = ""; el._html = null; delete el.dataset.scheletro; el.removeAttribute("aria-hidden"); });
    document.querySelector("main")?.removeAttribute("aria-busy");
  };

  /* ---------- tabelle ---------- */
  // tab([["Passo"], ["Durata", "n"], ["Note", "lungo"]], righe di celle già in HTML)
  // oltre PER_PAGINA righe si impagina: nel documento c'è solo la pagina aperta, e il ridisegno ogni minuto non la cambia
  const PER_PAGINA = 10, pagine = new Map();
  const tabella = (testa, righe) => `<div class="scorri"><table><thead><tr>${testa.map(([t, c]) => `<th class="${c || ""}">${t}</th>`).join("")}</tr></thead><tbody>${righe.map((r) => `<tr>${r.map((v, i) => `<td class="${testa[i][1] || ""}">${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const pagina = (t) => {
    const totale = Math.ceil(t.righe.length / PER_PAGINA);
    t.n = Math.min(t.n, totale - 1);
    return tabella(t.testa, t.righe.slice(t.n * PER_PAGINA, (t.n + 1) * PER_PAGINA))
      + `<nav class="pagine" aria-label="Pagine della tabella"><button class="mostra" data-vai="-1"${t.n ? "" : " disabled"}>Precedenti</button>`
      + `<span>Pagina ${t.n + 1} di ${totale} · ${t.righe.length} righe</span><button class="mostra" data-vai="1"${t.n < totale - 1 ? "" : " disabled"}>Successive</button></nav>`;
  };
  P.tab = (testa, righe, vuoto = "Nessun dato nel periodo.") => {
    if (!righe.length) return `<p class="vuoto">${vuoto}</p>`;
    if (righe.length <= PER_PAGINA) return tabella(testa, righe);
    const chiave = `${testa.map(([t]) => t).join("|")}|${righe.length}`;     // cambia col periodo: si riparte dalla prima pagina
    const t = pagine.get(chiave) || { n: 0 };
    pagine.set(chiave, Object.assign(t, { testa, righe }));
    return `<div data-tabella="${P.esc(chiave)}">${pagina(t)}</div>`;
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-vai]"), box = b?.closest("[data-tabella]"), t = box && pagine.get(box.dataset.tabella);
    if (!t) return;
    t.n += Number(b.dataset.vai);
    box.innerHTML = pagina(t);
    box.querySelector(`[data-vai="${b.dataset.vai}"]:not([disabled])`)?.focus();
  });
  // classifica: nome sulla barra, poi le colonne. col = [[titolo, (r) => cella], …]; valore = (r) => lunghezza della barra;
  // con `filtro` (nome della dimensione) ogni riga è un pulsante che filtra tutta la pagina. Oltre 8 righe, «Mostra tutte»
  const aperte = new Set();
  P.classifica = (k, righe, col, { valore, nome = (r) => r.voce, sotto, filtro, testa = "", n = 8 }) => {
    if (!righe?.length) return '<p class="vuoto">Nessun dato nel periodo.</p>';
    const max = Math.max(...righe.map(valore)) || 1, tutte = aperte.has(k), vedi = tutte ? righe : righe.slice(0, n);
    return `<table class="cl"><thead><tr><th>${testa}</th>${col.map(([t]) => `<th class="n">${t}</th>`).join("")}</tr></thead><tbody>${vedi.map((r) => {
      const t = P.esc(nome(r)), s = sotto ? `<small>${P.esc(sotto(r))}</small>` : "", barra = `<i style="width:${Math.max(.6, 100 * valore(r) / max).toFixed(1)}%"></i>`;
      return `<tr><td class="cl-voce">${filtro ? `<button type="button" data-filtro="${filtro}" data-valore="${P.esc(r.voce)}" title="Mostra solo: ${t}">${barra}<span>${t}${s}</span></button>` : `<div title="${t}">${barra}<span>${t}${s}</span></div>`}</td>${col.map(([, f]) => `<td class="n">${f(r)}</td>`).join("")}</tr>`; }).join("")}</tbody></table>`
      + (righe.length > n ? `<button type="button" class="mostra" data-tutte="${k}">${tutte ? "Mostra meno" : `Mostra tutte (${righe.length})`}</button>` : "");
  };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tutte]"); if (!b) return;
    const k = b.dataset.tutte; aperte.has(k) ? aperte.delete(k) : aperte.add(k);
    P.ridisegna && P.ridisegna(); $(`[data-tutte="${k}"]`)?.focus({ preventScroll: true });
  });
  P.stato = (s, t) => `<span class="stato ${s}">${P.esc(t)}</span>`;

  /* ---------- barra a segmenti: un intero e le sue parti ---------- */
  P.segmenti = (parti, unita) => {
    const tot = parti.reduce((a, p) => a + p.v, 0); if (!tot) return '<p class="vuoto">Nessun dato nel periodo.</p>';
    const nome = (p) => `${p.nome}: ${P.num(p.v)} ${unita}, ${P.perc(p.v, tot)}`;
    return `<div class="pn-seg" role="img" aria-label="${P.esc(parti.map(nome).join("; "))}">${parti.filter((p) => p.v).map((p) => `<i style="flex:${p.v};background:${p.colore}" data-tip="${P.esc(nome(p))}"></i>`).join("")}</div>
      <ul class="pn-seg-leg">${parti.map((p) => `<li><i style="background:${p.colore}"></i>${P.esc(p.nome)} <b>${P.perc(p.v, tot)}</b></li>`).join("")}</ul>`;
  };
  // la linea piccola di una cifra: solo la forma, senza assi
  P.scintilla = (v) => {
    if (v.length < 3) return "";
    const max = Math.max(...v) || 1, x = (i) => 2 + 96 * i / (v.length - 1), y = (n) => 26 - 23 * n / max;
    return `<svg class="scintilla" viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true"><path d="M${v.map((n, i) => `${x(i).toFixed(1)} ${y(n).toFixed(1)}`).join("L")}" vector-effect="non-scaling-stroke"/></svg>`;
  };

  /* ---------- fumetto: uno solo, per grafici e celle con data-tip ---------- */
  const fumetto = document.createElement("div"); fumetto.className = "fumetto"; fumetto.hidden = true;
  document.addEventListener("DOMContentLoaded", () => document.body.appendChild(fumetto));
  const mostra = (html, x, y) => {
    fumetto.innerHTML = html; fumetto.hidden = false;
    fumetto.style.left = `${Math.max(8, Math.min(x + 14, innerWidth - fumetto.offsetWidth - 8))}px`;
    fumetto.style.top = `${y - fumetto.offsetHeight - 12 < 8 ? y + 18 : y - fumetto.offsetHeight - 12}px`;
  };
  const via = () => { fumetto.hidden = true; };
  const suTip = (e) => { const t = e.target.closest?.("[data-tip]"); if (t) mostra(P.esc(t.dataset.tip).replace(/\n/g, "<br>"), e.clientX, e.clientY); else if (!e.target.closest?.(".grafico svg")) via(); };
  document.addEventListener("pointermove", suTip); document.addEventListener("pointerdown", suTip);
  addEventListener("scroll", via, { passive: true });

  /* ---------- grafico a colonne ---------- */
  // colonne: [{k, etichetta, titolo, parziale}]; serie: [{nome, colore, v: (k) => numero}], impilate; linea: una serie di confronto;
  // soglia: {v, nome}; formato: numeri dell'asse e del fumetto; picco: scrive il valore sulla colonna più alta
  P.colonne = (el, { colonne, serie, linea, soglia, formato = P.num, picco, nome }) => {
    if (typeof el === "string") el = $(el);
    let svg = el.querySelector("svg"); if (!svg) { el.innerHTML = '<svg tabindex="0" role="img"></svg>'; svg = el.firstChild; }
    const W = el.clientWidth || 900, H = el.clientHeight || 240, tot = (k) => serie.reduce((a, s) => a + (s.v(k) || 0), 0);
    const picchi = colonne.map((c) => tot(c.k)), cima = Math.max(...picchi, 0);
    let max = Math.max(cima, ...(linea ? colonne.map((c) => linea.v(c.k) || 0) : [0]), soglia?.dentro ? soglia.v : 0);
    let passo = (() => { const g = max / 4 || 1, e = 10 ** Math.floor(Math.log10(g)), f = g / e; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * e; })();
    if (formato === P.num) passo = Math.max(1, Math.ceil(passo));      // si contano persone e domande: niente mezzi
    max = Math.max(passo, Math.ceil(max / passo) * passo);
    const L = 12 + 7 * Math.max(...[max, passo].map((v) => String(formato(v)).length)), R = 4, T = 22, B = 26;
    const lw = (W - L - R) / Math.max(1, colonne.length), x = (i) => L + i * lw, y = (v) => H - B - v * (H - T - B) / max, bw = Math.max(2, Math.min(24, lw - 2));
    let s = "";
    for (let v = 0; v <= max + 1e-9; v += passo) s += `<line class="${v ? "riga-y" : "asse"}" x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${formato(v)}</text>`;
    colonne.forEach((c, i) => {
      let base = 0, g = `<rect class="sfondo" x="${x(i)}" y="${T}" width="${lw}" height="${H - T - B}"/>`;
      const parti = serie.map((q) => [q, q.v(c.k) || 0]).filter(([, v]) => v > 0);
      parti.forEach(([q, v], j) => {
        const a = y(base + v), h = Math.max(1, y(base) - a - (j ? 2 : 0)), X = x(i) + (lw - bw) / 2, r = j === parti.length - 1 ? Math.min(4, bw / 2, h) : 0;
        g += `<path d="M${X} ${a + h}V${a + r}q0 ${-r} ${r} ${-r}h${bw - 2 * r}q${r} 0 ${r} ${r}V${a + h}z" fill="${q.colore}"${c.parziale ? ' opacity=".5"' : ""}/>`; base += v;
      });
      s += `<g class="col" data-i="${i}">${g}</g>`;
    });
    if (linea) { const p = colonne.map((c, i) => [linea.v(c.k), i]).filter(([v]) => v != null); if (p.length) s += `<path class="linea" d="M${p.map(([v, i]) => `${x(i) + lw / 2} ${y(v)}`).join("L")}"/>`; }
    if (soglia && soglia.v <= max) s += `<line class="soglia" x1="${L}" x2="${W - R}" y1="${y(soglia.v)}" y2="${y(soglia.v)}"/><text x="${W - R}" y="${y(soglia.v) - 6}" text-anchor="end">${P.esc(soglia.nome)}</text>`;
    if (picco && cima) { const i = picchi.indexOf(cima); s += `<text class="picco" x="${Math.max(L + 14, Math.min(W - 16, x(i) + lw / 2))}" y="${y(cima) - 7}" text-anchor="middle">${formato(cima)}</text>`; }
    const ogni = Math.ceil(colonne.length / Math.max(2, Math.floor((W - L) / 66)));
    colonne.forEach((c, i) => { if (i % ogni === 0) s += `<text x="${x(i) + lw / 2}" y="${H - 8}" text-anchor="${i === 0 && lw < 40 ? "start" : "middle"}">${P.esc(c.etichetta)}</text>`; });
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`); svg.setAttribute("aria-label", `${nome || "Grafico"}. Con le frecce si leggono i valori.`); svg.innerHTML = s;
    let scelta = -1;
    const apri = (i, cx, cy) => {
      const c = colonne[i]; scelta = i;
      svg.querySelectorAll(".col").forEach((g) => g.classList.toggle("su", +g.dataset.i === i));
      const righe = [...serie, ...(linea ? [linea] : [])].map((q) => `<span><i style="background:${q.colore}"></i>${P.esc(q.nome)}</span><b>${formato(q.v(c.k) || 0)}</b>`).join("");
      mostra(`<strong>${P.esc(c.titolo || c.etichetta)}</strong><div class="fum-r">${righe}${serie.length > 1 ? `<span>Totale</span><b>${formato(tot(c.k))}</b>` : ""}</div>`, cx, cy);
    };
    const chiudi = () => { via(); scelta = -1; svg.querySelectorAll(".su").forEach((g) => g.classList.remove("su")); };
    svg.onpointermove = svg.onpointerdown = (ev) => { const i = Math.floor((ev.clientX - svg.getBoundingClientRect().left - L) / lw); if (i >= 0 && i < colonne.length) apri(i, ev.clientX, ev.clientY); else chiudi(); };
    svg.onpointerleave = (e) => { if (e.pointerType === "mouse") chiudi(); }; svg.onblur = chiudi;
    svg.onkeydown = (e) => {
      const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (e.key === "Escape") return chiudi(); if (!d) return;
      e.preventDefault(); const i = Math.max(0, Math.min(colonne.length - 1, scelta < 0 ? (d > 0 ? 0 : colonne.length - 1) : scelta + d)), r = svg.getBoundingClientRect();
      apri(i, r.left + x(i) + lw / 2, r.top + y(tot(colonne[i].k)));
    };
  };
  P.legenda = (serie) => `<div class="pn-legenda">${serie.map((s) => `<span><i class="${s.linea ? "l" : ""}" style="background:${s.colore}"></i>${P.esc(s.nome)}</span>`).join("")}</div>`;
})();
