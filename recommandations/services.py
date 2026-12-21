"""UC13 à UC15 — Suivi des recommandations (remplace le Tableau de suivi CS8).

Règles :
- RG14 : l'urgence se calcule à partir de la date indicative ; une recommandation
  réalisée n'a plus d'urgence (Excel affichait « Réalisé » + « En retard »).
- RG24 : la colonne F (Responsable(s)) est gardée telle quelle ; l'administrateur
  choisit les entités et responsables UCP liés, qui voient la recommandation et la suivent.
- Le Lead (colonne G) est le seul à pouvoir déclarer une recommandation « Réalisé ».
  Les autres acteurs commentent et peuvent proposer la clôture au Lead.
"""
from collections import Counter
from datetime import date

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q

from activites.services import est_admin
from referentiels.choix import StatutRecommandation, Urgence

from .models import Recommandation, SuiviRecommandation

# « En retard » n'est plus un statut saisi : c'est une urgence calculée (RG14).
STATUTS_SAISISSABLES = [c for c in StatutRecommandation.choices if c[0] != StatutRecommandation.EN_RETARD]
SANS_URGENCE = "Réalisé (sans urgence)"


def visibles(user):
    qs = Recommandation.objects.filter(archivee=False)
    if est_admin(user):
        return qs
    filtre = Q(pk__in=[])
    if user.responsable_id:
        filtre |= Q(lead_id=user.responsable_id) | Q(responsables_lies=user.responsable_id)
    if user.est_agmo and user.entite_id:
        filtre |= Q(entites_liees=user.entite_id)
    return qs.filter(filtre).distinct()


def filtres_liste(params):
    from tableaux_de_bord.views import valeurs
    filtres = {cle: valeurs(params, cle) for cle in ("axe", "lead", "responsable", "statut", "urgence")}
    return {**filtres, "q": params.get("q", ""), "cloture": params.get("cloture", "")}


def filtrer_liste(qs, filtres, aujourd_hui):
    if filtres["q"]:
        q = filtres["q"]
        qs = qs.filter(Q(sous_theme__icontains=q) | Q(constat__icontains=q) |
                       Q(recommandations__icontains=q) | Q(texte_responsables__icontains=q))
    for cle, champ in (("axe", "axe__libelle"), ("lead", "lead__code"), ("statut", "statut")):
        if filtres[cle]:
            qs = qs.filter(**{f"{champ}__in": filtres[cle]})
    if filtres["responsable"]:
        qs = qs.filter(responsables_lies__code__in=filtres["responsable"]).distinct()
    for reco in qs:
        urgence = urgence_affichee(reco, aujourd_hui)
        if filtres["urgence"] and urgence not in filtres["urgence"]:
            continue
        proposition = cloture_proposee(reco)
        if not filtres["cloture"] or proposition:
            yield reco, urgence, proposition


def peut_voir(user, reco):
    return visibles(user).filter(pk=reco.pk).exists()


def est_lead(user, reco):
    return bool(user.responsable_id) and user.responsable_id == reco.lead_id


def peut_changer_statut(user, reco):
    return est_admin(user) or est_lead(user, reco)


def cloture_proposee(reco):
    """Dernière proposition de clôture qui attend la décision du Lead, sinon None."""
    if reco.statut == StatutRecommandation.REALISE:
        return None
    for s in reco.suivis.select_related("auteur").order_by("-date", "-pk"):
        if s.proposition_cloture:
            return s
        if s.auteur_id and s.statut:  # décision du Lead ou de l'admin après la proposition
            return None
    return None


def a_cloturer(user):
    """Recommandations dont le Lead est cet utilisateur et dont la clôture est proposée."""
    if not user.responsable_id:
        return []
    return [r for r in Recommandation.objects.filter(archivee=False, lead_id=user.responsable_id)
            .exclude(statut=StatutRecommandation.REALISE) if cloture_proposee(r)]


