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
- Mise à jour 03/12/2026 : ~90 fonctions de test. La mécanique de `TerritoryStatsService` (helpers, évolution,
  repli ARM, zfill) et `PopulationService` sont caractérisés ; reste l'absence de tout test de **véracité**
  (voir section « Véracité des données » ci-dessous).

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

---

## Véracité des données importées et diffusées (audit du 03/12/2026, branche `develop`, `590821f`)

Question : comment savoir que les fichiers Excel / CSV / parquet sont importés fidèlement et que les indicateurs
servis par l'API sont justes ? Audit en lecture seule ; aucune valeur de référence n'est inventée ici.

### Constats
- **Les tests figent la mécanique, pas la vérité.** `test_territory_stats_unit.py` (num / pct / total, évolution),
  `test_territory_stats_api.py` (5 endpoints, repli ARM, zfill, codes fictifs), `test_population_legacy.py`,
  `test_controles_import.py` (contrôles d'import sur un DataFrame jouet). Aucun test ne compare une valeur servie
  à une valeur **publiée** (INSEE, CAF, DREES…).
- **Aucune formule d'indicateur n'est testée.** 18 services calculent des taux avec `pct(...)` dans `year_data`
  (ex. `family_service.py` 27 appels, `employment_activity_service.py` 25, `housing_service.py` 24) : un mauvais
  dénominateur (logements au lieu de résidences principales, par exemple) passerait inaperçu.
- **Les contrôles d'import existent mais ne sont pas branchés.** `scripts/controles_import.py` (non suivi par git)
  fournit `controler_temoins`, `controler_bornes`, `controler_additivite`, `controler_referentiel`,
  `controler_evolution`, `ecrire_et_verifier` ; aucun `scripts/import_*.py` ne l'importe encore.
- **Sources absentes du dépôt** (`data/` ignoré) : un parseur ne peut être testé que sur des mini-extraits figés.
- **Lecture des codes fragile — corrigé (PR #48).** `import_births.py` et `import_historical.py` lisaient le CSV
  sans `dtype=str` : sur un fichier sans commune corse, `01001` devenait `1001` (births) ou faisait échouer
  l'insertion (historical). Codes désormais lus en texte. Test : `tests/test_import_codes_zero_tete.py`.
- **Évolution depuis 0 — corrigé (PR #60).** `TerritoryStatsService.evolution`, `FamilyService` et
  `HouseholdService` renvoyaient `evolution_percentage = 0.0` quand la valeur de départ vaut 0 (une hausse
  s'affichait « stable ») ; ils renvoient désormais `None` (non calculable), `difference` restant fourni.
  Test : `tests/test_evolution_depuis_zero.py` (par `/housing`, `/families`, `/households`).
- **Période inversée — corrigé (PR #62).** `start_year > end_year` donnait une évolution calculée à rebours
  (une vacance qui double affichée −50 %). Les trois mêmes services renvoient désormais, dans `evolution`,
  `{"error": "Période inversée : …"}` (HTTP 200, style « Millésimes disponibles »). Test :
  `tests/test_periode_inversee.py`.
- **Formules de tous les thèmes testées (PR #47, #58, #59, #65).** Chaque service a un fichier
  `tests/test_formules_*.py` : valeurs attendues calculées à la main, dénominateurs distincts, contrôle mutant.
  Aucune formule fausse dans le cas courant ; seuil de couverture porté de 53,9 à 64,5.
- **Sommes partielles sous secret statistique — corrigé (PR #66).** `total()` ignore les valeurs absentes et
  additionnait les seules composantes publiées : en numérateur ou dénominateur d'un taux, l'API publiait un chiffre
  faux au lieu d'une valeur vide (rapport de dépendance 46,3 au lieu de vide, indice de jeunesse 555,6). Nouveau
  `strict_total()` (vide dès qu'une composante manque) sur 33 appels de 9 services ; `total()` reste réservé aux
  8 totaux de répartition (parts parmi les catégories publiées). Tests : `tests/test_secret_somme_partielle.py`
  (par `/population-structure`) et 27 garde-fous par thème dans `tests/test_formules_*.py`.
- **Fenêtre des créations d'entreprises — corrigé (PR #67).** Le résumé « 5 dernières années » prenait les
  5 dernières années **ayant une ligne** ; l'import SIDE n'en crée pas pour une année sans création. Pour une
  petite commune, la période remontait avant celle annoncée et la moyenne était fausse (6,7 au lieu de 2,0). La
  fenêtre suit désormais le dernier millésime publié, une année sans ligne comptant pour 0. Test :
  `tests/test_fenetre_creations_entreprises.py`. Reste ouvert : ces années n'apparaissent pas dans la série
  annuelle `business_creations_data` (le tableau de bord n'affiche rien au lieu de 0).
- **Choix de source figés par les tests, à valider.** Associations : une commune absente du RNA affiche
  0 association active (et non vide). Santé (ALD) : la valeur publiée `<10` est importée comme 5.

### Principe : 4 couches
| Couche | Ce qu'on vérifie | Base | CI |
|---|---|---|---|
| A. Parseurs | fichier source → DataFrame (codes, années, secret, mapping des colonnes) | aucune | oui |
| B. Formules | ligne en base → indicateurs (`year_data`) | aucune | oui |
| C. Données en base | invariants, additivité, cohérence inter-thèmes, complétude, témoins | copie locale de la prod | non |
| D. API | réponse HTTP == valeur publiée / == recalcul depuis la base | copie locale de la prod | non |

- A et B tournent sur `territory_test` (vide), comme aujourd'hui.
- C et D ont besoin des vraies données : restaurer un dump de prod dans une base **locale** dédiée (ex.
  `territory_ref`), jamais la prod. Le garde-fou de `tests/conftest.py` (base explicite et locale) reste valable.
  Marqueur pytest `donnees`, exclu par défaut, lancé par `DATABASE_URL=<territory_ref> pytest -m donnees`.
  Attention : ces tests ne doivent **rien écrire** (les tests API actuels suppriment la ligne `FRANCE`/`FM`).

### Échantillon de territoires témoins
Choisis pour couvrir les pièges, pas pour être représentatifs :

| Code | Territoire | Piège couvert |
|---|---|---|
| 75056 / 75101 | Paris / Paris 1er | commune à arrondissements, repli `ARM` |
| 69123, 13055 | Lyon, Marseille | idem |
| 01053 | Bourg-en-Bresse | zéro de tête |
| 2A004, 2B033 | Ajaccio, Bastia | codes Corse alphanumériques |
| 97411 | Saint-Denis (La Réunion) | DOM : présent en COM, exclu de `FM` |
| 26274 | Rochefourchat | très petite commune : secret statistique, NULL attendu |
| une commune nouvelle récente | (au choix) | géographie qui change entre millésimes |
| 44109 | Nantes | grande ville, valeurs faciles à retrouver |
| 76681 | Sotteville-lès-Rouen | commune urbaine de banlieue (métropole de Rouen), cas courant d'un diagnostic |
| une commune rurale moyenne | (au choix) | cas courant |
| 244400404, DEP 2A, REG 52, FM | Nantes Métropole, Corse-du-Sud, Pays de la Loire, France métro. | autres niveaux |

Valeurs attendues relevées **à la main** sur la publication officielle (insee.fr « Dossier complet » / « Comparateur
de territoire », caf.fr, data.drees…) et rangées dans `tests/fixtures/temoins.csv` :
`theme, niveau, code, annee, champ, attendu, tolerance, source_url`. Une dizaine d'indicateurs par thème suffit
(population, taux de vacance, part des propriétaires, taux de chômage, médiane du niveau de vie…). Tolérance 0 pour
un effectif publié, 0,1 point pour un taux arrondi par la source. Ce même fichier sert aux témoins des imports.

### Les 10 premiers tests (par priorité)
1. **Témoins publiés via l'API** (D) — `tests/test_donnees_temoins.py`, paramétré sur `temoins.csv` : GET de
   l'endpoint du thème, lecture du champ pour l'année, écart ≤ tolérance. Attrape tout : mauvais fichier,
   décalage de colonne, mauvais dénominateur, unité (% / ‰), millésime. C'est le test qui répond à « la donnée
   est-elle vraie ? ».
2. **Parseur SDMX / parquet sur mini-extrait** (A) — `tests/fixtures/<theme>_extrait.parquet|csv` (< 50 lignes,
   en-têtes réels) passé à la fonction de préparation du script (ex. `import_housing_by_territory.py`) :
   `OBS_STATUS == "K"` → NULL, `TIME_PERIOD` → année entière, chaque combinaison de dimensions → la bonne colonne,
   valeur attendue écrite à la main dans le test. Nécessite d'isoler la préparation dans une fonction pure
   quand elle ne l'est pas.
3. **Codes géographiques préservés** (A) — extrait CSV et Excel **sans** commune corse : `01001` reste `01001`,
   `2A004` reste `2A004`, EPCI sur 9 caractères, DEP `01`. Couvre `import_births.py`, `import_historical.py` et
   les 13 scripts qui lisent de l'Excel (`read_excel` convertit volontiers en nombre).
4. **Valeurs spéciales → NULL** (A) — cellules `s`, `nd`, `n.d.`, `-`, `secret`, vide : NULL en sortie, jamais 0
   ni texte (le contrôle « non numérique » de `controler_structure` le bloque déjà à l'import ; le test vérifie
   que chaque parseur convertit avant).
5. **Formules `year_data`** (B) — `tests/test_formules_<theme>.py` : une ligne synthétique du modèle avec des
   effectifs ronds (logements 1 000, résidences principales 800, vacants 100…) ; chaque taux comparé à la valeur
   calculée à la main avec le **bon dénominateur** (vacance / logements, propriétaires / résidences principales,
   suroccupation / `occ_total`…). Plus un test générique paramétré sur les 18 services : avec parts ≤ total, tous
   les champs `*_rate` / `*_percentage` sont dans [0, 100] ; avec total = 0 ou NULL → NULL, pas d'exception.
6. **Invariants internes en base** (C) — par table : taux ∈ [0, 100], effectifs ≥ 0, pas de NaN / inf,
   parts ≤ total (ex. résidences principales + secondaires + vacants ≈ logements à 1 %). Réutilise
   `controler_bornes` sur un `SELECT` du dernier millésime.
7. **Additivité COM → EPCI → DEP → REG → FM** (C) — effectifs additifs (populations, logements, ménages) :
   somme des enfants ≈ parent à 2 %. Réutilise `controler_additivite`, à étendre au lien COM → EPCI (absent
   aujourd'hui) ; les écarts dus au secret statistique sont listés, pas bloquants.
8. **Cohérence inter-thèmes** (C) — pour l'échantillon de communes et un même millésime : population identique
   (± 1 %) entre `population_structure`, `populations` (somme `nb`) et `historical` ; population des ménages
   (logement) ≤ population totale ; nombre de ménages (logement) ≈ ménages (`households`). Attrape un import fait
   avec le mauvais millésime ou la mauvaise géographie.
9. **Complétude du dernier millésime** (C) — par table `*_by_territory` : nombre de COM proche de `geo_codes`
   (~34 900), 101 DEP, 18 REG, ligne `FRANCE`/`FM` présente, dernier millésime = millésime attendu (constante
   par thème dans le test), pas de code absent de `geo_codes`. Réutilise `controler_referentiel`.
10. **API == base, recalcul indépendant** (D) — 50 communes tirées avec une graine fixe par thème : la réponse
    HTTP est égale à `year_data` appliqué à la ligne lue directement en SQL, et `evolution` est recalculée à la
    main (période par défaut ≥ 5 ans). Le cas départ à 0 → `None` est déjà couvert et corrigé
    (`tests/test_evolution_depuis_zero.py`, PR #60).

### Mise en œuvre proposée
1. Fixtures : `tests/fixtures/` avec les mini-extraits (versionnés, < 50 lignes, sans donnée personnelle) et
   `temoins.csv` (rempli par l'utilisateur, URL source par ligne).
2. Marqueur `donnees` déclaré dans `pyproject.toml`, exclu de la CI ; tests C/D en lecture seule.
3. Brancher `controles_import.controler(..., temoins=...)` dans chaque `import_*.py` avec les mêmes témoins :
   un import faux est refusé **avant** écriture, et le test 1 le confirme côté API.
4. Ordre conseillé : 5 et 3 (rapides, CI) → 1 sur 2-3 thèmes → 6, 7, 9 → 2, 4 → 8, 10. Estimation ~2 jours
   hors relevé des témoins (~½ jour pour 10 territoires × 3 thèmes).
