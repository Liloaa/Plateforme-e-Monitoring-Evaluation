// Tableau de bord des activités (remplace les feuilles Dashboard, Statut et Forecast Cloture).
// Données : /api/tableau-de-bord/ — mêmes calculs que l'écran Django, donc mêmes chiffres qu'Excel.
import { useEffect, useMemo, useState } from "react";
import { Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar } from "react-chartjs-2";
import { filtresDepuisUrl, filtresVersUrl, lire } from "../api.js";
import { COULEURS_STATUT, couleurAbsorption, couleurTaux, entier, montant, pourcent } from "../format.js";
import { BadgeTaux, CarteChiffre, Chargement, Erreur } from "../composants/Communs.jsx";
import Repartition from "../composants/Repartition.jsx";
import CarteActivites from "../composants/CarteActivites.jsx";
import Jauge from "../composants/Jauge.jsx";
import MultiSelecteur from "../composants/MultiSelecteur.jsx";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const CLES = ["module", "groupe", "element", "agmo", "responsable", "region", "district", "periode", "couleur"];
const TOUS = { module: "Tous les modules", groupe: "Tous les groupes de coût", element: "Tous les éléments de coût",
  agmo: "Toutes les AGMO", responsable: "Tous les responsables", region: "Toutes les régions",
  district: "Tous les districts", periode: "Toutes les périodes", couleur: "Toutes les couleurs" };
const COURT = { module: "Modules", groupe: "Groupes", element: "Éléments", agmo: "AGMO", responsable: "Responsables",
  region: "Régions", district: "Districts", periode: "Périodes", couleur: "Couleurs" };

function AbsorptionCloture({ lignes }) {
  const etiquettes = {
    id: "etiquettesTaux",
    afterDatasetsDraw(chart) {
      const { ctx } = chart; ctx.save(); ctx.font = "12px system-ui, sans-serif"; ctx.fillStyle = "#191919"; ctx.textBaseline = "middle";
      chart.data.datasets.forEach((ds, i) => chart.getDatasetMeta(i).data.forEach((bar, j) =>
        ctx.fillText(ds.data[j].toLocaleString("fr-FR") + " %", bar.x + 6, bar.y)));
      ctx.restore();
    },
  };
  const r1 = (v) => Math.round((v || 0) * 1000) / 10;
  const data = {
    labels: lignes.map((l) => (l.libelle.length > 45 ? l.libelle.slice(0, 44) + "…" : l.libelle)),
    datasets: [
      { label: "% Absorption", data: lignes.map((l) => r1(l.ind.taux_absorption)), backgroundColor: "#257de0", borderRadius: 4, barPercentage: 0.8, categoryPercentage: 0.7 },
      { label: "% Clôture", data: lignes.map((l) => r1(l.ind.taux_cloture)), backgroundColor: "#f47230", borderRadius: 4, barPercentage: 0.8, categoryPercentage: 0.7 },
    ],
  };
  const options = {
    indexAxis: "y", maintainAspectRatio: false, layout: { padding: { right: 48 } },
    scales: { x: { min: 0, suggestedMax: 100, grid: { color: "#eee" }, ticks: { color: "#666", callback: (v) => v + " %" } }, y: { grid: { display: false }, ticks: { color: "#191919" } } },
    plugins: { legend: { position: "top", align: "start", labels: { color: "#191919", boxWidth: 12 } },
      tooltip: { callbacks: { label: (c) => `${c.dataset.label} : ${c.parsed.x.toLocaleString("fr-FR")} %` } } },
  };
  return <div style={{ height: Math.max(130, 52 * lignes.length + 70) }}><Bar data={data} options={options} plugins={[etiquettes]} role="img" aria-label="Absorption et clôture par module" /></div>;
}

