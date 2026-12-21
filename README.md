# e-M&E — plateforme de suivi-évaluation de l'UCP

[Guide pratique des trois profils, de Docker et de la restauration](Guide-eME.md)

Application Django issue de la conception UML 2TUP (document « e-M&E — Conception UML 2TUP »).
Elle remplace pour l'usage quotidien les fichiers Excel de l'UCP : Plan-Suivi-SRPS-CS7, Suivi budgétaire GC7,
Tableau de suivi des recommandations et UCP_SRPS (RMA).

## Ce qui remplace quoi

| Fichier Excel | Écran e-M&E | Adresse |
| --- | --- | --- |
| Plan-Suivi : Suivi_Activités (saisie) | Mes activités, fiche activité, À valider | `/activites/`, `/a-valider/` |
| Plan-Suivi : ajout/suppression de lignes | Administration › Gestion des activités | `/gestion/activites/` |
| Plan-Suivi : Dashboard, Statut, Forecast Cloture | Tableau de bord | `/tableau-de-bord/` |
| Plan-Suivi : Listes_Taches, Calcul ; listes D à K | Administration › Paramétrage | `/parametrage/` |
| Suivi budgétaire GC7 (CUMUL) | Budget GC7 | `/budget/` |
| Tableau de suivi des recommandations | Recommandations | `/recommandations/` |
| UCP_SRPS : RMA Comm, RMA CSB | RMA (carte des 24 régions) | `/rma/` |
| — (nouveau) | Comptes, double authentification, journal de sécurité, alertes du lundi | Administration |

## Installation (poste de développement)

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver                 # terminal 1 : le site
python manage.py executer_taches           # terminal 2 : imports RMA et alertes du lundi
```

- Base SQLite par défaut ; PostgreSQL avec `EME_DB_NAME` (ou `POSTGRES_DB`), `EME_DB_USER`, `EME_DB_PASSWORD`, `EME_DB_HOST`.
- **E-mails** : sans serveur d'envoi, ils **ne partent pas** et s'affichent seulement dans le terminal du `runserver` ;
  l'écran des comptes le signale et donne l'identifiant et le mot de passe temporaire à transmettre. Pour un vrai envoi
  (par ex. une adresse Gmail avec un mot de passe d'application), copier `.env.exemple` en `.env` et le remplir.
- **Identifiant** de connexion : `prénom.nom` en minuscules sans accents (ex. `hery.rabe`), proposé automatiquement.
- Double authentification obligatoire. Pour travailler sur son PC sans téléphone :
  `EME_DOUBLE_AUTH=0 python manage.py runserver` (jamais en production).
- Bootstrap, Chart.js et les contours de la carte sont inclus (`static/`) : aucun accès Internet nécessaire.

## Déploiement avec Docker

Docker Compose lance `db` (PostgreSQL 16), `web` (application), `taches` (imports RMA et alertes du lundi) et `sauvegarde` (copie quotidienne de la base et des pièces justificatives).

```bash
cp .env.docker.exemple .env.docker        # puis remplacer les valeurs « changer-… »
docker compose up -d --build              # construit l'image, crée la base, applique les migrations
docker compose exec web python manage.py createsuperuser
# ouvrir http://localhost:8000
```

Reprise des données : déposer les fichiers Excel dans `donnees_test/` (monté en lecture seule dans le conteneur), puis
lancer les mêmes commandes que ci-dessous précédées de `docker compose exec web`, par exemple
`docker compose exec web python manage.py importer_plan_suivi donnees_test/Plan-Suivi-SRPS-CS7.xlsx`.

- `.env.docker` : un seul fichier pour la base et l'application (mots de passe, clé secrète, e-mails). Jamais versionné.
- `EME_HTTPS=0` pour une démonstration en http ; `1` derrière un vrai HTTPS (cookies sécurisés, redirection).
- Données conservées dans deux volumes : `donnees_postgres` (base) et `fichiers_deposes` (imports en cours).
- Journaux : `docker compose logs -f web` (les e-mails y apparaissent tant qu'aucun serveur d'envoi n'est configuré).
- Sauvegarde : `bash docker/sauvegarder.sh` (voir « Docker sur un PC » ci-dessous).
- Mise à jour du code : `docker compose up -d --build` (migrations appliquées au démarrage).

Vérifié hors Docker Hub (bloqué dans l'environnement de développement) : démarrage du conteneur reproduit avec
gunicorn, PostgreSQL 16, fichiers statiques de production ; 168 tests et reprise complète des données sur PostgreSQL.

### Docker sur un PC (sans serveur)

e-M&E tourne entièrement dans Docker Desktop, sur le PC qui l'héberge. Points à régler une fois :

1. **Démarrage automatique.** Docker Desktop › Settings › General : cocher « Start Docker Desktop when you sign in ».
   Les conteneurs (`restart: unless-stopped`) repartent tout seuls avec Docker. Quand le PC est éteint ou en veille,
   e-M&E est inaccessible.
2. **Alertes du lundi.** Elles partent le lundi à 8 h si le PC est allumé ; sinon, dès que Docker redémarre dans la
   semaine (rattrapage), et toujours une seule fois par semaine.
3. **E-mails.** Dans `.env.docker`, décommenter les lignes `EME_EMAIL_*`. Avec Gmail : activer la validation en deux
   étapes du compte Google, créer un « mot de passe d'application » (Compte Google › Sécurité) et le mettre dans
   `EME_EMAIL_PASSWORD` (pas le mot de passe habituel). Puis `docker compose up -d` et, dans Administration ›
   Alertes du lundi, cliquer « E-mail de test à mon adresse » : l'écran affiche l'erreur exacte si un réglage est faux. Gmail limite à environ 500 e-mails par jour.
4. **Accès depuis d'autres ordinateurs du bureau** (même réseau) : relever l'adresse IP du PC (`ipconfig`, ligne
   « Adresse IPv4 », par ex. 192.168.1.20), l'ajouter dans `.env.docker` :
   `EME_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.20`,
   `EME_CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://192.168.1.20:8000`, `EME_URL_BASE=http://192.168.1.20:8000`
   (adresse mise dans les liens des e-mails), puis `docker compose up -d`. Autoriser le port 8000 dans le pare-feu
   Windows si demandé. Les autres utilisent alors http://192.168.1.20:8000. Donner au PC une adresse IP fixe (box ou
   service informatique) pour que l'adresse ne change pas.
