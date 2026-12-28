"""Couche métier des activités : règles RG1, RG2, RG3, RG6.

Chaque règle est écrite une seule fois ici. Les vues, les imports, les exports
et les alertes appellent ces fonctions.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from referentiels.choix import Delai, EtatSaisie, StatutActivite
from referentiels.models import Parametre

from .models import Activite, Saisie, Tache


# --- RG2 : statut automatique --------------------------------------------------

def calculer_statut(activite):
    """Statut = statut associé à l'étape dont la date de réalisation est la plus
    récente ; en cas d'égalité, l'étape d'ordre le plus élevé (comme LOOKUP dans
    Excel). Aucune date : « Non démarrée »."""
    taches = [t for t in activite.taches.select_related("etape") if t.date_realisation]
    if not taches:
        return StatutActivite.NON_DEMARREE
    derniere = max(taches, key=lambda t: (t.date_realisation, t.etape.ordre))
    return derniere.etape.statut_associe


# --- RG3 : indicateur de délai -------------------------------------------------

def calculer_delai(activite, statut=None, aujourd_hui=None):
    statut = statut or activite.statut
    if statut in (StatutActivite.TERMINEE, StatutActivite.ABANDONNEE):
        return Delai.SANS_OBJET
    aujourd_hui = aujourd_hui or date.today()
    en_retard = activite.taches.filter(
        date_prevue__lt=aujourd_hui, date_realisation__isnull=True
    ).exists()
    return Delai.EN_RETARD if en_retard else Delai.DANS_LE_TEMPS


def recalculer(activite, aujourd_hui=None):
    """Recalcule et enregistre statut et délai. Renvoie (ancien, nouveau) statut."""
    ancien = activite.statut
    activite.statut = calculer_statut(activite)
    activite.delai = calculer_delai(activite, activite.statut, aujourd_hui)
    activite.save(update_fields=["statut", "delai"])
    return ancien, activite.statut


ORDRE_STATUT = [
    StatutActivite.NON_DEMARREE, StatutActivite.INITIEE, StatutActivite.DEMARREE,
    StatutActivite.EN_COURS, StatutActivite.TERMINEE,
]


def statut_recule(ancien, nouveau):
    """UC09 A4 : vrai si la saisie fait reculer le statut."""
    if ancien in ORDRE_STATUT and nouveau in ORDRE_STATUT:
        return ORDRE_STATUT.index(nouveau) < ORDRE_STATUT.index(ancien)
    return False


# --- UC07 : génération des tâches ----------------------------------------------

def generer_taches(activite):
    """Crée une tâche par étape du type de l'activité (sans date)."""
    existantes = set(activite.taches.values_list("etape_id", flat=True))
    nouvelles = [
        Tache(activite=activite, etape=e)
        for e in activite.type.etapes.all() if e.id not in existantes
    ]
    # Avec historique : la création de chaque tâche figure dans le journal des modifications.
    from simple_history.utils import bulk_create_with_history
    bulk_create_with_history(nouvelles, Tache)
    return nouvelles


# --- RG6 : justification obligatoire --------------------------------------------

def justification_obligatoire(activite):
    seuil = Decimal(Parametre.lire(activite.programme, Parametre.SEUIL_ECARTS)) / 100
    taux = activite.taux_physique()
    absorption = activite.taux_absorption()
    return (taux is not None and taux < seuil) or (absorption is not None and absorption > 1)


# --- Périmètre (colonne K pour l'AgMo, colonne I pour le Responsable UCP) -------

def est_admin(user):
    return user.is_superuser or user.est_admin_eme


def activites_visibles(user):
    qs = Activite.objects.filter(archivee=False)
    if est_admin(user):
        return qs
    filtre = Activite.objects.none()
    if user.est_agmo and user.entite_id:
        filtre = filtre | qs.filter(entite_agmo_id=user.entite_id)
    if user.est_responsable_ucp and user.responsable_id:
        filtre = filtre | qs.filter(responsable_pr_id=user.responsable_id)
    return filtre


def peut_saisir(user, activite):
    return activites_visibles(user).filter(pk=activite.pk).exists()