@transaction.atomic
def ajouter_suivi(user, reco, commentaire, statut="", proposer_cloture=False, aujourd_hui=None):
    if not peut_voir(user, reco):
        raise PermissionDenied("Recommandation hors de votre périmètre.")
    commentaire = (commentaire or "").strip()
    if not commentaire:
        raise ValidationError({"commentaire": ["Le commentaire est obligatoire."]})
    statut = statut or ""
    if statut == reco.statut:
        statut = ""
    if statut:
        if statut not in dict(StatutRecommandation.choices):
            raise ValidationError({"statut": ["Statut inconnu."]})
        if not peut_changer_statut(user, reco):
            raise PermissionDenied("Seul le Lead UCP de la recommandation change son statut.")
        if statut == StatutRecommandation.REALISE and not est_lead(user, reco):
            raise ValidationError({"statut": [f"Seul le Lead ({reco.lead}) peut déclarer la recommandation réalisée."]})
    if proposer_cloture and est_lead(user, reco):
        proposer_cloture = False  # le Lead clôture directement
    suivi = SuiviRecommandation.objects.create(
        recommandation=reco, auteur=user, statut=statut, commentaire=commentaire,
        proposition_cloture=proposer_cloture,
    )
    if statut:
        reco.statut = statut
        reco.date_cloture = (aujourd_hui or date.today()) if statut == StatutRecommandation.REALISE else None
        reco.save(update_fields=["statut", "date_cloture"])
    if proposer_cloture:
        _prevenir_lead(reco, suivi)
    return suivi


def _prevenir_lead(reco, suivi):
    from comptes.models import Utilisateur
    emails = list(Utilisateur.objects.filter(responsable_id=reco.lead_id, is_active=True)
                  .exclude(email="").values_list("email", flat=True))
    if not emails:
        return
    send_mail(
        subject=f"e-M&E : clôture proposée pour la recommandation n°{reco.numero}",
        message=(f"{suivi.auteur} propose de clôturer la recommandation n°{reco.numero} "
                 f"({reco.sous_theme}).\n\nCommentaire : {suivi.commentaire}\n\n"
                 "En tant que Lead, vous pouvez la déclarer « Réalisé » dans e-M&E ou répondre par un commentaire."),
        from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=emails, fail_silently=True,
    )


def urgence_affichee(reco, aujourd_hui=None):
    return reco.urgence(aujourd_hui) or SANS_URGENCE


def synthese(recos, aujourd_hui=None):
    """Feuille « Tableau de bord » du fichier : totaux par statut, urgence, axe et Lead."""
    recos = list(recos)
    urgences = Counter(urgence_affichee(r, aujourd_hui) for r in recos)
    return {
        "total": len(recos),
        "par_statut": [(c, l, sum(1 for r in recos if r.statut == c)) for c, l in StatutRecommandation.choices],
        "par_urgence": [(u, urgences.get(u, 0)) for u in [*Urgence.values, SANS_URGENCE]],
        "par_axe": Counter(r.axe.libelle for r in recos).most_common(),
        "par_lead": sorted(Counter(r.lead.code for r in recos).items()),
        "en_retard": urgences.get(Urgence.EN_RETARD, 0),
        "urgent": urgences.get(Urgence.URGENT, 0),
        "realisees": sum(1 for r in recos if r.statut == StatutRecommandation.REALISE),
    }


# --- V2 : sous-actions --------------------------------------------------------------------

def peut_gerer_sous_actions(user, reco):
    """Créer, modifier, supprimer : le Lead et l'administrateur."""
    return peut_changer_statut(user, reco)


def peut_avancer(user, sous_action):
    """Mettre à jour l'avancement : le Lead, l'administrateur, ou le porteur de la sous-action."""
    reco = sous_action.recommandation
    if peut_gerer_sous_actions(user, reco):
        return True
    if sous_action.responsable_id and sous_action.responsable_id == user.responsable_id:
        return True
    return bool(user.est_agmo and sous_action.entite_id and sous_action.entite_id == user.entite_id)


@transaction.atomic
def enregistrer_sous_action(user, reco, sous_action):
    from .models import SousAction
    if not peut_gerer_sous_actions(user, reco):
        raise PermissionDenied("Seul le Lead UCP de la recommandation gère ses sous-actions.")
    nouvelle = sous_action.pk is None
    sous_action.recommandation = reco
    if nouvelle:
        dernier = reco.sous_actions.order_by("-ordre").first()
        sous_action.ordre = (dernier.ordre + 1) if dernier else 1
    _coherence(sous_action)
    sous_action.save()
    SuiviRecommandation.objects.create(
        recommandation=reco, auteur=user,
        commentaire=f"Sous-action {reco.numero}.{sous_action.ordre} {'ajoutée' if nouvelle else 'modifiée'} : "
                    f"« {sous_action.libelle} » (porteur : {sous_action.porteur}"
                    f"{', échéance ' + sous_action.date_prevue.strftime('%d/%m/%Y') if sous_action.date_prevue else ''}).")
    return sous_action


