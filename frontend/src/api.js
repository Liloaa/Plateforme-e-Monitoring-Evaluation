// Appels à l'API Django (/api/…). La session du site sert d'authentification : aucun jeton à gérer.
export async function lire(chemin, params = {}) {
  const requete = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null));
  const url = chemin + (requete.toString() ? "?" + requete : "");
  const r = await fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } });
  if (r.status === 403) {
    const d = await r.json().catch(() => ({}));
    throw new Error(d.detail || "Accès refusé : reconnectez-vous.");
  }
  if (!r.ok) throw new Error(`Erreur ${r.status} du serveur.`);
  return r.json();
}

// Filtres dans l'adresse de la page : un lien copié redonne exactement le même tableau de bord.
export function filtresDepuisUrl(cles) {
  const p = new URLSearchParams(window.location.search);
  return Object.fromEntries(cles.map((c) => [c, p.get(c) || ""]));
}

export function filtresVersUrl(filtres) {
  const p = new URLSearchParams(Object.entries(filtres).filter(([, v]) => v));
  window.history.replaceState(null, "", window.location.pathname + (p.toString() ? "?" + p : ""));
}
