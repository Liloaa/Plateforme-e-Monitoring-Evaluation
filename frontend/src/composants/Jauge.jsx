// Jauge demi-cercle (cahier des charges, ch. 10 : « Taux Absorption jauge couleur »).
// Couleur officielle du taux (ch. 8) ; repères aux seuils 30 %, 60 % et 95 %. Au-delà de 100 %, l'arc est plein
// et la jauge signale le dépassement. « cible » (facultative) trace l'objectif en trait foncé (Paramétrage, Q7).
import { HEX_TAUX, couleurTaux, pourcent } from "../format.js";

const R = 80, CX = 100, CY = 96, EP = 18;
const point = (t, r = R) => [CX - r * Math.cos(Math.PI * t), CY - r * Math.sin(Math.PI * t)];
const arc = (t0, t1) => {
  const [x0, y0] = point(t0), [x1, y1] = point(t1);
  return `M${x0.toFixed(1)},${y0.toFixed(1)} A${R},${R} 0 0 1 ${x1.toFixed(1)},${y1.toFixed(1)}`;
};

export default function Jauge({ titre, valeur, couleur, sous, aide, cible }) {
  const classe = couleur || couleurTaux(valeur);
  const hex = HEX_TAUX[classe] || HEX_TAUX.secondary;
  const t = valeur == null ? 0 : Math.max(0, Math.min(1, valeur));
  const depasse = valeur != null && valeur > 1;
  return (
    <div className="card h-100" title={aide}>
      <div className="card-body py-2 text-center">
        <div className="small text-muted text-start">{titre}</div>
        <svg viewBox="0 0 200 112" style={{ width: "100%", maxWidth: 230 }} role="img"
             aria-label={`${titre} : ${valeur == null ? "aucune donnée" : pourcent(valeur, 1)}`}>
          <path d={arc(0, 1)} fill="none" stroke="#e9ecef" strokeWidth={EP} />
          {t > 0 && <path d={arc(0, t)} fill="none" stroke={hex} strokeWidth={EP} />}
          {[0.3, 0.6, 0.95].map((s) => {
            const [a, b] = point(s, R - EP / 2 - 2), [c, d] = point(s, R + EP / 2 + 2);
            return <line key={s} x1={a} y1={b} x2={c} y2={d} stroke="#fff" strokeWidth="2" />;
          })}
          {cible != null && cible > 0 && cible <= 1 && (() => {
            const [a, b] = point(cible, R - EP / 2 - 5), [c, d] = point(cible, R + EP / 2 + 5);
            return <line x1={a} y1={b} x2={c} y2={d} stroke="#191919" strokeWidth="3" strokeLinecap="round">
              <title>{`Objectif : ${pourcent(cible, 0)}`}</title></line>;
          })()}
          <text x={CX} y={CY - 8} textAnchor="middle" fontSize="26" fontWeight="600" fill="#191919">
            {valeur == null ? "—" : pourcent(valeur, 1)}
          </text>
          <text x={CX - R} y={CY + 14} textAnchor="middle" fontSize="10" fill="#6c757d">0 %</text>
          <text x={CX + R} y={CY + 14} textAnchor="middle" fontSize="10" fill="#6c757d">100 %</text>
        </svg>
        {depasse && <div className="small fw-semibold" style={{ color: "#E00000" }}>Dépassement du budget</div>}
        {sous && <div className="small text-muted">{sous}</div>}
        {cible != null && <div className="small text-muted">▮ Objectif : {pourcent(cible, 0)}{valeur != null && valeur < cible ? ` (écart ${pourcent(cible - valeur, 1)})` : ""}</div>}
      </div>
    </div>
  );
}
