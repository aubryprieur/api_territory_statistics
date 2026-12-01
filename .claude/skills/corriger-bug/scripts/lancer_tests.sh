#!/usr/bin/env bash
# Lance pytest sur la base de test LOCALE dédiée, jamais sur celle du .env.
# Usage : lancer_tests.sh [arguments pytest]
#   lancer_tests.sh tests/test_x.py -v     # le test de reproduction seul
#   lancer_tests.sh --cov                  # toute la suite + seuil de couverture
# Base : $TEST_DATABASE_URL, sinon postgresql://$USER@localhost:5432/territory_test
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

url="${TEST_DATABASE_URL:-postgresql://${USER}@localhost:5432/territory_test}"
hote="$(python3 -c 'import sys; from urllib.parse import urlparse; print(urlparse(sys.argv[1]).hostname or "")' "$url")"
case "$hote" in
  localhost|127.0.0.1|::1) ;;
  *) echo "Refus : base non locale ($hote)." >&2; exit 2 ;;
esac

if [[ ! -x venv/bin/pytest ]]; then
  echo "venv/bin/pytest introuvable : recréer le venv en Python 3.12 (voir CLAUDE.md)." >&2
  exit 2
fi

DATABASE_URL="$url" exec venv/bin/pytest -p no:cacheprovider "$@"
