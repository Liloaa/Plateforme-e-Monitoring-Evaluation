"""Formulaires des écrans AgMo et Responsable UCP."""
from django import forms

import re

from .models import Activite, Tache

DATE = forms.DateInput(attrs={"type": "date", "class": "form-control form-control-sm"}, format="%Y-%m-%d")


class TacheForm(forms.ModelForm):
    class Meta:
        model = Tache
        fields = ("date_prevue", "date_realisation", "observation")
        widgets = {
            "date_prevue": DATE,
            "date_realisation": DATE,
            "observation": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
        }


TacheFormSet = forms.modelformset_factory(Tache, form=TacheForm, extra=0)


class IndicateurForm(forms.Form):
    cible = forms.DecimalField(label="Valeur prévisionnelle (cible)", required=False, min_value=0,
                               max_digits=12, decimal_places=2,
                               widget=forms.NumberInput(attrs={"class": "form-control", "step": "any"}))
    motif_cible = forms.CharField(label="Motif si la cible change", required=False,
                                  widget=forms.TextInput(attrs={"class": "form-control"}))
    resultat_realise = forms.DecimalField(label="Résultat réalisé", required=False, min_value=0,
                                          max_digits=12, decimal_places=2,
                                          widget=forms.NumberInput(attrs={"class": "form-control", "step": "any"}))
    details = forms.CharField(label="Détails (nombre, dates, lieu)", required=False,
                              widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))
    cause_ecarts = forms.CharField(label="Cause des écarts", required=False,
                                   widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))
    mesure_attenuation = forms.CharField(label="Mesure d'atténuation", required=False,
                                         widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))


MONTANT_WIDGET = forms.NumberInput(attrs={"class": "form-control", "step": "0.01"})


class FinancierForm(forms.Form):
    realisation_cumulee = forms.DecimalField(label="Réalisation cumulée (USD)", required=False, min_value=0,
                                             max_digits=14, decimal_places=2, widget=MONTANT_WIDGET)
    engagement = forms.DecimalField(
        label="Engagement (USD)", required=False, min_value=0, max_digits=14, decimal_places=2,
        widget=MONTANT_WIDGET,
        help_text="Montant engagé non encore dépensé. Saisi par l'administrateur ; vide = 0.")


class ActiviteForm(forms.ModelForm):
    """Fiche d'une activité, pour l'administrateur (UC03)."""

    class Meta:
        model = Activite
        fields = ("programme", "code_tom2pro", "code_activite", "intitule", "intervention", "element_cout",
                  "type", "responsable_pr", "entite_agmo", "entite_sr", "budget_pluriannuel",
                  "indicateur_processus", "cible", "zones")
        labels = {
            "code_tom2pro": "Code TOM²PRO", "code_activite": "Code activité", "intitule": "Intitulé",
            "intervention": "Intervention (module)", "element_cout": "Élément de coût",
            "type": "Type d'activité (étapes)", "responsable_pr": "Responsable UCP (colonne I)",
            "entite_agmo": "AGMO (colonne K)", "entite_sr": "Responsable SR (colonne J)",
            "budget_pluriannuel": "Budget pluriannuel (USD)", "indicateur_processus": "Indicateur de processus",
            "cible": "Valeur prévisionnelle (cible)",
        }
        help_texts = {
            "code_tom2pro": "Une lettre H ou N suivie de 3 chiffres, comme dans les fichiers (ex. N078).",
            "type": "Les tâches sont créées automatiquement à partir des étapes de ce type.",
        }
        widgets = {
            "intitule": forms.Textarea(attrs={"rows": 3}),
            "indicateur_processus": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Un module ou une intervention archivés ne sont plus proposés (sauf la valeur actuelle).
        from django.db.models import Q
        actuelle = Q(pk=self.instance.intervention_id) if self.instance.intervention_id else Q(pk__in=[])
        self.fields["intervention"].queryset = self.fields["intervention"].queryset.select_related("module") \
            .filter(Q(archive=False, module__archive=False) | actuelle).order_by("module__libelle", "libelle")
        self.fields["intervention"].label_from_instance = lambda i: f"{i.module.libelle} — {i.libelle}"
        self.fields["element_cout"].queryset = self.fields["element_cout"].queryset.order_by("groupe__numero", "code")
        # Localisation : pays, régions, districts et communes, dans l'ordre des pcodes (= hiérarchie).
        from rma.models import ZoneAdmin
        zones = self.fields["zones"]
        zones.queryset = ZoneAdmin.objects.filter(niveau__lte=3).select_related("parent__parent").order_by("pcode")
        zones.required = False
        zones.help_text = ("Laisser vide si l'activité n'est pas localisée. Choisir « Madagascar » pour une activité "
                           "nationale. Ctrl + clic pour choisir plusieurs zones.")
        zones.label_from_instance = libelle_zone
        zones.widget.attrs.update({"size": 12, "class": "form-select", "data-filtrable": "1"})
        for nom, champ in self.fields.items():
            classe = "form-select" if isinstance(champ.widget, forms.Select) else "form-control"
            champ.widget.attrs.setdefault("class", classe)
        if self.instance.pk:
            self.fields["programme"].disabled = True

    def clean_code_tom2pro(self):
        code = (self.cleaned_data["code_tom2pro"] or "").strip().upper()
        if not re.fullmatch(r"[HN]\d{3}", code):
            raise forms.ValidationError("Format attendu : H ou N suivi de 3 chiffres (ex. N078).")
        return code

    def clean(self):
        d = super().clean()
        programme = d.get("programme") or getattr(self.instance, "programme", None)
        code = d.get("code_tom2pro")
        if programme and code and Activite.objects.filter(programme=programme, code_tom2pro=code) \
                .exclude(pk=self.instance.pk).exists():
            self.add_error("code_tom2pro", f"Le code {code} existe déjà dans ce programme.")
        for champ in ("budget_pluriannuel", "cible"):
            if d.get(champ) is not None and d[champ] < 0:
                self.add_error(champ, "La valeur doit être positive ou nulle.")
        # Décision du 28/12/2026 : le forecast (budget restant − engagement) ne peut pas être négatif.
        budget = d.get("budget_pluriannuel")
        if self.instance.pk and budget is not None and budget >= 0:
            from .services import message_engagement_trop_eleve
            msg = message_engagement_trop_eleve(budget, self.instance.realisation_cumulee, self.instance.engagement)
            if msg:
                self.add_error("budget_pluriannuel", msg)
        return d


def libelle_zone(z):
    """Libellé d'une zone dans la liste de localisation, avec son rattachement."""
    if z.niveau == 0:
        return "Madagascar (niveau national)"
    if z.niveau == 1:
        return f"Région {z.nom}"
    if z.niveau == 2:
        return f"\u2003District {z.nom} ({z.parent.nom if z.parent else ''})"
    return f"\u2003\u2003Commune {z.nom} ({z.parent.nom if z.parent else ''})"
