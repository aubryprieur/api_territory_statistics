"""
Caractérisation d'un endpoint par router (app/routers/) et de /epci-communes sur base vide : code HTTP et forme
de la réponse actuelle. Les styles d'erreur diffèrent selon les routers (404, 400 ou HTTP 200 + {"error"}) :
on les fige tels quels.
"""
import pytest


@pytest.mark.parametrize("path, status, body", [
    # routers/iris_map.py
    ("/iris/geometry/commune/99001", 404, {"detail": "Aucun IRIS pour la commune '99001'"}),
    ("/iris/map/commune/99001?indicator=under_18_share", 404, {"detail": "Aucun IRIS pour la commune '99001'"}),
    # routers/grid_map.py
    ("/grid/map/commune/99001?indicator=living_standard", 200,
     {"error": "Aucun carreau habité pour la commune 99001"}),
    # routers/iris_activity.py (représentatif des routers iris_* thématiques)
    ("/iris/activity/years", 200, {"available_years": [], "latest_year": None}),
    ("/iris/activity/990010000", 404, {"detail": "IRIS '990010000' introuvable"}),
    # routers/epci.py
    ("/epci/population/children/999999999/communes", 200,
     {"epci": "999999999", "epci_name": "", "communes_count": 0, "communes": []}),
    # main.py : comparaison des communes d'un EPCI
    ("/epci-communes/999999999/energy-poverty", 200, {"error": "Aucune commune pour l'EPCI 999999999"}),
    ("/epci-communes/999999999/nope", 404, {"detail": "Jeu de données inconnu : nope"}),
])
def test_empty_base_responses(client, auth_headers, path, status, body):
    r = client.get(path, headers=auth_headers)
    assert r.status_code == status, r.text
    assert r.json() == body


def test_grid_unknown_indicator_is_400(client, auth_headers):
    r = client.get("/grid/map/commune/99001?indicator=nope", headers=auth_headers)
    assert r.status_code == 400
    assert r.json()["detail"].startswith("Indicateur inconnu : nope. Disponibles : ")


def test_grid_indicator_is_required(client, auth_headers):
    assert client.get("/grid/map/commune/99001", headers=auth_headers).status_code == 422


def test_map_indicator_catalogues(client, auth_headers):
    grid = client.get("/grid/map/indicators", headers=auth_headers).json()
    assert list(grid) == ["living_standard", "poor_households_share", "single_parent_share",
                          "social_housing_share", "age_0_3_share", "age_80p_share"]
    assert grid["living_standard"] == {"label": "Niveau de vie moyen des habitants", "count_label": None, "unit": "€"}
    iris = client.get("/iris/map/indicators", headers=auth_headers).json()
    assert iris["under_18_share"] == {"label": "Part des moins de 18 ans", "count_label": "moins de 18 ans",
                                      "unit": "%", "table": "iris_population"}
    assert all({"label", "unit", "table"} <= set(v) for v in iris.values())
