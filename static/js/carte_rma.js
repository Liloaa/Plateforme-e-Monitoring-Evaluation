/* Carte RMA (24 régions / districts, SVG sans service extérieur) et courbe mensuelle.
 * Utilisées par l'écran RMA et par le tableau de bord public. */
window.carteRMA = function (svg, bulle, donnees, urlGeo, options) {
  function placerBulle(ev) {
    const cadre = svg.parentElement.getBoundingClientRect();
    bulle.style.display = "block";
    const x = ev.clientX - cadre.left;
    const y = ev.clientY - cadre.top;
    const largeur = bulle.offsetWidth;
    const hauteur = bulle.offsetHeight;
    bulle.style.left = Math.max(4, x + largeur + 16 > cadre.width ? x - largeur - 12 : x + 12) + "px";
    bulle.style.top = Math.max(4, y + hauteur + 16 > cadre.height ? y - hauteur - 12 : y + 12) + "px";
  }
  options = options || {};
  const palette = { rouge: "#FF0000", jaune: "#FFC000", bleu: "#0070C0", vert: "#00B050" };
  const couleur = v => {
    if (v == null) return "#e9ecef";
    const cle = v < 30 ? "rouge" : v < 60 ? "jaune" : v <= 95 ? "bleu" : "vert";
    return !donnees.couleur || donnees.couleur === cle ? palette[cle] : "#e9ecef";
  };
  const fr = v => v === null || v === undefined ? "—" : v.toLocaleString("fr-FR", {maximumFractionDigits: 1}) + " %";
  const texte = document.createElement("span");
  const echapper = valeur => {
    texte.textContent = valeur;
    return texte.innerHTML;
  };
  const NS = "http://www.w3.org/2000/svg";
  let vue = donnees.region ? "districts" : "regions";
  // Sans rechargement de la page si navigation_ajax.js est chargé, sinon navigation classique.
  const aller = u => (window.emeAller ? window.emeAller(u) : (location.href = u));

  fetch(urlGeo).then(r => r.json()).then(geo => {
    if (donnees.district) return carteCommunes(geo);
    let feats = geo.features;
    if (donnees.region) feats = feats.filter(f => f.properties.region === donnees.region);
    // Projection équirectangulaire corrigée de la latitude, ajustée à la zone affichée.
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    feats.forEach(f => f.geometry.coordinates.forEach(p => p[0].forEach(([x, y]) => {
      minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); })));
    const k = Math.cos(((minY + maxY) / 2) * Math.PI / 180);
    const l = 400, h = 600, marge = 8;
    const echelle = Math.min((l - 2 * marge) / ((maxX - minX) * k), (h - 2 * marge) / (maxY - minY));
    svg.setAttribute("viewBox", `0 0 ${l} ${(maxY - minY) * echelle + 2 * marge}`);
    const dx = (l - (maxX - minX) * k * echelle) / 2;
    const proj = ([x, y]) => [dx + (x - minX) * k * echelle, marge + (maxY - y) * echelle];
    const chemin = g => g.coordinates.map(poly => poly.map(ring => "M" + ring.map(p => proj(p).map(n => n.toFixed(1)).join(",")).join("L") + "Z").join("")).join("");
    const D = {}; feats.forEach(f => D[f.properties.pcode] = chemin(f.geometry));
    const parRegion = {}; feats.forEach(f => (parRegion[f.properties.region] = parRegion[f.properties.region] || []).push(f.properties.pcode));
    const nouveau = (tag, attrs, parent) => { const e = document.createElementNS(NS, tag);
      Object.entries(attrs).forEach(([a, v]) => e.setAttribute(a, v)); (parent || svg).appendChild(e); return e; };

    // Vue « Régions » : pour chaque région, ses districts avec un trait épais, puis les mêmes districts
    // remplis par-dessus : les traits intérieurs sont recouverts, seul le pourtour de la région reste.
    const coucheRegions = nouveau("g", {});
    const zonesRegion = [];
    Object.entries(parRegion).forEach(([region, pcs]) => {
      const g = nouveau("g", {}, coucheRegions);
      pcs.forEach(pc => nouveau("path", {d: D[pc], fill: "#fff", stroke: "#fff", "stroke-width": 2.2, "stroke-linejoin": "round", "pointer-events": "none"}, g));
      pcs.forEach(pc => { const z = nouveau("path", {d: D[pc], stroke: "none", cursor: "pointer"}, g);
        z.dataset.region = region; z.dataset.district = pc; zonesRegion.push(z); });
    });
    // Contour de la région survolée (même principe, au-dessus de tout).
    const survol = nouveau("g", {"pointer-events": "none"});

    // Vue « Districts » : chaque district avec un trait fin.
    const coucheDistricts = nouveau("g", {});
    const zonesDistrict = feats.map(f => { const z = nouveau("path", {d: D[f.properties.pcode], stroke: "#fff", "stroke-width": .6, cursor: "pointer"}, coucheDistricts);
      z.dataset.region = f.properties.region; z.dataset.district = f.properties.pcode; return z; });
    // District sans contour dans geoBoundaries (Antanimora Atsimo) : un cercle à son chef-lieu.
    const avecContour = new Set(feats.map(f => f.properties.pcode));
    Object.entries(donnees.districts).forEach(([pc, d]) => {
      if (avecContour.has(pc) || d.x === null || (donnees.region && d.region !== donnees.region)) return;
      const [cx, cy] = proj([d.x, d.y]);
      const c = nouveau("circle", {cx, cy, r: 5, stroke: "#191919", "stroke-width": 1, cursor: "pointer"}, coucheDistricts);
      c.dataset.district = pc; c.dataset.region = d.region; zonesDistrict.push(c);
    });

    const info = el => vue === "regions" ? donnees.regions[el.dataset.region] : donnees.districts[el.dataset.district];
    function peindre() {
      zonesRegion.forEach(z => z.setAttribute("fill", couleur((donnees.regions[z.dataset.region] || {}).c)));
      zonesDistrict.forEach(z => z.setAttribute("fill", couleur((donnees.districts[z.dataset.district] || {}).c)));
      coucheRegions.style.display = vue === "regions" ? "" : "none";
      coucheDistricts.style.display = vue === "regions" ? "none" : "";
      const t = document.getElementById("titre-niveau"); if (t) t.textContent = vue === "regions" ? "région" : "district";
    }
    function surligner(el) {
      survol.innerHTML = "";
      const pcs = vue === "regions" ? parRegion[el.dataset.region] : [el.dataset.district];
      const fill = el.getAttribute("fill");
      pcs.forEach(pc => D[pc] && nouveau("path", {d: D[pc], fill, stroke: "#191919", "stroke-width": 3, "stroke-linejoin": "round"}, survol));
      pcs.forEach(pc => D[pc] && nouveau("path", {d: D[pc], fill, stroke: "none"}, survol));
    }
    peindre();
    [...zonesRegion, ...zonesDistrict].forEach(el => {
      el.addEventListener("mousemove", e => {
        const d = info(el); if (!d) return;
        if (!survol.dataset.cle || survol.dataset.cle !== (el.dataset.region + el.dataset.district + vue)) {
          survol.dataset.cle = el.dataset.region + el.dataset.district + vue; surligner(el); }
        bulle.innerHTML = `<strong>${echapper(d.nom)}</strong><br>Complétude : ${fr(d.c)}<br>Promptitude : ${fr(d.p)}<br>` +
          `<span class="text-muted">${(d.recu || 0).toLocaleString("fr-FR")} reçus / ${(d.attendu || 0).toLocaleString("fr-FR")} attendus</span>`;
        placerBulle(e);
      });
      el.addEventListener("mouseleave", () => { bulle.style.display = "none"; survol.innerHTML = ""; survol.dataset.cle = ""; });
      el.addEventListener("click", () => {
        if (!options.cliquable) return;
        const u = new URL(location.href);
        if (donnees.region) { u.searchParams.set("district", el.dataset.district); }  // descente vers les communes
        else { u.searchParams.set("region", el.dataset.region); }
        aller(u);
      });
    });
    document.querySelectorAll("[data-vue]").forEach(b => b.addEventListener("click", () => {
      vue = b.dataset.vue;
      document.querySelectorAll("[data-vue]").forEach(x => {
        x.classList.toggle("active", x === b);
        x.setAttribute("aria-pressed", String(x === b));
      });
      peindre();
    }));
  });

  // V2 : vue d'un district. Contour du district et un point par commune (coordonnées du découpage OCHA),
  // couleur = complétude, taille = nombre de rapports attendus. Les fokontany n'ont pas de coordonnées :
  // ils sont listés sous la carte quand on choisit une commune.
  // Vues district et commune : contours OCHA (static/geo/communes/<district>.geojson et fokontany/<commune>.geojson,
  // préparés par « manage.py preparer_contours »). Si un fichier manque, repli sur les points GPS (ancienne vue).
  function carteCommunes(geo) {
    const base = urlGeo.replace(/districts\.geojson.*$/, "");
    const lire = u => fetch(u).then(r => (r.ok ? r.json() : null)).catch(() => null);
    Promise.all([lire(`${base}communes/${donnees.district}.geojson`),
                 donnees.commune ? lire(`${base}fokontany/${donnees.commune}.geojson`) : Promise.resolve(null)])
      .then(([communes, fokontany]) => {
        if (communes && (!donnees.commune || fokontany)) contours(geo, communes, fokontany);
        else points(geo);
      });
  }

  function cadre(anneaux, marge) {
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    anneaux.forEach(r => r.forEach(([x, y]) => { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); }));
    const mx = (maxX - minX) * marge, my = (maxY - minY) * marge;
    minX -= mx; maxX += mx; minY -= my; maxY += my;
    const k = Math.cos(((minY + maxY) / 2) * Math.PI / 180), l = 400, h = 520, m = 12;
    const e = Math.min((l - 2 * m) / Math.max((maxX - minX) * k, 1e-6), (h - 2 * m) / Math.max(maxY - minY, 1e-6));
    svg.setAttribute("viewBox", `0 0 ${l} ${(maxY - minY) * e + 2 * m}`);
    const dx = (l - (maxX - minX) * k * e) / 2;
    return ([x, y]) => [dx + (x - minX) * k * e, m + (maxY - y) * e];
  }
  const anneauxDe = f => f.geometry.coordinates.flat();
  const chemin = (f, proj) => f.geometry.coordinates.map(poly => poly.map(ring =>
    "M" + ring.map(p => proj(p).map(n => n.toFixed(1)).join(",")).join("L") + "Z").join("")).join("");
  function element(tag, attrs) {
    const el = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([a, v]) => el.setAttribute(a, v)); svg.appendChild(el); return el;
  }
  function bulleSur(el, html) {
    el.addEventListener("mousemove", ev => {
      bulle.innerHTML = html;
      placerBulle(ev);
    });
    el.addEventListener("mouseleave", () => { bulle.style.display = "none"; });
  }
  const chiffres = (nom, c, quoi) => `<strong>${echapper(nom)}</strong>${quoi ? " (" + quoi + ")" : ""}<br>` + (c && c.attendu
    ? `Complétude : ${fr(c.c)}<br>Promptitude : ${fr(c.p)}<br><span class="text-muted">${(c.recu || 0).toLocaleString("fr-FR")} reçus / ${c.attendu.toLocaleString("fr-FR")} attendus</span>`
    : `<span class="text-muted">Aucun rapport attendu sur la période</span>`);
  const versCommune = pc => { if (!options.cliquable) return; const u = new URL(location.href); u.searchParams.set("commune", pc); aller(u); };

  function contours(geo, communes, fokontany) {
    if (!fokontany) {
      // Vue district : chaque commune colorée selon sa complétude.
      const proj = cadre(communes.features.flatMap(anneauxDe), 0.02);
      communes.features.forEach(f => {
        const pc = f.properties.pcode, c = donnees.communes[pc];
        const el = element("path", {d: chemin(f, proj), fill: couleur(c && c.attendu ? c.c : null), stroke: "#fff",
                                    "stroke-width": 0.8, "stroke-linejoin": "round", cursor: options.cliquable ? "pointer" : "default"});
        bulleSur(el, chiffres(c ? c.nom : f.properties.nom, c, "commune") + (options.cliquable ? `<br><span class="text-muted">Cliquer : ses fokontany</span>` : ""));
        el.addEventListener("click", () => versCommune(pc));
        el.addEventListener("mouseenter", () => el.setAttribute("stroke", "#191919"));
        el.addEventListener("mouseleave", () => el.setAttribute("stroke", "#fff"));
      });
      return;
    }
    // Vue commune : ses fokontany colorés, les communes voisines en gris (cliquables).
    const choisie = communes.features.find(f => f.properties.pcode === donnees.commune);
    const proj = cadre(fokontany.features.flatMap(anneauxDe), 0.12);
    communes.features.filter(f => f !== choisie).forEach(f => {
      const pc = f.properties.pcode, c = donnees.communes[pc];
      const el = element("path", {d: chemin(f, proj), fill: "#f1f3f5", stroke: "#ced4da", "stroke-width": 0.8, cursor: options.cliquable ? "pointer" : "default"});
      bulleSur(el, chiffres(c ? c.nom : f.properties.nom, c, "commune voisine") + (options.cliquable ? `<br><span class="text-muted">Cliquer : y aller</span>` : ""));
      el.addEventListener("click", () => versCommune(pc));
    });
    const parPcode = {};
    (donnees.fokontany || []).forEach(x => { if (x.pcode) parPcode[x.pcode] = x; });
    fokontany.features.forEach(f => {
      const x = parPcode[f.properties.pcode];
      const el = element("path", {d: chemin(f, proj), fill: x ? couleur(x.attendu ? x.c : null) : "#e9ecef", stroke: "#fff", "stroke-width": 0.7,
                                  "stroke-linejoin": "round"});
      bulleSur(el, x ? chiffres(x.nom, x, "fokontany") + (x.approche ? `<br><span class="text-muted">Rapproché par un nom proche : ${echapper(f.properties.nom)}</span>` : "")
                     : `<strong>${echapper(f.properties.nom)}</strong> (fokontany)<br><span class="text-muted">Aucun RMA rattaché à ce fokontany</span>`);
      el.addEventListener("mouseenter", () => el.setAttribute("stroke", "#191919"));
      el.addEventListener("mouseleave", () => el.setAttribute("stroke", "#fff"));
    });
    if (choisie) element("path", {d: chemin(choisie, proj), fill: "none", stroke: "#191919", "stroke-width": 1.6, "pointer-events": "none"});
    const c = donnees.communes[donnees.commune];
    if (c && c.x !== null) {
      const [cx, cy] = proj([c.x, c.y]);
      bulleSur(element("rect", {x: cx - 4, y: cy - 4, width: 8, height: 8, fill: "#fff", stroke: "#191919", "stroke-width": 1.6,
                                transform: `rotate(45 ${cx} ${cy})`}), `<strong>${echapper(c.nom)}</strong> (chef-lieu de commune)`);
    }
  }

  function points(geo) {
    const f = geo.features.find(x => x.properties.pcode === donnees.district);
    const pts = Object.entries(donnees.communes).filter(([, c]) => c.x !== null);
    const fkt = (donnees.fokontany || []);
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
    const etendre = ([x, y]) => { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); };
    if (fkt.length) {
      // Vue commune : cadrage sur ses fokontany (et le chef-lieu), avec une marge.
      fkt.forEach(p => etendre([p.x, p.y]));
      const c = donnees.communes[donnees.commune]; if (c && c.x !== null) etendre([c.x, c.y]);
      const mx = Math.max((maxX - minX) * .15, .02), my = Math.max((maxY - minY) * .15, .02);
      minX -= mx; maxX += mx; minY -= my; maxY += my;
    } else {
      if (f) f.geometry.coordinates.forEach(p => p[0].forEach(etendre));
      pts.forEach(([, c]) => etendre([c.x, c.y]));
    }
    if (minX > maxX) return;
    const k = Math.cos(((minY + maxY) / 2) * Math.PI / 180), l = 400, h = 520, m = 18;
    const e = Math.min((l - 2 * m) / Math.max((maxX - minX) * k, 1e-6), (h - 2 * m) / Math.max(maxY - minY, 1e-6));
    svg.setAttribute("viewBox", `0 0 ${l} ${(maxY - minY) * e + 2 * m}`);
    const dx = (l - (maxX - minX) * k * e) / 2;
    const proj = ([x, y]) => [dx + (x - minX) * k * e, m + (maxY - y) * e];
    const nouveau = (tag, attrs) => { const el = document.createElementNS(NS, tag);
      Object.entries(attrs).forEach(([a, v]) => el.setAttribute(a, v)); svg.appendChild(el); return el; };
    if (f) nouveau("path", {d: f.geometry.coordinates.map(poly => poly.map(ring => "M" + ring.map(p => proj(p).map(n => n.toFixed(1)).join(",")).join("L") + "Z").join("")).join(""),
                            fill: "#f1f3f5", stroke: "#adb5bd", "stroke-width": 1.2});
    if (fkt.length) {
      const bulleSur = (el, html) => {
        el.addEventListener("mousemove", ev => {
          bulle.innerHTML = html;
          placerBulle(ev);
        });
        el.addEventListener("mouseleave", () => { bulle.style.display = "none"; });
      };
      // Communes voisines en gris, chef-lieu de la commune choisie en losange, fokontany en couleur.
      pts.filter(([pc]) => pc !== donnees.commune).forEach(([, c]) => {
        const [cx, cy] = proj([c.x, c.y]); bulleSur(nouveau("circle", {cx, cy, r: 3, fill: "#adb5bd"}), `<strong>${echapper(c.nom)}</strong>`);
      });
      const maxF = Math.max(1, ...fkt.map(p => p.attendu || 0));
      fkt.slice().sort((a, b) => (b.attendu || 0) - (a.attendu || 0)).forEach(p => {
        const [cx, cy] = proj([p.x, p.y]);
        const el = nouveau("circle", {cx, cy, r: p.attendu ? 4 + 6 * Math.sqrt(p.attendu / maxF) : 3, fill: couleur(p.attendu ? p.c : null),
                                      stroke: "#191919", "stroke-width": p.approche ? 1 : 0.6, "stroke-dasharray": p.approche ? "2 1.5" : "none"});
        bulleSur(el, `<strong>${echapper(p.nom)}</strong> (fokontany)<br>Complétude : ${fr(p.c)}<br>Promptitude : ${fr(p.p)}<br>` +
          `<span class="text-muted">${p.recu} reçus / ${p.attendu} attendus${p.approche ? "<br>Position approchée (nom proche)" : ""}</span>`);
      });
      const c = donnees.communes[donnees.commune];
      if (c && c.x !== null) {
        const [cx, cy] = proj([c.x, c.y]);
        bulleSur(nouveau("rect", {x: cx - 5, y: cy - 5, width: 10, height: 10, fill: "#fff", stroke: "#191919", "stroke-width": 2,
                                  transform: `rotate(45 ${cx} ${cy})`}), `<strong>${echapper(c.nom)}</strong> (chef-lieu de commune)`);
      }
      return;
    }
    const maxAtt = Math.max(1, ...pts.map(([, c]) => c.attendu || 0));
    pts.sort((a, b) => (b[1].attendu || 0) - (a[1].attendu || 0)).forEach(([pc, c]) => {
      const [cx, cy] = proj([c.x, c.y]);
      const r = c.attendu ? 4 + 10 * Math.sqrt(c.attendu / maxAtt) : 3;
      const choisie = pc === donnees.commune;
      const rond = nouveau("circle", {cx, cy, r, fill: couleur(c.attendu ? c.c : null), stroke: choisie ? "#191919" : "#fff",
                                      "stroke-width": choisie ? 3 : 1.2, cursor: "pointer"});
      rond.addEventListener("mousemove", ev => {
        bulle.innerHTML = `<strong>${echapper(c.nom)}</strong><br>Complétude : ${fr(c.c)}<br>Promptitude : ${fr(c.p)}<br>` +
          `<span class="text-muted">${(c.recu || 0).toLocaleString("fr-FR")} reçus / ${(c.attendu || 0).toLocaleString("fr-FR")} attendus</span>`;
        placerBulle(ev);
      });
      rond.addEventListener("mouseleave", () => { bulle.style.display = "none"; });
      rond.addEventListener("click", () => {
        if (!options.cliquable) return;
        const u = new URL(location.href); u.searchParams.set("commune", pc); aller(u);
      });
    });
  }
};

