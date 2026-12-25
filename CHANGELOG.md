# Changelog

Toutes les évolutions notables de l'API sont consignées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions : [SemVer](https://semver.org/lang/fr/).

- **MAJEUR** : changement cassant pour les clients (endpoint supprimé ou renommé, format de réponse modifié).
- **MINEUR** : ajout compatible (nouvel endpoint, nouveau thème ou indicateur).
- **CORRECTIF** : correction de bug sans changement de contrat.

## Publier une version

1. Branche `chore/release-X.Y.Z` depuis `develop` : mettre à jour `VERSION` et ajouter la section `X.Y.Z` ci-dessous.
2. PR vers `develop`, CI verte, merge.
3. PR `develop` → `main` (« Release X.Y.Z »), CI verte, merge commit (Heroku déploie).
4. Sur `main` à jour : `git tag vX.Y.Z` puis `git push origin vX.Y.Z`.
5. Le workflow « Release » relance la CI, vérifie que le tag correspond à `VERSION` et crée la GitHub Release.

## [Non publié]

### Ajouté
- Accueil du jeune enfant (Cnaf) : millésime 2024 (`/childcare-offer/*`), après import des données. L'évolution par
  défaut compare désormais 2019 et 2024 (au lieu de 2018 et 2023). Pierrefitte-sur-Seine (93059) n'est plus publiée
  en 2024 : ses places sont comptées dans Saint-Denis (93066).
- `import_childcare_by_territory.py` : option `--annees`, contrôles bloquants avant et après écriture.

### Corrigé
- `import_childcare_by_territory.py` : lignes sans code région (2018-2022), code EPCI mal saisi (2018) et codes
  techniques « 01XXX » (2020, 2021) écartés ; `DATABASE_URL` doit être passée explicitement.

## [1.0.2] - 2026-12-01

Correctif : aucun changement de contrat de l'API (tests, CI et documentation uniquement).

### Ajouté
- Filet de tests : mesure de couverture (pytest-cov), tests de caractérisation (TerritoryStatsService, population,
  authentification, routers, instantané des 256 routes), couverture dans la CI avec seuil minimal (53,9 %).

## [1.0.1] - 2026-11-30

Correctif : aucun changement de contrat de l'API.

### Modifié
- Dépendances : SQLAlchemy 2.0.49 → 2.1.9, passlib 1.7.4 → 1.9.5 (hash bcrypt existants toujours valides),
  pandas 3.0.2 → 3.1.1, uvicorn 0.46.0 → 0.54.0, python-dotenv 1.2.2 → 1.2.4.
- Flux git : `develop` intègre, `main` = production ; PR vers `main` uniquement depuis `develop` ou `hotfix/*`
  (job CI `source-branch`) ; Dependabot cible `develop`.

### Corrigé
- Alembic force le driver psycopg2 : avec SQLAlchemy 2.1, `postgresql://` sélectionnait psycopg v3 (non installé)
  et `alembic upgrade head` aurait échoué en phase release Heroku.
- Dépendances des scripts d'import déclarées dans `requirements-scripts.txt` (pyarrow, openpyxl, xlrd, pyproj,
  scipy, shapely, ijson), hors Heroku.

## [1.0.0] - 2026-11-30

Première version officielle. Elle formalise l'API déjà en production.

### Ajouté
- Statistiques territoriales (INSEE, CAF, INJEP, DREES, ANCT…) par commune, arrondissement, EPCI, département,
  région et France ; données infra-communales (IRIS, carreaux Filosofi 1 km).
- Authentification JWT (`/token`).
- Endpoint public `GET /version` (version et commit déployés) ; version affichée dans `/docs`.
- CI GitHub Actions : dépendances, `pip-audit`, ruff, import de l'app, migrations sur base vierge, `alembic check`, tests.
- Release automatique sur tag `vX.Y.Z`.
- Migrations Alembic appliquées en phase release Heroku.
