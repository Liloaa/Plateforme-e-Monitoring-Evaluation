// Tableau de bord des tâches (cahier des charges, ch. 10) : KPIs, barres empilées par type d'activité,
// échéances et « Gantt T1–T10 » (grille : une ligne par activité, une colonne par étape, couleur = état).
// Données : /api/taches/ — mêmes filtres que le tableau de bord des activités, plus le type d'activité.
import { useEffect, useMemo, useState } from "react";
import { Chart as ChartJS, BarElement, CategoryScale, LinearScale, Tooltip, Legend } from "chart.js";
import { Bar } from "react-chartjs-2";
import { filtresDepuisUrl, filtresVersUrl, lire } from "../api.js";
import { COULEURS_STATUT, entier, pourcent } from "../format.js";
import { CarteChiffre, Chargement, Erreur } from "../composants/Communs.jsx";
import MultiSelecteur from "../composants/MultiSelecteur.jsx";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip, Legend);

const CLES = ["type", "module", "groupe", "element", "agmo", "responsable", "region", "district", "periode", "couleur"];
const TOUS = { type: "Tous les types d'activité", module: "Tous les modules", groupe: "Tous les groupes de coût",
  element: "Tous les éléments de coût", agmo: "Toutes les AGMO", responsable: "Tous les responsables",
  region: "Toutes les régions", district: "Tous les districts", periode: "Toutes les périodes", couleur: "Toutes les couleurs" };
