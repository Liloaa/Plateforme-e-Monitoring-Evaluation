// Tableau de bord Budget GC7 (comptabilité TOM²PRO) : évolution par période, groupes de coût, top 10, écarts.
// Données : /api/budget/ — mêmes calculs que l'écran /budget/ (budget/services.py).
import { useEffect, useState } from "react";
import { Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar } from "react-chartjs-2";
import { filtresDepuisUrl, filtresVersUrl, lire } from "../api.js";
import { couleurAbsorption, montant, pourcent, PALETTE } from "../format.js";
import { BadgeTaux, CarteChiffre, Chargement, Erreur, Selecteur } from "../composants/Communs.jsx";
import MultiSelecteur from "../composants/MultiSelecteur.jsx";
import Jauge from "../composants/Jauge.jsx";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const usd = (v) => Math.round(v).toLocaleString("fr-FR") + " USD";
const court = (t, n = 48) => (t.length > n ? t.slice(0, n - 1) + "…" : t);
const axeUsd = { grid: { color: "#eee" }, ticks: { color: "#666", callback: (v) => Number(v).toLocaleString("fr-FR") } };

// Valeur écrite au bout de chaque barre (une étiquette par barre, pas de nombre sur la grille).
const etiquettes = (horizontal) => ({
  id: "etiquettesUsd",
  afterDatasetsDraw(chart) {
    const { ctx } = chart; ctx.save(); ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = "#191919";
    ctx.textBaseline = "middle"; ctx.textAlign = horizontal ? "left" : "center";
    chart.data.datasets.forEach((ds, i) => {
      if (chart.getDatasetMeta(i).hidden) return;
      chart.getDatasetMeta(i).data.forEach((bar, j) => {
        const v = ds.data[j]; if (!v) return;
        const t = Math.round(v).toLocaleString("fr-FR");
        horizontal ? ctx.fillText(t, bar.x + 6, bar.y) : ctx.fillText(t, bar.x, bar.y - 10);
      });
    });
    ctx.restore();
  },
});

function EvolutionPeriodes({ periodes }) {
  const data = {
    labels: periodes.map((p) => [p.code, p.libelle]),
    datasets: [{ label: "Réalisation GC7", data: periodes.map((p) => p.montant), backgroundColor: PALETTE[0],
      borderRadius: { topLeft: 4, topRight: 4 }, borderSkipped: "bottom", maxBarThickness: 90 }],
  };
  const options = {
    maintainAspectRatio: false, layout: { padding: { top: 22 } },
    scales: { y: { ...axeUsd, beginAtZero: true }, x: { grid: { display: false }, ticks: { color: "#191919" } } },
    plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => usd(c.parsed.y) } } },
  };
  return <div style={{ height: 260 }}><Bar data={data} options={options} plugins={[etiquettes(false)]} role="img" aria-label="Réalisation GC7 par période" /></div>;
}

function BudgetParGroupe({ groupes }) {
  const data = {
    labels: groupes.map((g) => court(g.libelle, 42)),
    datasets: [
      { label: "Budget réduit", data: groupes.map((g) => g.budget), backgroundColor: PALETTE[0], borderRadius: 4, categoryPercentage: 0.7, barPercentage: 0.85 },
      { label: "Réalisé GC7", data: groupes.map((g) => g.gc7), backgroundColor: PALETTE[1], borderRadius: 4, categoryPercentage: 0.7, barPercentage: 0.85 },
    ],
  };
  const options = {
    indexAxis: "y", maintainAspectRatio: false, layout: { padding: { right: 80 } },
    scales: { x: { ...axeUsd, beginAtZero: true }, y: { grid: { display: false }, ticks: { color: "#191919" } } },
    plugins: { legend: { position: "top", align: "start", labels: { color: "#191919", boxWidth: 12 } },
      tooltip: { callbacks: { title: (c) => groupes[c[0].dataIndex].libelle, label: (c) => `${c.dataset.label} : ${usd(c.parsed.x)}` } } },
  };
  return <div style={{ height: Math.max(160, 46 * groupes.length + 70) }}><Bar data={data} options={options} plugins={[etiquettes(true)]} role="img" aria-label="Budget et réalisé GC7 par groupe de coût" /></div>;
}

