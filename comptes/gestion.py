"""UC02 / UC03 côté administrateur : demandes, comptes, journal de sécurité."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.db.models.deletion import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from activites.services import est_admin
from journal.models import Evenement
from referentiels.choix import EtatCompte

from . import services
from .forms import CompteForm, MdpTemporaireForm
from .models import DemandeCompte, Utilisateur


def _admin(request):
    if not est_admin(request.user):
        raise PermissionDenied("Réservé à l'administrateur e-M&E.")


def _confirmation(request, actions, pk):
    if request.method != "POST":
        return
    action = request.POST.get("action")
    if action not in actions or request.POST.get("confirmation") != f"{action}:{pk}":
        raise PermissionDenied("Confirmation manquante. Rechargez la fiche et confirmez l’action.")


def _erreurs(form, e):
    if hasattr(e, "message_dict"):
        for champ, msgs in e.message_dict.items():
            cible = champ if champ in form.fields else None
            if champ == "roles":
                cible = None
            for m in msgs:
                form.add_error(cible, m)
    else:
        for m in e.messages:
            form.add_error(None, m)


@login_required
def liste(request):
    _admin(request)
    q = request.GET.get("q", "").strip()
    etat = request.GET.get("etat", "")
    comptes = Utilisateur.objects.select_related("entite", "responsable").order_by("username")
    if q:
        comptes = comptes.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                                 | Q(email__icontains=q))
    if etat == "verrouilles":
        comptes = [c for c in comptes if c.est_verrouille()]
    elif etat:
        comptes = comptes.filter(etat=etat)
    nb_admins = services.admins_actifs().count()
    return render(request, "comptes/gestion_liste.html", {
        "mode_console": services.mode_console(),
        "comptes": comptes, "q": q, "etat": etat, "etats": EtatCompte.choices,
        "demandes": DemandeCompte.objects.filter(etat=EtatCompte.EN_ATTENTE).select_related("entite", "responsable"),
        "nb_admins": nb_admins,
    })


def _resultat_email(request, u, mdp, quoi):
    """Dit la vérité sur l'e-mail : envoyé, ou à transmettre soi-même (avec l'identifiant et le mot de passe)."""
    if u.email_envoye:
        messages.success(request, f"{quoi} Identifiant et mot de passe temporaire envoyés à {u.email}.")
    else:
        messages.warning(request, f"{quoi} L'e-mail n'est PAS parti ({u.raison_email}). Transmettez vous-même à "
                                  f"{u.get_full_name() or u.username} : identifiant « {u.username} », mot de passe "
                                  f"temporaire « {mdp} » (valable 72 heures).")


def _initial_depuis_demande(d):
    return {"username": services.identifiant_propose(d.prenom, d.nom), "first_name": d.prenom, "last_name": d.nom, "email": d.email,
            "telephone": d.telephone, "entite": d.entite_id, "responsable": d.responsable_id,
            "role": d.role_demande}


@login_required
def demande(request, pk):
    _admin(request)
    _confirmation(request, {"valider", "refuser"}, pk)
    d = get_object_or_404(DemandeCompte.objects.select_related("entite", "responsable"), pk=pk)
    if d.etat != EtatCompte.EN_ATTENTE:
        messages.info(request, f"Cette demande est déjà traitée ({d.etat}).")
        return redirect("comptes")
    form = CompteForm(request.POST if request.POST.get("action") == "valider" else None,
                      initial=_initial_depuis_demande(d), creation=True, validation=True)
    if request.method == "POST" and request.POST.get("action") == "refuser":
        try:
            envoye, raison = services.refuser_demande(request.user, d, request.POST.get("motif_refus"), request)
            if envoye:
                messages.success(request, f"Demande de {d} refusée ; le demandeur est prévenu par e-mail.")
            else:
                messages.warning(request, f"Demande de {d} refusée, mais l'e-mail n'est PAS parti ({raison}). "
                                          f"Prévenez {d.email} vous-même.")
            return redirect("comptes")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
    elif request.method == "POST" and form.is_valid():
        try:
            mdp = form.cleaned_data["mdp_temporaire"]
            u = services.creer_compte(request.user, form.save(commit=False), mdp, request, demande=d)
            _resultat_email(request, u, mdp, f"Compte {u.username} créé.")
            return redirect("comptes")
        except ValidationError as e:
            _erreurs(form, e)
    return render(request, "comptes/gestion_demande.html", {"d": d, "form": form})


@login_required
def nouveau(request):
    _admin(request)
    _confirmation(request, {"creer"}, "nouveau")
    form = CompteForm(request.POST or None, creation=True)
    if request.method == "POST" and form.is_valid():
        try:
            mdp = form.cleaned_data["mdp_temporaire"]
            u = services.creer_compte(request.user, form.save(commit=False), mdp, request)
            _resultat_email(request, u, mdp, f"Compte {u.username} créé.")
            return redirect("comptes")
        except ValidationError as e:
            _erreurs(form, e)
    return render(request, "comptes/gestion_compte.html", {"form": form, "creation": True})


@login_required
def compte(request, pk):
    _admin(request)
    _confirmation(request, {"modifier", "mdp"}, pk)
    u = get_object_or_404(Utilisateur, pk=pk)
    form = CompteForm(request.POST if request.POST.get("action") == "modifier" else None, instance=u)
    form_mdp = MdpTemporaireForm(request.POST if request.POST.get("action") == "mdp" else None, user=u)
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "modifier" and form.is_valid():
                services.modifier_compte(request.user, form.save(commit=False), request)
                messages.success(request, "Compte modifié.")
                return redirect("comptes_compte", pk=u.pk)
            if action == "mdp" and form_mdp.is_valid():
                mdp = form_mdp.cleaned_data["mdp_temporaire"]
                u.email_envoye, u.raison_email = services.reinitialiser_mdp(request.user, u, mdp, request)
                _resultat_email(request, u, mdp, "Mot de passe réinitialisé.")
                return redirect("comptes_compte", pk=u.pk)
        except ValidationError as e:
            _erreurs(form if action == "modifier" else form_mdp, e)
    # La validation du ModelForm peut modifier l’instance en mémoire même en cas d’erreur.
    if form.is_bound:
        u.refresh_from_db()
    return render(request, "comptes/gestion_compte.html", {
        "motif_suppression": services.motif_suppression_interdite(request.user, u),
        "form": form, "form_mdp": form_mdp, "u": u, "creation": False,
        "evenements": Evenement.objects.filter(utilisateur=u).select_related("acteur")[:15],
    })


@login_required
@require_POST
def action(request, pk):
    _admin(request)
    u = get_object_or_404(Utilisateur, pk=pk)
    a = request.POST.get("action")
    actions = {
        "desactiver": (services.desactiver, "Compte désactivé."),
        "reactiver": (services.reactiver, "Compte réactivé."),
        "double_auth": (services.reinitialiser_double_auth, "Double authentification réinitialisée : "
                                                              "l'utilisateur scannera un nouveau QR code."),
        "deverrouiller": (services.deverrouiller, "Compte déverrouillé."),
    }
    _confirmation(request, {*actions, "supprimer"}, pk)
    if a == "supprimer":
        try:
            services.supprimer_compte(request.user, u, request.POST.get("identifiant_confirmation"), request)
        except (ProtectedError, RestrictedError):
            messages.error(request, "Ce compte est lié à des données protégées. Utilisez la désactivation.")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
        else:
            messages.success(request, f"Compte {u.username} supprimé.")
            return redirect("comptes")
        return redirect("comptes_compte", pk=pk)
    fonction, message = actions[a]
    try:
        fonction(request.user, u, request)
        messages.success(request, message)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("comptes_compte", pk=u.pk)


@login_required
def journal(request):
    _admin(request)
    qs = Evenement.objects.select_related("utilisateur", "acteur")
    t = request.GET.get("type", "")
    if t:
        qs = qs.filter(type=t)
    return render(request, "comptes/journal.html", {"evenements": qs[:300], "types": Evenement.TYPES, "t": t})
