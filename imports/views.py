"""Suivi des tâches de fond et import RMA à l'écran (administrateur)."""
import uuid
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from activites.services import est_admin

from . import taches
from .models import TacheFond


def _admin(request):
    if not est_admin(request.user):
        raise PermissionDenied("Réservé à l'administrateur.")


class FichierRMAForm(forms.Form):
    fichier = forms.FileField(label="Fichier RMA (.xlsx, feuilles « RMA Comm » et/ou « RMA CSB »)",
                              widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".xlsx"}))


@login_required
def importer_rma(request):
    _admin(request)
    form = FichierRMAForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        f = form.cleaned_data["fichier"]
        if Path(f.name).suffix.lower() != ".xlsx":
            form.add_error("fichier", "Format attendu : .xlsx (export DHIS2 enregistré en Excel).")
        else:
            dossier = Path(settings.MEDIA_ROOT) / "imports"
            dossier.mkdir(parents=True, exist_ok=True)
            chemin = dossier / f"rma-{uuid.uuid4().hex}.xlsx"
            with open(chemin, "wb") as out:
                for morceau in f.chunks():
                    out.write(morceau)
            t = taches.creer(TacheFond.CONTROLE_RMA, request.user, chemin=str(chemin), nom=f.name)
            return redirect("tache", pk=t.pk)
    return render(request, "imports/importer_rma.html", {
        "form": form, "actif": taches.executeur_actif(),
        "recentes": TacheFond.objects.filter(type__in=[TacheFond.CONTROLE_RMA, TacheFond.IMPORT_RMA])[:8],
    })


@login_required
def tache(request, pk):
    _admin(request)
    t = get_object_or_404(TacheFond, pk=pk)
    suite = TacheFond.objects.filter(type=TacheFond.IMPORTS.get(t.type), parametres__controle=t.pk).first()
    destinations = {
        "budget_import": "Importer un fichier GC7",
        "taches": "Tâches de fond",
        "alertes": "Alertes du lundi",
        "rma_importer": "Importer les RMA",
    }
    origine = request.GET.get("origine")
    if origine not in destinations:
        origine = "taches" if t.type == TacheFond.ALERTES else "rma_importer"
        if t.type in (TacheFond.CONTROLE_GC7, TacheFond.IMPORT_GC7):
            origine = "budget_import"
    return render(request, "imports/tache.html", {
        "controle": t.type in TacheFond.IMPORTS,
        "t": t, "r": t.rapport, "actif": taches.executeur_actif(), "suite": suite,
        "url_retour": reverse(origine), "libelle_retour": destinations[origine],
        "peut_confirmer": (t.type in TacheFond.IMPORTS and t.etat == TacheFond.TERMINEE
                           and not t.rapport.get("erreurs") and suite is None
                           and Path(t.parametres.get("chemin", "")).is_file()),
    })


@login_required
@require_POST
@transaction.atomic
def confirmer(request, pk):
    _admin(request)
    t = get_object_or_404(TacheFond.objects.select_for_update(), pk=pk, type__in=list(TacheFond.IMPORTS),
                          etat=TacheFond.TERMINEE)
    if (t.rapport.get("erreurs") or not Path(t.parametres.get("chemin", "")).is_file()
            or TacheFond.objects.filter(parametres__controle=t.pk).exists()):
        messages.error(request, "Ce contrôle ne peut pas être confirmé.")
        return redirect(reverse("tache", kwargs={"pk": t.pk}, query=request.GET))
    suite = taches.creer(TacheFond.IMPORTS[t.type], request.user, controle=t.pk, **t.parametres)
    return redirect(reverse("tache", kwargs={"pk": suite.pk}, query=request.GET))


@login_required
def liste(request):
    _admin(request)
    return render(request, "imports/taches.html", {"taches": TacheFond.objects.select_related("cree_par")[:50],
                                                   "actif": taches.executeur_actif()})