function Top10({ lignes, lien }) {
  const data = {
    labels: lignes.map((l) => `${l.code} — ${court(l.libelle, 38)}`),
    datasets: [{ label: "Cumul GC7", data: lignes.map((l) => l.gc7), backgroundColor: PALETTE[1], borderRadius: 4, barPercentage: 0.75 }],
  };
  const options = {
    indexAxis: "y", maintainAspectRatio: false, layout: { padding: { right: 70 } },
    onClick: (_, el) => el.length && (window.location.href = lien(lignes[el[0].index].id)),
    onHover: (e, el) => { e.native.target.style.cursor = el.length ? "pointer" : "default"; },
    scales: { x: { ...axeUsd, beginAtZero: true }, y: { grid: { display: false }, ticks: { color: "#191919" } } },
    plugins: { legend: { display: false },
      tooltip: { callbacks: { title: (c) => `${lignes[c[0].dataIndex].code} — ${lignes[c[0].dataIndex].libelle}`,
        label: (c) => [`Cumul GC7 : ${usd(c.parsed.x)}`, `Budget : ${usd(lignes[c.dataIndex].budget)}`] } } },
  };
  return <div style={{ height: Math.max(160, 34 * lignes.length + 40) }}><Bar data={data} options={options} plugins={[etiquettes(true)]} role="img" aria-label="Les 10 lignes qui ont le plus dépensé" /></div>;
}

