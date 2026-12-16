"""Écrans du suivi budgétaire GC7."""
import uuid
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render

from activites.models import Activite
from activites.services import est_admin
from imports.lecteurs import FormatInvalide
from imports.models import Import
from imports.services import ImportRefuse, importer_gc7
from referentiels.models import Programme

from . import services
from .models import LigneBudgetaire


def _programme(request):
    programmes = Programme.objects.order_by("code")
    pk = request.GET.get("programme")
    return (programmes.filter(pk=pk).first() if pk else None) or programmes.first(), programmes


@login_required
def tableau(request):
    """Tableau de bord Budget GC7 en React (frontend/src/pages/TableauBudget.jsx), données : /api/budget/."""
    from django.urls import reverse
    return render(request, "react/page.html", {
        "titre": "Tableau de bord Budget GC7", "page": "tableau-budget",
        "donnees": {"export": reverse("export_budget")}, "secours": reverse("budget"),
    })


@login_required
def liste(request):
    programme, programmes = _programme(request)
    if programme is None:
        messages.info(request, "Aucun programme pour l'instant.")
        return redirect("accueil")
    periodes = services.periodes_du(programme)
    toutes = [l for l in services.lignes_visibles(request.user, programme).order_by("code")]
    vue = request.GET.get("vue", "")
    q = request.GET.get("q", "").strip().upper()
    lignes = []
    for l in toutes:
        if vue != "toutes" and not services.ligne_utile(l):
            continue
        e = services.ecart(l)
        if vue == "ecarts" and (e is None or abs(e) <= services.SEUIL_ECART):
            continue
        if vue == "a_expliquer" and not services.a_expliquer(l):
            continue
        if vue == "sans_activite" and l.activite_id:
            continue
        if q and q not in l.code and q.lower() not in l.libelle.lower():
            continue
        lignes.append({"l": l, "montants": services.montants(l, periodes), "cumul": services.cumul(l), "ecart": e,
                       "a_expliquer": services.a_expliquer(l)})
    return render(request, "budget/liste.html", {
        "programme": programme, "programmes": programmes, "periodes": periodes, "lignes": lignes,
        "s": services.synthese(toutes, periodes), "vue": vue, "q": request.GET.get("q", ""),
        "est_admin": est_admin(request.user), "seuil": services.SEUIL_ECART,
        "dernier_import": Import.objects.filter(type="gc7", programme=programme).order_by("-date").first(),
    })


def _ligne_visible(request, pk):
    ligne = get_object_or_404(LigneBudgetaire.objects.select_related("activite", "programme"), pk=pk)
    if not services.lignes_visibles(request.user).filter(pk=pk).exists():
        raise PermissionDenied("Ligne hors de votre périmètre.")
    return ligne


class LigneForm(forms.Form):
    explication_ecart_periode = forms.CharField(
        label="Explication des écarts de la période", required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))
    explication_ecart_cumul = forms.CharField(
        label="Explication de l'écart cumulé (e-M&E ↔ GC7)", required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}))

    def __init__(self, *args, periodes=(), ligne=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.periodes = periodes
        par_periode = {r.periode_id: r.montant for r in ligne.realisations.all()}
        for p in periodes:
            self.fields[f"p{p.pk}"] = forms.DecimalField(
                label=f"{p.code} — {p.libelle}", max_digits=14, decimal_places=2, required=False,
                initial=par_periode.get(p.pk, 0),
                widget=forms.NumberInput(attrs={"class": "form-control text-end", "step": "0.01"}))
        self.fields["explication_ecart_periode"].initial = ligne.explication_ecart_periode
        self.fields["explication_ecart_cumul"].initial = ligne.explication_ecart_cumul

    def champs_periodes(self):
        return [self[f"p{p.pk}"] for p in self.periodes]


@login_required
def ligne(request, pk):
    ligne = _ligne_visible(request, pk)
    periodes = services.periodes_du(ligne.programme)
    modifiable = services.peut_modifier(request.user, ligne)
    form = LigneForm(request.POST or None, periodes=periodes, ligne=ligne)
    if request.method == "POST" and request.POST.get("action") == "rattacher":
        code = request.POST.get("activite", "").strip().upper()
        activite = Activite.objects.filter(programme=ligne.programme, code_tom2pro=code).first() if code else None
        if code and activite is None:
            messages.error(request, f"Activité {code} introuvable.")
        else:
            try:
                services.rattacher(request.user, ligne, activite)
                messages.success(request, f"Ligne {ligne.code} reliée à {code}." if activite else "Rattachement retiré.")
            except ValidationError as e:
                messages.error(request, " ".join(e.messages))
        return redirect("budget_ligne", pk=ligne.pk)
    if request.method == "POST" and form.is_valid():
        if not modifiable:
            raise PermissionDenied
        d = form.cleaned_data
        try:
            n = services.enregistrer_ligne(request.user, ligne, {p: d[f"p{p.pk}"] for p in periodes},
                                           d["explication_ecart_periode"], d["explication_ecart_cumul"])
            messages.success(request, f"Ligne {ligne.code} enregistrée"
                                      + (f" : {n} montant{'s' if n > 1 else ''} corrigé{'s' if n > 1 else ''} à la main."
                                         if n else "."))
            return redirect("budget_ligne", pk=ligne.pk)
        except ValidationError as e:
            for champ, msgs in e.message_dict.items():
                for m in msgs:
                    form.add_error(champ if champ in form.fields else None, m)
    ligne = _ligne_visible(request, pk)
    return render(request, "budget/ligne.html", {
        "l": ligne, "periodes": periodes, "form": form, "modifiable": modifiable,
        "lignes_periodes": list(zip(form.champs_periodes(), services.montants(ligne, periodes))),
        "cumul": services.cumul(ligne), "ecart": services.ecart(ligne), "a_expliquer": services.a_expliquer(ligne),
        "est_admin": est_admin(request.user), "seuil": services.SEUIL_ECART,
        "historique": [h for r in ligne.realisations.all() for h in r.history.select_related("history_user")[:5]],
    })


class ImportForm(forms.Form):
    fichier = forms.FileField(label="Fichier GC7 (.xls ou .xlsx, feuille CUMUL)",
                              widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".xls,.xlsx"}))


