"""Journal des modifications (administrateur) : toutes les tables suivies, filtrables."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render

from activites.services import est_admin
from comptes.models import Utilisateur

from . import historique


@login_required
def modifications(request):
    if not est_admin(request.user):
        raise PermissionDenied("Réservé à l'administrateur.")
    source = request.GET.get("source", "")
    auteur = request.GET.get("auteur", "")
    humains = request.GET.get("humains", "1") == "1"
    versions = []
    for cle, _, modele in historique.sources():
        if source and cle != source:
            continue
        qs = modele.history.select_related("history_user").order_by("-history_date")
        if auteur:
            qs = qs.filter(history_user_id=auteur)
        elif humains:
            qs = qs.filter(history_user__isnull=False)
        versions += list(qs[:200])
    versions.sort(key=lambda h: h.history_date, reverse=True)
    return render(request, "journal/modifications.html", {
        "lignes": historique.lignes(versions[:300])[:200],
        "sources": [(c, l) for c, l, _ in historique.sources()], "source": source,
        "auteurs": Utilisateur.objects.order_by("username"), "auteur": auteur, "humains": humains,
    })
