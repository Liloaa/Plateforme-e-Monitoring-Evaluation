# e-M&E — plateforme de suivi-évaluation de l'UCP

Squelette du projet Django issu de la conception UML 2TUP (document « e-M&E — Conception UML 2TUP »).
Cette première version contient les modèles de données, les règles de calcul d'Excel, l'import
des types d'étapes et de Plan-Suivi-SRPS-CS7, et les tests de recette.

## Ce qui est fait

| Élément | Où | Remplace dans Excel |
| --- | --- | --- |
| 10 applications Django | `comptes`, `referentiels`, `activites`, `budget`, `rma`, `recommandations`, `imports`, `tableaux_de_bord`, `alertes`, `journal` | — |
| Modèles (diagramme de classes de conception) | `*/models.py` | Toutes les feuilles |
| Règles RG1, RG2, RG3, RG6, périmètre, saisie UC09 | `activites/services.py` | Colonne X, formules N, O, P, T |
| Indicateurs Dashboard, Statut, Forecast | `tableaux_de_bord/services.py` | Feuilles Dashboard, Statut, Forecast Cloture |
| Urgence des recommandations (RG14) | `recommandations/models.py` | Colonnes J et K du Tableau de suivi |
| Import Listes_Taches et Plan-Suivi | `imports/` + commandes | Reprise initiale (UC05) |
| Historique des modifications | django-simple-history | — (nouveau) |
| Changement de mot de passe obligatoire à la 1re connexion | `comptes/middleware.py` | — (nouveau) |
| Session fermée après 1 heure d'inactivité (RG17) | `config/settings.py` | — |

## Installation (poste de développement)

```bash
python -m venv venv
source venv/bin/activate        # Windows : venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
```

Sans réglage, la base est un fichier SQLite et les emails s'affichent dans la console.
Pour utiliser PostgreSQL, définissez les variables `EME_DB_NAME`, `EME_DB_USER`,
`EME_DB_PASSWORD`, `EME_DB_HOST` avant `migrate`.

## Reprise des données

```bash
# 1. Types d'activité et étapes (feuille Listes_Taches)
python manage.py importer_listes_taches chemin/Plan-Suivi-SRPS-CS7.xlsx

# 2. Activités et tâches. --simuler contrôle le fichier sans rien enregistrer.
python manage.py importer_plan_suivi chemin/Plan-Suivi-SRPS-CS7.xlsx --simuler
python manage.py importer_plan_suivi chemin/Plan-Suivi-SRPS-CS7.xlsx
```

L'import est « tout ou rien » : s'il reste une erreur dans le fichier, rien n'est enregistré
et la commande affiche la feuille, la ligne et le problème.

Ensuite : `python manage.py runserver`, puis http://127.0.0.1:8000/admin/ pour voir les activités,
leurs tâches et l'historique.

## Tests

Copiez `Plan-Suivi-SRPS-CS7.xlsx` dans le dossier `donnees_test/`, puis :

```bash
python manage.py test
```

Le test de recette vérifie que e-M&E retrouve exactement les chiffres d'Excel :
67 activités, 735 tâches, 67 statuts identiques, budget 4 038 685,47, réalisation
2 658 087,19, absorption 65,82 %, 44 activités clôturées, performance 43,22 %,
réalisation prévisionnelle 3 879 562,04 et reliquat 159 123,43.

## Prochaines étapes

1. Écrans pour l'AgMo et le Responsable UCP : liste de mes activités, fiche, saisie (UC08 à UC10), validation (UC12).
2. Import GC7 (`budget`) et import des recommandations.
3. Tableaux de bord (Chart.js) et export Excel.
4. Double authentification (django-two-factor-auth), blocage après échecs (django-axes).
5. Import RMA, carte (Leaflet), alertes du lundi (Celery).

Remarque : les rôles sont pour l'instant trois cases à cocher sur l'utilisateur
(`est_admin_eme`, `est_agmo`, `est_responsable_ucp`), ce qui permet de cumuler les rôles
simplement. On pourra passer aux groupes Django plus tard sans changer les règles.