@login_required
def importer(request):
    """UC05 pour GC7 : 1) dépôt + simulation, 2) confirmation. Le fichier attend dans media/imports/."""
    if not est_admin(request.user):
        raise PermissionDenied("Réservé à l'administrateur.")
    programme, _ = _programme(request)
    dossier = Path(settings.MEDIA_ROOT) / "imports"
    rapport, form = None, ImportForm()
    if request.method == "POST" and request.POST.get("action") == "confirmer":
        chemin = request.session.get("gc7_fichier")
        if not chemin or not Path(chemin).exists():
            messages.error(request, "Fichier expiré : déposez-le à nouveau.")
            return redirect("budget_import")
        try:
            rapport = importer_gc7(chemin, programme=programme, auteur=request.user)
        except (FormatInvalide, ImportRefuse) as e:
            messages.error(request, str(e))
            return redirect("budget_import")
        Path(chemin).unlink(missing_ok=True)
        request.session.pop("gc7_fichier", None)
        nom = request.session.pop("gc7_nom", "")
        if nom and not rapport["erreurs"]:
            Import.objects.filter(type="gc7").order_by("-date").filter(pk__in=Import.objects.filter(type="gc7")
                                                                       .order_by("-date").values("pk")[:1]).update(nom_fichier=nom[:255])
        if rapport["erreurs"]:
            messages.error(request, "Import annulé : le fichier contient des erreurs.")
        else:
            messages.success(request, f"Import GC7 terminé : {rapport['lignes']} lignes, "
                                      f"{rapport['montants_modifies']} montant(s) modifié(s).")
            return redirect("budget")
    elif request.method == "POST":
        form = ImportForm(request.POST, request.FILES)
        if form.is_valid():
            f = form.cleaned_data["fichier"]
            ext = Path(f.name).suffix.lower()
            if ext not in (".xls", ".xlsx"):
                form.add_error("fichier", "Format attendu : .xls ou .xlsx.")
            else:
                dossier.mkdir(parents=True, exist_ok=True)
                chemin = dossier / f"gc7-{uuid.uuid4().hex}{ext}"
                with open(chemin, "wb") as out:
                    for morceau in f.chunks():
                        out.write(morceau)
                try:
                    rapport = importer_gc7(chemin, programme=programme, auteur=request.user, simuler=True)
                    rapport["nom_depose"] = f.name
                    request.session["gc7_fichier"] = str(chemin)
                    request.session["gc7_nom"] = f.name
                except (FormatInvalide, ImportRefuse) as e:
                    chemin.unlink(missing_ok=True)
                    form.add_error("fichier", str(e))
    return render(request, "budget/import.html", {
        "form": form, "rapport": rapport, "programme": programme,
        "historique": Import.objects.filter(type="gc7").select_related("auteur").order_by("-date")[:10],
    })