@transaction.atomic
def avancer_sous_action(user, sous_action, statut, commentaire="", aujourd_hui=None):
    if not peut_avancer(user, sous_action):
        raise PermissionDenied("Seuls le porteur de la sous-action et le Lead mettent à jour son avancement.")
    if statut not in dict(STATUTS_SAISISSABLES):
        raise ValidationError({"statut": ["Statut inconnu."]})
    if statut == sous_action.statut:
        return sous_action
    ancien = sous_action.statut
    sous_action.statut = statut
    sous_action.date_realisation = (aujourd_hui or date.today()) if statut == StatutRecommandation.REALISE else None
    sous_action.save(update_fields=["statut", "date_realisation"])
    reco = sous_action.recommandation
    fait, total = reco.avancement()
    texte = (f"Sous-action {reco.numero}.{sous_action.ordre} « {sous_action.libelle} » : {ancien} → {statut}"
             f" ({fait}/{total} réalisées).")
    if (commentaire or "").strip():
        texte += f" {commentaire.strip()}"
    SuiviRecommandation.objects.create(recommandation=reco, auteur=user, commentaire=texte)
    return sous_action


def supprimer_sous_action(user, sous_action):
    reco = sous_action.recommandation
    if not peut_gerer_sous_actions(user, reco):
        raise PermissionDenied("Seul le Lead UCP de la recommandation gère ses sous-actions.")
    SuiviRecommandation.objects.create(
        recommandation=reco, auteur=user,
        commentaire=f"Sous-action {reco.numero}.{sous_action.ordre} supprimée : « {sous_action.libelle} ».")
    sous_action.delete()


def _coherence(sa):
    if sa.statut == StatutRecommandation.REALISE and not sa.date_realisation:
        sa.date_realisation = date.today()
    if sa.statut != StatutRecommandation.REALISE:
        sa.date_realisation = None


# --- V2 (RG34) : pièces justificatives ------------------------------------------------------

EXTENSIONS_PIECES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods",
                     ".jpg", ".jpeg", ".png", ".txt", ".csv", ".zip"}
TAILLE_MAX_PIECE = 10 * 1024 * 1024  # 10 Mo


def peut_supprimer_piece(user, piece):
    """L'auteur du dépôt, le Lead et l'administrateur."""
    return piece.deposee_par_id == user.pk or peut_changer_statut(user, piece.recommandation)


@transaction.atomic
def deposer_piece(user, reco, fichier, description="", sous_action=None):
    from pathlib import Path

    from .models import PieceJointe
    if not peut_voir(user, reco):
        raise PermissionDenied("Recommandation hors de votre périmètre.")
    if reco.statut == StatutRecommandation.REALISE and not peut_changer_statut(user, reco):
        raise ValidationError({"fichier": ["La recommandation est clôturée : seul le Lead peut encore y joindre une pièce."]})
    ext = Path(fichier.name).suffix.lower()
    if ext not in EXTENSIONS_PIECES:
        raise ValidationError({"fichier": [f"Type de fichier non accepté ({ext or 'sans extension'}). Acceptés : "
                                           + ", ".join(sorted(e[1:] for e in EXTENSIONS_PIECES)) + "."]})
    if fichier.size > TAILLE_MAX_PIECE:
        raise ValidationError({"fichier": ["Fichier trop lourd : 10 Mo au maximum."]})
    if sous_action is not None and sous_action.recommandation_id != reco.pk:
        raise ValidationError({"sous_action": ["Cette sous-action n'appartient pas à la recommandation."]})
    piece = PieceJointe.objects.create(
        recommandation=reco, sous_action=sous_action, fichier=fichier, nom_original=Path(fichier.name).name[:255],
        taille=fichier.size, description=(description or "").strip()[:255], deposee_par=user)
    cible = f" (sous-action {reco.numero}.{sous_action.ordre})" if sous_action else ""
    SuiviRecommandation.objects.create(
        recommandation=reco, auteur=user,
        commentaire=f"Pièce jointe ajoutée{cible} : {piece.nom_original}"
                    + (f" — {piece.description}" if piece.description else "") + ".")
    return piece


@transaction.atomic
def supprimer_piece(user, piece):
    if not peut_supprimer_piece(user, piece):
        raise PermissionDenied("Seuls l'auteur du dépôt et le Lead suppriment une pièce jointe.")
    SuiviRecommandation.objects.create(recommandation=piece.recommandation, auteur=user,
                                       commentaire=f"Pièce jointe supprimée : {piece.nom_original}.")
    piece.fichier.delete(save=False)
    piece.delete()