def peut_valider(user, activite):
    return est_admin(user) or (
        user.est_responsable_ucp and user.responsable_id == activite.responsable_pr_id
    )


# --- Contrôles des dates (RG1, RG23) --------------------------------------------

def controler_date_realisation(activite, d, aujourd_hui=None):
    """RG1 : entre le début du programme et aujourd'hui."""
    aujourd_hui = aujourd_hui or date.today()
    if d is None:
        return
    if d < activite.programme.date_debut:
        raise ValidationError("La date de réalisation est antérieure au début du programme.")
    if d > aujourd_hui:
        raise ValidationError("La date de réalisation ne peut pas être dans le futur.")


def controler_date_prevue(activite, d):
    """RG23 : comprise dans la période du programme."""
    if d is None:
        return
    p = activite.programme
    if not (p.date_debut <= d <= p.date_fin):
        raise ValidationError(
            f"La date prévue doit être comprise entre le {p.date_debut:%d/%m/%Y} et le {p.date_fin:%d/%m/%Y}."
        )


def _texte(v):
    return "" if v is None else str(v)


def _creer_saisie(user, activite, champ, ancienne, nouvelle, tache=None):
    """Trace une modification. RG8 : la saisie d'un AgMo est une PROPOSITION « Soumise » ;
    la valeur officielle (celle des tableaux de bord, des taux et des alertes) ne change
    qu'à la validation. S'il modifie
    à nouveau le même champ avant la décision (ou après un renvoi), la même saisie est
    mise à jour (diagramme d'états : Soumise -> Soumise, Renvoyée -> Soumise) et garde
    la valeur officielle d'origine comme ancienne valeur."""
    directe = peut_valider(user, activite)
    en_cours = Saisie.objects.filter(
        activite=activite, tache=tache, champ=champ, etat__in=[EtatSaisie.SOUMISE, EtatSaisie.RENVOYEE]
    ).order_by("-date_soumission").first()
    if directe:
        if en_cours:
            # Le valideur écrit lui-même : la proposition en attente est close.
            en_cours.etat = EtatSaisie.RENVOYEE
            en_cours.valideur = user
            en_cours.date_decision = timezone.now()
            en_cours.commentaire_valideur = "Remplacée par une saisie du Responsable UCP."
            en_cours.save()
        return Saisie.objects.create(
            activite=activite, tache=tache, champ=champ, ancienne_valeur=_texte(ancienne),
            nouvelle_valeur=_texte(nouvelle), auteur=user, etat=EtatSaisie.VALIDEE,
            valideur=user, date_decision=timezone.now(),
        )
    if _texte(nouvelle) == _texte(ancienne):
        # RG8 : l'AgMo remet la valeur officielle : sa proposition en attente est retirée.
        if en_cours and en_cours.etat == EtatSaisie.SOUMISE:
            en_cours.delete()
        return None
    if en_cours:
        if en_cours.etat == EtatSaisie.RENVOYEE:
            en_cours.ancienne_valeur = _texte(ancienne)
        en_cours.nouvelle_valeur = _texte(nouvelle)
        en_cours.etat = EtatSaisie.SOUMISE
        en_cours.auteur = user
        en_cours.valideur = None
        en_cours.date_decision = None
        en_cours.date_soumission = timezone.now()
        en_cours.save()
        return en_cours
    return Saisie.objects.create(
        activite=activite, tache=tache, champ=champ, ancienne_valeur=_texte(ancienne),
        nouvelle_valeur=_texte(nouvelle), auteur=user, etat=EtatSaisie.SOUMISE,
    )


# --- UC08 et UC09 : planifier et saisir la réalisation des tâches -------------------

def simuler_statut(activite, dates_realisation):
    """Statut qu'aurait l'activité avec ces dates de réalisation {tache_id: date} (UC09 A4)."""
    taches = list(activite.taches.select_related("etape"))
    datees = []
    for t in taches:
        d = dates_realisation.get(t.id, t.date_realisation)
        if d:
            datees.append((d, t.etape.ordre, t.etape.statut_associe))
    if not datees:
        return StatutActivite.NON_DEMARREE
    return max(datees)[2]


CHAMPS_TACHE = ("date_prevue", "date_realisation", "observation")