function Ecarts({ ecarts, seuil, lien }) {
  const [seulement, setSeulement] = useState(false);
  const liste = seulement ? ecarts.filter((e) => !e.explication.trim()) : ecarts;
  const total = (cle) => liste.reduce((a, e) => a + e[cle], 0);
  return (
    <>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
        <p className="small text-muted mb-0">
          Écart = réalisation saisie dans e-M&E (Plan-Suivi) − cumul comptable GC7. Au-delà de {seuil} USD, l'écart doit être expliqué sur la ligne.
        </p>
        <div className="form-check form-switch mb-0 no-print">
          <input className="form-check-input" type="checkbox" id="seulement" checked={seulement} onChange={(e) => setSeulement(e.target.checked)} />
          <label className="form-check-label small" htmlFor="seulement">Seulement les écarts non expliqués</label>
        </div>
      </div>
      {liste.length === 0 ? <p className="text-success mb-0">✓ Aucun écart à afficher.</p> : (
        <div className="table-defilement" role="region" aria-label="Écarts budgétaires GC7" tabIndex={0}>
          <table className="table table-entetes-fixes table-sm table-hover align-middle mb-0">
            <thead className="table-light"><tr>
              <th>Ligne</th><th>Libellé</th><th className="text-end">e-M&E</th><th className="text-end">GC7</th>
              <th className="text-end">Écart</th><th>Explication</th><th></th>
            </tr></thead>
            <tbody>
              {liste.map((e) => (
                <tr key={e.id}>
                  <td className="text-nowrap fw-semibold">{e.code}</td>
                  <td className="small" style={{ minWidth: 220 }} title={e.libelle}>{court(e.libelle, 60)}</td>
                  <td className="text-end text-nowrap">{montant(e.eme)}</td>
                  <td className="text-end text-nowrap">{montant(e.gc7)}</td>
                  <td className={"text-end text-nowrap fw-semibold" + (e.ecart < 0 ? " text-danger" : "")}>{montant(e.ecart)}</td>
                  <td className="small">{e.explication.trim()
                    ? <span title={e.explication}>✓ {court(e.explication, 50)}</span>
                    : <span className="badge text-bg-warning">⚠ À expliquer</span>}</td>
                  <td className="text-end text-nowrap small no-print"><a href={lien(e.id)}>Ouvrir →</a></td>
                </tr>
              ))}
              <tr className="table-light fw-semibold">
                <td colSpan={2}>Total ({liste.length} ligne{liste.length > 1 ? "s" : ""})</td>
                <td className="text-end text-nowrap">{montant(total("eme"))}</td><td className="text-end text-nowrap">{montant(total("gc7"))}</td>
                <td className="text-end text-nowrap">{montant(total("ecart"))}</td><td colSpan={2}></td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function TableauBudget({ export: urlExport }) {
  const [filtres, setFiltres] = useState(() => filtresDepuisUrl(["programme", "module", "groupe", "element", "periode"]));
  const [d, setD] = useState(null);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    let actif = true;
    filtresVersUrl(filtres);
    lire("/api/budget/", filtres).then((r) => actif && (setD(r), setErreur(""))).catch((e) => actif && setErreur(e.message));
    return () => { actif = false; };
  }, [filtres]);

  if (erreur) return <Erreur message={erreur} />;
  if (!d) return <Chargement />;
  if (!d.programme) return <div className="alert alert-info">Aucun programme pour l'instant.</div>;
  const s = d.synthese;
  const nbFiltres = Object.keys(filtres).filter((c) => c !== "programme" && filtres[c]).length;
  const requeteExport = new URLSearchParams({ ...Object.fromEntries(Object.entries(filtres).filter(([, v]) => v)), programme: d.programme.valeur });
  const lien = (id) => `/budget/ligne/${id}/?${requeteExport}&origine=tableau`;
  const changerFiltre = (cle, valeur) => setFiltres((ancien) => ({ ...ancien, [cle]: valeur }));
  let cumul = 0;

  return (
    <div>
      <div className="dashboard-header mb-3">
        <div>
          <h1 className="h3 mb-0">Budget GC7 · {d.programme.libelle}</h1>
          <p className="text-muted small mb-0">Comptabilité TOM²PRO · Montants en USD</p>
        </div>
        <div className="d-flex flex-wrap gap-2 no-print">
          <a className="btn btn-sm btn-outline-primary" href={"/budget/?" + requeteExport}>Lignes budgétaires</a>
          {d.admin && <a className="btn btn-sm btn-outline-primary" href="/budget/importer/">Importer GC7</a>}
          <a className="btn btn-sm btn-primary" href={`${urlExport}?${requeteExport}`}>Exporter Excel</a>
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => window.print()}>Imprimer / PDF</button>
        </div>
      </div>

      <div className="d-flex flex-wrap align-items-center gap-3 mb-2 no-print">
        <h2 className="h6 mb-0">Filtres {nbFiltres > 0 && <span className="badge text-bg-light border">{nbFiltres}</span>}</h2>
        {nbFiltres > 0 && <button className="btn btn-sm btn-link p-0" type="button"
          onClick={() => setFiltres({ programme: String(d.programme.valeur) })}>Effacer les filtres</button>}
        <span className="small text-muted ms-auto" role="status">{s.nb_utiles} ligne{s.nb_utiles > 1 ? "s utiles" : " utile"}</span>
      </div>
      <div className="row g-2 mb-3 no-print">
        {d.programmes.length > 1 && <div className="col-md">
          <Selecteur nom="programme" valeur={String(d.programme.valeur)} options={d.programmes} tous="Programme" onChange={(k, v) => setFiltres({ [k]: v })} />
        </div>}
        {[["module", "Tous les modules", "Modules"], ["groupe", "Tous les groupes de coût", "Groupes"],
          ["element", "Tous les éléments de coût", "Éléments"], ["periode", "Toutes les périodes", "Périodes"]].map(([cle, tous, court]) => (
          <div key={cle} className="col-sm-6 col-xl"><div className="small text-muted mb-1">{court}</div><MultiSelecteur nom={cle} valeur={filtres[cle] || ""}
            options={d.choix[cle]} tous={tous} court={court} onChange={changerFiltre} /></div>
        ))}
      </div>

      {filtres.periode && <p className="small text-muted">La sélection limite les périodes affichées. Les totaux GC7 et les écarts couvrent toutes les périodes.</p>}
      {s.nb_lignes === 0 ? <p className="alert alert-info">Aucune ligne budgétaire pour cette sélection.</p> : <>
      {s.nb_a_expliquer > 0 && (
        <div className="alert alert-warning py-2">
          <strong>{s.nb_a_expliquer} écart{s.nb_a_expliquer > 1 ? "s" : ""} à expliquer</strong> entre la réalisation e-M&E et la comptabilité GC7.{" "}
          <a href="#ecarts">Voir la liste</a>
        </div>
      )}

      <h2 className="h6 text-uppercase text-muted mb-2">Synthèse</h2>
      <div className="row g-3 mb-2">
        <div className="col-md-4"><Jauge titre="% Absorption GC7" valeur={s.absorption_gc7} couleur={couleurAbsorption(s.absorption_gc7)}
          sous={`${montant(s.cumul_gc7)} sur ${montant(s.budget)} USD`} cible={d.objectif_absorption} aide="Réalisé GC7 / budget réduit" /></div>
        <div className="col-md-8"><div className="row g-3 h-100">
          <div className="col-12 col-sm-6"><CarteChiffre titre="Budget réduit" valeur={montant(s.budget)} sous={`${s.nb_lignes} lignes TOM²PRO, dont ${s.nb_utiles} utilisées`} /></div>
          <div className="col-12 col-sm-6"><CarteChiffre titre="Réalisé GC7 (toutes périodes)" valeur={montant(s.cumul_gc7)} /></div>
          <div className="col-12 col-sm-6"><CarteChiffre titre="Restant" valeur={montant(s.restant)} couleur={s.restant < 0 ? "danger" : null} /></div>
          <div className="col-12 col-sm-6"><CarteChiffre titre="Réalisation e-M&E (Plan-Suivi)" valeur={montant(s.cumul_eme)} aide="Réalisation cumulée saisie sur les activités reliées à une ligne GC7" /></div>
        </div></div>
      </div>
      <div className="row g-3 mb-4">
        <div className="col-12 col-sm-6 col-lg-4"><CarteChiffre titre="Écart e-M&E − GC7" valeur={montant(s.ecart)} /></div>
        <div className="col-12 col-sm-6 col-lg-4"><CarteChiffre titre={`Lignes avec écart > ${d.seuil} USD`} valeur={s.nb_ecarts} sous={`${s.nb_a_expliquer} sans explication`} couleur={s.nb_a_expliquer ? "warning" : "success"} /></div>
        <div className="col-12 col-sm-6 col-lg-4"><CarteChiffre titre="Corrections manuelles" valeur={s.nb_corrections} aide="Montants GC7 corrigés à la main après l'import (historique conservé)" /></div>
      </div>

      <div className="row g-3 mb-4">
        <div className="col-lg-5"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Réalisation GC7 par période</h2>
          <p className="small text-muted mb-2">Montant dépensé pendant chaque période comptable.</p>
          <EvolutionPeriodes periodes={d.periodes} />
          <div className="table-defilement mt-2" role="region" aria-label="Réalisation GC7 par période" tabIndex={0}>
          <table className="table table-entetes-fixes table-sm small mb-0">
            <thead><tr><th>Période</th><th className="text-end">Réalisé</th><th className="text-end">Cumul affiché</th><th className="text-end">% du budget</th></tr></thead>
            <tbody>{d.periodes.map((p) => { cumul += p.montant; return (
              <tr key={p.code}><td>{p.code} <span className="text-muted">({p.libelle})</span></td>
                <td className="text-end text-nowrap">{montant(p.montant)}</td><td className="text-end text-nowrap">{montant(cumul)}</td>
                <td className="text-end">{pourcent(s.budget ? cumul / s.budget : null, 1)}</td></tr>); })}
            </tbody>
          </table>
          </div>
        </div></div></div>
        <div className="col-lg-7"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Les 10 lignes qui ont le plus dépensé (cumul GC7)</h2>
          <p className="small text-muted mb-2">Cliquer sur une barre ouvre la ligne budgétaire.</p>
          <Top10 lien={lien} lignes={d.top} />
        </div></div></div>
      </div>

      <div className="card mb-4"><div className="card-body">
        <h2 className="h6 mb-1">Budget et réalisé GC7 par groupe de coût</h2>
        <p className="small text-muted mb-2">Groupe de coût de l'activité reliée à chaque ligne budgétaire.</p>
        <BudgetParGroupe groupes={d.groupes} />
        <div className="table-defilement mt-3" role="region" aria-label="Budget et réalisé GC7 par groupe de coût" tabIndex={0}>
          <table className="table table-entetes-fixes table-sm align-middle mb-0">
            <thead className="table-light"><tr><th>Groupe de coût</th><th className="text-end">Lignes</th><th className="text-end">Budget réduit</th>
              <th className="text-end">Réalisé GC7</th><th className="text-end">% Absorption</th><th className="text-end">Restant</th></tr></thead>
            <tbody>
              {d.groupes.map((g) => (
                <tr key={g.code}><td className="small">{g.libelle}</td><td className="text-end">{g.lignes}</td>
                  <td className="text-end text-nowrap">{montant(g.budget)}</td><td className="text-end text-nowrap">{montant(g.gc7)}</td>
                  <td className="text-end"><BadgeTaux valeur={g.budget ? g.gc7 / g.budget : null} texte={pourcent(g.budget ? g.gc7 / g.budget : null)} couleur={couleurAbsorption(g.budget ? g.gc7 / g.budget : null)} /></td>
                  <td className={"text-end text-nowrap" + (g.budget - g.gc7 < 0 ? " text-danger" : "")}>{montant(g.budget - g.gc7)}</td></tr>
              ))}
              <tr className="table-light fw-semibold"><td>Total</td><td className="text-end">{d.groupes.reduce((a, g) => a + g.lignes, 0)}</td>
                <td className="text-end text-nowrap">{montant(s.budget)}</td><td className="text-end text-nowrap">{montant(s.cumul_gc7)}</td>
                <td className="text-end">{pourcent(s.absorption_gc7)}</td><td className="text-end text-nowrap">{montant(s.restant)}</td></tr>
            </tbody>
          </table>
        </div>
      </div></div>

      <div className="card mb-4" id="ecarts"><div className="card-body">
        <h2 className="h6 mb-1">Écarts entre e-M&E et la comptabilité GC7 ({d.ecarts.length})</h2>
        <Ecarts lien={lien} ecarts={d.ecarts} seuil={d.seuil} />
      </div></div>
      <p className="small text-muted">Couleurs d'absorption : rouge &lt; 30 %, jaune 30–60 %, bleu 60–95 %, vert &gt; 95 %, rouge au-delà de 100 % (dépassement).</p>
      </>}
    </div>
  );
}
