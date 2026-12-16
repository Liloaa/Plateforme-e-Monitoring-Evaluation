// Formats français et couleurs métier (mêmes règles que les écrans Django).
const nb2 = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nb0 = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });

export const montant = (v) => (v == null ? "—" : nb2.format(v));
export const entier = (v) => (v == null ? "—" : nb0.format(v));
export const pourcent = (v, decimales = 2) =>
  v == null ? "—" : (v * 100).toLocaleString("fr-FR", { minimumFractionDigits: decimales, maximumFractionDigits: decimales }) + " %";

// RG7, couleurs officielles du cahier des charges (ch. 8) : classes taux-… définies dans base.html.
export const couleurTaux = (v) => (v == null ? "secondary" : v < 0.3 ? "taux-rouge" : v < 0.6 ? "taux-jaune" : v <= 0.95 ? "taux-bleu" : "taux-vert");
// Absorption : au-delà de 100 %, dépassement de budget, en rouge.
export const couleurAbsorption = (v) => (v != null && v > 1 ? "taux-rouge" : couleurTaux(v));
export const HEX_TAUX = { "taux-rouge": "#FF0000", "taux-jaune": "#FFC000", "taux-bleu": "#0070C0", "taux-vert": "#00B050", secondary: "#ced4da" };

export const COULEURS_STATUT = {
  "Non démarrée": "secondary", "Initiée": "info", "Démarrée": "primary", "En cours": "primary",
  "Terminée": "success", "Abandonnée": "dark",
};

// Palette catégorielle validée (ordre fixe), la même que static/js/graphiques.js.
export const PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"];
