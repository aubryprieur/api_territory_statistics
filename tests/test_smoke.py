"""Tests de fumée : l'app démarre, l'authentification fonctionne, les endpoints répondent sur base vide."""


def test_openapi_schema_builds(client):
    # Construit le schéma de tous les routers et modèles Pydantic.
    r = client.get("/openapi.json")
    assert r.status_code == 200
    assert len(r.json()["paths"]) > 100


def test_docs_page(client):
    assert client.get("/docs").status_code == 200


def test_protected_endpoint_requires_token(client):
    assert client.get("/").status_code == 401


def test_invalid_token_rejected(client):
    r = client.get("/", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_login_with_wrong_credentials(client):
    r = client.post("/token", data={"username": "nobody", "password": "wrong"})
    assert r.status_code == 401


def test_login_and_access_root(client, auth_headers):
    r = client.get("/", headers=auth_headers)
    assert r.status_code == 200
    assert "message" in r.json()


def test_population_unknown_code_returns_404(client, auth_headers):
    # Interroge la table populations (créée par la migration ff9a1d5f46e4) sur base vide.
    r = client.get("/population/00000", headers=auth_headers)
    assert r.status_code == 404
