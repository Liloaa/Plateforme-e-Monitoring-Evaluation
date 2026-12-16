import { couleurTaux } from "../format.js";

export function CarteChiffre({ titre, valeur, sous, couleur, aide }) {
  return (
    <div className="card carte-chiffre h-100" title={aide}>
      <div className="card-body py-2">
        <div className="small text-muted">{titre}</div>
        <div className={"valeur" + (couleur ? " text-" + couleur : "")}>{valeur}</div>
        {sous && <div className="small text-muted">{sous}</div>}
      </div>
    </div>
  );
}

export function BadgeTaux({ valeur, texte, couleur }) {
  if (valeur == null) return <span className="text-muted small" title="Aucune donnée">—</span>;
  return <span className={"badge text-bg-" + (couleur || couleurTaux(valeur))}>{texte}</span>;
}

export function Chargement() {
  return (
    <div className="d-flex align-items-center gap-2 text-muted py-5 justify-content-center">
      <div className="spinner-border spinner-border-sm" role="status" /> Chargement…
    </div>
  );
}

export function Erreur({ message }) {
  return <div className="alert alert-danger">{message}</div>;
}

export function Selecteur({ nom, valeur, options, tous, onChange }) {
  return (
    <select className="form-select" name={nom} value={valeur} onChange={(e) => onChange(nom, e.target.value)}>
      <option value="">{tous}</option>
      {options.map((o) => (
        <option key={o.valeur} value={o.valeur}>{o.libelle.length > 60 ? o.libelle.slice(0, 59) + "…" : o.libelle}</option>
      ))}
    </select>
  );
}