def propositions(activite):
    """RG8 : valeurs proposées par un AgMo et pas encore validées, {(tache_id ou None, champ): valeur}.
    La fiche les montre à la place des valeurs officielles pour que l'AgMo voie ce qu'il a soumis."""
    out = {}
    for s in activite.saisies.filter(etat=EtatSaisie.SOUMISE).order_by("date_soumission"):
        out[(s.tache_id, s.champ)] = _convertir(s.champ, s.nouvelle_valeur)
    return out


def erreurs_chronologie(activite, dates, props=None):
    """Comparer les dates modifiées aux autres étapes renseignées, même non consécutives."""
    if not dates:
        return {}
    props = props or {}
    lignes = []
    for t in activite.taches.select_related("etape").order_by("etape__ordre"):
        d = dates.get(t.pk, props.get((t.pk, "date_realisation"), t.date_realisation))
        if d:
            lignes.append((t, d))
    erreurs = {}
    for i, (avant, debut) in enumerate(lignes):
        for apres, fin in lignes[i + 1:]:
            if debut <= fin or (avant.pk not in dates and apres.pk not in dates):
                continue
            if avant.pk in dates:
                code = avant.etape.code
                message = f"La date réalisée doit être au plus tard le {fin:%d/%m/%Y} (étape {apres.etape.code})."
            else:
                code = apres.etape.code
                message = f"La date réalisée doit être au plus tôt le {debut:%d/%m/%Y} (étape {avant.etape.code})."
            erreurs.setdefault(code, []).append(message)
    return erreurs


@transaction.atomic
def enregistrer_taches(user, activite, changements, aujourd_hui=None):
    """changements : liste de (tache, {champ: nouvelle valeur}).
    Contrôle tout, puis enregistre tout (ou rien), crée les saisies et recalcule le statut."""
    if not peut_saisir(user, activite):
        raise PermissionDenied("Activité hors de votre périmètre.")
    directe = peut_valider(user, activite)
    dates = {t.pk: v["date_realisation"] for t, v in changements if "date_realisation" in v}
    erreurs = erreurs_chronologie(activite, dates, None if directe else propositions(activite))
    for tache, valeurs in changements:
        try:
            if "date_prevue" in valeurs:
                controler_date_prevue(activite, valeurs["date_prevue"])
            if "date_realisation" in valeurs:
                controler_date_realisation(activite, valeurs["date_realisation"], aujourd_hui)
                if tache.etape.statut_associe == StatutActivite.ABANDONNEE and valeurs["date_realisation"] \
                        and not (valeurs.get("observation") or tache.observation):
                    raise ValidationError("Une observation est obligatoire pour l'étape « Abandonnée ».")
        except ValidationError as e:
            erreurs[tache.etape.code] = e.messages
    if erreurs:
        raise ValidationError(erreurs)
    for tache, valeurs in changements:
        for champ, nouvelle in valeurs.items():
            _creer_saisie(user, activite, champ, getattr(tache, champ), nouvelle, tache=tache)
            if directe:
                setattr(tache, champ, nouvelle)
        if directe:
            tache.save()
    if not directe:
        # RG8 : rien ne change avant la validation ; on indique le statut qu'aurait l'activité.
        futur = simuler_statut(activite, {t.id: v["date_realisation"] for t, v in changements if "date_realisation" in v})
        return {"ancien_statut": activite.statut, "nouveau_statut": activite.statut, "statut_propose": futur,
                "recul": statut_recule(activite.statut, futur), "en_attente": True}
    ancien, nouveau = recalculer(activite, aujourd_hui)
    return {"ancien_statut": ancien, "nouveau_statut": nouveau, "recul": statut_recule(ancien, nouveau),
            "en_attente": False}


def enregistrer_realisation(user, tache, nouvelle_date, observation="", aujourd_hui=None):
    valeurs = {"date_realisation": nouvelle_date}
    if observation:
        valeurs["observation"] = observation
    return enregistrer_taches(user, tache.activite, [(tache, valeurs)], aujourd_hui)


# --- UC10 et UC11 : renseigner les indicateurs et justifier les écarts --------------

CHAMPS_INDICATEUR = ("resultat_realise", "details", "cause_ecarts", "mesure_attenuation")


