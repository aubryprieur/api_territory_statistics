#!/usr/bin/env bash
# Crée la branche fix/<slug> depuis develop à jour.
# Usage : nouvelle_branche.sh <slug>      (ex. session-birth-service)
set -euo pipefail

slug="${1:-}"
if [[ ! "$slug" =~ ^[a-z0-9][a-z0-9-]*$ ]]; then
  echo "Usage : $0 <slug>  (minuscules, chiffres et tirets, ex. session-birth-service)" >&2
  exit 2
fi
branche="fix/$slug"

cd "$(git rev-parse --show-toplevel)"

# Modifications suivies non commitées : on refuse de changer de branche.
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "Arbre de travail modifié : commiter ou mettre de côté avant de créer $branche." >&2
  git status --short --untracked-files=no >&2
  exit 1
fi

if git show-ref --verify --quiet "refs/heads/$branche"; then
  echo "La branche $branche existe déjà." >&2
  exit 1
fi

# git 2.15 : pas de « git switch ».
git checkout develop
git pull --ff-only
git checkout -b "$branche"
echo "Branche $branche créée depuis develop ($(git rev-parse --short HEAD))."
