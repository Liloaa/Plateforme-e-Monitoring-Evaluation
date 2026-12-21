"""UC01 à UC03 : demandes de compte et gestion des comptes par l'administrateur.

RG28 : tout compte est validé par l'administrateur (pas d'inscription directe).
RG18 : au plus 2 comptes AgMo actifs, nominatifs, par entité.
RG29 : il reste toujours au moins un administrateur actif (2 recommandés).
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from activites.services import est_admin
from journal.models import Evenement, noter
from referentiels.choix import EtatCompte

from . import securite
from .models import DemandeCompte, Utilisateur

MAX_AGMO_PAR_ENTITE = 2


def admins_actifs():
    from django.db.models import Q
    return Utilisateur.objects.filter(Q(est_admin_eme=True) | Q(is_superuser=True), is_active=True)


def _url(request, nom, *args):
    chemin = reverse(nom, args=args)
    return request.build_absolute_uri(chemin) if request is not None else chemin


def mode_console():
    return settings.EMAIL_BACKEND.endswith("console.EmailBackend")


def _envoyer(sujet, message, destinataires):
    """Renvoie (envoyé, raison). En mode console (développement), rien ne part réellement."""
    destinataires = [d for d in destinataires if d]
    if not destinataires:
        return False, "aucune adresse e-mail"
    try:
        send_mail(f"e-M&E : {sujet}", message, settings.DEFAULT_FROM_EMAIL, destinataires, fail_silently=False)
    except Exception as e:  # serveur injoignable, identifiants refusés…
        return False, f"le serveur d'envoi a refusé ou n'a pas répondu ({e.__class__.__name__} : {e})"
    if mode_console():
        return False, ("mode développement : aucun serveur d'envoi configuré, l'e-mail est seulement affiché "
                       "dans le terminal du runserver (voir le fichier .env.exemple)")
    return True, ""


def identifiant_propose(prenom, nom, exclure_pk=None):
    """Identifiant de connexion : prénom.nom, en minuscules, sans accents ni espaces (ex. hery.rabe).
    En cas d'homonyme : hery.rabe2, hery.rabe3…"""
    import re
    import unicodedata

    def propre(t):
        t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    base = ".".join(x for x in (propre(prenom), propre(nom)) if x) or "utilisateur"
    identifiant, n = base, 1
    while Utilisateur.objects.filter(username=identifiant).exclude(pk=exclure_pk).exists():
        n += 1
        identifiant = f"{base}{n}"
    return identifiant


def _exiger_admin(user):
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur e-M&E.")


# --- Demande de compte (public) ----------------------------------------------------------

def enregistrer_demande(demande, request=None):
    if Utilisateur.objects.filter(email__iexact=demande.email).exists():
        raise ValidationError({"email": ["Un compte existe déjà avec cet e-mail. Utilisez « Mot de passe oublié »."]})
    if DemandeCompte.objects.filter(email__iexact=demande.email, etat=EtatCompte.EN_ATTENTE).exists():
        raise ValidationError({"email": ["Une demande avec cet e-mail attend déjà la validation de l'administrateur."]})
    demande.save()
    _envoyer(
        "nouvelle demande de compte",
        f"{demande} ({demande.email}) demande un compte {demande.role_demande}"
        f"{' pour ' + str(demande.entite) if demande.entite else ''}"
        f"{' (' + str(demande.responsable) + ')' if demande.responsable else ''}.\n\n"
        f"Traiter la demande : {_url(request, 'comptes_demande', demande.pk)}",
        list(admins_actifs().values_list("email", flat=True)))
    return demande


def signaler_mdp_oublie(email, request=None):
    """Ne révèle pas si l'e-mail existe : on prévient seulement les administrateurs."""
    user = Utilisateur.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user:
        noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, detail="Mot de passe oublié signalé")
        _envoyer("mot de passe oublié",
                 f"{user.get_full_name() or user.username} ({user.email}) signale un mot de passe oublié.\n"
                 f"Réinitialiser : {_url(request, 'comptes_compte', user.pk)}",
                 list(admins_actifs().values_list("email", flat=True)))


# --- Contrôles des rôles -------------------------------------------------------------------

