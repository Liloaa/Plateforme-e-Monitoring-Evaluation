"""UC02 — Paramétrer les référentiels (administrateur).

Remplace les listes de Listes_Taches et Calcul et les colonnes de classement (D à K)
de Suivi_Activités. Un même écran générique sert pour les référentiels simples ;
les types d'activité (avec leurs étapes) et les paramètres ont leur propre écran.
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import Http404
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from activites import services
from activites.models import Activite
from budget.models import Periode
from rma.models import AliasLieu
from recommandations.models import Axe, Evaluation

from .models import (
    ElementCout, Entite, EtapeReference, GroupeCout, Intervention, Module, Parametre, Programme,
    Responsable, TypeActivite,
)


def _admin(request):
    if not services.est_admin(request.user):
        raise PermissionDenied("Écran réservé à l'administrateur e-M&E.")


# --- Description des référentiels simples ------------------------------------------------
# cle d'URL -> réglages. « usage » : nombre d'activités qui utilisent la valeur.

REFERENTIELS = {
    "programmes": dict(
        modele=Programme, titre="Programmes", singulier="programme",
        aide="Un programme regroupe ses activités, son budget et ses paramètres (ex. SRPS-CS7).",
        champs=["code", "libelle", "date_debut", "date_fin", "devise"],
        colonnes=[("code", "Code"), ("libelle", "Libellé"), ("date_debut", "Début"), ("date_fin", "Fin"), ("devise", "Devise")],
        usage="activites", ordre=["code"],
    ),
    "modules": dict(
        modele=Module, titre="Modules", singulier="module",
        aide="Colonne D de Suivi_Activités. Un module archivé n'est plus proposé pour les nouvelles activités.",
        champs=["programme", "libelle", "archive"],
        colonnes=[("libelle", "Libellé"), ("programme", "Programme"), ("archive", "Archivé")],
        usage="interventions__activites", ordre=["programme__code", "libelle"],
    ),
    "interventions": dict(
        modele=Intervention, titre="Interventions", singulier="intervention",
        aide="Colonne E. Chaque intervention appartient à un module.",
        champs=["module", "libelle", "archive"],
        colonnes=[("libelle", "Libellé"), ("module", "Module"), ("archive", "Archivée")],
        usage="activites", ordre=["module__libelle", "libelle"],
    ),
    "groupes-cout": dict(
        modele=GroupeCout, titre="Groupes de coût", singulier="groupe de coût",
        aide="Colonne F (numéro, libellé et code, ex. 2. Travel related costs (TRC)).",
        champs=["numero", "code", "libelle"],
        colonnes=[("numero", "N°"), ("code", "Code"), ("libelle", "Libellé")],
        usage="elements__activites", ordre=["numero"],
    ),
    "elements-cout": dict(
        modele=ElementCout, titre="Éléments de coût", singulier="élément de coût",
        aide="Colonne G (ex. 2.1 Indemnités). Chaque élément appartient à un groupe de coût.",
        champs=["groupe", "code", "libelle"],
        colonnes=[("code", "Code"), ("libelle", "Libellé"), ("groupe", "Groupe")],
        usage="activites", ordre=["groupe__numero", "code"],
    ),
    "entites": dict(
        modele=Entite, titre="Entités (AGMO / SR)", singulier="entité",
        aide="Colonnes J (Responsable SR) et K (AGMO). Les comptes AgMo sont rattachés à une entité.",
        champs=["sigle", "libelle"],
        colonnes=[("sigle", "Sigle"), ("libelle", "Libellé")],
        usage="activites_agmo", ordre=["sigle"],
    ),
    "responsables": dict(
        modele=Responsable, titre="Responsables UCP", singulier="responsable",
        aide="Colonne I (Responsable UCP) et colonne G des recommandations (lead).",
        champs=["code", "libelle"],
        colonnes=[("code", "Code"), ("libelle", "Libellé")],
        usage="activites", ordre=["code"],
    ),
    "periodes": dict(
        modele=Periode, titre="Périodes budgétaires (GC7)", singulier="période",
        aide="Colonnes « Réalisations A1, A2… » de GC7. Créées par l'import ; ajoutez-en une pour saisir à la main.",
        champs=["programme", "code", "libelle", "date_debut", "date_fin"],
        colonnes=[("code", "Code"), ("libelle", "Libellé"), ("date_debut", "Début"), ("date_fin", "Fin"), ("programme", "Programme")],
        usage="realisations", ordre=["programme__code", "date_debut"], usage_libelle="Montants",
    ),
    "alias-lieux": dict(
        modele=AliasLieu, titre="Alias de lieux (RMA)", singulier="alias de lieu",
        aide="Nom de district ou de commune écrit autrement dans les fichiers RMA, relié à la zone officielle (code P).",
        champs=["nom_source", "niveau", "district", "zone"],
        colonnes=[("nom_source", "Nom dans le fichier"), ("niveau", "Niveau"), ("zone", "Zone officielle"), ("district", "District")],
        usage="zone__rapports_rma", ordre=["niveau", "nom_source"], usage_libelle="Rapports",
    ),
    "evaluations": dict(
        modele=Evaluation, titre="Évaluations (recommandations)", singulier="évaluation",
        aide="Rapport d'évaluation ou d'audit d'où viennent les recommandations (ex. évaluation CS8).",
        champs=["programme", "titre", "date"],
        colonnes=[("titre", "Titre"), ("programme", "Programme"), ("date", "Date")],
        usage="axes__recommandations", ordre=["-date", "titre"], usage_libelle="Recommandations",
    ),
    "axes": dict(
        modele=Axe, titre="Axes des recommandations", singulier="axe",
        aide="Colonne B du tableau de suivi des recommandations, par évaluation.",
        champs=["evaluation", "libelle"],
        colonnes=[("libelle", "Libellé"), ("evaluation", "Évaluation")],
        usage="recommandations", ordre=["evaluation__titre", "libelle"], usage_libelle="Recommandations",
    ),
}

LIBELLES = {
    "code": "Code", "libelle": "Libellé", "date_debut": "Date de début", "date_fin": "Date de fin",
    "devise": "Devise", "programme": "Programme", "archive": "Archivé", "module": "Module",
    "numero": "Numéro", "groupe": "Groupe de coût", "sigle": "Sigle", "titre": "Titre", "date": "Date",
    "evaluation": "Évaluation", "nom_source": "Nom dans le fichier RMA", "niveau": "Niveau (2 = district, 3 = commune)",
    "district": "District (pour un alias de commune)", "zone": "Zone officielle",
}


def _config(cle):
    if cle not in REFERENTIELS:
        raise Http404
    return REFERENTIELS[cle]


def _formulaire(config):
    class Formulaire(forms.ModelForm):
        class Meta:
            model = config["modele"]
            fields = config["champs"]
            labels = {c: LIBELLES.get(c, c) for c in config["champs"]}
            widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                       "date_debut": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                       "date_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if "zone" in self.fields:
                from rma.models import ZoneAdmin
                self.fields["zone"].queryset = ZoneAdmin.objects.filter(niveau__in=[2, 3]).select_related("parent").order_by("niveau", "nom")
                self.fields["district"].queryset = ZoneAdmin.objects.filter(niveau=2).order_by("nom")
            for champ in self.fields.values():
                if isinstance(champ.widget, forms.CheckboxInput):
                    champ.widget.attrs["class"] = "form-check-input"
                elif isinstance(champ.widget, forms.Select):
                    champ.widget.attrs["class"] = "form-select"
                else:
                    champ.widget.attrs["class"] = "form-control"

        def clean(self):
            d = super().clean()
            if self._meta.model is AliasLieu:
                if d.get("niveau") not in (2, 3):
                    self.add_error("niveau", "Un alias concerne un district (2) ou une commune (3).")
                elif d.get("zone") and d["zone"].niveau != d["niveau"]:
                    self.add_error("zone", "La zone officielle doit être du même niveau que l'alias.")
                if d.get("niveau") == 3 and not d.get("district"):
                    self.add_error("district", "Indiquez le district de la commune.")
            if d.get("date_debut") and d.get("date_fin") and d["date_fin"] <= d["date_debut"]:
                self.add_error("date_fin", "La date de fin doit être après la date de début.")
            for c in ("code", "sigle", "libelle"):
                if c in d and isinstance(d[c], str):
                    d[c] = d[c].strip()
            return d

    return Formulaire


def _valeur(obj, champ):
    v = getattr(obj, champ)
    if isinstance(v, bool):
        return "Oui" if v else ""
    if hasattr(v, "strftime"):
        return v.strftime("%d/%m/%Y")
    return v


# --- Vues ---------------------------------------------------------------------------------

@login_required
def accueil(request):
    _admin(request)
    cartes = [(cle, c["titre"], c["aide"], c["modele"].objects.count()) for cle, c in REFERENTIELS.items()]
    return render(request, "parametrage/accueil.html", {
        "cartes": cartes,
        "nb_types": TypeActivite.objects.count(),
        "nb_etapes": EtapeReference.objects.count(),
    })


@login_required
def liste(request, cle):
    _admin(request)
    config = _config(cle)
    qs = config["modele"].objects.annotate(nb=Count(config["usage"], distinct=True)).order_by(*config["ordre"])
    recherche = request.GET.get("q", "").strip()
    usage = request.GET.get("usage", "")
    total = qs.count()
    if usage in ("lie", "libre"):
        qs = qs.filter(nb=0) if usage == "libre" else qs.filter(nb__gt=0)
    lignes = []
    termes = recherche.casefold().split()
    for objet in qs:
        valeurs = [_valeur(objet, champ) for champ, _ in config["colonnes"]]
        texte = " ".join(str(v) for v in valeurs if v is not None).casefold()
        if all(mot in texte for mot in termes):
            lignes.append((objet, valeurs))
    return render(request, "parametrage/liste.html", {
        "cle": cle, "c": config, "lignes": lignes, "total": total, "q": recherche, "usage": usage,
    })


@login_required
def editer(request, cle, pk=None):
    _admin(request)
    config = _config(cle)
    objet = get_object_or_404(config["modele"].objects.annotate(nb=Count(config["usage"], distinct=True)), pk=pk) \
        if pk else None
    form = _formulaire(config)(request.POST or None, instance=objet)
    if request.method == "POST" and form.is_valid():
        o = form.save()
        messages.success(request, f"{config['singulier'].capitalize()} « {o} » enregistré.")
        return redirect(reverse("parametrage_liste", args=[cle], query=request.GET))
    return render(request, "parametrage/form.html", {"cle": cle, "c": config, "form": form, "objet": objet})


@login_required
@require_POST
def supprimer(request, cle, pk):
    _admin(request)
    config = _config(cle)
    objet = get_object_or_404(config["modele"], pk=pk)
    try:
        objet.delete()
        messages.success(request, f"« {objet} » supprimé.")
    except ProtectedError:
        conseil = " Archivez-le plutôt." if "archive" in config["champs"] else ""
        messages.error(request, f"« {objet} » est encore utilisé (activités, comptes ou sous-éléments) : "
                                f"impossible de le supprimer.{conseil}")
    return redirect(reverse("parametrage_liste", args=[cle], query=request.GET))


# --- Types d'activité et étapes (Listes_Taches) -------------------------------------------

class TypeForm(forms.ModelForm):
    class Meta:
        model = TypeActivite
        fields = ["code", "libelle"]
        labels = {"code": "Code (une lettre)", "libelle": "Libellé"}
        widgets = {"code": forms.TextInput(attrs={"class": "form-control", "maxlength": 1}),
                   "libelle": forms.TextInput(attrs={"class": "form-control"})}

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if not code.isalpha():
            raise forms.ValidationError("Une lettre (ex. F, S, A, R, C).")
        return code


class EtapeForm(forms.ModelForm):
    class Meta:
        model = EtapeReference
        fields = ["ordre", "libelle", "statut_associe"]
        widgets = {
            "ordre": forms.NumberInput(attrs={"class": "form-control form-control-sm", "min": 1, "style": "width:5rem"}),
            "libelle": forms.TextInput(attrs={"class": "form-control form-control-sm"}),
            "statut_associe": forms.Select(attrs={"class": "form-select form-select-sm"}),
        }

    def validate_unique(self):
        # L'unicité (type, ordre) est contrôlée sur l'ensemble du tableau (permutations permises).
        pass


class BaseEtapeFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        ordres = []
        for f in self.forms:
            if not hasattr(f, "cleaned_data") or not f.cleaned_data or f.cleaned_data.get("DELETE"):
                continue
            o = f.cleaned_data.get("ordre")
            if o in ordres:
                raise forms.ValidationError(f"Deux étapes ont le même ordre ({o}).")
            ordres.append(o)
        if not ordres:
            raise forms.ValidationError("Un type d'activité doit avoir au moins une étape.")


EtapeFormSet = forms.inlineformset_factory(
    TypeActivite, EtapeReference, form=EtapeForm, formset=BaseEtapeFormSet, extra=2, can_delete=True,
)


@transaction.atomic
def enregistrer_type(type_form, formset):
    """Enregistre le type et ses étapes, puis met à jour les activités de ce type :
    nouvelles étapes -> tâches créées ; statut associé ou ordre changé -> statut recalculé.
    Une étape dont des tâches ont déjà des dates ne peut pas être supprimée."""
    t = type_form.save()
    a_supprimer = [f.instance for f in formset.deleted_forms if f.instance.pk]
    for e in a_supprimer:
        if e.taches.exclude(date_prevue=None, date_realisation=None).exists():
            raise ValidationError(f"L'étape {e.code} a des dates dans des activités : impossible de la supprimer.")
    for e in a_supprimer:
        e.taches.all().delete()
        e.delete()
    gardees = [f for f in formset.forms if f.has_changed() or f.instance.pk]
    gardees = [f for f in gardees if f not in formset.deleted_forms and f.cleaned_data]
    # Deux temps pour permettre de permuter les ordres sans violer l'unicité (type, ordre).
    for f in gardees:
        if f.instance.pk:
            EtapeReference.objects.filter(pk=f.instance.pk).update(ordre=f.instance.ordre + 1000)
    for f in gardees:
        e = f.save(commit=False)
        e.type = t
        e.save()
    activites = Activite.objects.filter(type=t)
    for a in activites:
        services.generer_taches(a)
        services.recalculer(a)
    return t, activites.count()


@login_required
def types(request):
    _admin(request)
    qs = TypeActivite.objects.annotate(nb=Count("activites", distinct=True)).prefetch_related("etapes").order_by("code")
    return render(request, "parametrage/types.html", {"types": qs})


@login_required
def editer_type(request, pk=None):
    _admin(request)
    objet = get_object_or_404(TypeActivite, pk=pk) if pk else TypeActivite()
    type_form = TypeForm(request.POST or None, instance=objet if pk else None)
    formset = EtapeFormSet(request.POST or None, instance=objet, prefix="e",
                           queryset=EtapeReference.objects.filter(type=objet) if pk else EtapeReference.objects.none())
    if request.method == "POST" and type_form.is_valid() and formset.is_valid():
        try:
            t, n = enregistrer_type(type_form, formset)
            suite = f" {n} activité{'s' if n > 1 else ''} mise{'s' if n > 1 else ''} à jour." if n else ""
            messages.success(request, f"Type {t.code} enregistré.{suite}")
            return redirect("parametrage_types")
        except ValidationError as e:
            messages.error(request, " ".join(e.messages))
    return render(request, "parametrage/type_form.html", {
        "type_form": type_form, "formset": formset, "objet": objet if pk else None,
        "nb_activites": Activite.objects.filter(type=objet).count() if pk else 0,
    })


# --- Paramètres (feuille Calcul, RG6, RG9) --------------------------------------------------

class ParametresForm(forms.Form):
    seuil_ecarts = forms.DecimalField(
        label="Seuil de justification des écarts (%)", min_value=0, max_value=100, decimal_places=2,
        help_text="RG6 : sous ce taux de réalisation physique, la cause des écarts et la mesure d'atténuation "
                  "sont obligatoires. 100 % = toujours obligatoire sauf si la cible est atteinte.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "any"}))
    delai_attente = forms.IntegerField(
        label="Délai avant alerte d'une saisie non validée (jours)", min_value=1, max_value=60,
        help_text="RG9 : utilisé par les alertes du lundi.",
        widget=forms.NumberInput(attrs={"class": "form-control"}))
    objectif_absorption = forms.DecimalField(
        label="Objectif d'absorption budgétaire (%)", min_value=0, max_value=100, decimal_places=2,
        help_text="Repère tracé sur les jauges d'absorption des tableaux de bord activités et budget GC7.",
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "any"}))
    vue_publique = forms.BooleanField(
        label="Publier le tableau de bord public (sans compte)", required=False,
        help_text="Chiffres agrégés seulement : aucune activité, aucun nom, aucun commentaire. Adresse : /public/.",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}))


@login_required
def parametres(request):
    _admin(request)
    programmes = Programme.objects.order_by("code")
    programme = get_object_or_404(Programme, pk=request.GET["programme"]) if request.GET.get("programme") \
        else programmes.first()
    if programme is None:
        messages.info(request, "Créez d'abord un programme.")
        return redirect("parametrage_liste", cle="programmes")
    initial = {c: Parametre.lire(programme, c) for c in (Parametre.SEUIL_ECARTS, Parametre.DELAI_ATTENTE_ALERTE,
                                                          Parametre.OBJECTIF_ABSORPTION)}
    initial["vue_publique"] = Parametre.lire(programme, Parametre.VUE_PUBLIQUE) == "1"
    form = ParametresForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        for cle in (Parametre.SEUIL_ECARTS, Parametre.DELAI_ATTENTE_ALERTE, Parametre.OBJECTIF_ABSORPTION):
            v = form.cleaned_data[cle]
            texte = format(v.normalize(), "f") if hasattr(v, "normalize") else str(v)  # 100 et non 1E+2
            Parametre.objects.update_or_create(programme=programme, cle=cle, defaults={"valeur": texte})
        Parametre.objects.update_or_create(programme=programme, cle=Parametre.VUE_PUBLIQUE,
                                           defaults={"valeur": "1" if form.cleaned_data["vue_publique"] else "0"})
        messages.success(request, f"Paramètres du programme {programme} enregistrés.")
        return redirect(f"{request.path}?programme={programme.pk}")
    return render(request, "parametrage/parametres.html", {
        "form": form, "programme": programme, "programmes": programmes,
    })
