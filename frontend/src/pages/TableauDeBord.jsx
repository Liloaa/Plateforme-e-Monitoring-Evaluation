// Tableau de bord des activités (remplace les feuilles Dashboard, Statut et Forecast Cloture).
// Données : /api/tableau-de-bord/ — mêmes calculs que l'écran Django, donc mêmes chiffres qu'Excel.
import { useEffect, useMemo, useState } from "react";
import { Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar } from "react-chartjs-2";
import { filtresDepuisUrl, filtresVersUrl, lire } from "../api.js";
import { COULEURS_STATUT, HEX_TAUX, couleurAbsorption, couleurTaux, entier, montant, pourcent } from "../format.js";
import { BadgeTaux, CarteChiffre, Chargement, Erreur } from "../composants/Communs.jsx";
import Repartition from "../composants/Repartition.jsx";
import CarteActivites from "../composants/CarteActivites.jsx";
import MultiSelecteur from "../composants/MultiSelecteur.jsx";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const CLES = ["module", "groupe", "element", "agmo", "responsable", "region", "district", "periode", "couleur", "type", "statut"];
const TOUS = { module: "Tous les modules", groupe: "Tous les groupes de coût", element: "Tous les éléments de coût",
  agmo: "Toutes les AGMO", responsable: "Tous les responsables", region: "Toutes les régions",
  district: "Tous les districts", periode: "Toutes les périodes", couleur: "Toutes les couleurs",
  type: "Tous les types d’activité", statut: "Tous les statuts" };
const COURT = { module: "Modules", groupe: "Groupes", element: "Éléments", agmo: "AGMO", responsable: "Responsables",
  region: "Régions", district: "Districts", periode: "Périodes", couleur: "Couleurs", type: "Types d’activité", statut: "Statuts" };

const FILTRES_PRINCIPAUX = ["module", "region", "agmo", "periode"];
const LIBELLES_PRINCIPAUX = { module: "Module", region: "Région", agmo: "Entité AgMo", periode: "Période" };
const SEUILS = [["taux-rouge", "Moins de 30 %"], ["taux-jaune", "30 % à moins de 60 %"],
  ["taux-bleu", "60 à 95 %"], ["taux-vert", "Plus de 95 %"]];
const TEINTES_STATUT = {
  "Terminée": "#117c84", "En cours": "#7ebfc2", "Démarrée": "#427183",
  "Initiée": "#3b5f7c", "Abandonnée": "#97a6bb", "Non démarrée": "#c8d3df",
};

const positionSurBarre = (taux) => Math.max(0, Math.min(1, taux)) * 100 + "%";

function BarreTaux({ taux, cible, couleur }) {
  return (
    <div className="dashboard-track" aria-hidden="true">
      {taux != null && <span className="dashboard-track-fill" style={{ width: positionSurBarre(taux), backgroundColor: HEX_TAUX[couleur] }} />}
      {cible > 0 && cible <= 1 && <span className="dashboard-track-target" style={{ left: positionSurBarre(cible) }} />}
    </div>
  );
}

function CarteTaux({ titre, taux, cible, couleur = couleurTaux(taux), sous }) {
  return <div className="card h-100"><div className="card-body">
    <div className="small text-muted">{titre}</div>
    <div className="dashboard-value my-1">{pourcent(taux, 1)}</div>
    <BarreTaux taux={taux} cible={cible} couleur={couleur} />
    <div className="small text-muted mt-2">{sous}</div>
  </div></div>;
}