def taux_physique_pour(cible, resultat):
    if resultat is None or not cible:
        return None
    return resultat / cible


def justification_requise_pour(activite, cible, resultat):
    seuil = Decimal(Parametre.lire(activite.programme, Parametre.SEUIL_ECARTS)) / 100
    taux = taux_physique_pour(cible, resultat)
    absorption = activite.taux_absorption()
    return (taux is not None and taux < seuil) or (absorption is not None and absorption > 1)


def cible_en_attente(activite):
    """Cible révisée par un AgMo, pas encore validée (UC10 A2)."""
    return activite.saisies.filter(champ="cible", etat=EtatSaisie.SOUMISE).order_by("-date_soumission").first()


@transaction.atomic
def enregistrer_indicateur(user, activite, donnees, motif_cible=""):
    """donnees : resultat_realise, details, cause_ecarts, mesure_attenuation, cible."""
    if not peut_saisir(user, activite):
        raise PermissionDenied("Activité hors de votre périmètre.")
    for champ in ("resultat_realise", "cible"):
        v = donnees.get(champ)
        if v is not None and v < 0:
            raise ValidationError({champ: ["La valeur doit être positive ou nulle."]})  # RG4

    nouvelle_cible = donnees.get("cible")
    cible_change = nouvelle_cible is not None and nouvelle_cible != activite.cible
    directe = peut_valider(user, activite)
    if cible_change and not motif_cible.strip():
        raise ValidationError({"motif_cible": ["Indiquez le motif de la modification de la cible."]})

    # La cible utilisée pour le contrôle est la cible officielle, sauf si le valideur la change.
    cible_controle = nouvelle_cible if (cible_change and directe) else activite.cible
    if justification_requise_pour(activite, cible_controle, donnees.get("resultat_realise")):
        manquants = {c: ["Obligatoire : le taux est sous le seuil ou le budget est dépassé."]
                     for c in ("cause_ecarts", "mesure_attenuation") if not (donnees.get(c) or "").strip()}
        if manquants:
            raise ValidationError(manquants)  # RG6, UC10 E2

    for champ in CHAMPS_INDICATEUR:
        nouvelle = donnees.get(champ)
        if champ != "resultat_realise":
            nouvelle = (nouvelle or "").strip()
        if nouvelle != getattr(activite, champ) or (not directe and (None, champ) in propositions(activite)):
            _creer_saisie(user, activite, champ, getattr(activite, champ), nouvelle)
            if directe:
                setattr(activite, champ, nouvelle)

    if cible_change:
        saisie = _creer_saisie(user, activite, "cible", activite.cible, nouvelle_cible)
        saisie.commentaire_auteur = motif_cible.strip()
        saisie.save(update_fields=["commentaire_auteur"])
        if directe:
            if activite.cible_initiale is None:
                activite.cible_initiale = activite.cible
            activite.cible = nouvelle_cible
    activite.save()
    return {"cible_en_attente": cible_change and not directe}


# --- Suivi financier : réalisation cumulée (M) et engagement ---------------------------
# Décision UCP du 28/12/2026 : forecast clôture = budget restant − engagement (calculé, plus saisi).

def _fmt(v):
    return f"{Decimal(v):,.2f}".replace(",", "\u00a0").replace(".", ",")


def message_engagement_trop_eleve(budget, realisation, engagement):
    """Texte d'erreur si l'engagement dépasse le budget restant (forecast négatif), sinon None."""
    restant = budget - realisation
    if engagement > restant:
        return (f"L'engagement ({_fmt(engagement)} USD) dépasse le budget restant ({_fmt(restant)} USD = budget "
                f"{_fmt(budget)} − réalisation cumulée {_fmt(realisation)}). Le forecast clôture "
                f"(budget restant − engagement) serait négatif : {_fmt(restant - engagement)} USD. "
                "Réduisez l'engagement (une partie a sans doute été payée et est déjà dans la réalisation), "
                "ou vérifiez le budget.")
    return None


