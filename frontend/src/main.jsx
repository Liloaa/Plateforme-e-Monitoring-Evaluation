// Point d'entrée : chaque page Django qui contient <div id="racine-react" data-page="…"> reçoit son écran React.
// Le reste du site (menus, connexion, saisie) reste en gabarits Django.
import { createRoot } from "react-dom/client";
import { StrictMode } from "react";
import TableauDeBord from "./pages/TableauDeBord.jsx";
import TableauBudget from "./pages/TableauBudget.jsx";
import TableauTaches from "./pages/TableauTaches.jsx";

const PAGES = { "tableau-de-bord": TableauDeBord, "tableau-budget": TableauBudget, "tableau-taches": TableauTaches };

const racine = document.getElementById("racine-react");
if (racine) {
  const Page = PAGES[racine.dataset.page];
  if (Page) {
    createRoot(racine).render(<StrictMode><Page {...racine.dataset} /></StrictMode>);
  } else {
    racine.textContent = `Écran React inconnu : ${racine.dataset.page}`;
  }
}
