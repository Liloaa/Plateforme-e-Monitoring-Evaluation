"""UC03 — Gérer les activités (administrateur) : créer, modifier, archiver, restaurer,
supprimer une activité créée par erreur. Remplace l'ajout ou la suppression de lignes
dans la feuille Suivi_Activités."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from referentiels.models import Programme

from . import services
from .forms import ActiviteForm
from .models import Activite


def _admin(request):
    if not services.est_admin(request.user):
        raise PermissionDenied("Écran réservé à l'administrateur e-M&E.")


@login_required
def gestion(request):
    _admin(request)
    vue = request.GET.get("vue", "actives")
    q = request.GET.get("q", "").strip()
    qs = Activite.objects.select_related("entite_agmo", "responsable_pr", "type", "programme") \
        .order_by("programme__code", "code_tom2pro")
    qs = qs.filter(archivee=(vue == "archivees"))
    if q:
        qs = qs.filter(Q(code_tom2pro__icontains=q) | Q(intitule__icontains=q))
    return render(request, "activites/gestion.html", {
        "activites": [(a, services.peut_supprimer(a)) for a in qs],
        "vue": vue, "q": q,
        "nb_actives": Activite.objects.filter(archivee=False).count(),
        "nb_archivees": Activite.objects.filter(archivee=True).count(),
    })


def _erreurs_vers_form(form, e):
    for champ, msgs in e.message_dict.items():
        for m in msgs:
            form.add_error(champ if champ in form.fields else None, m)


@login_required
def nouvelle_activite(request):
    _admin(request)
    initial = {}
    programmes = Programme.objects.all()
    if programmes.count() == 1:
        initial["programme"] = programmes.first()
    form = ActiviteForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            a = services.creer_activite(request.user, form.save(commit=False))
            form.instance = a
            form.save_m2m()  # localisation
            messages.success(request, f"Activité {a.code_tom2pro} créée avec {a.taches.count()} tâches à planifier.")
            return redirect("fiche_activite", code=a.code_tom2pro)
        except ValidationError as e:
            _erreurs_vers_form(form, e)
    return render(request, "activites/activite_form.html", {"form": form, "creation": True})


@login_required
def modifier_activite(request, code):
    _admin(request)
    activite = get_object_or_404(Activite, code_tom2pro=code)
    ancien_type_id = activite.type_id
    form = ActiviteForm(request.POST or None, instance=activite)
    if request.method == "POST" and form.is_valid():
        try:
            a = services.modifier_activite(request.user, form.save(commit=False), ancien_type_id)
            form.instance = a
            form.save_m2m()  # localisation
            messages.success(request, f"Activité {a.code_tom2pro} modifiée.")
            if a.archivee:
                return redirect("gestion_activites")
            return redirect("fiche_activite", code=a.code_tom2pro)
        except ValidationError as e:
            _erreurs_vers_form(form, e)
    return render(request, "activites/activite_form.html", {
        "form": form, "creation": False, "a": activite,
        "type_bloque": services.taches_renseignees(activite),
        "peut_supprimer": services.peut_supprimer(activite),
    })


@login_required
@require_POST
def archiver_activite(request, code):
    _admin(request)
    activite = get_object_or_404(Activite, code_tom2pro=code)
    restaurer = request.POST.get("restaurer") == "1"
    services.archiver(request.user, activite, archivee=not restaurer)
    if restaurer:
        messages.success(request, f"Activité {code} restaurée : elle revient dans les listes et les tableaux de bord.")
    else:
        messages.success(request, f"Activité {code} archivée : elle n'apparaît plus dans les listes ni dans les "
                                  "tableaux de bord. Son historique est conservé.")
    return redirect("gestion_activites")


@login_required
@require_POST
def supprimer_activite(request, code):
    _admin(request)
    activite = get_object_or_404(Activite, code_tom2pro=code)
    try:
        services.supprimer(request.user, activite)
        messages.success(request, f"Activité {code} supprimée.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("gestion_activites")
