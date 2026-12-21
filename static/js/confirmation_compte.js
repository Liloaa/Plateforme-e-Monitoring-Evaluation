(() => {
  const dialogue = document.getElementById("confirmation-compte");
  const { cible, numero } = dialogue.dataset;
  const nom = document.getElementById("confirmation-nom");
  const valider = document.getElementById("confirmation-valider");
  const actions = {
    creer: ["Créer le compte", "Le compte sera activé et les identifiants seront envoyés par e-mail."],
    valider: ["Accepter la demande", "Le compte sera créé et les identifiants seront envoyés par e-mail."],
    refuser: ["Refuser la demande", "Le demandeur recevra le motif du refus par e-mail."],
    modifier: ["Enregistrer les modifications", "Les nouvelles informations et les droits associés au rôle prendront effet immédiatement."],
    mdp: ["Réinitialiser le mot de passe", "Le mot de passe actuel sera remplacé. Le mot de passe temporaire sera envoyé par e-mail."],
    double_auth: ["Réinitialiser la double authentification", "Les codes de secours seront invalidés. Un nouveau QR code devra être scanné à la prochaine connexion."],
    deverrouiller: ["Déverrouiller le compte", "Le compteur des échecs sera remis à zéro."],
    desactiver: ["Désactiver le compte", "La connexion sera bloquée. Les données et l’historique seront conservés."],
    reactiver: ["Réactiver le compte", "L’utilisateur pourra de nouveau se connecter avec les droits de son rôle."],
    supprimer: ["Supprimer définitivement le compte", "Cette opération est irréversible. La suppression sera inscrite au journal de sécurité."],
  };
  let attente;
  document.getElementById("confirmation-annuler").onclick = () => dialogue.close();
  nom.oninput = () => { valider.disabled = nom.value !== cible; };
  dialogue.onclose = () => { attente = null; nom.value = ""; };

  document.querySelectorAll('main form[method="post"]').forEach(form => {
    const action = form.querySelector('input[name="action"]')?.value;
    if (!actions[action]) return;
    form.addEventListener("submit", event => {
      event.preventDefault();
      if (dialogue.open) return;
      const [titre, effet] = actions[action];
      const donnees = new FormData(form);
      const rattachement = form.querySelector("select:enabled")?.selectedOptions[0];
      const compte = [donnees.get("username"), donnees.get("email"), donnees.get("role"),
        rattachement?.value ? rattachement.text : ""].filter(Boolean).join(" · ");
      document.getElementById("confirmation-titre").textContent = titre + " ?";
      document.getElementById("confirmation-cible").textContent = compte || cible;
      document.getElementById("confirmation-effet").textContent = effet;
      document.getElementById("confirmation-saisie").hidden = action !== "supprimer";
      nom.value = "";
      valider.disabled = action === "supprimer";
      valider.className = ["supprimer", "desactiver", "refuser"].includes(action) ? "btn btn-danger" : "btn btn-primary";
      valider.textContent = action === "supprimer" ? "Supprimer définitivement" : "Confirmer";
      attente = { form, action };
      dialogue.showModal();
    });
  });

  valider.onclick = () => {
    if (!attente || valider.disabled) return;
    const { form, action } = attente;
    if (action === "supprimer" && nom.value !== cible) return;
    valider.disabled = true;
    function joindre(name, value) {
      const champ = document.createElement("input");
      Object.assign(champ, { type: "hidden", name, value });
      form.append(champ);
    }
    joindre("confirmation", action + ":" + numero);
    if (action === "supprimer") joindre("identifiant_confirmation", nom.value);
    HTMLFormElement.prototype.submit.call(form);
    form.querySelectorAll('input[name="confirmation"], input[name="identifiant_confirmation"]').forEach(champ => champ.remove());
    dialogue.close();
  };
})();
