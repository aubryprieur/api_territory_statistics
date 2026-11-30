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
