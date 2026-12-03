#!/usr/bin/env bash
# Après le merge de la PR dans develop : met develop à jour et supprime la branche fix/ locale.
# Ne pousse rien. La branche distante est normalement supprimée par GitHub au merge ; --prune
# retire la référence locale correspondante.
# Usage : nettoyer_apres_merge.sh fix/<slug>
set -euo pipefail

branche="${1:-}"
case "$branche" in
  fix/?*) ;;
  *) echo "Usage : $0 fix/<slug>" >&2; exit 2 ;;
esac

cd "$(git rev-parse --show-toplevel)"
git fetch --prune origin

if ! git show-ref --verify --quiet "refs/heads/$branche"; then
  echo "Branche locale $branche absente : rien à supprimer."
else
  pointe="$(git rev-parse "refs/heads/$branche")"
  if ! git merge-base --is-ancestor "$pointe" origin/develop; then
    echo "Refus : $branche ($(git rev-parse --short "$pointe")) n'est pas dans origin/develop. PR mergée ?" >&2
    exit 1
  fi
fi

git checkout develop
git pull --ff-only
if git show-ref --verify --quiet "refs/heads/$branche"; then
  git branch -d "$branche"
fi
echo "develop à jour ($(git rev-parse --short HEAD)) :"
git --no-pager log --oneline -3   # sans pager : le script rendrait sinon la main sur « (END) »
