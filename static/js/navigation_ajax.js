/* Mise à jour sans rechargement de la page (cahier des charges, ch. 10 : « quand on filtre, graphiques et carte se
 * mettent à jour sans recharger la page »).
 *
 * Principe, sans rien changer côté serveur : la page demande à Django la même adresse avec les nouveaux filtres,
 * puis remplace seulement les blocs marqués data-ajax-zone (chacun avec un id) par ceux de la réponse.
 * - formulaire GET marqué data-ajax : envoi au changement d'une case, d'une liste ou du texte (petit délai pour
 *   cocher plusieurs cases d'affilée) ; le formulaire n'est pas remplacé, une liste déroulante ouverte reste ouverte ;
 * - liens vers la même page (« ?region=… ») dans un bloc ou dans le formulaire : suivis sans rechargement ;
 * - window.emeAller(url) : même chose depuis un script (clic sur la carte RMA) ;
 * - l'adresse de la page suit les filtres (lien partageable) et le bouton « Précédent » du navigateur fonctionne ;
 * - après chaque mise à jour, l'événement « eme:actualise » permet aux pages de redessiner graphiques et cartes.
 * Sans JavaScript, ou en cas d'erreur, la page se recharge normalement : rien n'est perdu.
 */
(function () {
  const zones = () => Array.from(document.querySelectorAll("[data-ajax-zone][id]"));
  if (!zones().length) return;
  document.documentElement.classList.add("js-ajax");
  let requete = null;

  function etat(texte) {
    document.querySelectorAll(".ajax-etat").forEach((e) => (e.textContent = texte));
  }

  // Le formulaire reste en place : on recale ses champs sur l'adresse (lien de carte cliqué, bouton Précédent…).
  function caler(form, params) {
    form.querySelectorAll("input, select").forEach((el) => {
      if (!el.name || el.type === "hidden" && el.closest("[data-ajax-zone]")) return;
      const vals = params.getAll(el.name).flatMap((v) => v.split(","));
      if (el.type === "checkbox" || el.type === "radio") el.checked = vals.includes(el.value);
      else if (el.tagName === "SELECT") el.value = vals[0] || "";
      else if (document.activeElement !== el) el.value = vals[0] || "";
    });
    form.querySelectorAll("details.filtre-multiple").forEach(resumer);
  }

  // Texte du bouton d'une liste à cocher, comme le gabarit _filtre_multiple.html.
  function resumer(details) {
    const cochees = Array.from(details.querySelectorAll("input[type=checkbox]:checked"));
    const s = details.querySelector("summary");
    if (!cochees.length) s.textContent = details.dataset.titre;
    else if (cochees.length === 1) {
      const l = cochees[0].closest("label").textContent.trim();
      s.textContent = l.length > 40 ? l.slice(0, 39) + "…" : l;
    } else s.textContent = `${details.dataset.court} (${cochees.length})`;
  }

  async function aller(url, pousser = true) {
    url = new URL(url, location.href);
    if (url.pathname !== location.pathname) { location.href = url; return; }
    if (requete) requete.abort();
    requete = new AbortController();
    const actuelles = zones();
    actuelles.forEach((z) => { z.classList.add("ajax-chargement"); z.setAttribute("aria-busy", "true"); });
    etat("Mise à jour…");
    try {
      const r = await fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" }, signal: requete.signal });
      if (!r.ok || new URL(r.url).pathname !== url.pathname) { location.href = url; return; } // session expirée, erreur…
      const doc = new DOMParser().parseFromString(await r.text(), "text/html");
      if (actuelles.some((z) => !doc.getElementById(z.id))) { location.href = url; return; }
      actuelles.forEach((z) => {
        // Graphiques Chart.js du bloc : les libérer avant de le remplacer.
        if (window.Chart) z.querySelectorAll("canvas").forEach((c) => { const g = Chart.getChart(c); if (g) g.destroy(); });
        z.replaceWith(document.importNode(doc.getElementById(z.id), true));
      });
      if (pousser) history.pushState({ ajax: true }, "", url);
      document.title = doc.title;
      document.querySelectorAll("form[data-ajax]").forEach((f) => {
        if (!f.closest("[data-ajax-zone]")) caler(f, url.searchParams);
      });
      document.dispatchEvent(new CustomEvent("eme:actualise", { detail: { url } }));
      etat("");
    } catch (e) {
      if (e.name !== "AbortError") location.href = url;
    } finally {
      zones().forEach((z) => { z.classList.remove("ajax-chargement"); z.removeAttribute("aria-busy"); });
    }
  }
  window.emeAller = (url) => aller(url);

  function adresseDuFormulaire(form) {
    const p = new URLSearchParams();
    for (const [k, v] of new FormData(form)) if (v !== "") p.append(k, v);
    return location.pathname + (p.toString() ? "?" + p : "");
  }

  let minuterie = null;
  function plusTard(form, delai) {
    clearTimeout(minuterie);
    minuterie = setTimeout(() => aller(adresseDuFormulaire(form)), delai);
  }

  document.addEventListener("submit", (e) => {
    const form = e.target.closest("form[data-ajax]");
    if (!form || (form.method || "get").toLowerCase() !== "get") return;
    e.preventDefault();
    clearTimeout(minuterie);
    aller(adresseDuFormulaire(form));
  });
  document.addEventListener("change", (e) => {
    const form = e.target.closest("form[data-ajax]");
    if (!form || e.target.type === "text" || e.target.type === "search") return;
    const details = e.target.closest("details.filtre-multiple");
    if (details) resumer(details);
    plusTard(form, details ? 600 : 50);
  });
  document.addEventListener("input", (e) => {
    const form = e.target.closest("form[data-ajax]");
    if (form && (e.target.type === "text" || e.target.type === "search")) plusTard(form, 500);
  });
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || a.target || a.hasAttribute("download")) return;
    if (!a.closest("[data-ajax-zone], form[data-ajax], [data-ajax-lien]")) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname) return;
    if (url.hash && url.search === location.search) return;
    e.preventDefault();
    aller(url);
  });
  window.addEventListener("popstate", () => aller(location.href, false));
})();