function TableauAxe({ axe, total, statuts, filtres, surFiltre }) {
  const lien = (l) => "/activites/?" + new URLSearchParams({ ...Object.fromEntries(Object.entries(filtres).filter(([, v]) => v)), [axe.cle]: l.valeur });
  return (
    <>
      <h3 className="h6">Technico-financier et forecast</h3>
      <div className="table-responsive mb-4">
        <table className="table table-sm table-hover align-middle tdb-chiffres">
          <thead className="table-light"><tr>
            <th>{axe.titre}</th><th className="text-end">Budget</th><th className="text-end">Réalisation</th><th className="text-end">% Absorption</th>
            <th className="text-end">Restant</th><th className="text-end">Activités</th><th className="text-end">Clôturées</th><th className="text-end">% Clôture</th>
            <th className="text-end">Restantes</th><th className="text-end">Performance</th>
            <th className="text-end" title="Σ (résultat / cible) × budget de l'activité / budget du groupe, sur les activités dont le résultat est saisi">Réal. physique pondérée</th>
            <th className="text-end">Réal. prévisionnelle</th><th className="text-end">Reliquat</th><th></th>
          </tr></thead>
          <tbody>
            {axe.lignes.map((l) => (
              <tr key={l.valeur}>
                <td className="small" style={{ minWidth: 220 }}><a href="#" onClick={(e) => { e.preventDefault(); surFiltre(axe.cle, l.valeur); }} title="Filtrer le tableau de bord">{l.libelle.length > 55 ? l.libelle.slice(0, 54) + "…" : l.libelle}</a></td>
                <td className="text-end">{montant(l.ind.budget_pluriannuel)}</td>
                <td className="text-end">{montant(l.ind.realisation_cumulee)}</td>
                <td className="text-end"><BadgeTaux valeur={l.ind.taux_absorption} texte={pourcent(l.ind.taux_absorption)} couleur={couleurAbsorption(l.ind.taux_absorption)} /></td>
                <td className={"text-end" + (l.ind.budget_restant < 0 ? " text-danger" : "")}>{montant(l.ind.budget_restant)}</td>
                <td className="text-end">{l.ind.nombre_activites}</td>
                <td className="text-end">{l.ind.cloturees}</td>
                <td className="text-end">{pourcent(l.ind.taux_cloture)}</td>
                <td className="text-end">{l.ind.restantes}</td>
                <td className="text-end">{pourcent(l.ind.performance)}</td>
                <td className="text-end"><BadgeTaux valeur={l.ind.taux_pondere} texte={pourcent(l.ind.taux_pondere, 1)} />
                  <div className="small text-muted">{l.ind.nb_physique}/{l.ind.nombre_activites} saisis</div></td>
                <td className="text-end">{montant(l.ind.realisation_previsionnelle)}</td>
                <td className="text-end">{montant(l.ind.reliquat)}</td>
                <td className="text-end small text-nowrap"><a href={lien(l)}>Voir les activités →</a></td>
              </tr>
            ))}
            <tr className="table-light fw-semibold">
              <td>Total général</td><td className="text-end">{montant(total.budget_pluriannuel)}</td><td className="text-end">{montant(total.realisation_cumulee)}</td>
              <td className="text-end">{pourcent(total.taux_absorption)}</td><td className="text-end">{montant(total.budget_restant)}</td>
              <td className="text-end">{total.nombre_activites}</td><td className="text-end">{total.cloturees}</td><td className="text-end">{pourcent(total.taux_cloture)}</td>
              <td className="text-end">{total.restantes}</td><td className="text-end">{pourcent(total.performance)}</td>
              <td className="text-end"><BadgeTaux valeur={total.taux_pondere} texte={pourcent(total.taux_pondere, 1)} /></td>
              <td className="text-end">{montant(total.realisation_previsionnelle)}</td><td className="text-end">{montant(total.reliquat)}</td><td></td>
            </tr>
          </tbody>
        </table>
      </div>
      <h3 className="h6">Statut des activités</h3>
      <div className="table-responsive">
        <table className="table table-sm align-middle mb-0">
          <thead className="table-light"><tr>
            <th>{axe.titre}</th>
            {statuts.map((s) => <th key={s.code} className="text-end"><span className={"badge text-bg-" + (COULEURS_STATUT[s.code] || "secondary")}>{s.libelle}</span></th>)}
            <th className="text-end">Total</th><th className="text-end">Contrôle</th>
          </tr></thead>
          <tbody>
            {axe.lignes.map((l) => (
              <tr key={l.valeur}>
                <td className="small">{l.libelle.length > 55 ? l.libelle.slice(0, 54) + "…" : l.libelle}</td>
                {l.statuts.map((n, i) => <td key={i} className={"text-end" + (n ? "" : " text-muted")}>{n}</td>)}
                <td className="text-end fw-semibold">{l.ind.nombre_activites}</td>
                <td className="text-end">{l.controle_ok ? <span className="text-success">✓ OK</span> : <span className="text-danger">✗ Écart</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function TableauDeBord({ export: urlExport, geo: urlGeo }) {
  const [filtres, setFiltres] = useState(() => filtresDepuisUrl(CLES));
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");
  const [onglet, setOnglet] = useState("module");

  useEffect(() => {
    let actif = true;
    filtresVersUrl(filtres);
    lire("/api/tableau-de-bord/", filtres).then((d) => actif && (setDonnees(d), setErreur(""))).catch((e) => actif && setErreur(e.message));
    return () => { actif = false; };
  }, [filtres]);

  // Le district dépend de la région (ch. 6) : changer de région efface le district.
  // Filtres dépendants (ch. 6) : changer de région efface le district, changer de groupe efface l'élément de coût.
  const changer = (cle, valeur) => setFiltres((f) => ({ ...f, [cle]: valeur,
    ...(cle === "region" ? { district: "" } : {}), ...(cle === "groupe" ? { element: "" } : {}) }));
  const filtresActifs = Object.values(filtres).some(Boolean);
  const requete = useMemo(() => new URLSearchParams(Object.entries(filtres).filter(([, v]) => v)).toString(), [filtres]);

  if (erreur) return <Erreur message={erreur} />;
  if (!donnees) return <Chargement />;
  const t = donnees.total;
  const modules = donnees.axes.find((a) => a.cle === "module")?.lignes || [];
  const axe = donnees.axes.find((a) => a.cle === onglet) || donnees.axes[0];

  return (
    <div>
      <div className="d-flex flex-wrap justify-content-between align-items-end gap-2 mb-3">
        <div>
          <h1 className="h3 mb-0">Tableau de bord technico-financier — SRPS CS7</h1>
          <p className="text-muted small mb-0">Remplace les feuilles Dashboard, Statut et Forecast Cloture. Montants en USD.</p>
        </div>
        <div className="d-flex gap-2 no-print">
          <a className="btn btn-sm btn-outline-success" href={urlExport + (requete ? "?" + requete : "")} title="Télécharger ce qui est affiché (mêmes filtres) au format Excel">⬇ Excel</a>
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => window.print()}>Imprimer / PDF</button>
        </div>
      </div>

      {donnees.en_attente > 0 && (
        <div className="alert alert-warning py-2">
          Chiffres à jour, dont <strong>{donnees.en_attente} saisie{donnees.en_attente > 1 ? "s" : ""} en attente de validation</strong> par les Responsables UCP.
        </div>
      )}

      <div className="row g-2 mb-3 no-print">
        {CLES.filter((c) => c !== "district" || donnees.choix.district.length).map((c) => (
          <div className="col-6 col-md-4 col-xl" key={c}>
            <MultiSelecteur nom={c} valeur={filtres[c]} options={donnees.choix[c]} tous={TOUS[c]} court={COURT[c]} onChange={changer} />
          </div>
        ))}
        {filtresActifs && <div className="col-12"><a href="#" className="small" onClick={(e) => { e.preventDefault(); setFiltres(Object.fromEntries(CLES.map((c) => [c, ""]))); }}>Réinitialiser les filtres</a></div>}
      </div>

      <h2 className="h6 text-uppercase text-muted mb-2">Synthèse</h2>
      <div className="row g-3 mb-2">
        <div className="col-md-4"><Jauge titre="% Absorption budgétaire" valeur={t.taux_absorption} couleur={couleurAbsorption(t.taux_absorption)}
          sous={`${montant(t.realisation_cumulee)} sur ${montant(t.budget_pluriannuel)} USD`} aide="Réalisation cumulée / budget pluriannuel" /></div>
        <div className="col-md-4"><Jauge titre="% Clôture (Excel)" valeur={t.taux_cloture}
          sous={`${t.cloturees} activités clôturées sur ${t.nombre_activites}`} aide="(Terminées + Abandonnées) / Activités — « % réalisation physique » d'Excel" /></div>
        <div className="col-md-4"><Jauge titre="Réalisation physique pondérée" valeur={t.taux_pondere}
          sous={`${t.nb_physique} activités avec résultat saisi sur ${t.nombre_activites}`} aide="Σ (résultat / cible) × budget de l'activité / budget, sur les activités dont le résultat est renseigné (cahier des charges, ch. 3)" /></div>
      </div>
      <div className="row g-3 mb-2">
        <div className="col-6 col-lg-4"><CarteChiffre titre="Budget pluriannuel" valeur={montant(t.budget_pluriannuel)} /></div>
        <div className="col-6 col-lg-4"><CarteChiffre titre="Réalisation cumulée" valeur={montant(t.realisation_cumulee)}
          sous={t.cumul_gc7 != null ? <>GC7 (comptabilité) : <a href="/budget/tableau-de-bord/">{montant(t.cumul_gc7)}</a></> : null} /></div>
        <div className="col-6 col-lg-4"><CarteChiffre titre="Budget restant" valeur={montant(t.budget_restant)} /></div>
        {t.gc7_periode != null && (
          <div className="col-12"><div className="alert alert-info py-2 mb-0 small">
            Filtre période {t.periodes} : <strong>{montant(t.gc7_periode)} USD</strong> dépensés (comptabilité GC7) sur ces périodes
            par les {t.nombre_activites} activités affichées. Les autres chiffres restent cumulés depuis le début du programme.
          </div></div>
        )}
      </div>
      <div className="row g-3 mb-2">
        <div className="col-6 col-lg"><CarteChiffre titre="Activités" valeur={t.nombre_activites} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Terminées" valeur={t.terminees} couleur="success" /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Abandonnées" valeur={t.abandonnees} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Restantes" valeur={t.restantes} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Performance SRPS CS7" valeur={pourcent(t.performance)} aide="% Clôture × % Absorption, formule d'Excel" /></div>
      </div>
      <div className="row g-3 mb-4">
        <div className="col-6 col-lg-4"><CarteChiffre titre="Réalisation prévisionnelle (clôture)" valeur={montant(t.realisation_previsionnelle)} /></div>
        <div className="col-6 col-lg-4"><CarteChiffre titre="% Absorption prévisionnelle" valeur={pourcent(t.absorption_previsionnelle)} /></div>
        <div className="col-6 col-lg-4"><CarteChiffre titre="Reliquat (réaffectable)" valeur={montant(t.reliquat)} /></div>
      </div>

      <div className="row g-3 mb-2">
        <div className="col-lg-6"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Activités par statut</h2>
          <Repartition libelles={donnees.statuts.map((s) => s.libelle)} valeurs={donnees.statuts.map((s) => t.par_statut[s.code] || 0)} unite="activités" label="Répartition des activités par statut" />
        </div></div></div>
        <div className="col-lg-6"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Budget pluriannuel par module (USD)</h2>
          <Repartition libelles={modules.map((m) => m.libelle)} valeurs={modules.map((m) => m.ind.budget_pluriannuel)} unite="USD" label="Répartition du budget par module" />
        </div></div></div>
      </div>
      <p className="small text-muted mb-3">Règle d'affichage : 5 éléments ou moins en graphique circulaire, plus de 5 en histogramme.</p>

      <div className="card mb-4"><div className="card-body">
        <h2 className="h6 mb-1">Carte des activités — taux de réalisation physique pondéré</h2>
        <p className="small text-muted mb-2">Par {donnees.carte.region ? "district de la région choisie" : "région"}, selon les zones choisies sur chaque activité.</p>
        <CarteActivites urlGeo={urlGeo} carte={donnees.carte} couleurFiltre={filtres.couleur} district={filtres.district}
                        onRegion={(v) => changer("region", v)} onDistrict={(v) => changer("district", v)} />
      </div></div>

      <div className="card mb-4"><div className="card-body">
        <h2 className="h6 mb-1">Absorption budgétaire et taux de clôture par module (%)</h2>
        <p className="small text-muted mb-2">Taux de clôture = activités terminées ou abandonnées / activités du module.</p>
        <AbsorptionCloture lignes={modules} />
      </div></div>

      <ul className="nav nav-tabs" role="tablist">
        {donnees.axes.map((a) => (
          <li className="nav-item" key={a.cle}>
            <button className={"nav-link" + (a.cle === axe.cle ? " active" : "")} type="button" onClick={() => setOnglet(a.cle)}>Par {a.titre}</button>
          </li>
        ))}
      </ul>
      <div className="card border-top-0 rounded-top-0 mb-4 p-3">
        <TableauAxe axe={axe} total={t} statuts={donnees.statuts} filtres={filtres} surFiltre={changer} />
      </div>
      <p className="small text-muted">
        « % Clôture » et « Performance SRPS CS7 » reprennent les formules du fichier Excel : les activités abandonnées y comptent comme clôturées.
        Couleurs : rouge &lt; 30 %, jaune 30–60 %, bleu 60–95 %, vert &gt; 95 % ; absorption &gt; 100 % en rouge. Écran en React (données : /api/tableau-de-bord/).
      </p>
    </div>
  );
}