def controler_roles(user, exclure_pk=None):
    """user : instance (pas forcément enregistrée) avec ses rôles. Lève ValidationError."""
    erreurs = {}
    if len(user.roles) != 1 and not (user.is_superuser and not user.roles):
        erreurs["role"] = ["Choisissez un seul rôle."]
    if user.is_superuser and (user.est_agmo or user.est_responsable_ucp):
        erreurs["role"] = ["Un superutilisateur conserve le rôle Administrateur."]
    if user.est_agmo:
        if not user.entite_id:
            erreurs["entite"] = ["Un AgMo est rattaché à une entité."]
        else:
            n = Utilisateur.objects.filter(est_agmo=True, entite_id=user.entite_id, is_active=True) \
                .exclude(pk=exclure_pk or user.pk).count()
            if n >= MAX_AGMO_PAR_ENTITE:
                erreurs["entite"] = [f"L'entité {user.entite} a déjà {n} comptes AgMo actifs (maximum {MAX_AGMO_PAR_ENTITE})."]
    if user.est_responsable_ucp and not user.responsable_id:
        erreurs["responsable"] = ["Un Responsable UCP est rattaché à un code responsable (colonne I ou G)."]
    if erreurs:
        raise ValidationError(erreurs)


def _message_bienvenue(user, mdp, request):
    return (f"Bonjour {user.first_name or user.username},\n\n"
            f"Votre compte e-M&E est ouvert.\n\n"
            f"Identifiant : {user.username}\n"
            f"Mot de passe temporaire : {mdp}\n"
            f"Valable jusqu'au {timezone.localtime(user.expiration_mdp_temporaire):%d/%m/%Y à %H:%M}.\n\n"
            f"Connexion : {_url(request, 'login')}\n\n"
            "À la première connexion, vous choisirez votre propre mot de passe, puis vous activerez la double "
            "authentification avec une application comme Google Authenticator ou Microsoft Authenticator.\n")


# --- Actions de l'administrateur -------------------------------------------------------------

def _verrouiller_demande(demande):
    etat = DemandeCompte.objects.select_for_update().get(pk=demande.pk).etat
    if etat != EtatCompte.EN_ATTENTE:
        raise ValidationError("Cette demande a déjà été traitée.")


@transaction.atomic
def creer_compte(admin, user, mdp, request=None, demande=None):
    _exiger_admin(admin)
    if demande:
        _verrouiller_demande(demande)
        if user.est_admin_eme or user.is_superuser:
            raise ValidationError({"role": ["Choisissez AgMo ou Responsable UCP."]})
    if Utilisateur.objects.filter(email__iexact=user.email).exists():
        raise ValidationError({"email": ["Un compte existe déjà avec cet e-mail."]})
    controler_roles(user)
    securite.definir_mdp_temporaire(user, mdp)
    user.etat, user.is_active = EtatCompte.ACTIF, True
    user.save()
    if demande:
        demande.etat, demande.compte = EtatCompte.ACTIF, user
        demande.traitee_par, demande.date_traitement = admin, timezone.now()
        demande.save()
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin,
          detail="Compte créé" + (" (demande validée)" if demande else ""))
    user.email_envoye, user.raison_email = _envoyer("votre compte est ouvert", _message_bienvenue(user, mdp, request), [user.email])
    return user


@transaction.atomic
def refuser_demande(admin, demande, motif, request=None):
    _exiger_admin(admin)
    _verrouiller_demande(demande)
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError({"motif_refus": ["Indiquez le motif du refus : il est envoyé au demandeur."]})
    demande.etat, demande.motif_refus = EtatCompte.REFUSE, motif
    demande.traitee_par, demande.date_traitement = admin, timezone.now()
    demande.save()
    noter(Evenement.COMPTE, request, acteur=admin, detail=f"Demande n°{demande.pk} refusée")
    return _envoyer("demande de compte refusée",
             f"Bonjour {demande.prenom or demande.nom},\n\nVotre demande de compte e-M&E n'a pas été acceptée.\n"
             f"Motif : {motif}\n", [demande.email])