5. **Sauvegardes (automatiques).** Le service `sauvegarde` fait chaque jour, dès que le PC est allumé, une copie
   de la base et des pièces justificatives dans `sauvegardes/auto/` (`eme_<date>.sql.gz`, `pieces_<date>.tar.gz`) ;
   les 14 derniers jours sont gardés (`EME_SAUVEGARDE_JOURS` dans `.env.docker` pour changer). Suivi :
   `docker compose logs sauvegarde`. Chaque semaine, copier le dossier `sauvegardes` sur un disque externe : si le
   disque du PC lâche, c'est la seule copie. Sauvegarde manuelle à tout moment : `bash docker/sauvegarder.sh`.
   Restauration sur une base vide :
   `gunzip -c sauvegardes/auto/eme_<date>.sql.gz | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'`
   puis `docker compose cp` du contenu de `pieces_<date>.tar.gz` (décompressé) vers `web:/app/media`.
6. **Un seul e-M&E sur le port 8000.** Pendant que Docker tourne, lancer le serveur de développement sur un autre
   port : `python manage.py runserver 8001` (http://localhost:8001, base `db.sqlite3`). Sinon le navigateur peut
   tomber sur lui au lieu de Docker, avec d'autres comptes : « Identifiant ou mot de passe incorrect ».
7. **Ne jamais lancer** `docker compose down -v` : l'option `-v` supprime les volumes, donc toutes les données.

## Écrans React (`frontend/`)

Les tableaux de bord sont écrits en React ; le reste de l'application (saisie, validation, gestion des comptes) reste en pages Django.
Django garde la connexion, la double authentification, le menu et les droits ; React affiche seulement le contenu de la page.

- **API** : `/api/` (Django REST Framework). Elle utilise la même session que le site : un utilisateur non connecté ou sans double authentification reçoit une erreur 403.
  - `/api/moi/` : l'utilisateur connecté et ses rôles ;
  - `/api/tableau-de-bord/?module=&groupe=&agmo=&responsable=` : mêmes calculs que l'écran Django, donc mêmes chiffres qu'Excel ;
  - `/api/budget/?programme=` : tableau de bord Budget GC7 (périodes, groupes de coût, top 10, écarts).
- **Pages** : `/tableau-de-bord/` est la version React. `/tableau-de-bord/classique/` garde la version Django, sans JavaScript.
  `/budget/tableau-de-bord/` (menu « Budget GC7 ») est le tableau de bord GC7 en React. La liste des lignes, avec corrections et explications, reste sur `/budget/`.
- **Fichier construit** : `static/frontend/app.js` est déjà inclus dans le projet. Sans Node.js, il suffit de lancer Django.

Pour modifier les écrans React (Node.js 20 ou plus) :

```bash
cd frontend
npm install          # une seule fois
npm run watch        # reconstruit app.js à chaque modification (laisser tourner à côté de runserver)
npm run build        # construction finale avant de livrer
```

Avec Docker, l'image reconstruit elle-même les écrans React : une étape Node est prévue dans le `Dockerfile`.

## Reprise des données (dans cet ordre)

```bash
python manage.py importer_listes_taches   donnees_test/Plan-Suivi-SRPS-CS7.xlsx
python manage.py importer_plan_suivi      donnees_test/Plan-Suivi-SRPS-CS7.xlsx      # --simuler pour contrôler
python manage.py importer_gc7             donnees_test/Suivi-budgetaire-GC7.xls      # aussi à l'écran
python manage.py importer_recommandations donnees_test/Tableau-suivi-recommandations-CS8.xlsx
python manage.py importer_decoupage       donnees_test/mdg_admin_boundaries.xlsx     # une seule fois
python manage.py importer_rma             donnees_test/UCP_SRPS.xlsx                 # ensuite : à l'écran, chaque mois
python manage.py creer_comptes_essai      # développement : agmo_dplmt, cp_gaslab, lead_gp / Essai-eME-2026
```

Tous les imports sont « tout ou rien » : une erreur bloquante et rien n'est enregistré ; le rapport donne la ligne et
le problème. Les fichiers de données de l'UCP ne sont pas dans le dépôt (dossier `donnees_test/`).

## Règles principales

**Activités** — statut = statut de l'étape dont la date de réalisation est la plus récente ; délai « En retard » si une
tâche a dépassé sa date prévue ; justification des écarts obligatoire sous le seuil (paramètre) ou si absorption > 100 %.
Saisies de l'AgMo soumises au Responsable UCP (valider ou renvoyer avec commentaire). Réalisation cumulée : Responsable
UCP ou admin ; forecast : AgMo, avec validation. On archive une activité au lieu de la supprimer.

**Budget GC7** — on garde les deux réalisations (suivi Plan-Suivi et comptabilité GC7 par période) ; écart > 1 USD
à expliquer. Rattachement des lignes par code (N225/N226 de GC7 → H225/H226). Correction manuelle possible ; le prochain
import la remplace et le signale.

**Recommandations** — urgence calculée chaque jour ; seul le Lead (colonne G) déclare « Réalisé » ; les autres
commentent et peuvent proposer la clôture ; l'admin choisit les entités et responsables qui suivent.

**RMA** — complétude = reçus / attendus ; promptitude = à temps / attendus. La région vient du district (code P),
jamais de la colonne REGION (Maroantsetra et Mananara-Avaratra → Ambatosoa). Lignes avec du texte au lieu d'un nombre,
ou incohérentes, ignorées et listées. Les mois du fichier remplacent ceux déjà en base. Carte : contours geoBoundaries
(CC BY 4.0) reliés aux codes OCHA ; Antanimora Atsimo, district récent absent des contours, est un cercle à son chef-lieu.

**Comptes et sécurité** — demande de compte validée par l'admin ; mot de passe temporaire (72 h) envoyé par e-mail et
changé à la première connexion ; double authentification (Google ou Microsoft Authenticator) avec 8 codes de secours ;
verrouillage 15 min après 5 échecs ; session fermée après 1 h d'inactivité ; mots de passe de 10 caractères avec lettres
et chiffres ; 2 AgMo actifs au plus par entité ; le dernier administrateur ne peut pas être retiré ; journal de sécurité.

**Alertes du lundi** (cahier des charges, ch. 7) — à 8 h :
- **un e-mail par échéance** : chaque tâche non réalisée dont la date prévue tombe dans les 30 jours ou est dépassée,
  et chaque recommandation non réalisée en retard ou dont la date indicative tombe dans les 30 jours. Objet
  « [e-M&E Alerte] Tâche T5 échéance dans 10j - N001 » (ou « en retard de 12j »), corps : activité, tâche, date
  prévue, jours restants, lien direct. Destinataires d'une tâche : AgMo de l'activité, Responsable PR et Responsable SR
  (comptes actifs de l'entité SR) ; d'une recommandation : Lead, responsables liés, AgMo des entités liées.
  L'alerte s'arrête quand la date de réalisation est saisie ou la recommandation déclarée « Réalisé » ;
- **un récapitulatif par personne** pour le reste (saisies renvoyées ou à valider, clôtures proposées, sous-actions
  en retard, vue d'ensemble pour l'admin), seulement s'il y a quelque chose.
Chaque e-mail part au plus une fois par semaine à chaque personne. Aperçu (avec les échéances sans destinataire) et
envoi manuel : Administration › Alertes du lundi. Migration : `python manage.py migrate`.

**Graphiques de répartition** — 5 éléments ou moins : graphique circulaire ; plus de 5 : histogramme
(`static/js/graphiques.js`).

## Tableau de bord public (`/public/`)

Rôle « Public » : sans compte, en lecture seule, **chiffres agrégés seulement** (budget, réalisation, activités par
statut et par module, carte et courbe RMA par région, recommandations par statut et par axe). Jamais le détail d'une
activité, un nom de personne, un commentaire, le texte d'une recommandation ni une ligne budgétaire.
**Désactivé par défaut** : l'admin le publie dans Paramétrage › Paramètres ; avant cela, il en voit un aperçu
(Administration › Tableau de bord public). Une fois publié, un lien apparaît sur la page de connexion.

## Exports

Sur Mes activités, Tableau de bord, Budget GC7, Recommandations et RMA : bouton **⬇ Excel** (exporte exactement ce
qui est affiché : mêmes filtres, même périmètre ; en-tête avec les filtres, la date et l'auteur ; totaux) et bouton
**Imprimer / PDF** (mise en page A4 paysage sans menus ni boutons ; choisir « Enregistrer au format PDF » comme
imprimante). Classeurs produits :
- activités : Suivi_Activités (colonnes du fichier) + Tâches ;
- tableau de bord : Synthèse + technico-financier/forecast et statut par module, groupe de coût, AGMO, responsable ;
- budget : CUMUL (périodes, cumul, écart, explications, montants corrigés à la main) ;
- recommandations : Tableau de suivi + Historique du suivi ;
- RMA : par région, par district, par mois, structures en difficulté.

## Tâches de fond

`python manage.py executer_taches` exécute les imports RMA demandés à l'écran et planifie les alertes du lundi.
Pas de Celery ni de Redis : la file est dans la base, ce qui marche sous Windows comme sous Linux. Sur le serveur, la
lancer comme service permanent (ou `--une-fois` toutes les 5 minutes avec cron / le Planificateur de tâches).
Suivi : Administration › Tâches de fond.

## Tests

Pour vérifier les formats des tableaux de bord et les seuils de couleur RG7, exécuter `npm test` dans `frontend/` avec Node.js 22. Pour lancer la suite Django depuis la racine du projet, activer l’environnement virtuel puis exécuter la commande suivante.

```bash
python manage.py test
```

La suite couvre les règles, écrans, droits, connexions et imports. Avec les fichiers dans `donnees_test/`, les tests de recette
vérifient que e-M&E retrouve les chiffres d'Excel (67 activités, budget 4 038 685,47, absorption 65,82 %, performance
43,22 %, GC7 1 639 782,33, 36 recommandations…).

## Administrateur bloqué (mot de passe oublié, téléphone perdu)

Sur la machine qui héberge e-M&E (avec Docker : préfixer par `docker compose exec web`) :

```bash
python manage.py secours_compte                          # liste les comptes administrateurs
python manage.py secours_compte prenom.nom               # mot de passe temporaire (72 h), compte débloqué
python manage.py secours_compte prenom.nom --double-auth # en plus : nouveau QR code à la connexion
```

L'action est notée dans le journal de sécurité. Garder au moins deux administrateurs actifs (RG29).

## Code couleur officiel (cahier des charges, ch. 8)

Rouge #FF0000 (< 30 %), jaune #FFC000 (30–60 %), bleu #0070C0 (60–95 %), vert #00B050 (> 95 %) : badges, cartes,
jauges et cellules « taux » des exports Excel. Classes CSS `text-bg-taux-*` / `text-taux-*` dans `templates/base.html`,
filtre `couleur_taux` (Django) et `couleurTaux` (React). Jauges demi-cercle : absorption, clôture et réalisation
physique pondérée (tableau de bord), absorption GC7 (tableau de bord budget).

## Fonctionnalités v2

- **Localisation des activités** : dans Gestion des activités, cadre « Localisation » (pays, régions, districts ou
  communes du référentiel OCHA). Filtres « Région », « District » (dépend de la région) et « Couleur » dans le tableau
  de bord, la liste et les exports. Carte du tableau de bord React : chaque région, puis chaque district de la région
  choisie, a la couleur officielle de son taux moyen pondéré (ch. 3 et 5 du cahier des charges).
  Migration : `python manage.py migrate`.
- **Gantt des étapes** : sur la fiche d'une activité, date prévue (losange) et date réalisée (rond vert à temps,
  rouge en retard) de chaque étape, retard en jours, étapes en retard non réalisées en pointillé jusqu'à aujourd'hui.
  Dessin SVG fait par le serveur (`activites/gantt.py`), sans JavaScript.
- **Sous-actions des recommandations** : le Lead découpe une recommandation en actions (porteur, échéance) ;
  le porteur met à jour l'avancement ; tout est noté dans l'historique du suivi. Colonne « Sous-actions » dans la
  liste, feuille « Sous-actions » dans l'export, retards dans l'alerte du lundi. Migration : `python manage.py migrate`.
- **Pièces justificatives des recommandations** : dépôt sur la fiche (10 Mo max, formats bureautiques, images, CSV,
  ZIP), téléchargement contrôlé par le périmètre (jamais d'accès direct à `media/`), feuille « Pièces jointes » dans
  l'export. Fichiers dans `media/pieces/` (volume Docker `fichiers_deposes`) : à inclure dans les sauvegardes.
- **Carte RMA jusqu'à la commune** : Région › District (clic) › Commune (clic). Vue district : contour du district et
  un point par commune (coordonnées OCHA, couleur = complétude, taille = rapports attendus). Vue commune : un point GPS
  par fokontany (feuilles `mdg_admin4` et `mdg_adminpoints`, 17 465 fokontany, importés par `importer_decoupage`) et la
  liste des fokontany et formations sanitaires. Rapprochement par le nom dans la commune (exact, Nord/Sud traduits, ou
  ressemblance ≥ 90 % sans ambiguïté) : 73 % des fokontany RMA sont placés. Les contours des communes ne sont pas fournis.
  Après mise à jour : relancer `python manage.py importer_decoupage donnees_test/mdg_admin_boundaries.xlsx` (6 s).

- **Filtres à choix multiples** (cahier des charges, ch. 6) : dans le tableau de bord, Mes activités et la liste des
  recommandations, chaque filtre accepte plusieurs valeurs (cases à cocher). Plusieurs valeurs d'un même filtre =
  « OU », filtres différents = « ET ». Nouveaux filtres « Élément de coût » (dépend du groupe de coût) et « Période »
  (A1, A2, A3 : activités ayant une dépense GC7 sur la période, avec le montant dépensé sur ces périodes). Les
  paramètres d'URL acceptent `?module=5,6` ou `?module=5&module=6` ; l'API et les exports Excel suivent les mêmes règles.

- **Tableau de bord des tâches** (`/tableau-de-bord/taches/`, menu « Tâches », cahier des charges ch. 10) : nombre
  d'activités par statut et en retard ; tâches réalisées, à temps, en retard, échéance ≤ 30 jours ; barres empilées
  par type d'activité (tâches par état, activités par statut) ; liste des tâches en retard et des échéances proches ;
  « Gantt T1–T12 » sous forme de grille (une ligne par activité, une colonne par étape du type, couleur = état, date
  dans la case). Filtres de statut et de type d’activité sur les deux tableaux de bord ; export Excel avec le détail des tâches.
  Données : `/api/taches/`, calculs dans `tableaux_de_bord/taches.py`.

- **Frise chronologique des recommandations** (cahier des charges, ch. 10) : sur la page Recommandations, une ligne
  par axe, un rond numéroté par recommandation à sa date indicative (ou de clôture si réalisée), couleur = urgence ;
  clic = fiche. Dessin SVG côté serveur (`recommandations/frise.py`). Chiffres, graphiques et frise suivent désormais
  les filtres.
- **Mise à jour sans rechargement** (ch. 10, « AJAX ») : sur Recommandations et RMA, changer un filtre, cliquer une
  carte, une région, un district ou un lien du fil d'Ariane met à jour la page sur place ; l'adresse suit (lien
  partageable) et le bouton Précédent fonctionne. `static/js/navigation_ajax.js` redemande la même page à Django et
  remplace les blocs `data-ajax-zone` : aucun calcul en double côté serveur, et tout marche encore sans JavaScript.
  Les tableaux de bord React (activités, tâches, budget) l'étaient déjà.

- **Contours des communes et des fokontany** sur la carte RMA (découpage OCHA/BNGRC cod-ab-mdg, CC BY-IGO) : en
  vue district, chaque commune est colorée selon sa complétude ; en vue commune, chaque fokontany, avec les
  communes voisines en gris (cliquables). Fichiers légers dans `static/geo/communes/<district>.geojson` et
  `static/geo/fokontany/<commune>.geojson`, produits par `python manage.py preparer_contours <dossier shapefile>`
  (outils : `pip install pyshp shapely`, seulement pour cette commande). À relancer seulement si l'OCHA publie un
  nouveau découpage. Les codes utilisés sont les anciens P-codes (MG11103210), ceux de la base.

- **Décisions du 16/12/2026** (registre des décisions, questions Q1 à Q15) :
  - **RG8, valeurs validées seulement** : la saisie d'un AgMo est une proposition (`Saisie` « Soumise ») ; la valeur
    officielle (tableaux de bord, taux, statut, alertes, exports) ne change qu'à la validation par le Responsable UCP
    ou l'administrateur. La fiche montre à l'AgMo ses propositions en attente ; remettre la valeur officielle retire
    la proposition. Code : `activites/services.py` (`_creer_saisie`, `propositions`, `valider`).
  - **Contribution au module** (Q4) : `Activite.contribution_module()`, sur la fiche et dans l'export.
  - **Objectif d'absorption** (Q7) : paramètre du programme, 80 % par défaut, repère sur les deux jauges d'absorption.
  - **Taux de clôture** (Q5) : formule d'Excel gardée, terminées et abandonnées affichées séparément.
  - **Sauvegarde quotidienne automatique** (Q15) : service `sauvegarde` (voir « Docker sur un PC »).
  - **Accès** : réseau du bureau seulement ; page publique activée par l'administrateur (Paramétrage) sur autorisation.

## Recette et mise en service

Le [dossier de recette et le guide de lecture des écrans](Mise-a-jour-dossier-soutenance.md#recette-des-fonctionnalités) décrivent les chiffres vérifiés, les filtres, la couverture des communes et les adaptations à faire valider par l’UCP. La mise en service dépend notamment de la validation des fichiers à reprendre et du test de réception SMTP.