const COURT = { type: "Types", module: "Modules", groupe: "Groupes", element: "Éléments", agmo: "AGMO",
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

function GrilleType({ bloc, etats, masquerCloses }) {
  const parCode = Object.fromEntries(etats.map((e) => [e.code, e]));
  const lignes = masquerCloses ? bloc.lignes.filter((l) => l.statut !== "Terminée" && l.statut !== "Abandonnée") : bloc.lignes;
  return (
    <div className="mb-4">
      <h3 className="h6 mb-2">{bloc.code} : {bloc.libelle} <span className="text-muted fw-normal">— {lignes.length} activité{lignes.length > 1 ? "s" : ""}</span></h3>
      {lignes.length === 0 ? <p className="small text-muted">Aucune activité en cours pour ce type.</p> : (
        <div className="table-responsive">
          <table className="table table-sm table-bordered align-middle gantt-grille mb-0">
            <thead className="table-light"><tr>
              <th className="gantt-activite">Activité</th><th>Statut</th>
              {bloc.etapes.map((e) => <th key={e.ordre} className="text-center" title={`${e.code} : ${e.libelle} (statut associé : ${e.statut})`}>{e.code}</th>)}
            </tr></thead>
            <tbody>
              {lignes.map((l) => (
                <tr key={l.code}>
                  <td className="gantt-activite small" title={l.intitule}>
                    {l.lien ? <a href={`/activites/${l.code}/`}>{l.code}</a> : <strong>{l.code}</strong>}{" "}
                    <span className="text-muted">{l.intitule.length > 42 ? l.intitule.slice(0, 41) + "…" : l.intitule}</span>
                  </td>
                  <td className="small text-nowrap"><span className={"badge text-bg-" + (COULEURS_STATUT[l.statut] || "secondary")}>{l.statut}</span>
                    {l.delai === "En retard" && <span className="badge text-bg-taux-rouge ms-1">En retard</span>}</td>
                  {l.cellules.map((c, i) => {
                    const e = c ? parCode[c.etat] : null;
                    return (
                      <td key={i} className="text-center p-1" title={c ? `${c.bulle} — ${e.libelle}` : "Pas de tâche"}
                          style={e ? { background: e.fond, color: e.texte } : undefined}>
                        {e && <span className="gantt-texte">{e.symbole}{c.date ? " " + c.date : ""}</span>}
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
  const [masquerCloses, setMasquerCloses] = useState(false);

  useEffect(() => {
    let actif = true;
    filtresVersUrl(filtres);
    lire("/api/taches/", filtres).then((d) => actif && (setDonnees(d), setErreur(""))).catch((e) => actif && setErreur(e.message));
    return () => { actif = false; };
  }, [filtres]);

  const changer = (cle, valeur) => setFiltres((f) => ({ ...f, [cle]: valeur,
    ...(cle === "region" ? { district: "" } : {}), ...(cle === "groupe" ? { element: "" } : {}) }));
  const requete = useMemo(() => new URLSearchParams(Object.entries(filtres).filter(([, v]) => v)).toString(), [filtres]);
  const filtresActifs = Object.values(filtres).some(Boolean);

  if (erreur) return <Erreur message={erreur} />;
  if (!donnees) return <Chargement />;
  const t = donnees.total;
  const pe = t.par_etat;
  const types = donnees.types;
  const libellesTypes = types.map((b) => [b.code, b.libelle.split(",")[0].trim()]);
  const etatsBarres = donnees.etats.filter((e) => e.code !== "sans_objet");
  const fondBarre = (e) => (e.code === "a_venir" ? "#9ec5fe" : e.code === "non_planifiee" ? "#ced4da" : e.fond);

  return (
    <div>
      <div className="d-flex flex-wrap justify-content-between align-items-end gap-2 mb-3">
        <div>
          <h1 className="h3 mb-0">Tableau de bord des tâches</h1>
          <p className="text-muted small mb-0">Étapes T1 à T{Math.max(0, ...types.map((b) => b.etapes.length))} de chaque activité (feuille Suivi_Tâches). Situation au {new Date(donnees.aujourd_hui).toLocaleDateString("fr-FR")}.</p>
        </div>
        <div className="d-flex gap-2 no-print">
          <a className="btn btn-sm btn-outline-success" href={urlExport + (requete ? "?" + requete : "")} title="Télécharger ce qui est affiché (mêmes filtres) au format Excel">⬇ Excel</a>
          <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => window.print()}>Imprimer / PDF</button>
        </div>
      </div>

      <div className="row g-2 mb-3 no-print">
        {CLES.filter((c) => c !== "district" || donnees.choix.district.length).map((c) => (
          <div className="col-6 col-md-4 col-xl" key={c}>
            <MultiSelecteur nom={c} valeur={filtres[c]} options={donnees.choix[c]} tous={TOUS[c]} court={COURT[c]} onChange={changer} />
          </div>
        ))}
        {filtresActifs && <div className="col-12"><a href="#" className="small" onClick={(e) => { e.preventDefault(); setFiltres(Object.fromEntries(CLES.map((c) => [c, ""]))); }}>Réinitialiser les filtres</a></div>}
      </div>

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

      {donnees.echeances.length > 0 && (
        <div className="card my-4"><div className="card-body">
          <h2 className="h6 mb-2">Tâches en retard et échéances des 30 prochains jours</h2>
          <div className="table-responsive" style={{ maxHeight: 320 }}>
            <table className="table table-sm align-middle mb-0">
              <thead className="table-light"><tr><th>Activité</th><th>Tâche</th><th>Étape</th><th>Date prévue</th><th className="text-end">Échéance</th></tr></thead>
              <tbody>
                {donnees.echeances.map((e, i) => (
                  <tr key={i}>
                    <td>{e.lien ? <a href={`/activites/${e.activite}/`}>{e.activite}</a> : e.activite}</td>
                    <td>{e.tache}</td><td className="small">{e.libelle}</td>
                    <td>{new Date(e.date_prevue).toLocaleDateString("fr-FR")}</td>
                    <td className="text-end">{e.jours < 0
                      ? <span className="badge text-bg-taux-rouge">{-e.jours} j de retard</span>
                      : <span className="badge text-bg-taux-jaune">dans {e.jours} j</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div></div>
      )}

      <div className="card mb-4"><div className="card-body">
        <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2">
          <h2 className="h6 mb-0">Gantt des étapes T1–T{Math.max(0, ...types.map((b) => b.etapes.length))} de toutes les activités</h2>
          <div className="form-check form-switch small mb-0 no-print">
            <input className="form-check-input" type="checkbox" id="masquer-closes" checked={masquerCloses} onChange={(e) => setMasquerCloses(e.target.checked)} />
            <label className="form-check-label" htmlFor="masquer-closes">Masquer les activités terminées ou abandonnées</label>
          </div>
        </div>
        <p className="small text-muted mb-2">Chaque case est une étape : date de réalisation si elle est faite, sinon date prévue (jj/mm/aa). Survoler une case donne le détail ; le code de l'activité ouvre sa fiche et son Gantt daté. Les étapes diffèrent selon le type d'activité : une grille par type.</p>
        <Legende etats={donnees.etats} />
        {types.length === 0 ? <p className="text-muted">Aucune activité pour ces filtres.</p>
          : types.map((b) => <GrilleType key={b.code} bloc={b} etats={donnees.etats} masquerCloses={masquerCloses} />)}
      </div></div>
    </div>
  );
}
