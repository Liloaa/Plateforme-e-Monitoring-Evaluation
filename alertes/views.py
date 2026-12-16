"""Alertes du lundi : aperçu par personne, envoi manuel, historique (administrateur)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from activites.services import est_admin
from imports import taches
from imports.models import TacheFond

from . import services
from .models import AlerteEcheance, AlerteEnvoyee


@login_required
def apercu(request):
    if not est_admin(request.user):
        raise PermissionDenied
    lignes = [(u, services.contenu_pour(u)) for u in services.destinataires()]
    echeances = services.echeances()
    return render(request, "alertes/apercu.html", {
        "echeances": echeances, "nb_mails": sum(len(e["destinataires"]) for e in echeances),
        "sans_destinataire": [e for e in echeances if not e["destinataires"]],
        "historique_echeances": AlerteEcheance.objects.select_related("destinataire")[:40],
        "avec": [(u, s) for u, s in lignes if s], "sans": [u for u, s in lignes if not s],
        "historique": AlerteEnvoyee.objects.select_related("destinataire").order_by("-date", "destinataire__username")[:40],
        "dernieres": TacheFond.objects.filter(type=TacheFond.ALERTES)[:5], "actif": taches.executeur_actif(),
        "heure": taches.HEURE_ALERTES,
    })


@login_required
@require_POST
def envoyer(request):
    if not est_admin(request.user):
        raise PermissionDenied
    forcer = request.POST.get("forcer") == "1"
    t = taches.creer(TacheFond.ALERTES, request.user, forcer=forcer, semaine="manuel")
    messages.success(request, "Envoi des alertes demandé" + (" (y compris aux personnes déjà prévenues cette semaine)." if forcer else "."))
    return redirect("tache", pk=t.pk)


@login_required
@require_POST
def tester_email(request):
    """Envoie un e-mail de test à l'administrateur connecté et affiche l'erreur exacte si l'envoi échoue
    (réglages EME_EMAIL_* de .env.docker)."""
    from django.conf import settings
    from django.core.mail import send_mail
    if not est_admin(request.user):
        raise PermissionDenied
    if not request.user.email:
        messages.error(request, "Votre compte n'a pas d'adresse e-mail : ajoutez-la d'abord dans votre profil.")
        return redirect("alertes")
    if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
        messages.warning(request, "Aucun serveur d'envoi n'est configuré (EME_EMAIL_HOST dans .env.docker) : l'e-mail "
                                  "de test s'affiche seulement dans « docker compose logs web ».")
    try:
        send_mail("[e-M&E] E-mail de test", "Si vous lisez ce message, l'envoi des e-mails d'e-M&E fonctionne.\n\ne-M&E — UCP",
                  settings.DEFAULT_FROM_EMAIL, [request.user.email], fail_silently=False)
    except Exception as e:  # erreur SMTP, réseau, identifiants…
        messages.error(request, f"Échec de l'envoi vers {request.user.email} : {e.__class__.__name__} — {e}. "
                                "Vérifiez EME_EMAIL_HOST, EME_EMAIL_PORT, EME_EMAIL_USER et EME_EMAIL_PASSWORD "
                                "(avec Gmail : mot de passe d'application), puis « docker compose up -d ».")
    else:
        messages.success(request, f"E-mail de test envoyé à {request.user.email}. Regardez aussi les courriers indésirables.")
    return redirect("alertes")
