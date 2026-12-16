"""Écrans des comptes : connexion en deux étapes, première connexion, demande de compte, mon compte."""
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from journal.models import Evenement, noter

from . import securite, services
from .forms import CodeForm, ConnexionForm, DemandeForm, MdpOublieForm

CLE_DOUBLE_AUTH = "double_auth_ok"
CLE_SECRET_EN_COURS = "totp_secret_en_cours"
CLE_SUITE = "apres_double_auth"
CLE_CODES = "codes_secours_a_afficher"


class ConnexionView(auth_views.LoginView):
    """Étape 1 : identifiant + mot de passe. L'étape 2 (code) est imposée par le middleware."""
    form_class = ConnexionForm
    template_name = "registration/login.html"

    def form_valid(self, form):
        user = form.get_user()
        securite.remettre_a_zero(user)
        suite = self.get_redirect_url()
        reponse = super().form_valid(form)  # nouvelle session (anti-fixation)
        self.request.session[CLE_DOUBLE_AUTH] = False
        if suite:
            self.request.session[CLE_SUITE] = suite
        noter(Evenement.CONNEXION, self.request, utilisateur=user, identifiant=user.username, detail="Mot de passe correct")
        return reponse


class DeconnexionView(auth_views.LogoutView):
    def post(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            noter(Evenement.DECONNEXION, request, utilisateur=request.user, identifiant=request.user.username)
        return super().post(request, *args, **kwargs)


def _apres_double_auth(request):
    request.session[CLE_DOUBLE_AUTH] = True
    suite = request.session.pop(CLE_SUITE, "")
    if suite and url_has_allowed_host_and_scheme(suite, {request.get_host()}, request.is_secure()):
        return redirect(suite)
    return redirect("accueil")


@login_required
def double_auth(request):
    """Étape 2 : code de l'application (ou code de secours)."""
    user = request.user
    if request.session.get(CLE_DOUBLE_AUTH):
        return redirect("accueil")
    if not user.double_auth_active:
        return redirect("double_auth_activer")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ok, moyen = securite.verifier_second_facteur(user, form.cleaned_data["code"])
        if ok:
            securite.remettre_a_zero(user)
            noter(Evenement.DOUBLE_AUTH, request, utilisateur=user, identifiant=user.username,
                  detail="Code de secours utilisé" if moyen == "secours" else "Code correct")
            if moyen == "secours":
                messages.warning(request, f"Code de secours utilisé. Il vous en reste {len(user.codes_secours)}. "
                                          "Pensez à en générer de nouveaux dans « Mon compte ».")
            return _apres_double_auth(request)
        if securite.noter_echec(user, request, Evenement.ECHEC_CODE):
            logout(request)
            messages.error(request, "Trop de codes incorrects : compte verrouillé 15 minutes.")
            return redirect("login")
        form.add_error("code", f"Code incorrect. Encore {securite.MAX_ECHECS - user.nb_echecs} essai(s).")
    return render(request, "comptes/double_auth.html", {"form": form})


@login_required
def activer_double_auth(request):
    """Première connexion (ou après réinitialisation) : scanner le QR code puis confirmer un code."""
    user = request.user
    if user.double_auth_active:
        return redirect("double_auth" if not request.session.get(CLE_DOUBLE_AUTH) else "mon_compte")
    secret = request.session.get(CLE_SECRET_EN_COURS) or securite.nouveau_secret()
    request.session[CLE_SECRET_EN_COURS] = secret
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if securite.code_valide(secret, form.cleaned_data["code"]):
            user.totp_secret = secret
            user.save(update_fields=["totp_secret"])
            request.session.pop(CLE_SECRET_EN_COURS, None)
            request.session[CLE_CODES] = securite.generer_codes_secours(user)
            noter(Evenement.DOUBLE_AUTH, request, utilisateur=user, identifiant=user.username, detail="Activée")
            request.session[CLE_DOUBLE_AUTH] = True
            return redirect("codes_secours")
        if securite.noter_echec(user, request, Evenement.ECHEC_CODE):
            logout(request)
            messages.error(request, "Trop de codes incorrects : compte verrouillé 15 minutes.")
            return redirect("login")
        form.add_error("code", "Code incorrect : vérifiez l'heure de votre téléphone et réessayez.")
    uri = securite.uri_totp(user, secret)
    return render(request, "comptes/activer_double_auth.html", {
        "form": form, "qr": securite.qr_png_base64(uri), "cle": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
    })


@login_required
def codes_secours(request):
    codes = request.session.pop(CLE_CODES, None)
    if request.method == "POST":
        codes = securite.generer_codes_secours(request.user)
        noter(Evenement.DOUBLE_AUTH, request, utilisateur=request.user, identifiant=request.user.username,
              detail="Nouveaux codes de secours")
    if not codes:
        return redirect("mon_compte")
    return render(request, "comptes/codes_secours.html", {"codes": codes, "suite": request.session.pop(CLE_SUITE, "")})


class ChangementMotDePasseView(auth_views.PasswordChangeView):
    """UC01 A1 : après le changement, le compte n'est plus obligé de changer son mot de passe."""

    def form_valid(self, form):
        reponse = super().form_valid(form)
        user = form.user
        user.doit_changer_mdp = False
        user.expiration_mdp_temporaire = None
        user.save(update_fields=["doit_changer_mdp", "expiration_mdp_temporaire"])
        noter(Evenement.COMPTE, self.request, utilisateur=user, identifiant=user.username, acteur=user,
              detail="Mot de passe changé")
        return reponse


@login_required
def mon_compte(request):
    u = request.user
    return render(request, "comptes/mon_compte.html", {
        "u": u, "nb_codes": len(u.codes_secours),
        "evenements": u.evenements.all()[:10],
    })


def demande(request):
    if request.user.is_authenticated:
        return redirect("accueil")
    form = DemandeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            d = services.enregistrer_demande(form.save(commit=False), request)
            return render(request, "comptes/demande_envoyee.html", {
                "email": d.email, "identifiant": services.identifiant_propose(d.prenom, d.nom)})
        except ValidationError as e:
            for champ, msgs in e.message_dict.items():
                for m in msgs:
                    form.add_error(champ if champ in form.fields else None, m)
    return render(request, "comptes/demande.html", {"form": form})


def mdp_oublie(request):
    form = MdpOublieForm(request.POST or None)
    envoye = False
    if request.method == "POST" and form.is_valid():
        services.signaler_mdp_oublie(form.cleaned_data["email"], request)
        envoye = True
    return render(request, "comptes/mdp_oublie.html", {"form": form, "envoye": envoye})
