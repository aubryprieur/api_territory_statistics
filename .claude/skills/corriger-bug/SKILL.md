---
name: corriger-bug
description: Corriger un bug de l'API en trois commits (test qui reproduit, correctif, merge de la PR), avec une pause pour que l'utilisateur commite après chaque temps. À utiliser quand l'utilisateur demande de « choisir un bug dans AUDIT.md », « corriger un bug », « créer une branche fix/ », « écrire d'abord un test qui reproduit le bug », « faire échouer un test puis corriger », « en deux temps », « sans modifier le test » ou « montre-moi qu'il échoue pour cette raison-là ».
---

# Corriger un bug en trois commits

Trois commits sur `develop` : (1) le test qui reproduit le bug, (2) le correctif, (3) le merge de la PR.
**Claude ne commite ni ne pousse** (deny dans `.claude/settings.json`) : à chaque pause, il donne les commandes
et l'utilisateur les lance. Les scripts sont dans `.claude/skills/corriger-bug/scripts/` (noté `S/` ci-dessous) ;
ils font les étapes qui doivent être exactes à chaque fois, ne pas les refaire à la main.

## 0. Choisir le bug (en mode plan si actif)
- Lire `AUDIT.md`. Préférer un constat qui se reproduit **par l'API publique** (endpoints, base de test) plutôt
  qu'en appelant l'intérieur d'un service : le test doit survivre au correctif sans être modifié.
- Vérifier la cause dans le code avant de proposer (ex. §7 : `self.db = SessionLocal()` jamais fermé ni annulé).
- Si l'utilisateur a nommé le bug, le prendre tel quel. Noter au passage les bugs voisins hors périmètre.

## 1. Branche
```bash
S/nouvelle_branche.sh <slug>        # fix/<slug> depuis develop à jour (refuse un arbre modifié)
```

## 2. Temps 1 — le test qui reproduit (commit 1)
- Un nouveau fichier `tests/test_<sujet>.py`, docstring en français : constat AUDIT, scénario, effet observé.
  Réutiliser les fixtures de `tests/conftest.py` (`client`, `auth_headers`, `user`). **Ne rien toucher dans `app/`.**
- Provoquer le bug depuis le test seulement (ex. coupure de connexion : `pg_terminate_backend` sur la base de test,
  puis `engine.dispose()` pour protéger auth et fixtures).
- Lancer et montrer l'échec :
  ```bash
  S/lancer_tests.sh tests/test_<sujet>.py -v
  ```
- **Prouver la raison** de l'échec, pas seulement le statut : si la sortie ne montre qu'un `500`, rejouer le
  scénario avec un `TestClient` qui lève les exceptions (fichier temporaire dans `tests/`, supprimé aussitôt) et
  afficher le type et le message de l'exception (ex. `PendingRollbackError`). Montrer cette ligne à l'utilisateur.
- Contrôler le périmètre, puis générer les commandes de commit :
  ```bash
  S/verifier_perimetre.sh test
  S/commandes_commit.sh "Test : <constat> (AUDIT §N)" "<scénario reproduit et effet ; échoue tant que le correctif n'est pas appliqué>" tests/test_<sujet>.py
  ```
- **Pause** : donner les deux commandes (blocs `bash` séparés) et attendre que l'utilisateur ait commité.

## 3. Temps 2 — le correctif (commit 2)
- Énoncer la cause en une ou deux phrases, puis appliquer **le correctif le plus simple**, conforme à CLAUDE.md
  (ex. une session par appel fermée dans `finally`). **Ne pas modifier le test.** Pas de refactor annexe.
- Vérifier qu'aucun autre code n'utilisait ce qui a été retiré (`grep`).
- Relancer **toute la suite** avec couverture et montrer la sortie (ligne du test, TOTAL, seuil, `N passed`) :
  ```bash
  S/lancer_tests.sh --cov
  ```
  Couverture sous `fail_under` : ajouter des tests, ne jamais baisser le seuil. Route ajoutée → régénérer
  `tests/snapshots/routes.txt` (ce qui touche `tests/` : le signaler).
- ```bash
  S/verifier_perimetre.sh correctif
  S/commandes_commit.sh "Correctif : <ce qui change> (AUDIT §N)" "<cause ; ce que fait le correctif ; fait passer tests/test_<sujet>.py>" app/...
  ```
- **Pause** : donner les commandes, attendre le commit.

## 4. PR et merge (commit 3)
- Commandes à donner : `git push -u origin fix/<slug>`, puis la PR **vers `develop`** (jamais `main`).
  Titre = celui du correctif ; description : constat, les deux SHA (test puis correctif), sortie locale
  (`N passed`, couverture), reste à faire ; terminer par la ligne d'attribution Claude Code en vigueur.
  Si l'utilisateur passe par la page GitHub : titre et description dans deux champs séparés, base `develop`.
- Après `gh pr create`, rattacher la PR à la session (outils `ccd_pr`) ; si `gh` est absent ou non connecté,
  le dire et proposer `brew install gh` puis `gh auth login` (interactif, côté utilisateur). Ne pas sonder la CI.
- Après le merge par l'utilisateur, vérifier qu'il est dans `origin/develop`, puis :
  ```bash
  S/nettoyer_apres_merge.sh fix/<slug>
  ```

## 5. Clore
- Résumer : bug, cause, correctif, SHA des trois commits.
- Proposer en cartes de session (pas en prose) les bugs voisins repérés hors périmètre, chacun avec le même
  déroulé en trois commits.

## Pièges
- Toujours passer par `S/lancer_tests.sh` : il force une base locale (`TEST_DATABASE_URL`, sinon
  `territory_test`), car `.env` peut viser la production.
- git 2.15 sur ce poste : `git checkout`, pas `git switch`.
- `TestClient` par défaut relève les exceptions serveur ; `raise_server_exceptions=False` les masque en `500` :
  d'où l'étape « prouver la raison ».
- `verifier_perimetre.sh` compare à `HEAD` : le lancer **avant** que l'utilisateur commite l'étape.