@transaction.atomic
def enregistrer_financier(user, activite, donnees, aujourd_hui=None):
    """donnees : realisation_cumulee, engagement (None = inchangé pour la réalisation, 0 pour l'engagement).

    La réalisation cumulée vient de la comptabilité (GC7) : seuls le Responsable UCP de
    l'activité et l'administrateur la modifient. L'engagement est saisi par l'administrateur seul.
    Le forecast n'est plus saisi : il vaut budget restant − engagement et ne peut pas être négatif.
    """
    if not peut_saisir(user, activite):
        raise PermissionDenied("Activité hors de votre périmètre.")
    directe = peut_valider(user, activite)
    admin = est_admin(user)
    erreurs = {}
    for champ in ("realisation_cumulee", "engagement"):
        v = donnees.get(champ)
        if v is not None and v < 0:
            erreurs[champ] = ["Le montant doit être positif ou nul."]  # RG4
    nouvelle_real = donnees.get("realisation_cumulee")
    if nouvelle_real is None:
        nouvelle_real = activite.realisation_cumulee
    if nouvelle_real != activite.realisation_cumulee and not directe:
        erreurs["realisation_cumulee"] = [
            "La réalisation cumulée est saisie par le Responsable UCP (données comptables)."]
    nouvel_engagement = donnees.get("engagement") if "engagement" in donnees else activite.engagement
    if nouvel_engagement is None:
        nouvel_engagement = Decimal("0")
    if nouvel_engagement != activite.engagement and not admin:
        erreurs["engagement"] = ["L'engagement est saisi par l'administrateur."]
    if not erreurs:
        msg = message_engagement_trop_eleve(activite.budget_pluriannuel, nouvelle_real, nouvel_engagement)
        if msg:
            champ = "engagement" if nouvel_engagement != activite.engagement else "realisation_cumulee"
            erreurs[champ] = [msg]
    if erreurs:
        raise ValidationError(erreurs)

    changes = []
    if nouvelle_real != activite.realisation_cumulee:
        _creer_saisie(user, activite, "realisation_cumulee", activite.realisation_cumulee, nouvelle_real)
        activite.realisation_cumulee = nouvelle_real
        changes.append("realisation_cumulee")
    if nouvel_engagement != activite.engagement:
        _creer_saisie(user, activite, "engagement", activite.engagement, nouvel_engagement)
        activite.engagement = nouvel_engagement
        changes.append("engagement")
    if changes:
        activite.save(update_fields=changes)
    return changes


# --- UC03 : gérer les activités (administrateur) ------------------------------------

def taches_renseignees(activite):
    return activite.taches.exclude(date_prevue=None, date_realisation=None).exists()


def peut_supprimer(activite):
    """Suppression réservée à une activité créée par erreur : aucune date, aucune saisie,
    aucune dépense. Sinon on archive pour garder l'historique."""
    return (not taches_renseignees(activite) and not activite.saisies.exists()
            and not activite.realisation_cumulee)


@transaction.atomic
def creer_activite(user, activite, aujourd_hui=None):
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur.")
    activite.cible_initiale = activite.cible
    activite.save()
    generer_taches(activite)
    recalculer(activite, aujourd_hui)
    return activite


@transaction.atomic
def modifier_activite(user, activite, ancien_type_id, aujourd_hui=None):
    """Enregistre la fiche modifiée. Le type ne change que si aucune tâche n'a de date :
    les étapes sont alors remplacées par celles du nouveau type."""
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur.")
    if activite.type_id != ancien_type_id:
        if taches_renseignees(activite):
            raise ValidationError({"type": [
                "Impossible de changer le type : des tâches ont déjà des dates. Videz-les d'abord."]})
        activite.taches.all().delete()
        activite.save()
        generer_taches(activite)
    else:
        activite.save()
    recalculer(activite, aujourd_hui)
    return activite


def archiver(user, activite, archivee=True):
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur.")
    activite.archivee = archivee
    activite.save(update_fields=["archivee"])


def supprimer(user, activite):
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur.")
    if not peut_supprimer(activite):
        raise ValidationError("Cette activité a déjà un historique : archivez-la au lieu de la supprimer.")
    activite.delete()


# --- Explication des statuts à l'écran ------------------------------------------------