function AbsorptionParModule({ modules, cible }) {
  const lignes = [...modules].sort((a, b) => (b.ind.taux_absorption ?? -Infinity) - (a.ind.taux_absorption ?? -Infinity));
  return <div className="card mb-3"><div className="card-body">
    <div className="d-flex flex-wrap gap-2 align-items-center justify-content-between mb-2">
      <h2 className="dashboard-title mb-0">Taux d’absorption par module</h2>
      <div className="dashboard-legend small text-muted">
        {SEUILS.map(([couleur, libelle]) => <span key={couleur}><span className="dashboard-key" style={{ backgroundColor: HEX_TAUX[couleur] }} />{libelle}</span>)}
        {cible != null && <span><span className="dashboard-key dashboard-target-key" />Objectif {pourcent(cible, 0)}</span>}
      </div>
    </div>
    {lignes.length === 0 && <p className="small text-muted mb-0">Aucun module pour les filtres choisis.</p>}
    {lignes.map(({ valeur, libelle, ind }) => (
      <div className="dashboard-module" key={valeur}>
        <span>{libelle} <span className="text-muted">· {entier(ind.nombre_activites)} act.</span></span>
        <BarreTaux taux={ind.taux_absorption} cible={cible} couleur={couleurAbsorption(ind.taux_absorption)} />
        <strong className="text-end text-nowrap">{pourcent(ind.taux_absorption, 1)}</strong>
      </div>
    ))}
  </div></div>;
}

function StatutsActivites({ statuts, total }) {
  const lignes = statuts.map((s) => ({ ...s, nombre: total.par_statut[s.code] || 0 }))
    .filter((s) => s.nombre > 0).sort((a, b) => b.nombre - a.nombre);
  return <div className="card h-100"><div className="card-body">
    <h2 className="dashboard-title">Activités par statut</h2>
    {lignes.length === 0 ? <p className="small text-muted mb-0">Aucune activité pour les filtres choisis.</p> : <>
      <div className="dashboard-status-track mb-2" aria-hidden="true">
        {lignes.map((s) => <span key={s.code} style={{ backgroundColor: TEINTES_STATUT[s.code], flex: s.nombre }} />)}
      </div>
      <dl className="dashboard-stat-list row gx-3">
        {lignes.map((s) => <div className="col-sm-6" key={s.code}>
          <dt><span className="dashboard-key" style={{ backgroundColor: TEINTES_STATUT[s.code] }} />{s.libelle}</dt><dd>{entier(s.nombre)}</dd>
        </div>)}
      </dl>
    </>}
  </div></div>;
}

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
      <h3 className="h6">Suivi technique, budget et prévisions</h3>
      <div className="table-defilement mb-4" role="region" aria-label="Tableau technico-financier" tabIndex={0}>
        <table className="table table-entetes-fixes table-sm table-hover align-middle tdb-chiffres mb-0">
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
      <div className="table-defilement table-defilement-page" role="region" aria-label="Statuts des activités" tabIndex={0}>
        <table className="table table-entetes-fixes table-sm align-middle mb-0">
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

