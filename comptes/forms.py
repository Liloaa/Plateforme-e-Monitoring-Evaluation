from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from journal.models import Evenement, noter
from referentiels.choix import Role
from referentiels.models import Entite, Responsable

from . import securite
from .models import DemandeCompte, Utilisateur


def _style(form):
    for champ in form.fields.values():
        w = champ.widget
        if isinstance(w, (forms.CheckboxInput, forms.RadioSelect)):
            w.attrs.setdefault("class", "form-check-input")
        elif isinstance(w, forms.Select):
            w.attrs.setdefault("class", "form-select")
        else:
            w.attrs.setdefault("class", "form-control")


class ConnexionForm(AuthenticationForm):
    """Connexion avec RG16 (verrouillage) et RG27 (mot de passe temporaire expiré)."""
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Identifiant ou mot de passe incorrect.",
        "inactive": "Ce compte est désactivé. Contactez l'administrateur.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)
        self.fields["username"].label = "Identifiant (prénom.nom)"

    def _verrou(self, user):
        return forms.ValidationError(
            f"Trop d'essais : compte verrouillé jusqu'à {timezone.localtime(user.verrouille_jusqua):%H:%M}. "
            "Réessayez plus tard ou contactez l'administrateur.", code="verrouille")

    def clean(self):
        identifiant = (self.cleaned_data.get("username") or "").strip()
        compte = Utilisateur.objects.filter(username=identifiant).first() if identifiant else None
        if compte and compte.est_verrouille():
            raise self._verrou(compte)
        try:
            super().clean()
        except forms.ValidationError as e:
            if compte and compte.is_active and getattr(e, "code", "") == "invalid_login":
                if securite.noter_echec(compte, self.request):
                    raise self._verrou(compte)
                reste = securite.MAX_ECHECS - compte.nb_echecs
                raise forms.ValidationError(
                    f"Identifiant ou mot de passe incorrect. Encore {reste} essai{'s' if reste > 1 else ''} "
                    "avant le verrouillage du compte (15 minutes).", code="invalid_login")
            if not compte and identifiant:
                noter(Evenement.ECHEC, self.request, identifiant=identifiant, detail="Identifiant inconnu")
            raise
        if self.user_cache.mdp_temporaire_expire():
            raise forms.ValidationError("Votre mot de passe temporaire a expiré (72 heures). "
                                        "Demandez-en un nouveau à l'administrateur.", code="expire")
        return self.cleaned_data


class CodeForm(forms.Form):
    code = forms.CharField(label="Code à 6 chiffres", max_length=20,
                           widget=forms.TextInput(attrs={"class": "form-control form-control-lg text-center",
                                                         "autocomplete": "one-time-code", "inputmode": "numeric",
                                                         "autofocus": True, "placeholder": "123 456"}))


ROLES_METIER = [(r.value, r.label) for r in (Role.AGMO, Role.RESPONSABLE_UCP)]


class RattachementForm(forms.ModelForm):
    def clean(self):
        d = super().clean()
        champ = "role_demande" if "role_demande" in self.fields else "role"
        if hasattr(self.data, "getlist") and len(self.data.getlist(self.add_prefix(champ))) > 1:
            self.add_error(champ, "Choisissez un seul rôle.")
        role = d.get(champ)
        for nom, attendu, message in (
            ("entite", Role.AGMO, "Indiquez votre entité."),
            ("responsable", Role.RESPONSABLE_UCP, "Indiquez votre code responsable."),
        ):
            if role != attendu:
                d[nom] = None
            elif not d.get(nom) and nom not in self.errors:
                self.add_error(nom, message)
        return d