DEFINITIONS_STATUT = {
    StatutActivite.NON_DEMARREE: "Aucune étape n'a encore de date de réalisation.",
    StatutActivite.INITIEE: "La requête est en préparation ou en validation (MSanP, passation de marché démarrée).",
    StatutActivite.DEMARREE: "Les préalables sont faits (passation terminée ou requête validée par l'UCP) ; l'exécution n'a pas commencé.",
    StatutActivite.EN_COURS: "L'exécution est lancée (requête validée par l'UCP, activité démarrée, marché en cours).",
    StatutActivite.TERMINEE: "L'activité est réalisée (activité terminée, livraison, pièces justificatives, facture).",
    StatutActivite.ABANDONNEE: "L'étape « Abandonnée » a une date : l'activité est arrêtée.",
}
DEFINITIONS_DELAI = {
    Delai.DANS_LE_TEMPS: "Aucune tâche n'a dépassé sa date prévue sans être réalisée.",
    Delai.EN_RETARD: "Au moins une tâche a dépassé sa date prévue sans date de réalisation.",
    Delai.SANS_OBJET: "Activité terminée ou abandonnée : le délai n'est plus suivi.",
}


def explication(activite, aujourd_hui=None):
    """Étape qui détermine le statut (RG2) et tâches qui causent le retard (RG3).
    Utilise les tâches préchargées (prefetch_related("taches__etape")) si elles le sont."""
    aujourd_hui = aujourd_hui or date.today()
    taches = list(activite.taches.all())
    datees = [t for t in taches if t.date_realisation]
    determinante = max(datees, key=lambda t: (t.date_realisation, t.etape.ordre)) if datees else None
    en_retard = sorted(
        (t for t in taches if t.date_prevue and not t.date_realisation and t.date_prevue < aujourd_hui),
        key=lambda t: t.date_prevue,
    )
    # Étapes sautées : sans date alors qu'une étape plus avancée en a une.
    sautees = [t for t in taches if determinante and not t.date_realisation
               and t.etape.ordre < determinante.etape.ordre
               and t.etape.statut_associe != StatutActivite.ABANDONNEE]
    return {
        "determinante": determinante,
        "en_retard": [(t, (aujourd_hui - t.date_prevue).days) for t in en_retard],
        "sautees": sautees,
        "definition_statut": DEFINITIONS_STATUT.get(activite.statut, ""),
        "definition_delai": DEFINITIONS_DELAI.get(activite.delai, ""),
    }


# --- UC12 : valider ou renvoyer les saisies --------------------------------------------

LIBELLES_CHAMPS = {
    "date_prevue": "Date prévue", "date_realisation": "Date de réalisation", "observation": "Observation",
    "resultat_realise": "Résultat réalisé", "cible": "Cible (valeur prévisionnelle)",
    "details": "Détails (nombre, dates, lieu)", "cause_ecarts": "Cause des écarts",
    "mesure_attenuation": "Mesure d'atténuation",
    "realisation_cumulee": "Réalisation cumulée (USD)", "forecast_reste": "Forecast — reste à dépenser (USD)",
    "engagement": "Engagement (USD)",
}
CHAMPS_DATE = {"date_prevue", "date_realisation"}
CHAMPS_NOMBRE = {"resultat_realise", "cible", "realisation_cumulee", "forecast_reste", "engagement"}


def _convertir(champ, texte):
    """Retrouve la valeur typée à partir du texte enregistré dans la saisie."""
    if texte == "":
        return None if (champ in CHAMPS_DATE or champ in CHAMPS_NOMBRE) else ""
    if champ in CHAMPS_DATE:
        return date.fromisoformat(texte)
    if champ in CHAMPS_NOMBRE:
        return Decimal(texte)
    return texte


def saisies_a_valider(user):
    qs = Saisie.objects.filter(etat=EtatSaisie.SOUMISE).select_related(
        "activite", "tache__etape", "auteur", "activite__entite_agmo"
    ).order_by("activite__code_activite", "tache__etape__ordre", "date_soumission")
    if est_admin(user):
        return qs
    if user.est_responsable_ucp and user.responsable_id:
        return qs.filter(activite__responsable_pr_id=user.responsable_id)
    return qs.none()


