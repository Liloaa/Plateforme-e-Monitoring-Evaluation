// Filtre à choix multiples (cahier des charges, ch. 6) : liste déroulante de cases à cocher.
// La valeur est une chaîne « a,b,c » : c'est la forme gardée dans l'URL et envoyée à l'API.
import { useEffect, useRef, useState } from "react";

export default function MultiSelecteur({ nom, valeur, options, tous, court, onChange }) {
  const [ouvert, setOuvert] = useState(false);
  const boite = useRef(null);
  const choisis = valeur ? valeur.split(",") : [];

  useEffect(() => {
    if (!ouvert) return undefined;
    const fermer = (e) => { if (boite.current && !boite.current.contains(e.target)) setOuvert(false); };
    const echap = (e) => { if (e.key === "Escape") setOuvert(false); };
    document.addEventListener("mousedown", fermer);
    document.addEventListener("keydown", echap);
    return () => { document.removeEventListener("mousedown", fermer); document.removeEventListener("keydown", echap); };
  }, [ouvert]);

  const basculer = (v) => {
    const suivant = choisis.includes(v) ? choisis.filter((x) => x !== v) : [...choisis, v];
    onChange(nom, suivant.join(","));
  };
  const libelle = (v) => options.find((o) => o.valeur === v)?.libelle || v;
  const texte = !choisis.length ? tous : choisis.length === 1 ? libelle(choisis[0]) : `${court} (${choisis.length})`;

  return (
    <div className="position-relative" ref={boite}>
      <button type="button" className="form-select text-start text-truncate" aria-haspopup="listbox" aria-expanded={ouvert}
              onClick={() => setOuvert(!ouvert)} title={choisis.map(libelle).join(", ") || tous}>
        {texte}
      </button>
      {ouvert && (
        <div className="filtre-multiple-liste" role="listbox" aria-multiselectable="true">
          {options.map((o) => (
            <label key={o.valeur} className="form-check small">
              <input type="checkbox" className="form-check-input" checked={choisis.includes(o.valeur)} onChange={() => basculer(o.valeur)} />
              <span className="form-check-label">{o.libelle}</span>
            </label>
          ))}
          {!options.length && <span className="small text-muted">Aucun choix.</span>}
          {choisis.length > 0 && (
            <button type="button" className="btn btn-link btn-sm p-0 mt-1" onClick={() => onChange(nom, "")}>Tout effacer</button>
          )}
        </div>
      )}
    </div>
  );
}
