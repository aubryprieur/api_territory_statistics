"""
Caractérisation des 5 endpoints d'un thème « *_by_territory » via HTTP, sur le thème précarité énergétique
(/energy-poverty/..., EnergyPovertyService) : le plus simple des thèmes, représentatif de TerritoryStatsService.

Les lignes sont insérées avec des codes fictifs (sauf FRANCE/FM) et supprimées en fin de test : à lancer sur une
base de test dédiée (la ligne FRANCE/FM serait sinon supprimée).
"""
import pytest

from app.database import SessionLocal
from app.models import EnergyPovertyByTerritory as M

ROWS = [
    # (geo_level, geo_code, year, rate, households)
    ("COM", "09001", 2016, 10.0, 100.0),
    ("COM", "09001", 2018, 11.0, 110.0),
    ("COM", "09001", 2022, 12.5, 125.0),
    ("ARM", "99102", 2022, 20.0, 2000.0),   # arrondissement sans ligne COM : repli de by_commune
    ("EPCI", "999999999", 2022, 8.0, None),  # mesure absente
    ("DEP", "09", 2022, 9.0, 900.0),
    ("REG", "09", 2022, 7.0, 7000.0),
    ("FRANCE", "FM", 2017, 10.0, 3000000.0),
    ("FRANCE", "FM", 2022, 0.0, 0.0),
]

EXPECTED_EXTRA_KEYS = {
    "territory", "available_years", "latest_year", "comparison_year",
    "indicators", "source", "definition", "energy_poverty_data", "evolution",
}


@pytest.fixture
def energy_rows():
    db = SessionLocal()
    keys = {(lvl, code) for lvl, code, *_ in ROWS}
    try:
        for lvl, code, year, rate, hh in ROWS:
            db.add(M(geo_level=lvl, geo_code=code, year=year, energy_poverty_rate=rate, energy_poverty_households=hh))
        db.commit()
        yield
    finally:
        db.rollback()
        for lvl, code in keys:
            db.query(M).filter(M.geo_level == lvl, M.geo_code == code).delete()
        db.commit()
        db.close()


def get(client, headers, path):
    r = client.get(path, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_commune_full_payload(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/commune/09001")
    assert set(body) == EXPECTED_EXTRA_KEYS
    assert body["territory"] == {"level": "COM", "code": "09001"}
    assert body["available_years"] == [2016, 2018, 2022]
    assert body["latest_year"] == 2022
    assert body["comparison_year"] == 2016  # dernier millésime ≤ 2022 - 5
    # Clés JSON : les années deviennent des chaînes.
    assert body["energy_poverty_data"] == {
        "2016": {"energy_poverty_rate": 10.0, "energy_poverty_households": 100.0},
        "2018": {"energy_poverty_rate": 11.0, "energy_poverty_households": 110.0},
        "2022": {"energy_poverty_rate": 12.5, "energy_poverty_households": 125.0},
    }
    assert set(body["indicators"]) == {"energy_poverty_rate", "energy_poverty_households"}
    # EVOLUTION_METRICS est vide pour ce thème : pas d'évolution calculée.
    assert body["evolution"] == {}


def test_commune_code_is_zero_padded(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/commune/9001")
    assert body["territory"] == {"level": "COM", "code": "09001"}


def test_commune_falls_back_to_arm(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/commune/99102")
    assert body["territory"] == {"level": "ARM", "code": "99102"}
    assert body["energy_poverty_data"]["2022"]["energy_poverty_rate"] == 20.0


def test_epci_with_missing_measure(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/epci/999999999")
    assert body["territory"] == {"level": "EPCI", "code": "999999999"}
    assert body["energy_poverty_data"]["2022"] == {"energy_poverty_rate": 8.0, "energy_poverty_households": None}
    # Un seul millésime : comparaison = dernier millésime.
    assert body["latest_year"] == body["comparison_year"] == 2022


def test_department_single_digit_is_padded(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/department/9")
    assert body["territory"] == {"level": "DEP", "code": "09"}


def test_region_is_padded(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/region/9")
    assert body["territory"] == {"level": "REG", "code": "09"}


def test_france_is_metropolitan(client, auth_headers, energy_rows):
    body = get(client, auth_headers, "/energy-poverty/france")
    assert body["territory"] == {"level": "FRANCE", "code": "FM"}
    assert body["available_years"] == [2017, 2022]
    assert body["energy_poverty_data"]["2022"] == {"energy_poverty_rate": 0.0, "energy_poverty_households": 0.0}


@pytest.mark.parametrize("path, message", [
    ("/energy-poverty/commune/99999", "Aucune donnée précarité énergétique pour COM 99999"),
    ("/energy-poverty/epci/000000000", "Aucune donnée précarité énergétique pour EPCI 000000000"),
    ("/energy-poverty/department/98", "Aucune donnée précarité énergétique pour DEP 98"),
    ("/energy-poverty/region/98", "Aucune donnée précarité énergétique pour REG 98"),
])
def test_unknown_code_is_http_200_with_error(client, auth_headers, path, message):
    # Comportement actuel (CLAUDE.md, Erreurs) : HTTP 200 + {"error": ...}, pas de 404.
    r = client.get(path, headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"error": message}


def test_france_without_data_is_http_200_with_error(client, auth_headers):
    r = client.get("/energy-poverty/france", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == {"error": "Aucune donnée précarité énergétique pour FRANCE FM"}


def test_service_evolution_with_metrics(energy_rows):
    # Évolution sur une sous-classe qui déclare des métriques (non exposé par l'endpoint, qui ignore start/end).
    from app.services.energy_poverty_service import EnergyPovertyService

    class WithEvolution(EnergyPovertyService):
        EVOLUTION_METRICS = ["energy_poverty_rate", "energy_poverty_households"]

    s = WithEvolution()
    body = s.by_commune("09001")
    assert body["evolution"] == {
        "energy_poverty_rate": {"start_value": 10.0, "end_value": 12.5, "difference": 2.5,
                                "evolution_percentage": 25.0, "period": "2016-2022"},
        "energy_poverty_households": {"start_value": 100.0, "end_value": 125.0, "difference": 25.0,
                                      "evolution_percentage": 25.0, "period": "2016-2022"},
    }
    assert s.by_commune("09001", 2018, 2022)["evolution"]["energy_poverty_rate"]["period"] == "2018-2022"
    assert s.by_commune("09001", 2000)["evolution"] == {"error": "Millésimes disponibles : 2016, 2018, 2022"}
    # Arrivée à 0 → -100 %.
    assert s.france()["evolution"]["energy_poverty_rate"]["evolution_percentage"] == -100.0
    # Comportement actuel : période inversée acceptée sans contrôle ; départ à 0 → non calculable (None).
    inverted = s.france(2022, 2017)["evolution"]["energy_poverty_rate"]
    assert inverted["period"] == "2022-2017"
    assert inverted["evolution_percentage"] is None
    assert inverted["difference"] == 10.0