def _verifier_decision(user, saisie):
    if not peut_valider(user, saisie.activite):
        raise PermissionDenied("Cette saisie n'est pas dans votre périmètre de validation.")
    if saisie.etat != EtatSaisie.SOUMISE:
        raise ValidationError("Cette saisie a déjà été traitée ou modifiée entre-temps (UC12 E1).")


@transaction.atomic
def valider(user, saisie):
    saisie = Saisie.objects.select_for_update().get(pk=saisie.pk)
    _verifier_decision(user, saisie)
    activite = saisie.activite
    valeur = _convertir(saisie.champ, saisie.nouvelle_valeur)
    if saisie.champ == "cible":
        # La nouvelle cible n'est appliquée qu'à la validation (UC10 A2).
        if activite.cible_initiale is None:
            activite.cible_initiale = activite.cible
        activite.cible = valeur
        activite.save(update_fields=["cible", "cible_initiale"])
    elif saisie.tache_id:
        # RG8 : la proposition de l'AgMo devient la valeur officielle, puis statut et délai sont recalculés.
        tache = saisie.tache
        if saisie.champ == "date_realisation":
            erreurs = erreurs_chronologie(activite, {tache.pk: valeur})
            if erreurs:
                raise ValidationError([f"{code} : {m}" for code, msgs in erreurs.items() for m in msgs])
        setattr(tache, saisie.champ, valeur)
        tache.save(update_fields=[saisie.champ])
        recalculer(activite)
    else:
        setattr(activite, saisie.champ, valeur)
        activite.save(update_fields=[saisie.champ])
    saisie.etat = EtatSaisie.VALIDEE
    saisie.valideur = user
    saisie.date_decision = timezone.now()
    saisie.save()
    return saisie


@transaction.atomic
def renvoyer(user, saisie, commentaire, aujourd_hui=None):
    """Renvoie la saisie à l'AgMo. La valeur officielle n'a pas changé (RG8) ; pour une saisie
    ancienne, appliquée avant cette règle, la valeur précédente est rétablie."""
    if not (commentaire or "").strip():
        raise ValidationError("Le commentaire est obligatoire pour renvoyer une saisie.")
    saisie = Saisie.objects.select_for_update().get(pk=saisie.pk)
    _verifier_decision(user, saisie)
    activite = saisie.activite
    if saisie.champ != "cible":
        cible_obj = saisie.tache if saisie.tache_id else activite
        actuelle = getattr(cible_obj, saisie.champ)
        if actuelle == _convertir(saisie.champ, saisie.nouvelle_valeur) or _texte(actuelle) == saisie.nouvelle_valeur:
            setattr(cible_obj, saisie.champ, _convertir(saisie.champ, saisie.ancienne_valeur))
            cible_obj.save()
        if saisie.tache_id:
            recalculer(activite, aujourd_hui)
    saisie.etat = EtatSaisie.RENVOYEE
    saisie.valideur = user
    saisie.date_decision = timezone.now()
    saisie.commentaire_valideur = commentaire.strip()
    saisie.save()
    _informer_auteur(saisie)
    return saisie


def _informer_auteur(saisie):
    from django.conf import settings
    from django.core.mail import send_mail
    if not saisie.auteur.email:
        return
    quoi = LIBELLES_CHAMPS.get(saisie.champ, saisie.champ)
    if saisie.tache_id:
        quoi += f" de l'étape {saisie.tache.etape.code}"
    send_mail(
        subject=f"e-M&E : saisie renvoyée sur {saisie.activite.code_tom2pro}",
        message=(
            f"Votre saisie « {quoi} » ({saisie.nouvelle_valeur or 'vide'}) sur l'activité "
            f"{saisie.activite.code_tom2pro} a été renvoyée par {saisie.valideur}.\n\n"
            f"Commentaire : {saisie.commentaire_valideur}\n\nMerci de la corriger dans e-M&E."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[saisie.auteur.email],
        fail_silently=True,
    )


def valider_lot(user, saisies):
    """UC12 A2 : renvoie (nombre validé, erreurs)."""
    ok, erreurs = 0, []
    for s in saisies:
        try:
            valider(user, s)
            ok += 1
        except (PermissionDenied, ValidationError) as e:
            erreurs.append(f"{s.activite.code_tom2pro} : {e}")
    return ok, erreurs