export default function TableauDeBord({ export: urlExport, geo: urlGeo, validation: urlValidation }) {
  const [filtres, setFiltres] = useState(() => filtresDepuisUrl(CLES));
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");
  const [actualisation, setActualisation] = useState(false);
  const [onglet, setOnglet] = useState("module");

  useEffect(() => {
    let actif = true;
    filtresVersUrl(filtres);
    setActualisation(true);
    lire("/api/tableau-de-bord/", filtres)
      .then((d) => { if (actif) { setDonnees(d); setErreur(""); } })
      .catch((e) => { if (actif) setErreur(e.message); })
      .finally(() => { if (actif) setActualisation(false); });
    return () => { actif = false; };
  }, [filtres]);

  // Le district dépend de la région (ch. 6) : changer de région efface le district.
  // Filtres dépendants (ch. 6) : changer de région efface le district, changer de groupe efface l'élément de coût.
  const changer = (cle, valeur) => setFiltres((f) => ({ ...f, [cle]: valeur,
    ...(cle === "region" ? { district: "" } : {}), ...(cle === "groupe" ? { element: "" } : {}) }));
  const nbFiltres = Object.values(filtres).filter(Boolean).length;
  const requete = useMemo(() => new URLSearchParams(Object.entries(filtres).filter(([, v]) => v)).toString(), [filtres]);

  if (erreur) return <Erreur message={erreur} />;
  if (!donnees) return <Chargement />;
  const t = donnees.total;
  const modules = donnees.axes.find((a) => a.cle === "module")?.lignes || [];
  const axe = donnees.axes.find((a) => a.cle === onglet) || donnees.axes[0];

  const filtre = (c) => (
    <div key={c}>
      <div className="small text-muted mb-1">{LIBELLES_PRINCIPAUX[c] || COURT[c]}</div>
      <MultiSelecteur nom={c} valeur={filtres[c]} options={donnees.choix[c]} tous={TOUS[c]} court={COURT[c]} onChange={changer} />
    </div>
  );
  const autresFiltres = CLES.filter((c) => !FILTRES_PRINCIPAUX.includes(c) && (c !== "district" || donnees.choix.district.length));
  const cible = donnees.objectif_absorption;

  return (
    <div>
      <header className="dashboard-header mb-3">
        <div>
          <h1>Tableau de bord</h1>
          <p className="text-muted small mb-0">Programme GC7 · Plan de suivi SRPS</p>
        </div>
        <div className="d-flex flex-wrap gap-2 no-print">
          <button type="button" className="btn btn-sm btn-outline-secondary" disabled={actualisation} onClick={() => window.print()}>Imprimer / PDF</button>
          <a className="btn btn-sm btn-primary" href={urlExport + (requete ? "?" + requete : "")}>Exporter Excel</a>
        </div>
      </header>

      <div className="no-print mb-3">
        <div className="d-flex align-items-center flex-wrap gap-3 mb-2">
          <h2 className="h6 mb-0">Filtres {nbFiltres > 0 && <span className="badge text-bg-light border">{nbFiltres}</span>}</h2>
          {nbFiltres > 0 && <button type="button" className="btn btn-sm btn-link p-0" onClick={() => setFiltres(Object.fromEntries(CLES.map((c) => [c, ""])))}>Effacer les filtres</button>}
          <span className="small text-muted ms-auto" role="status">
            {actualisation ? "Actualisation…" : entier(t.nombre_activites) + (t.nombre_activites === 1 ? " activité" : " activités")}
          </span>
        </div>
        <div className="dashboard-filters">
          {FILTRES_PRINCIPAUX.map(filtre)}
        </div>
        <details className="mt-2" open={autresFiltres.some((c) => filtres[c]) || undefined}>
          <summary className="small text-muted">Autres filtres</summary>
          <div className="dashboard-filters mt-2">{autresFiltres.map(filtre)}</div>
        </details>
      </div>

      {t.nombre_activites === 0 ? (
        <p className="alert alert-info">{nbFiltres ? "Aucune activité ne correspond aux filtres choisis." : "Aucune activité disponible."}</p>
      ) : <>
      <div className="dashboard-notice mb-3 small">
        <span><strong>Chiffres validés uniquement.</strong> {donnees.en_attente > 0 && <span className="text-muted">{donnees.en_attente} {donnees.en_attente === 1 ? "saisie en attente de validation" : "saisies en attente de validation"}.</span>}</span>
        {urlValidation && donnees.en_attente > 0 && <a className="fw-semibold no-print" href={urlValidation}>Voir les saisies</a>}
      </div>

      <div className="row g-3 mb-3">
        <div className="col-12 col-sm-6 col-xl-3"><div className="card h-100"><div className="card-body">
          <div className="small text-muted">Budget pluriannuel</div>
          <div className="dashboard-value my-1">{montant(t.budget_pluriannuel)} <span className="dashboard-currency text-muted">USD</span></div>
          <div className="small text-muted">{entier(t.nombre_activites)} activité{t.nombre_activites > 1 ? "s" : ""} · reste {montant(t.budget_restant)} USD</div>
        </div></div></div>
        <div className="col-12 col-sm-6 col-xl-3"><CarteTaux titre="Taux d’absorption" taux={t.taux_absorption} cible={cible}
          couleur={couleurAbsorption(t.taux_absorption)} sous={cible == null ? "Réalisation cumulée / budget pluriannuel" : "Objectif " + pourcent(cible, 0) + (t.taux_absorption != null && t.taux_absorption < cible ? " · écart " + ((cible - t.taux_absorption) * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " pts" : "")} /></div>
        <div className="col-12 col-sm-6 col-xl-3"><CarteTaux titre="Taux de clôture" taux={t.taux_cloture}
          sous={t.terminees + " terminées + " + t.abandonnees + " abandonnées sur " + t.nombre_activites} /></div>
        <div className="col-12 col-sm-6 col-xl-3"><CarteTaux titre="Réalisation physique pondérée" taux={t.taux_pondere}
          sous={t.nb_physique + " activités avec résultat saisi sur " + t.nombre_activites} /></div>
      </div>

      {t.gc7_periode != null && (
        <div className="alert alert-info py-2 small">
          Filtre période {t.periodes} : <strong>{montant(t.gc7_periode)} USD</strong> dépensés (comptabilité GC7) sur ces périodes
          par les {t.nombre_activites} activités affichées. Les autres chiffres restent cumulés depuis le début du programme.
        </div>
      )}

      <AbsorptionParModule modules={modules} cible={cible} />

      <div className="row g-3 mb-3">
        <div className="col-lg-6"><StatutsActivites statuts={donnees.statuts} total={t} /></div>
        <div className="col-lg-6"><div className="card h-100"><div className="card-body">
          <h2 className="dashboard-title">Budget GC7</h2>
          <dl className="dashboard-stat-list">
            <div><dt>Réalisation cumulée (Plan-Suivi)</dt><dd>{montant(t.realisation_cumulee)} USD</dd></div>
            <div><dt><a href="/budget/tableau-de-bord/">Cumul comptable GC7</a></dt><dd>{t.cumul_gc7 == null ? "—" : montant(t.cumul_gc7) + " USD"}</dd></div>
            <div><dt>Écart avec le GC7</dt><dd>{t.ecart_gc7 == null ? "—" : montant(t.ecart_gc7) + " USD"}</dd></div>
            <div><dt>Absorption prévisionnelle</dt><dd>{pourcent(t.absorption_previsionnelle, 1)}</dd></div>
          </dl>
        </div></div></div>
      </div>

      <div className="row g-3 mb-3">
        <div className="col-6 col-lg"><CarteChiffre titre="Activités" valeur={t.nombre_activites} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Terminées" valeur={t.terminees} couleur="success" /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Abandonnées" valeur={t.abandonnees} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Restantes" valeur={t.restantes} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Performance SRPS CS7" valeur={pourcent(t.performance)} aide="% Clôture × % Absorption, formule d'Excel" /></div>
      </div>
      <div className="row g-3 mb-3">
        <div className="col-md-6"><CarteChiffre titre="Réalisation prévisionnelle (clôture)" valeur={montant(t.realisation_previsionnelle)} /></div>
        <div className="col-md-6"><CarteChiffre titre="Reliquat (réaffectable)" valeur={montant(t.reliquat)} /></div>
      </div>

      <div className="card mb-3"><div className="card-body">
        <h2 className="dashboard-title">Budget pluriannuel par module (USD)</h2>
        <Repartition libelles={modules.map((m) => m.libelle)} valeurs={modules.map((m) => m.ind.budget_pluriannuel)} unite="USD" label="Répartition du budget par module" />
      </div></div>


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
        Couleurs : rouge &lt; 30 %, jaune 30–60 %, bleu 60–95 %, vert &gt; 95 % ; absorption &gt; 100 % en rouge.
      </p>
      </>}
    </div>
  );
}
