from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, reverse_lazy
from django.templatetags.static import static
from django.views.generic import RedirectView

from activites import views as activites_views
from comptes import gestion as comptes_gestion
from comptes import views as comptes_views
from comptes.views import ChangementMotDePasseView
from tableaux_de_bord import views as tdb_views
from activites import gestion
from referentiels import parametrage
from recommandations import views as reco_views
from budget import views as budget_views
from rma import views as rma_views
from imports import views as imports_views
from alertes import views as alertes_views
from exports import views as exports_views
from tableaux_de_bord.public import tableau_public
from journal import views as journal_views

urlpatterns = [
    # Les navigateurs demandent /favicon.ico d'eux-mêmes : on renvoie l'icône UCP (évite une erreur 404 dans la console).
    path("favicon.ico", RedirectView.as_view(url=static("images/favicon.ico"), permanent=True)),
    path("", activites_views.accueil, name="accueil"),
    path("activites/", activites_views.mes_activites, name="mes_activites"),
    path("tableau-de-bord/", tdb_views.tableau_de_bord_react, name="tableau_de_bord"),
    path("tableau-de-bord/classique/", tdb_views.tableau_de_bord, name="tableau_de_bord_classique"),
    path("tableau-de-bord/taches/", tdb_views.taches_react, name="tableau_taches"),
    path("a-valider/", activites_views.a_valider, name="a_valider"),
    path("gestion/activites/", gestion.gestion, name="gestion_activites"),
    path("gestion/activites/nouvelle/", gestion.nouvelle_activite, name="nouvelle_activite"),
    path("gestion/activites/<str:code>/modifier/", gestion.modifier_activite, name="modifier_activite"),
    path("gestion/activites/<str:code>/archiver/", gestion.archiver_activite, name="archiver_activite"),
    path("gestion/activites/<str:code>/supprimer/", gestion.supprimer_activite, name="supprimer_activite"),
    path("api/", include("api.urls")),
    path("public/", tableau_public, name="public"),
    path("rma/", rma_views.tableau, name="rma"),
    path("export/activites.xlsx", exports_views.activites, name="export_activites"),
    path("export/tableau-de-bord.xlsx", exports_views.tableau_de_bord, name="export_tableau_de_bord"),
    path("export/taches.xlsx", exports_views.taches, name="export_taches"),
    path("export/budget-gc7.xlsx", exports_views.budget, name="export_budget"),
    path("export/recommandations.xlsx", exports_views.recommandations, name="export_recommandations"),
    path("export/rma.xlsx", exports_views.rma, name="export_rma"),
    path("rma/importer/", imports_views.importer_rma, name="rma_importer"),
    path("gestion/taches/", imports_views.liste, name="taches"),
    path("gestion/alertes/", alertes_views.apercu, name="alertes"),
    path("gestion/alertes/envoyer/", alertes_views.envoyer, name="alertes_envoyer"),
    path("gestion/alertes/tester/", alertes_views.tester_email, name="alertes_tester"),
    path("gestion/taches/<int:pk>/", imports_views.tache, name="tache"),
    path("gestion/taches/<int:pk>/confirmer/", imports_views.confirmer, name="tache_confirmer"),
    path("budget/", budget_views.liste, name="budget"),
    path("budget/tableau-de-bord/", budget_views.tableau, name="budget_tableau"),
    path("budget/importer/", budget_views.importer, name="budget_import"),
    path("budget/ligne/<int:pk>/", budget_views.ligne, name="budget_ligne"),
    path("recommandations/", reco_views.liste, name="recommandations"),
    path("recommandations/nouvelle/", reco_views.editer, name="recommandation_nouvelle"),
    path("recommandations/<int:pk>/", reco_views.detail, name="recommandation"),
    path("recommandations/<int:pk>/modifier/", reco_views.editer, name="recommandation_modifier"),
    path("recommandations/<int:pk>/archiver/", reco_views.archiver, name="recommandation_archiver"),
    path("recommandations/<int:pk>/sous-actions/nouvelle/", reco_views.sous_action, name="sous_action_nouvelle"),
    path("recommandations/<int:pk>/sous-actions/<int:sa_pk>/", reco_views.sous_action, name="sous_action"),
    path("recommandations/<int:pk>/sous-actions/<int:sa_pk>/avancer/", reco_views.avancer_sous_action,
         name="sous_action_avancer"),
    path("recommandations/<int:pk>/pieces/", reco_views.deposer_piece, name="piece_deposer"),
    path("recommandations/<int:pk>/pieces/<int:piece_pk>/", reco_views.telecharger_piece, name="piece_telecharger"),
    path("recommandations/<int:pk>/pieces/<int:piece_pk>/supprimer/", reco_views.supprimer_piece, name="piece_supprimer"),
    path("parametrage/", parametrage.accueil, name="parametrage"),
    path("parametrage/types/", parametrage.types, name="parametrage_types"),
    path("parametrage/types/nouveau/", parametrage.editer_type, name="parametrage_type_nouveau"),
    path("parametrage/types/<int:pk>/", parametrage.editer_type, name="parametrage_type"),
    path("parametrage/parametres/", parametrage.parametres, name="parametrage_parametres"),
    path("parametrage/<slug:cle>/", parametrage.liste, name="parametrage_liste"),
    path("parametrage/<slug:cle>/nouveau/", parametrage.editer, name="parametrage_nouveau"),
    path("parametrage/<slug:cle>/<int:pk>/", parametrage.editer, name="parametrage_editer"),
    path("parametrage/<slug:cle>/<int:pk>/supprimer/", parametrage.supprimer, name="parametrage_supprimer"),
    path("activites/<str:code>/", activites_views.fiche_activite, name="fiche_activite"),
    # L'écran de connexion de l'interface technique passe par la connexion e-M&E (verrouillage + double authentification).
    path("admin/login/", RedirectView.as_view(url=reverse_lazy("login"), query_string=True)),
    path("admin/", admin.site.urls),
    path("compte/connexion/", comptes_views.ConnexionView.as_view(), name="login"),
    path("compte/deconnexion/", comptes_views.DeconnexionView.as_view(), name="logout"),
    path("compte/double-authentification/", comptes_views.double_auth, name="double_auth"),
    path("compte/double-authentification/activer/", comptes_views.activer_double_auth, name="double_auth_activer"),
    path("compte/codes-de-secours/", comptes_views.codes_secours, name="codes_secours"),
    path("compte/", comptes_views.mon_compte, name="mon_compte"),
    path("compte/demande/", comptes_views.demande, name="demande_compte"),
    path("compte/mot-de-passe-oublie/", comptes_views.mdp_oublie, name="mdp_oublie"),
    path("gestion/comptes/", comptes_gestion.liste, name="comptes"),
    path("gestion/comptes/nouveau/", comptes_gestion.nouveau, name="comptes_nouveau"),
    path("gestion/comptes/demande/<int:pk>/", comptes_gestion.demande, name="comptes_demande"),
    path("gestion/comptes/<int:pk>/", comptes_gestion.compte, name="comptes_compte"),
    path("gestion/comptes/<int:pk>/action/", comptes_gestion.action, name="comptes_action"),
    path("gestion/journal/", comptes_gestion.journal, name="journal_securite"),
    path("gestion/journal-modifications/", journal_views.modifications, name="journal_modifications"),
    path("compte/mot-de-passe/", ChangementMotDePasseView.as_view(), name="password_change"),
    path("compte/mot-de-passe/ok/", auth_views.PasswordChangeDoneView.as_view(), name="password_change_done"),
]
