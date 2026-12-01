#!/usr/bin/env bash
# Vérifie que les modifications en cours (non commitées) respectent l'étape.
# Usage :
#   verifier_perimetre.sh test       # temps 1 : seuls des fichiers sous tests/, rien dans app/
#   verifier_perimetre.sh correctif  # temps 2 : aucun fichier sous tests/ (le test reste tel quel)
set -euo pipefail

etape="${1:-}"
cd "$(git rev-parse --show-toplevel)"

# Fichiers modifiés, ajoutés ou nouveaux (hors venv*/), relativement à HEAD.
fichiers="$( { git diff --name-only HEAD; git ls-files --others --exclude-standard; } \
  | grep -v '^venv' | sort -u || true)"

if [[ -z "$fichiers" ]]; then
  echo "Aucune modification par rapport à HEAD." >&2
  exit 1
fi

echo "Fichiers modifiés :"
echo "$fichiers" | sed 's/^/  /'

case "$etape" in
  test)
    hors_tests="$(echo "$fichiers" | grep -v '^tests/' || true)"
    if [[ -n "$hors_tests" ]]; then
      echo "ÉCHEC : le temps 1 ne doit toucher que tests/. Hors périmètre :" >&2
      echo "$hors_tests" | sed 's/^/  /' >&2
      exit 1
    fi
    ;;
  correctif)
    dans_tests="$(echo "$fichiers" | grep '^tests/' || true)"
    if [[ -n "$dans_tests" ]]; then
      echo "ÉCHEC : le temps 2 ne doit pas modifier les tests :" >&2
      echo "$dans_tests" | sed 's/^/  /' >&2
      exit 1
    fi
    ;;
  *)
    echo "Usage : $0 test|correctif" >&2
    exit 2
    ;;
esac
echo "OK : périmètre de l'étape « $etape » respecté."
