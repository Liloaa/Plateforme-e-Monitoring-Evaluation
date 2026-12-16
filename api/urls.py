from django.urls import path

from . import views

urlpatterns = [
    path("moi/", views.moi, name="api_moi"),
    path("tableau-de-bord/", views.tableau_de_bord, name="api_tableau_de_bord"),
    path("budget/", views.budget, name="api_budget"),
    path("taches/", views.taches, name="api_taches"),
]
