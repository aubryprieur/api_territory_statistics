# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Projet
API FastAPI (privée, JWT) qui sert des statistiques territoriales françaises (INSEE, CAF, INJEP, DREES, ANCT…)
par commune, arrondissement, EPCI, département, région et France, plus des données infra-communales (IRIS,
carreaux Filosofi 1 km). Déployée sur Heroku, PostgreSQL. Code, commentaires, docstrings et messages de commit en français.
Constats et tâches ouvertes : voir `AUDIT.md`.

## Stack
- Python 3.12 (`.python-version`), FastAPI / Starlette, Uvicorn, Pydantic 2 ; SQLAlchemy 2 (ORM) + psycopg2 ; Alembic
- pandas / numpy (scripts d'import uniquement) ; PyJWT + passlib/bcrypt ; slowapi (mémoire, par worker)
- pytest + `fastapi.testclient` ; CI GitHub Actions ; Dependabot ; déploiement Heroku (`Procfile`)

## Carte
- `app/main.py` (~2 800 lignes) : app, middlewares (CORS, GZip), `/token`, instanciation des services et la plupart
  des endpoints sur `protected_router` (protégé par `get_current_user`).
- `app/routers/` : `epci.py` (via `app/api.py`), `iris*.py`, `iris_map.py`, `grid_map.py`.
- `app/services/` : un service par thème ; les thèmes `*_by_territory` héritent de `territory_stats_service.TerritoryStatsService`
  (`MODEL`, `DATA_KEY`, `LABEL`, `EVOLUTION_METRICS`, `EXTRA`, `year_data(row)` ; helpers `num`, `pct`, `total`).
- `app/models.py` : tous les modèles SQLAlchemy. `app/schemas.py` : modèles Pydantic de réponse.
- `app/security.py` : JWT, hash, `get_current_user`. `app/database.py` : engine, `SessionLocal`, `get_db`.
- `alembic/versions/` : migrations écrites à la main. `scripts/import_*.py` : imports depuis `data/` (non versionné).
- `tests/` : `conftest.py` (garde-fous base), `test_smoke.py` (API sur base vide), `test_units.py` (sans données),
  tests de caractérisation (`test_territory_stats_*`, `test_population_legacy`, `test_security_characterization`,
  `test_routers_empty_base`) et instantané des routes (`test_routes_snapshot.py` + `snapshots/routes.txt`).
- `.claude/agents/relecteur.md` : sous-agent qui relit un diff sans rien modifier (constats `fichier:ligne`, `BLOQUANT`
  ou `RAS`). Son hook `.claude/hooks/relecteur-git-lecture-seule.py` limite Bash aux lectures git et refuse `.env` ;
  testé par `tests/test_hook_relecteur.py`.
- `.claude/hooks/tests-lies.py` : hook PostToolUse (`Edit|Write`, déclaré dans `.claude/settings.json`) qui lance
  les tests liés au fichier modifié sur la base locale `territory_test` et renvoie à l'agent les 30 dernières lignes
  en cas d'échec (code 2) ; testé par `tests/test_hook_tests_lies.py`.

## Architecture
- Chaîne : endpoint (`main.py` ou `routers/`) → service instancié une fois au niveau module → modèle SQLAlchemy.
  Les services ouvrent eux-mêmes leur session ; `Depends(get_db)` ne sert qu'à `/token`.
- Thèmes `*_by_territory` : 5 endpoints identiques (`/<theme>/commune|epci|department|region/{code}`, `/<theme>/france`)
  qui renvoient directement `service.by_commune(...)` etc.
- Un nouveau router doit être inclus dans `main.py` (`app.include_router`) et porter lui-même
  `dependencies=[Depends(get_current_user)]`. Plusieurs routers IRIS partagent le préfixe `/iris` (collisions possibles).

## Commandes
```bash
python3.12 -m venv venv && source venv/bin/activate && pip install -r requirements-dev.txt
DATABASE_URL=<base-locale> uvicorn app.main:app --reload   # dev local, docs sur /docs
DATABASE_URL=<base-locale> alembic upgrade head     # migrer une base LOCALE
alembic heads                                       # doit renvoyer UNE seule tête
DATABASE_URL=<base-locale> alembic check            # modèles == schéma migré
DATABASE_URL=<base-locale> pytest                   # tous les tests
DATABASE_URL=<base-locale> pytest tests/test_smoke.py::test_docs_page   # un seul test
DATABASE_URL=<base-locale> pytest --cov             # tests + couverture, échoue sous le seuil fail_under
pip-audit -r requirements.txt                       # audit des dépendances
pip install -r requirements-scripts.txt             # dépendances des scripts d'import (hors Heroku)
python scripts/import_<theme>.py --dry-run          # puis sans --dry-run
python scripts/set_user_password.py                 # mot de passe saisi via getpass
```
- Pas de linter ni de formateur configuré.
- `conftest.py` s'arrête avant toute collecte si `DATABASE_URL` est absente ou non locale, même pour `test_units.py`.
- CI (`.github/workflows/ci.yml`) : `pip check`, `pip-audit`, `compileall`, import de l'app, tête Alembic unique,
  migrations sur Postgres vierge, `alembic check`, `pytest --cov` (seuil `fail_under` de `pyproject.toml`, rapport
  `coverage.xml` en artefact). Heroku lance `alembic upgrade head` en phase release.

## Conventions
- Tables `*_by_territory` : clé `(geo_level, geo_code, year)`, `geo_level` ∈ `COM, ARM, EPCI, DEP, REG, FRANCE`
  (`FM` = France métropolitaine) ; mesures `Float` nullable ; codes en `String` (zéros conservés, `zfill(5)` communes).
  `ARM` (arrondissements Paris/Lyon/Marseille) sert de repli à `by_commune`.
- Nouveau thème = migration + modèle + `scripts/import_<theme>.py` (avec `--dry-run`, docstring source/millésime/niveaux)
  + service + endpoints. Migration et service citent la source et le script d'import.
- Endpoints : `@limiter.limit(DEFAULT_RATE)` (ou `HIGH_LOAD_RATE`), paramètre `request: Request` obligatoire,
  `summary`/`description` en français.
- Erreurs : `TerritoryStatsService` renvoie `{"error": ...}` (HTTP 200) ; les anciens endpoints (population, enfants,
  familles…) lèvent `HTTPException(404)`. Garder le style du thème modifié.
- Sessions : nouveau service = une session par appel, fermée dans `finally` (motif de `TerritoryStatsService`).
  Ne pas recopier `self.db = SessionLocal()` des anciens services.
- Évolutions : dernier millésime contre un millésime ≥ 5 ans avant (`MIN_EVOLUTION_GAP`).
- Dépendances figées, une mise à jour par PR.
- Git : `main` = production, `develop` = intégration. Branches `feat/`, `fix/`, `doc/` (et `perf/`, `ci/`, `chore/`)
  créées depuis `develop`, PR vers `develop`, CI verte. Seules `develop` (release) et `hotfix/*` visent `main`.
  Claude ne commite ni ne pousse (deny dans `.claude/settings.json`) : l'utilisateur s'en charge.

## Zones à ne pas modifier sans demande explicite
- Garde-fous de `tests/conftest.py` (base explicite et locale obligatoire).
- Épinglages : `bcrypt` (passlib casse au-delà de 4.0) ; `starlette`, `python-multipart`, `PyJWT` (CVE). Ne pas réintroduire `python-jose`.
- Migrations déjà déployées : en écrire une nouvelle, jamais modifier l'existante. Une seule tête Alembic.
- Partitions `schooling_YYYY` (SQL brut, sans modèle, ignorées par `alembic/env.py`) : ne pas les « réparer » par autogenerate.
- Réécriture `postgres://` → `postgresql+psycopg2://` dans `app/database.py` (requise par Heroku).
- `app/main.py` : modifications ciblées, pas de réorganisation ni de découpage non demandé.

## Pièges
- **`.env` peut viser la production** : `load_dotenv()` est appelé dans l'app, Alembic et les scripts. Toujours passer
  `DATABASE_URL` explicitement pour tests, migrations et imports. Ne jamais lire, afficher ni committer `.env`.
- L'historique git contient d'anciens identifiants (`test_concurrent.py`, supprimé) : ne jamais les afficher ni les citer.
- Le `venv/` existant peut être en Python 3.8 avec d'anciennes versions : `requirements-dev.txt` ne s'y installe pas.
  Le recréer en 3.12 avant de lancer quoi que ce soit.
- L'app démarre sans `SECRET_KEY` (simple `print`) : l'erreur n'apparaît qu'à `/token` ou à la validation d'un jeton.
- `/token` n'a pas de limite de débit (`AUTH_RATE` commenté). Les routers créent leur propre `Limiter` avec des
  limites codées en dur qui ignorent les variables `RATE_LIMIT_*` de `main.py`.
- 10 services anciens partagent une session unique entre requêtes, sans rollback : une erreur SQL peut la laisser en échec.
- `scripts/create_user.py` prend le mot de passe en argument (visible dans l'historique shell) : préférer
  `set_user_password.py`.
- Noms proches à ne pas confondre : `revenue_service` / `revenues_service`, `childcare_service` / `childcare_offer_service`.
- `data/` et les `.csv` sont ignorés par git : les fichiers sources ne sont pas dans le dépôt.
- Couverture partielle (~54 %, surtout `TerritoryStatsService`, population, auth) : la plupart des services ne sont
  pas testés. Seuil `fail_under` (`pyproject.toml`) : le relever quand des tests s'ajoutent, jamais le baisser.
- Tests de caractérisation : ils figent le comportement actuel, défauts compris (`/token` sans limite, utilisateur
  inactif accepté…). Un échec après correction est attendu : mettre le test à jour. Lancer sur une base de test
  dédiée et vide (les agrégats France lisent toute la table, la ligne `FRANCE`/`FM` est supprimée en fin de test).
- Route ajoutée ou renommée → régénérer `tests/snapshots/routes.txt` (commande dans `test_routes_snapshot.py`).

## Direction
- Enrichir la couverture thématique (tables `*_by_territory`, indicateurs IRIS, cartes) pour des diagnostics de territoire.
- Industrialisation par étapes `ci/etape-N` ; prochaines tâches dans `AUDIT.md` (sécurité `/token` et `SECRET_KEY`,
  sessions par appel, tests de contenu, README).
