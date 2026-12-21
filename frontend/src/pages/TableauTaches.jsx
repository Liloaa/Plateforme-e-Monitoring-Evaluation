// Tableau de bord des tâches (cahier des charges, ch. 10) : KPIs, barres empilées par type d'activité,
// échéances et « Gantt T1–T10 » (grille : une ligne par activité, une colonne par étape, couleur = état).
// Données : /api/taches/ — mêmes filtres que le tableau de bord des activités.
import { useEffect, useMemo, useRef, useState } from "react";
import { Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar } from "react-chartjs-2";
import { filtresDepuisUrl, filtresVersUrl, lire } from "../api.js";
import { COULEURS_STATUT, entier, pourcent } from "../format.js";
import { CarteChiffre, Chargement, Erreur } from "../composants/Communs.jsx";
import MultiSelecteur from "../composants/MultiSelecteur.jsx";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const CLES = ["type", "statut", "module", "groupe", "element", "agmo", "responsable", "region", "district", "periode", "couleur"];
const TOUS = { type: "Tous les types d'activité", statut: "Tous les statuts", module: "Tous les modules", groupe: "Tous les groupes de coût",
  element: "Tous les éléments de coût", agmo: "Toutes les AGMO", responsable: "Tous les responsables",
  region: "Toutes les régions", district: "Tous les districts", periode: "Toutes les périodes", couleur: "Toutes les couleurs" };
const COURT = { type: "Types", statut: "Statuts", module: "Modules", groupe: "Groupes", element: "Éléments", agmo: "AGMO",
  responsable: "Responsables", region: "Régions", district: "Districts", periode: "Périodes", couleur: "Couleurs" };

// Couleurs des statuts d'activité, dans l'ordre d'avancement (mêmes teintes que les badges).
const HEX_STATUT = { "Non démarrée": "#adb5bd", "Initiée": "#5bc0de", "Démarrée": "#8bb8f0", "En cours": "#257de0",
  "Terminée": "#00B050", "Abandonnée": "#495057" };

const AXES = (empile) => ({
  x: { stacked: empile, grid: { display: false }, ticks: { color: "#191919", maxRotation: 0, autoSkip: false } },
  y: { stacked: empile, beginAtZero: true, grid: { color: "#eee" }, ticks: { color: "#666", precision: 0 } },
});
const LEGENDE = { position: "top", align: "start", labels: { color: "#191919", boxWidth: 12 } };

function BarresEmpilees({ libelles, series, unite, label }) {
  const data = {
    labels: libelles,
    datasets: series.map((s) => ({ label: s.libelle, data: s.valeurs, backgroundColor: s.couleur,
      borderColor: "#ffffff", borderWidth: 2, borderSkipped: false, maxBarThickness: 56 })),
  };
  const options = {
    maintainAspectRatio: false, scales: AXES(true),
    plugins: { legend: LEGENDE, tooltip: { mode: "index", filter: (c) => c.parsed.y > 0,
      callbacks: { label: (c) => `${c.dataset.label} : ${entier(c.parsed.y)} ${unite}` } } },
  };
  return <div style={{ height: 300 }}><Bar data={data} options={options} role="img" aria-label={label} /></div>;
}

function Legende({ etats }) {
  return (
    <div className="d-flex flex-wrap gap-3 small mb-2">
      {etats.map((e) => (
        <span key={e.code} className="d-inline-flex align-items-center gap-1">
          <span className="gantt-case" style={{ background: e.fond, color: e.texte }}>{e.symbole}</span>{e.libelle}
        </span>
      ))}
    </div>
  );
}

function urlFiche(code, requete) {
  const params = new URLSearchParams(requete);
  params.set("origine", "taches");
  return `/activites/${encodeURIComponent(code)}/?${params}#taches`;
}

