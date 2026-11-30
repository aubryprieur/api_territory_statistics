# Audit — api_territory_statistics

Audit en lecture seule du 30/11/2026, branche `ci/etape-6c` (commit `499d551`). Chaque constat a été vérifié dans le
code actuel ; aucune valeur de secret ni de configuration n'est reproduite ici. Constats triés du plus sûr au moins sûr.

Déjà corrigé depuis le premier audit (non repris) : absence de CI et de tests (CI GitHub Actions + pytest en place),
dépendances vulnérables (pip-audit bloquant, Dependabot), dérive modèles/migrations (`alembic check` bloquant).

## Constats

### 1. Identifiants d'une base locale lisibles dans l'historique public — confiance très haute, gravité faible
- Où : `test_concurrent.py` (supprimé en `211b9b3`) et URL par défaut de `app/database.py` /
  `scripts/import_population.py` (commit `0c6d51d`, retirée depuis).
- Le dépôt GitHub est public : ces identifiants restent lisibles dans l'historique. Ils visent tous une base
  Postgres sur `localhost`, donc inaccessible depuis internet ; le risque tient à une éventuelle réutilisation du
  mot de passe ailleurs. Aucun `.env` ni `SECRET_KEY` n'a été commité.
- Réécrire l'historique n'est pas justifié pour une base locale (forks et copies garderaient l'ancien historique).

### 2. `/token` sans limite de débit (force brute possible) — confiance très haute
- Où : `app/main.py:203` — `# @limiter.limit(AUTH_RATE)`
- `AUTH_RATE` est défini mais le décorateur est commenté ; tous les autres endpoints sont limités.
- Vérifier : 10 POST `/token` avec un mauvais mot de passe → jamais de 429.

### 3. L'app démarre sans `SECRET_KEY` — confiance haute
- Où : `app/security.py:23-24` — `if not SECRET_KEY:` suivi d'un simple `print(...)`.
- Contrairement à `DATABASE_URL` (`app/database.py`, qui lève `ValueError`), l'absence de clé n'arrête rien :
  l'erreur n'apparaît qu'à la création ou à la validation d'un jeton.
- Vérifier : lancer l'app sans `SECRET_KEY`, puis POST `/token` avec un compte valide → erreur 500.

### 4. Le venv local ne correspond pas à la prod — confiance très haute
- Où : `venv/` (non versionné) contre `.python-version` (3.12) et `requirements.txt`.
- Le venv tourne en Python 3.8 avec fastapi 0.115, starlette 0.41, pandas 2.0, et sans pytest. pandas 3 épinglé
  exige Python ≥ 3.11 : `pip install -r requirements-dev.txt` échoue dans ce venv, et tout essai local diffère de la prod.
- Vérifier : `venv/bin/python --version` ; `venv/bin/pip list | grep -iE '^(fastapi|pandas|pytest) '`.

### 5. Mot de passe passé en argument de ligne de commande — confiance haute
- Où : `scripts/create_user.py:46` — `parser.add_argument("--password", required=True, ...)`
- Le mot de passe finit dans l'historique du shell et est visible dans `ps`. `scripts/set_user_password.py:33`
  utilise déjà `getpass` : incohérence.

### 6. Couverture de tests très faible — confiance haute
- Où : `tests/` — 13 tests (9 smoke, 4 unitaires) pour 205 endpoints de `main.py` plus ceux des routers.
- Les tests vérifient le démarrage et l'authentification, pas le contenu des réponses : aucune donnée de test,
  aucun test des calculs de `TerritoryStatsService` (évolution, repli ARM) ni des services historiques.

### 7. Sessions SQLAlchemy partagées par toutes les requêtes — confiance moyenne
- Où : `app/services/population_service.py:9` — `self.db = SessionLocal()` (même motif dans 10 services).
- Ces services sont instanciés une fois au chargement de `main.py` : une seule session pour toutes les requêtes,
  sans rollback. Une erreur SQL peut laisser la session en échec jusqu'au redémarrage. Les services
  `TerritoryStatsService` ouvrent et ferment, eux, une session par appel.
- Vérifier : `grep -ln "self.db = SessionLocal()" app/services/*.py` → 10 ; provoquer une erreur SQL sur un
  endpoint population puis rappeler un endpoint sain (non reproduit).

### 8. Fichiers trop longs et doublons de nommage — confiance haute (faits), moyenne (gravité)
- Où : `app/main.py` (2 841 lignes, 205 `@protected_router`, une quarantaine de services instanciés),
  `app/models.py` (1 780 lignes).
- Les routers `app/routers/` existent mais la plupart des endpoints restent dans `main.py` : conflits et revues
  difficiles. Doublons proches : `revenue_service.py` / `revenues_service.py`, `childcare_service.py` /
  `childcare_offer_service.py`.

### 9. Limites de débit incohérentes entre `main.py` et les routers — confiance moyenne
- Où : `app/routers/epci.py:47` — `DEFAULT_RATE = "60/minute"` codé en dur ; 8 routers créent leur propre `Limiter`.
- Les routers ignorent les variables d'environnement `RATE_LIMIT_*` lues par `main.py`, et chaque `Limiter` a son
  propre stockage mémoire (par worker) : un client peut cumuler les quotas.

### 10. Petits écarts de robustesse — confiance moyenne
- `app/security.py:54` utilise `datetime.utcnow()` (déprécié depuis Python 3.12).
- `app/main.py:135` : origine CORS par défaut fictive si `CORS_ORIGINS` manque ; en prod sans la variable, le
  front est bloqué sans message clair.
- `README.md` est vide : installation, variables d'environnement attendues, ordre des imports et création
  d'utilisateur ne sont documentés nulle part.

## 5 tâches pour 2 jours (la plus utile d'abord)
1. Changer le mot de passe exposé partout où il serait réutilisé, puis sur le Postgres local ; activer
   « Secret scanning » et « Push protection » dans GitHub. (~30 min)
2. Réactiver `@limiter.limit(AUTH_RATE)` sur `/token`, faire échouer le démarrage si `SECRET_KEY` manque,
   passer `create_user.py` à `getpass`. (~1 h)
3. Recréer le venv en Python 3.12 depuis `requirements-dev.txt` et vérifier que `pytest` passe en local. (~1 h)
4. Remplacer `self.db = SessionLocal()` dans les 10 services par une session par appel (motif de
   `TerritoryStatsService`), avec un test qui rappelle un endpoint après une erreur SQL. (~½ jour)
5. Ajouter des tests de contenu : calculs de `TerritoryStatsService` (`num`, `pct`, évolution, repli ARM) et
   2-3 endpoints avec données insérées ; écrire un README minimal. (~½ jour)
