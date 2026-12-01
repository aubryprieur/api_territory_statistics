"""
Instantané des routes exposées (méthode + chemin, depuis /openapi.json) et de leur protection.

Filet pour un futur découpage de app/main.py ou des routers : une route ajoutée, supprimée ou renommée fait
échouer test_routes_match_snapshot. Si le changement est voulu, régénérer l'instantané :

    DATABASE_URL=<base-locale> python -c "from app.main import app; s = app.openapi(); \
open('tests/snapshots/routes.txt', 'w').write('\\n'.join(sorted(f'{m.upper()} {p}' \
for p, o in s['paths'].items() for m in o)) + '\\n')"
"""
import re
from pathlib import Path

SNAPSHOT = Path(__file__).parent / "snapshots" / "routes.txt"

# Routes GET accessibles sans jeton (hors /docs, /redoc et /openapi.json, absentes du schéma).
PUBLIC_GET = {"/version"}


def current_routes(client):
    spec = client.get("/openapi.json").json()
    return sorted(f"{m.upper()} {p}" for p, ops in spec["paths"].items() for m in ops)


def test_routes_match_snapshot(client):
    expected = SNAPSHOT.read_text(encoding="utf-8").split("\n")
    expected = [line for line in expected if line]
    current = current_routes(client)
    added = sorted(set(current) - set(expected))
    removed = sorted(set(expected) - set(current))
    assert not added and not removed, f"Routes ajoutées : {added}\nRoutes supprimées : {removed}"
    assert len(current) == 256


def test_only_token_is_post(client):
    assert [r for r in current_routes(client) if not r.startswith("GET ")] == ["POST /token"]


def test_every_get_route_requires_a_token_except_public_ones(client):
    # Paramètres de chemin remplacés par « 1 » : la dépendance d'authentification passe avant la validation.
    unprotected = set()
    for route in current_routes(client):
        method, path = route.split(" ", 1)
        if method != "GET":
            continue
        url = re.sub(r"\{[^}]+\}", "1", path)
        if client.get(url).status_code != 401:
            unprotected.add(path)
    assert unprotected == PUBLIC_GET


def test_docs_and_schema_are_public(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
