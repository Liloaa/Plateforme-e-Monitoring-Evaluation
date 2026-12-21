/* Règle UCP (14/12/2026) pour les graphiques de répartition :
 *   5 éléments ou moins  -> graphique circulaire (anneau), chaque part étiquetée ;
 *   plus de 5 éléments   -> histogramme horizontal trié, chaque barre étiquetée.
 * Les éléments à zéro ne sont pas comptés (une part vide n'apporte rien).
 * Couleurs : palette catégorielle validée, toujours dans le même ordre. */
(function () {
  const PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"];
  /* Libellés qui ont un sens : toujours la même couleur, celle du code couleur officiel (en retard = rouge…). */
  const SENS = { "En retard": "#FF0000", "Urgent (≤30j)": "#FFC000", "À venir": "#0070C0", "Réalisé": "#00B050",
                 "Réalisé (sans urgence)": "#00B050", "En cours": "#0070C0", "Non démarré": "#94A3B8" };
  const couleurs = (libelles) => {
    const toutes = libelles.every(l => SENS[l]);
    return libelles.map((l, i) => (toutes ? SENS[l] : PALETTE[i]));
  };
  const TEXTE = "#191919", SECONDAIRE = "#666666";
  const nombre = (v, unite) => (unite === "USD"
    ? v.toLocaleString("fr-FR", { maximumFractionDigits: 0 }) + " USD"
    : v.toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + (unite ? " " + unite : ""));

  const etiquettesBarres = {
    id: "etiquettesBarres",
    afterDatasetsDraw(chart, _, opts) {
      const ctx = chart.ctx; ctx.save();
      ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = TEXTE; ctx.textBaseline = "middle";
      chart.getDatasetMeta(0).data.forEach((bar, i) => ctx.fillText(nombre(chart.data.datasets[0].data[i], opts.unite), bar.x + 6, bar.y));
      ctx.restore();
    },
  };
  const etiquettesParts = {
    id: "etiquettesParts",
    afterDatasetsDraw(chart) {
      const ctx = chart.ctx, data = chart.data.datasets[0].data, total = data.reduce((a, b) => a + b, 0);
      ctx.save(); ctx.font = "600 12px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      chart.getDatasetMeta(0).data.forEach((arc, i) => {
        const part = data[i] / total; if (part < 0.06) return; // trop petite : la légende suffit
        const p = arc.tooltipPosition();
        ctx.fillStyle = "#fff"; ctx.strokeStyle = "rgba(0,0,0,.35)"; ctx.lineWidth = 3;
        const t = Math.round(part * 100) + " %";
        ctx.strokeText(t, p.x, p.y); ctx.fillText(t, p.x, p.y);
      });
      ctx.restore();
    },
  };

  window.graphiqueRepartition = function (canvas, libelles, valeurs, options) {
    options = options || {};
    const unite = options.unite || "";
    let el = libelles.map((l, i) => ({ l, v: Number(valeurs[i]) || 0 })).filter(x => x.v > 0);
    if (!el.length) { canvas.replaceWith(Object.assign(document.createElement("p"), { className: "small text-muted", textContent: "Aucune donnée." })); return null; }
    const total = el.reduce((a, x) => a + x.v, 0);
    const infobulle = c => {
      const v = c.parsed.x !== undefined && typeof c.parsed === "object" && "x" in c.parsed ? c.parsed.x : c.parsed;
      return `${c.label} : ${nombre(v, unite)} (${Math.round(v / total * 100)} %)`;
    };
    if (el.length <= 5) {
      return new Chart(canvas, {
        type: "doughnut",
        data: { labels: el.map(x => x.l), datasets: [{ data: el.map(x => x.v), backgroundColor: couleurs(el.map(x => x.l)), borderColor: "#fff", borderWidth: 2 }] },
        options: { maintainAspectRatio: false, cutout: "50%",
          plugins: { legend: { position: "right", labels: { boxWidth: 12, color: TEXTE,
                       generateLabels: ch => ch.data.labels.map((l, i) => ({ text: `${l} — ${nombre(ch.data.datasets[0].data[i], unite)}`,
                         fillStyle: couleurs(ch.data.labels)[i], strokeStyle: couleurs(ch.data.labels)[i], index: i })) } },
                     tooltip: { callbacks: { label: infobulle } } } },
        plugins: [etiquettesParts],
      });
    }
    el.sort((a, b) => b.v - a.v);
    canvas.parentElement.style.height = Math.max(160, el.length * 28 + 40) + "px";
    return new Chart(canvas, {
      type: "bar",
      data: { labels: el.map(x => x.l.length > 40 ? x.l.slice(0, 39) + "…" : x.l),
              datasets: [{ data: el.map(x => x.v), backgroundColor: PALETTE[0], borderRadius: 4, barPercentage: 0.75 }] },
      options: { indexAxis: "y", maintainAspectRatio: false, layout: { padding: { right: 70 } },
        scales: { x: { beginAtZero: true, grid: { color: "#eee" }, ticks: { color: SECONDAIRE } },
                  y: { grid: { display: false }, ticks: { color: TEXTE } } },
        plugins: { legend: { display: false }, etiquettesBarres: { unite },
                   tooltip: { callbacks: { title: it => el[it[0].dataIndex].l, label: infobulle } } } },
      plugins: [etiquettesBarres],
    });
  };
})();
