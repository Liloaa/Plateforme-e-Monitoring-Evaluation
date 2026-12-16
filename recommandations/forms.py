from django import forms

from referentiels.models import Entite, Responsable

from . import services
from .models import Axe, Evaluation, Recommandation, SousAction


class SuiviForm(forms.Form):
    commentaire = forms.CharField(label="Commentaire de suivi", widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))
    statut = forms.ChoiceField(label="Nouveau statut", required=False,
                               widget=forms.Select(attrs={"class": "form-select"}))
    proposer_cloture = forms.BooleanField(label="Je propose au Lead de clôturer la recommandation (réalisée)",
                                          required=False, widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))

    def __init__(self, *args, reco=None, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        choix = [("", f"Inchangé ({reco.statut})")]
        for c, l in services.STATUTS_SAISISSABLES:
            if c == reco.statut:
                continue
            if c == "Réalisé" and not services.est_lead(user, reco):
                continue
            choix.append((c, l))
        self.fields["statut"].choices = choix
        if not services.peut_changer_statut(user, reco):
            del self.fields["statut"]
        if services.est_lead(user, reco) or reco.statut == "Réalisé":
            del self.fields["proposer_cloture"]


class RecommandationForm(forms.ModelForm):
    """Ajout ou modification par l'administrateur (UC13)."""
    evaluation = forms.ModelChoiceField(Evaluation.objects.order_by("-date", "titre"), label="Évaluation")
    axe_existant = forms.ModelChoiceField(Axe.objects.none(), label="Axe", required=False)
    nouvel_axe = forms.CharField(label="… ou nouvel axe", required=False)

    class Meta:
        model = Recommandation
        fields = ["numero", "sous_theme", "constat", "recommandations", "texte_responsables", "echeance_texte",
                  "date_indicative", "lead", "responsables_lies", "entites_liees"]
        labels = {
            "numero": "N°", "sous_theme": "Sous-thème", "constat": "Constat", "recommandations": "Recommandations",
            "texte_responsables": "Responsable(s) — texte du rapport (colonne F)",
            "echeance_texte": "Échéance (texte du rapport)", "date_indicative": "Date indicative",
            "lead": "Lead UCP (colonne G) — seul à pouvoir clôturer",
            "responsables_lies": "Responsables UCP qui suivent aussi", "entites_liees": "Entités (AGMO) qui suivent",
        }
        help_texts = {"entites_liees": "Les comptes AgMo de ces entités voient la recommandation et peuvent la commenter.",
                      "date_indicative": "Sert au calcul de l'urgence. Vide = continu / sans échéance."}
        widgets = {
            "constat": forms.Textarea(attrs={"rows": 3}), "recommandations": forms.Textarea(attrs={"rows": 5}),
            "texte_responsables": forms.Textarea(attrs={"rows": 2}),
            "date_indicative": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "responsables_lies": forms.CheckboxSelectMultiple, "entites_liees": forms.CheckboxSelectMultiple,
        }

    field_order = ["evaluation", "axe_existant", "nouvel_axe", "numero", "sous_theme"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["axe_existant"].queryset = Axe.objects.select_related("evaluation").order_by("evaluation__titre", "libelle")
        self.fields["axe_existant"].label_from_instance = lambda a: a.libelle
        self.fields["lead"].queryset = Responsable.objects.order_by("code")
        self.fields["responsables_lies"].queryset = Responsable.objects.order_by("code")
        self.fields["entites_liees"].queryset = Entite.objects.order_by("sigle")
        if self.instance.pk:
            self.fields["evaluation"].initial = self.instance.axe.evaluation_id
            self.fields["axe_existant"].initial = self.instance.axe_id
        elif Evaluation.objects.count() == 1:
            self.fields["evaluation"].initial = Evaluation.objects.first().pk
        for champ in self.fields.values():
            w = champ.widget
            if isinstance(w, (forms.CheckboxSelectMultiple, forms.CheckboxInput)):
                continue
            w.attrs.setdefault("class", "form-select" if isinstance(w, forms.Select) else "form-control")

    def clean(self):
        d = super().clean()
        ev, axe, nouvel = d.get("evaluation"), d.get("axe_existant"), (d.get("nouvel_axe") or "").strip()
        if not axe and not nouvel:
            self.add_error("axe_existant", "Choisissez un axe ou saisissez un nouvel axe.")
        if axe and ev and axe.evaluation_id != ev.pk and not nouvel:
            self.add_error("axe_existant", "Cet axe appartient à une autre évaluation.")
        if ev and d.get("numero") and Recommandation.objects.filter(axe__evaluation=ev, numero=d["numero"]) \
                .exclude(pk=self.instance.pk).exists():
            self.add_error("numero", f"Le n°{d['numero']} existe déjà dans cette évaluation.")
        return d

    def save(self, commit=True):
        d = self.cleaned_data
        if (d.get("nouvel_axe") or "").strip():
            self.instance.axe, _ = Axe.objects.get_or_create(evaluation=d["evaluation"], libelle=d["nouvel_axe"].strip())
        else:
            self.instance.axe = d["axe_existant"]
        return super().save(commit)

    def validate_unique(self):
        pass  # unicité contrôlée par évaluation dans clean()


class SousActionForm(forms.ModelForm):
    """V2 : sous-action d'une recommandation (Lead ou administrateur)."""

    class Meta:
        model = SousAction
        fields = ["libelle", "responsable", "entite", "date_prevue", "statut"]
        labels = {"libelle": "Action à mener", "responsable": "Porteur : Responsable UCP",
                  "entite": "… ou entité (AGMO)", "date_prevue": "Échéance", "statut": "Avancement"}
        help_texts = {"entite": "Les comptes AgMo de cette entité pourront mettre à jour l'avancement.",
                      "responsable": "Laisser les deux vides si le Lead porte lui-même l'action."}
        widgets = {"date_prevue": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "libelle": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["statut"].choices = services.STATUTS_SAISISSABLES
        self.fields["responsable"].queryset = Responsable.objects.order_by("code")
        self.fields["entite"].queryset = Entite.objects.order_by("sigle")
        for f in self.fields.values():
            f.widget.attrs.setdefault("class", "form-select" if isinstance(f.widget, forms.Select) else "form-control")