class DemandeForm(RattachementForm):
    class Meta:
        model = DemandeCompte
        fields = ["prenom", "nom", "email", "telephone", "fonction", "role_demande", "entite", "responsable",
                  "justification"]
        labels = {"prenom": "Prénom", "nom": "Nom", "email": "E-mail professionnel", "telephone": "Téléphone",
                  "fonction": "Fonction / Poste occupé (facultatif)", "role_demande": "Rôle demandé", "entite": "Entité (pour un AgMo)",
                  "responsable": "Code responsable UCP (pour un Responsable UCP)",
                  "justification": "Pourquoi avez-vous besoin d'un compte ?"}
        widgets = {"justification": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["entite"].queryset = Entite.objects.order_by("sigle")
        self.fields["responsable"].queryset = Responsable.objects.order_by("code")
        self.fields["role_demande"].choices = [("", "Choisir un rôle"), *ROLES_METIER]
        self.fields["fonction"].widget.attrs["placeholder"] = "Ex. Chargé de suivi-évaluation"
        self.fields["prenom"].required = True
        self.fields["prenom"].help_text = "Votre identifiant de connexion sera prénom.nom (ex. hery.rabe)."
        _style(self)


def _mot_temporaire():
    return forms.PasswordInput(render_value=True, attrs={"class": "form-control", "autocomplete": "new-password"})


class CompteForm(RattachementForm):
    role = forms.ChoiceField(label="Rôle", widget=forms.RadioSelect)
    mdp_temporaire = forms.CharField(label="Mot de passe temporaire", required=False, widget=_mot_temporaire(),
                                     help_text="Valable 72 heures. L’utilisateur devra le changer à sa première connexion.")

    class Meta:
        model = Utilisateur
        fields = ["username", "first_name", "last_name", "email", "telephone", "role", "entite", "responsable"]
        labels = {"username": "Identifiant", "first_name": "Prénom", "last_name": "Nom", "email": "E-mail",
                  "telephone": "Téléphone", "entite": "Entité (AgMo)",
                  "responsable": "Code responsable (Responsable UCP / Lead)"}
        help_texts = {"username": "Format conseillé : prénom.nom en minuscules, sans accents (ex. hery.rabe)."}

    def __init__(self, *args, creation=False, validation=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.creation = creation
        admin = (Role.ADMINISTRATEUR.value, Role.ADMINISTRATEUR.label)
        self.fields["role"].choices = ROLES_METIER if validation else [admin, *ROLES_METIER]
        if self.instance.is_superuser:
            self.fields["role"].choices = [admin]
            self.initial["role"] = Role.ADMINISTRATEUR
        elif len(self.instance.roles) == 1:
            self.initial["role"] = self.instance.roles[0]
        self.fields["entite"].queryset = Entite.objects.order_by("sigle")
        self.fields["responsable"].queryset = Responsable.objects.order_by("code")
        self.fields["email"].required = True
        if creation:
            self.fields["mdp_temporaire"].required = True
            if not self.initial.get("mdp_temporaire"):
                self.initial["mdp_temporaire"] = securite.generer_mdp_temporaire()
        else:
            del self.fields["mdp_temporaire"]
        _style(self)

    def clean_role(self):
        role = self.cleaned_data["role"]
        self.instance.est_admin_eme = role == Role.ADMINISTRATEUR
        self.instance.est_agmo = role == Role.AGMO
        self.instance.est_responsable_ucp = role == Role.RESPONSABLE_UCP
        return role

    def clean_mdp_temporaire(self):
        mdp = self.cleaned_data.get("mdp_temporaire")
        if mdp:
            validate_password(mdp, self.instance)
        return mdp


class MdpTemporaireForm(forms.Form):
    mdp_temporaire = forms.CharField(label="Nouveau mot de passe temporaire",
                                     widget=_mot_temporaire())

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.initial.setdefault("mdp_temporaire", securite.generer_mdp_temporaire(user))

    def clean_mdp_temporaire(self):
        mdp = self.cleaned_data["mdp_temporaire"]
        validate_password(mdp, self.user)
        return mdp


class MdpOublieForm(forms.Form):
    email = forms.EmailField(label="Votre e-mail", widget=forms.EmailInput(attrs={"class": "form-control"}))