function GrilleType({ bloc, etats, masquerCloses, requete, ouvrir }) {
  const parCode = Object.fromEntries(etats.map((e) => [e.code, e]));
  const lignes = masquerCloses ? bloc.lignes.filter((l) => l.statut !== "Terminée" && l.statut !== "Abandonnée") : bloc.lignes;
  return (
    <div className="mb-4">
      <h3 className="h6 mb-2">{bloc.code} : {bloc.libelle} <span className="text-muted fw-normal">— {lignes.length} activité{lignes.length > 1 ? "s" : ""}</span></h3>
      {lignes.length === 0 ? <p className="small text-muted">Aucune activité en cours pour ce type.</p> : (
        <div className="table-defilement" role="region" aria-label={`Grille des tâches · ${bloc.libelle}`} tabIndex={0}>
          <table className="table table-entetes-fixes table-sm table-bordered align-middle gantt-grille mb-0">
            <thead className="table-light"><tr>
              <th className="gantt-activite">Activité</th><th>Statut</th>
              {bloc.etapes.map((e) => <th key={e.ordre} className="text-center" title={`${e.code} : ${e.libelle} (statut associé : ${e.statut})`}>{e.code}</th>)}
            </tr></thead>
            <tbody>
              {lignes.map((l) => (
                <tr key={l.code}>
                  <td className="gantt-activite small" title={l.intitule}>
                    {l.lien ? <a href={urlFiche(l.code, requete)}>{l.code}</a> : <strong>{l.code}</strong>}{" "}
                    <span className="text-muted">{l.intitule.length > 42 ? l.intitule.slice(0, 41) + "…" : l.intitule}</span>
                  </td>
                  <td className="small text-nowrap"><span className={"badge text-bg-" + (COULEURS_STATUT[l.statut] || "secondary")}>{l.statut}</span>
                    {l.delai === "En retard" && <span className="badge text-bg-taux-rouge ms-1">En retard</span>}</td>
                  {l.cellules.map((c, i) => {
                    const e = c ? parCode[c.etat] : null;
                    return (
                      <td key={i} className="text-center p-1" title={c ? `${c.bulle} — ${e.libelle}` : "Pas de tâche"}
                          style={e ? { background: e.fond, color: e.texte } : undefined}>
                        {e && <button type="button" className="gantt-texte detail-etape"
                          aria-label={`${l.code} · ${c.bulle} · ${e.libelle}`} aria-haspopup="dialog"
                          onClick={() => ouvrir({ ligne: l, cellule: c, etat: e })}>
                          {e.symbole}{c.date ? " " + c.date : ""}
                        </button>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function TableauTaches({ export: urlExport }) {
  const [filtres, setFiltres] = useState(() => filtresDepuisUrl(CLES));
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");
  const dialogue = useRef(null);
  const [detail, setDetail] = useState(null);
  const [echeance, setEcheance] = useState("");
  const [masquerCloses, setMasquerCloses] = useState(false);

  useEffect(() => {
    if (detail) dialogue.current?.showModal();
  }, [detail]);

  useEffect(() => {
    let actif = true;
    filtresVersUrl(filtres);
    lire("/api/taches/", filtres).then((d) => actif && (setDonnees(d), setErreur(""))).catch((e) => actif && setErreur(e.message));
    return () => { actif = false; };
  }, [filtres]);

  const changer = (cle, valeur) => setFiltres((f) => ({ ...f, [cle]: valeur,
    ...(cle === "region" ? { district: "" } : {}), ...(cle === "groupe" ? { element: "" } : {}) }));
  const requete = useMemo(() => new URLSearchParams(Object.entries(filtres).filter(([, v]) => v)).toString(), [filtres]);
  const nbFiltres = Object.values(filtres).filter(Boolean).length;

  if (erreur) return <Erreur message={erreur} />;
  if (!donnees) return <Chargement />;
  const t = donnees.total;
  const pe = t.par_etat;
  const types = donnees.types;
  const libellesTypes = types.map((b) => [b.code, b.libelle.split(",")[0].trim()]);
  const etatsBarres = donnees.etats.filter((e) => e.code !== "sans_objet");
  const fondBarre = (e) => (e.code === "a_venir" ? "#9ec5fe" : e.code === "non_planifiee" ? "#ced4da" : e.fond);

  const visibles = donnees.echeances.filter((e) => !echeance || e.etat === echeance);
  const filtre = (c) => (
    <div key={c}>
      <div className="small text-muted mb-1">{COURT[c]}</div>
      <MultiSelecteur nom={c} valeur={filtres[c]} options={donnees.choix[c]} tous={TOUS[c]} court={COURT[c]} onChange={changer} />
    </div>
  );
  const autres = CLES.slice(3).filter((c) => c !== "district" || donnees.choix.district.length);
  return (
    <div className="suivi-taches">
      <header className="dashboard-header mb-3">
        <div>
          <h1>Tableau de bord des tâches</h1>
          <p className="text-muted small mb-0">Situation au {new Date(donnees.aujourd_hui).toLocaleDateString("fr-FR")}</p>
        </div>
        <div className="d-flex flex-wrap gap-2 no-print">
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => window.print()}>Imprimer / PDF</button>
          <a className="btn btn-sm btn-primary" href={urlExport + (requete ? "?" + requete : "")}>Exporter Excel</a>
        </div>
      </header>
      <div className="no-print mb-3">
        <div className="d-flex flex-wrap align-items-center gap-3 mb-2">
          <h2 className="h6 mb-0">Filtres {nbFiltres > 0 && <span className="badge text-bg-light border">{nbFiltres}</span>}</h2>
          {nbFiltres > 0 && <button type="button" className="btn btn-sm btn-link p-0"
            onClick={() => setFiltres(Object.fromEntries(CLES.map((c) => [c, ""])))}>Effacer les filtres</button>}
        </div>
        <div className="dashboard-filters">{CLES.slice(0, 3).map(filtre)}</div>
        <details className="mt-2" open={autres.some((c) => filtres[c]) || undefined}>
          <summary className="small text-muted">Autres filtres</summary>
          <div className="dashboard-filters mt-2">{autres.map(filtre)}</div>
        </details>
      </div>
      {t.nb_activites === 0 ? <p role="status" className="alert alert-info">Aucune activité pour ces filtres.</p> : <>
      <nav className="d-flex flex-wrap gap-2 mb-3 no-print" aria-label="Sections des tâches">
        <a className="btn btn-sm btn-outline-primary" href="#echeances">Échéances ({donnees.echeances.length})</a>
        <a className="btn btn-sm btn-outline-primary" href="#grille">Grille des étapes</a>
      </nav>

      <h2 className="h6 text-uppercase text-muted mb-2">Activités</h2>
      <div className="row g-3 mb-3">
        <div className="col-6 col-md-3 col-xl"><CarteChiffre titre="Activités" valeur={t.nb_activites} /></div>
        {donnees.statuts.map((s) => (
          <div className="col-6 col-md-3 col-xl" key={s.code}><CarteChiffre titre={s.libelle} valeur={t.par_statut[s.code] || 0} /></div>
        ))}
        <div className="col-6 col-md-3 col-xl"><CarteChiffre titre="En retard" valeur={t.activites_en_retard} couleur={t.activites_en_retard ? "danger" : null}
          aide="Activités non closes qui ont au moins une tâche dont la date prévue est dépassée sans date de réalisation" /></div>
      </div>

      <h2 className="h6 text-uppercase text-muted mb-2">Tâches</h2>
      <div className="row g-3 mb-4">
        <div className="col-6 col-lg"><CarteChiffre titre="Tâches réalisées" valeur={`${entier(t.realisees)} / ${entier(t.taches)}`} sous={pourcent(t.taux_realisees, 1)} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Réalisées à temps" valeur={pourcent(t.taux_a_temps, 0)}
          sous={`${pe.a_temps} sur ${pe.a_temps + pe.realisee_retard} avec date prévue`} aide="Parmi les tâches réalisées qui avaient une date prévue" /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Tâches en retard" valeur={pe.en_retard} couleur={pe.en_retard ? "danger" : null} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Échéance ≤ 30 jours" valeur={pe.bientot} couleur={pe.bientot ? "taux-jaune" : null} aide="Période d'alerte du cahier des charges (ch. 7)" /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="À venir" valeur={pe.a_venir} /></div>
        <div className="col-6 col-lg"><CarteChiffre titre="Sans date prévue" valeur={pe.non_planifiee} aide="Tâches d'activités non closes, ni planifiées ni réalisées" /></div>
      </div>

      <div className="row g-3 mb-2">
        <div className="col-lg-6"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Tâches par type d'activité et par état</h2>
          <BarresEmpilees libelles={libellesTypes} unite="tâches" label="Tâches par type d'activité et par état"
            series={etatsBarres.map((e) => ({ libelle: e.libelle, couleur: fondBarre(e), valeurs: types.map((b) => b.etats[e.code]) }))} />
          <p className="small text-muted mb-0 mt-2">Les {entier(pe.sans_objet)} étapes non réalisées des activités terminées ou abandonnées (sans objet) ne sont pas représentées.</p>
        </div></div></div>
        <div className="col-lg-6"><div className="card h-100"><div className="card-body">
          <h2 className="h6 mb-1">Activités par type et par statut</h2>
          <BarresEmpilees libelles={libellesTypes} unite="activités" label="Activités par type d'activité et par statut"
            series={donnees.statuts.map((s) => ({ libelle: s.libelle, couleur: HEX_STATUT[s.code] || "#adb5bd", valeurs: types.map((b) => b.statuts[s.code] || 0) }))} />
        </div></div></div>
      </div>

      <div id="echeances" className="card my-4"><div className="card-body">
          <h2 className="h6 mb-2">Tâches en retard et échéances des 30 prochains jours</h2>
          {donnees.echeances.length > 0 && <div className="d-flex flex-wrap gap-2 mb-2">
            {[["", "Toutes"], ["en_retard", "En retard"], ["bientot", "À venir"]].map(([code, nom]) =>
              <button type="button" key={code} aria-pressed={echeance === code}
                className={"btn btn-sm " + (echeance === code ? "btn-primary" : "btn-outline-secondary")}
                onClick={() => setEcheance(code)}>{nom} ({code ? donnees.echeances.filter((e) => e.etat === code).length : donnees.echeances.length})</button>)}
          </div>}
          {visibles.length === 0 ? <p className="text-muted mb-0" role="status">Aucune échéance dans cette sélection.</p> :
          <div className="table-defilement" style={{ "--table-hauteur-max": "320px" }} role="region" aria-label="Échéances des tâches" tabIndex={0}>
            <table className="table table-entetes-fixes table-sm align-middle mb-0">
              <thead className="table-light"><tr><th>Activité</th><th>Tâche</th><th>Étape</th><th>Date prévue</th><th className="text-end">Échéance</th></tr></thead>
              <tbody>
                {visibles.map((e, i) => (
                  <tr key={i}>
                    <td>{e.lien ? <a href={urlFiche(e.activite, requete)}>{e.activite}</a> : e.activite}</td>
                    <td>{e.tache}</td><td className="small">{e.libelle}</td>
                    <td>{new Date(e.date_prevue).toLocaleDateString("fr-FR")}</td>
                    <td className="text-end">{e.jours < 0
                      ? <span className="badge text-bg-taux-rouge">{-e.jours} j de retard</span>
                      : <span className="badge text-bg-taux-jaune">{e.jours === 0 ? "Aujourd’hui" : `dans ${e.jours} j`}</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>}
        </div></div>

      <div id="grille" className="card mb-4"><div className="card-body">
        <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
          <h2 className="h6 mb-0">Gantt des étapes T1–T{Math.max(0, ...types.map((b) => b.etapes.length))} de toutes les activités</h2>
          <div className="form-check form-switch small mb-0 no-print">
            <input className="form-check-input" type="checkbox" id="masquer-closes" checked={masquerCloses} onChange={(e) => setMasquerCloses(e.target.checked)} />
            <label className="form-check-label" htmlFor="masquer-closes">Masquer les activités terminées ou abandonnées</label>
          </div>
        </div>
        <p className="small text-muted mb-2">Sélectionnez une case pour voir les dates prévue et réalisée. Les codes cliquables ouvrent les fiches auxquelles vous avez accès.</p>
        <Legende etats={donnees.etats} />
        {types.length === 0 ? <p className="text-muted">Aucune activité pour ces filtres.</p>
          : types.map((b) => <GrilleType key={b.code} bloc={b} etats={donnees.etats} masquerCloses={masquerCloses}
            requete={requete} ouvrir={setDetail} />)}
      </div></div>
      <dialog ref={dialogue} aria-labelledby="titre-etape" className="rounded-3 border p-4" onClose={() => setDetail(null)}>
        {detail && <>
          <h2 id="titre-etape" className="h5">{detail.ligne.code} · {detail.etat.libelle}</h2>
          <p className="text-muted small">{detail.ligne.intitule}</p>
          <p>{detail.cellule.bulle}</p>
          <div className="d-flex flex-wrap justify-content-end gap-2">
            <button type="button" className="btn btn-outline-secondary" onClick={() => dialogue.current.close()}>Fermer</button>
            {detail.ligne.lien && <a className="btn btn-primary" href={urlFiche(detail.ligne.code, requete)}>Ouvrir la fiche</a>}
          </div>
        </>}
      </dialog>
      </>}
    </div>
  );
}