def motif_suppression_interdite(admin, user):
    """Conserver les comptes utilisés, y compris les liens masqués dans Django."""
    _exiger_admin(admin)
    if admin.pk == user.pk:
        return "Vous ne pouvez pas supprimer votre propre compte."
    if est_admin(user) and not admins_actifs().exclude(pk=user.pk).exists():
        return "Le dernier administrateur actif doit être conservé."
    if user.last_login or user.double_auth_active or user.codes_secours or not user.doit_changer_mdp:
        return "Ce compte a déjà été utilisé. Désactivez-le pour conserver son historique."
    if user.evenements.filter(type__in=[Evenement.CONNEXION, Evenement.DOUBLE_AUTH]).exists():
        return "Ce compte possède un historique de connexion."
    for rel in Utilisateur._meta.get_fields(include_hidden=True):
        if not rel.auto_created or not (rel.one_to_many or rel.one_to_one):
            continue
        # Le journal conserve l’identifiant et la demande conserve la décision.
        if (rel.related_model, rel.field.name) in (
            (Evenement, "utilisateur"), (DemandeCompte, "compte"),
        ):
            continue
        if rel.related_model._base_manager.filter(**{rel.field.name: user}).exists():
            return "Des données sont liées à ce compte. Désactivez-le pour préserver l’historique."
    return ""


@transaction.atomic
def supprimer_compte(admin, user, identifiant, request=None):
    _exiger_admin(admin)
    cible = Utilisateur.objects.select_for_update().filter(pk=user.pk).first()
    if cible is None:
        raise ValidationError("Ce compte a déjà été supprimé.")
    motif = motif_suppression_interdite(admin, cible)
    if motif:
        raise ValidationError(motif)
    if identifiant != cible.username:
        raise ValidationError("L’identifiant de confirmation ne correspond pas au compte.")
    nom, numero = cible.username, cible.pk
    cible.delete()
    noter(Evenement.COMPTE, request, acteur=admin, identifiant=nom,
          detail=f"Compte inutilisé n°{numero} supprimé définitivement")


@transaction.atomic
def modifier_compte(admin, user, request=None):
    _exiger_admin(admin)
    controler_roles(user)
    if not (user.est_admin_eme or user.is_superuser):
        _garder_un_admin(user)
    user.save(update_fields=["username", "first_name", "last_name", "telephone", "email",
                             "est_admin_eme", "est_agmo", "est_responsable_ucp", "entite", "responsable"])
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin, detail="Compte modifié")


def _garder_un_admin(user):
    if not list(admins_actifs().select_for_update().exclude(pk=user.pk).values_list("pk", flat=True)):
        raise ValidationError("Impossible : ce compte est le dernier administrateur actif.")


@transaction.atomic
def desactiver(admin, user, request=None):
    _exiger_admin(admin)
    if user == admin:
        raise ValidationError("Vous ne pouvez pas désactiver votre propre compte.")
    if user.est_admin_eme or user.is_superuser:
        _garder_un_admin(user)
    user.is_active, user.etat = False, EtatCompte.DESACTIVE
    user.save(update_fields=["is_active", "etat"])
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin, detail="Compte désactivé")


def reactiver(admin, user, request=None):
    _exiger_admin(admin)
    controler_roles(user)
    user.is_active, user.etat = True, EtatCompte.ACTIF
    user.save(update_fields=["is_active", "etat"])
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin, detail="Compte réactivé")


def reinitialiser_mdp(admin, user, mdp, request=None):
    _exiger_admin(admin)
    securite.definir_mdp_temporaire(user, mdp)
    user.save()
    securite.remettre_a_zero(user)
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin,
          detail="Mot de passe réinitialisé")
    return _envoyer("nouveau mot de passe temporaire", _message_bienvenue(user, mdp, request).replace(
        "Votre compte e-M&E est ouvert.", "Votre mot de passe e-M&E a été réinitialisé par l'administrateur."), [user.email])


def reinitialiser_double_auth(admin, user, request=None):
    """Téléphone perdu : l'utilisateur réactivera la double authentification à sa prochaine connexion."""
    _exiger_admin(admin)
    user.totp_secret, user.codes_secours = "", []
    user.save(update_fields=["totp_secret", "codes_secours"])
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin,
          detail="Double authentification réinitialisée")
    _envoyer("double authentification réinitialisée",
             "L'administrateur a réinitialisé votre double authentification. À votre prochaine connexion, "
             "scannez le nouveau QR code avec votre application.", [user.email])


def deverrouiller(admin, user, request=None):
    _exiger_admin(admin)
    securite.remettre_a_zero(user)
    noter(Evenement.COMPTE, request, utilisateur=user, identifiant=user.username, acteur=admin, detail="Compte déverrouillé")
