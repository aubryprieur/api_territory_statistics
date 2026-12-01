#!/usr/bin/env bash
# Affiche (sans les exécuter) les commandes git add / git commit à donner à l'utilisateur.
# Claude ne commite pas (deny dans .claude/settings.json) : l'utilisateur les lance.
# Usage : commandes_commit.sh "<titre>" "<corps>" <fichier> [<fichier>...]
#   Titre : « Test : … (AUDIT §N) » au temps 1, « Correctif : … (AUDIT §N) » au temps 2.
# Attribution : $COAUTHOR, sinon la valeur par défaut ci-dessous (à aligner sur la consigne en cours).
set -euo pipefail

if [[ $# -lt 3 ]]; then
  echo "Usage : $0 \"<titre>\" \"<corps>\" <fichier> [<fichier>...]" >&2
  exit 2
fi
titre="$1"; corps="$2"; shift 2
coauthor="${COAUTHOR:-Claude Opus 5.5 <noreply@anthropic.com>}"

case "$titre" in
  "Test : "*|"Correctif : "*) ;;
  *) echo "Le titre doit commencer par « Test : » ou « Correctif : »." >&2; exit 2 ;;
esac

cd "$(git rev-parse --show-toplevel)"
for f in "$@"; do
  [[ -e "$f" ]] || { echo "Fichier introuvable : $f" >&2; exit 1; }
done

# Échappe pour une chaîne entre guillemets doubles dans le shell de l'utilisateur.
q() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/\$/\\$/g' -e 's/`/\\`/g'; }

echo "git add $*"
echo
echo "git commit -m \"$(q "$titre")\" -m \"$(q "$corps")\" -m \"Co-Authored-By: $(q "$coauthor")\""
