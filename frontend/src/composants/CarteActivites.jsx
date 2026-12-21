// Carte des activités (cahier des charges, ch. 5) : chaque région, puis chaque district de la région choisie,
// prend la couleur officielle de son taux moyen pondéré (formule du ch. 3). Même dessin que la carte RMA :
// contours simplifiés, sans fond de carte en ligne.
import { useEffect, useMemo, useState } from "react";
import { HEX_TAUX, couleurTaux, entier, montant, pourcent } from "../format.js";
import { BadgeTaux } from "./Communs.jsx";

const GRIS = "#e9ecef";
let cacheGeo = null;
const chargerGeo = (url) => (cacheGeo = cacheGeo || fetch(url).then((r) => r.json()));

function projeter(features) {
  let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9;
  features.forEach((f) => f.geometry.coordinates.forEach((p) => p[0].forEach(([x, y]) => {
    minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y);
  })));
  const k = Math.cos(((minY + maxY) / 2) * Math.PI / 180), l = 300, h = 460, m = 6;
  const e = Math.min((l - 2 * m) / ((maxX - minX) * k), (h - 2 * m) / (maxY - minY));
  const dx = (l - (maxX - minX) * k * e) / 2;
  const proj = ([x, y]) => [dx + (x - minX) * k * e, m + (maxY - y) * e];
  const chemin = (g) => g.coordinates.map((poly) => poly.map((ring) =>
    "M" + ring.map((p) => proj(p).map((n) => n.toFixed(1)).join(",")).join("L") + "Z").join("")).join("");
  return { chemin, largeur: l, hauteur: (maxY - minY) * e + 2 * m };
}

