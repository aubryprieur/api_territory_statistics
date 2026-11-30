# API Population — statistiques territoriales

[![CI](https://github.com/aubryprieur/api_territory_statistics/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/aubryprieur/api_territory_statistics/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/aubryprieur/api_territory_statistics)](https://github.com/aubryprieur/api_territory_statistics/releases)

API FastAPI privée (authentification JWT) qui sert des statistiques territoriales françaises (INSEE, CAF, INJEP,
DREES, ANCT…) par commune, arrondissement, EPCI, département, région et France, ainsi que des données
infra-communales (IRIS, carreaux Filosofi 1 km). Base PostgreSQL, déploiement sur Heroku.

- Documentation interactive : `/docs` (Swagger) et `/openapi.json`.
- Version déployée : `GET /version` (public). Historique : [CHANGELOG.md](CHANGELOG.md).

## Démarrage local

Prérequis : Python 3.12 (voir `.python-version`) et un PostgreSQL 16 local.

```bash
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
```

> ⚠️ **Toujours passer `DATABASE_URL` explicitement.** L'application, Alembic et les scripts appellent
> `load_dotenv()` : sans variable explicite, ils utilisent celle du `.env`, qui peut viser la production.
> Une variable déjà définie dans le shell n'est pas écrasée par le `.env`.

```bash
# Base locale jetable (exemple)
createdb api_local
export DATABASE_URL=postgresql://localhost:5432/api_local
export SECRET_KEY=dev-secret-key-at-least-32-bytes-long

alembic upgrade head                 # crée le schéma complet
uvicorn app.main:app --reload        # http://127.0.0.1:8000/docs
```

Les tables sont vides : les données s'importent avec les scripts `scripts/import_<theme>.py` depuis `data/`
(non versionné). Lancer d'abord avec `--dry-run` quand le script le propose. Les scripts ont besoin de
dépendances en plus de l'API (pyarrow, openpyxl, xlrd, pyproj, scipy, shapely, ijson), non installées sur Heroku :

```bash
pip install -r requirements-scripts.txt
```

### Variables d'environnement

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | Base PostgreSQL (obligatoire) | — |
| `SECRET_KEY` | Signature des jetons JWT, 32 octets minimum (obligatoire pour `/token`) | — |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Durée de vie des jetons | `30` |
| `CORS_ORIGINS` | Origines autorisées, séparées par des virgules | `https://votre-domaine.com` |
| `DEBUG` | `true` : CORS ouvert à tous | `False` |
| `RATE_LIMIT_DEFAULT` / `RATE_LIMIT_HIGH_LOAD` | Limites de débit des endpoints de `main.py` | `60/minute` / `20/minute` |
| `LOG_LEVEL` | Niveau de log | `INFO` |

### Utilisateurs

L'API n'a pas d'inscription : les comptes sont dans la table `users`. Pour définir un mot de passe
(saisi au clavier, jamais en argument) :

```bash
python scripts/set_user_password.py --username <nom>
```

Puis : `POST /token` (formulaire `username`, `password`) → `Authorization: Bearer <jeton>` sur les autres endpoints.

## Tests et contrôles

Les tests refusent de démarrer si `DATABASE_URL` est absente ou ne vise pas la machine locale (`localhost`, `127.0.0.1`, `::1` ; garde-fou dans
`tests/conftest.py`). Ils tournent sur une base migrée **vide**.

```bash
export DATABASE_URL=postgresql://localhost:5432/api_local
alembic upgrade head
pytest                                    # tous les tests
pytest tests/test_smoke.py::test_docs_page # un seul test
ruff check app alembic scripts tests      # analyse statique
alembic check                             # modèles == schéma migré
pip-audit -r requirements.txt             # vulnérabilités des dépendances
```

La CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) tourne sur chaque PR vers `main` ou `develop` et
sur chaque push sur ces deux branches : installation et `pip check`, `pip-audit`, ruff, compilation, import de
l'app, tête Alembic unique, migrations sur une base PostgreSQL vierge, `alembic check`, puis `pytest`.
Sur une PR vers `main`, le job `source-branch` vérifie en plus qu'elle vient de `develop` ou de `hotfix/*`.

## Contribuer

- `main` = production, toujours fonctionnelle : modifiable uniquement par PR depuis `develop` (release) ou
  `hotfix/*`, avec les checks `checks` et `source-branch` verts, en merge commit.
- `develop` = intégration (branche par défaut) : modifiable uniquement par PR avec `checks` vert.
- Une branche par sujet, créée depuis `develop` à jour et fusionnée dans `develop` par PR :
  `feat/` (fonctionnalité), `fix/` (correction), `doc/` (documentation), `perf/`, `ci/`, `chore/`.
  ```bash
  git switch develop && git pull --ff-only && git switch -c feat/mon-sujet
  ```
- Correctif urgent en production : `hotfix/…` depuis `main`, PR vers `main`, puis PR `main` → `develop`.
- Nouvelle table ou colonne : modifier `app/models.py` **et** écrire une nouvelle migration dans `alembic/versions/`
  (ne jamais modifier une migration déjà déployée) ; `alembic check` échoue sinon.
- Dépendances épinglées dans `requirements.txt`, une mise à jour par PR (Dependabot en propose chaque semaine).
- Conventions détaillées du code : [CLAUDE.md](CLAUDE.md). Constats et chantiers ouverts : [AUDIT.md](AUDIT.md).

## Déploiement

Heroku déploie automatiquement `main` une fois la CI verte. En phase release, `alembic upgrade head` applique
les migrations ([`Procfile`](Procfile)) : si une migration échoue, la nouvelle version n'est pas mise en ligne.

## Publier une version

Versions [SemVer](https://semver.org/lang/fr/), source unique dans le fichier [`VERSION`](VERSION).

1. Branche `chore/release-X.Y.Z` depuis `develop` : mettre à jour `VERSION` et [CHANGELOG.md](CHANGELOG.md),
   PR vers `develop`, merge.
2. PR `develop` → `main` intitulée « Release X.Y.Z », CI verte, merge commit (Heroku déploie).
3. Sur `main` à jour :
   ```bash
   git tag vX.Y.Z && git push origin vX.Y.Z
   ```
4. Le workflow [Release](.github/workflows/release.yml) relance la CI, vérifie que le tag correspond à `VERSION`
   et crée la GitHub Release avec ses notes.