window.courbeRMA = function (canvas, courbe) {
  const fr = v => v === null || v === undefined ? "—" : v.toLocaleString("fr-FR", {maximumFractionDigits: 1}) + " %";
  {
    new Chart(canvas, {
      type: "line",
      data: { labels: courbe.libelles, datasets: [
        { label: "Complétude", data: courbe.completude, borderColor: "#257de0", backgroundColor: "#257de0", borderWidth: 2, pointRadius: 3, tension: .2 },
        { label: "Promptitude", data: courbe.promptitude, borderColor: "#f47230", backgroundColor: "#f47230", borderWidth: 2, pointRadius: 3, tension: .2 },
      ]},
      options: { maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        scales: { y: { min: 0, max: 100, ticks: { callback: v => v + " %", color: "#666" }, grid: { color: "#eee" } },
                  x: { grid: { display: false }, ticks: { color: "#666", maxRotation: 0, autoSkip: true } } },
        plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12, color: "#191919" } },
                   tooltip: { callbacks: { label: c => `${c.dataset.label} : ${fr(c.parsed.y)}` } } } },
    });
  }
};

window.volumesRMA = function (canvas, series) {
  new Chart(canvas, {
    type: "bar",
    data: { labels: series.libelles, datasets: [
      { label: "Attendus", data: series.attendus, backgroundColor: "#52677e" },
      { label: "Reçus", data: series.recus, backgroundColor: "#117c84" },
      { label: "Non reçus", data: series.attendus.map((n, i) => n - series.recus[i]), backgroundColor: "#f47230" },
    ] },
    options: {
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, ticks: { precision: 0 } },
        x: { ticks: { maxRotation: 0, autoSkip: true } } },
      plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12 } } },
    },
  });
};