export default function CarteActivites({ urlGeo, carte, couleurFiltre, onRegion, onDistrict, district }) {
  const [geo, setGeo] = useState(null);
  const [bulle, setBulle] = useState(null);
  useEffect(() => { chargerGeo(urlGeo).then(setGeo).catch(() => setGeo(false)); }, [urlGeo]);

  const vueDistricts = Boolean(carte.region);
  const zones = vueDistricts ? carte.districts : carte.regions;

  const dessin = useMemo(() => {
    if (!geo) return null;
    const feats = vueDistricts ? geo.features.filter((f) => f.properties.region === carte.region) : geo.features;
    if (!feats.length) return null;
    const { chemin, largeur, hauteur } = projeter(feats);
    const groupes = {};
    feats.forEach((f) => {
      const cle = vueDistricts ? f.properties.pcode : f.properties.region;
      (groupes[cle] = groupes[cle] || []).push(chemin(f.geometry));
    });
    return { groupes, largeur, hauteur };
  }, [geo, vueDistricts, carte.region]);

  const remplissage = (z) => {
    if (!z || z.taux == null) return GRIS;
    if (couleurFiltre && z.couleur !== couleurFiltre) return GRIS;
    return HEX_TAUX[couleurTaux(z.taux)];
  };
  const choisir = (pc) => (vueDistricts ? onDistrict(district === pc ? "" : pc) : onRegion(pc));
  const classement = Object.entries(zones).filter(([, z]) => z.nb).sort((a, b) => (b[1].taux ?? -1) - (a[1].taux ?? -1));

  if (geo === false) return <p className="small text-danger">Contours de la carte introuvables.</p>;
  return (
    <div className="row g-3">
      <div className="col-md-6 position-relative">
        {vueDistricts && <div className="small mb-1"><a href="#" onClick={(e) => { e.preventDefault(); onRegion(""); }}>← Toute la carte</a></div>}
        {!dessin ? <p className="small text-muted">Chargement de la carte…</p> : (
          <svg viewBox={`0 0 ${dessin.largeur} ${dessin.hauteur}`} className="w-100" style={{ maxHeight: 460 }}
               role="img" aria-label={`Taux de réalisation physique pondéré par ${vueDistricts ? "district" : "région"}`}
               onMouseLeave={() => setBulle(null)}>
            {Object.entries(dessin.groupes).map(([pc, chemins]) => {
              const z = zones[pc];
              const actif = (vueDistricts && district === pc) || bulle?.pc === pc;
              const fond = remplissage(z);
              return (
                <g key={pc} style={{ cursor: "pointer" }} onClick={() => choisir(pc)}
                   onMouseMove={(ev) => {
                     const b = ev.currentTarget.ownerSVGElement.parentElement.getBoundingClientRect();
                     setBulle({ x: ev.clientX - b.left + 12, y: ev.clientY - b.top + 12, pc });
                   }}>
                  {chemins.map((d, i) => <path key={"t" + i} d={d} fill="#fff" stroke={actif ? "#191919" : "#fff"} strokeWidth={actif ? 3 : 2} strokeLinejoin="round" />)}
                  {chemins.map((d, i) => <path key={"f" + i} d={d} fill={fond} stroke={fond} strokeWidth={0.9} strokeLinejoin="round" />)}
                </g>
              );
            })}
          </svg>
        )}
        {bulle && zones[bulle.pc] && (
          <div className="carte-bulle" style={{ left: bulle.x, top: bulle.y }}>
            <strong>{zones[bulle.pc].nom}</strong><br />
            Taux pondéré : {pourcent(zones[bulle.pc].taux, 1)}<br />
            <span className="text-muted">{entier(zones[bulle.pc].nb)} activité{zones[bulle.pc].nb > 1 ? "s" : ""}, dont {zones[bulle.pc].nb_physique} avec résultat ·
              budget {montant(zones[bulle.pc].budget)} USD</span>
          </div>
        )}
        <div className="d-flex flex-wrap gap-2 small text-muted mt-1">
          {[["#FF0000", "< 30 %"], ["#FFC000", "30–60 %"], ["#0070C0", "60–95 %"], ["#00B050", "> 95 %"], [GRIS, "sans résultat"]].map(([c, l]) => (
            <span key={l}><span style={{ display: "inline-block", width: 12, height: 12, background: c, border: "1px solid #ced4da", verticalAlign: -2 }} /> {l}</span>
          ))}
        </div>
      </div>
      <div className="col-md-6">
        <div className="table-defilement mb-2" role="region" aria-label="Classement des zones d’intervention" tabIndex={0}>
        <table className="table table-entetes-fixes table-sm small mb-0">
          <thead><tr><th>{vueDistricts ? "District" : "Région"}</th><th className="text-end">Activités</th><th className="text-end">Taux pondéré</th><th className="text-end">Budget (USD)</th></tr></thead>
          <tbody>
            {classement.map(([pc, z]) => (
              <tr key={pc} className={district === pc ? "table-primary" : ""}>
                <td><a href="#" onClick={(e) => { e.preventDefault(); choisir(pc); }}>{z.nom}</a></td>
                <td className="text-end">{z.nb}</td>
                <td className="text-end"><BadgeTaux valeur={z.taux} texte={pourcent(z.taux, 1)} /></td>
                <td className="text-end text-nowrap">{montant(z.budget)}</td>
              </tr>
            ))}
            {classement.length === 0 && <tr><td colSpan={4} className="text-muted">Aucune activité localisée {vueDistricts ? "dans un district de cette région" : "pour l'instant"}.</td></tr>}
          </tbody>
        </table>
        </div>
        <p className="small mb-1">
          {vueDistricts
            ? <>Activités localisées sur toute la région : {carte.niveau_region}</>
            : <><a href="#" onClick={(e) => { e.preventDefault(); onRegion("national"); }}>Niveau national</a> : {carte.national} ·{" "}
                <a href="#" onClick={(e) => { e.preventDefault(); onRegion("aucune"); }}>Non localisées</a> : {carte.non_localisees}</>}
        </p>
        <p className="small text-muted mb-0">
          Couleur = taux moyen pondéré (formule du cahier des charges) des activités de la zone qui ont un résultat saisi.
          {vueDistricts ? " Cliquer sur un district filtre le tableau de bord." : " Cliquer sur une région affiche ses districts."}
        </p>
      </div>
    </div>
  );
}
