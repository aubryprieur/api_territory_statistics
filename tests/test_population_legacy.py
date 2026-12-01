"""
Caractérisation d'un service ancien : PopulationService (app/services/population_service.py), tables populations
et geo_codes. Endpoints /population/{code}, /population/children/... (main.py) et
/epci/population/children/{epci}/communes (routers/epci.py).

Ces services partagent une session unique entre requêtes (AUDIT §7). Les agrégats France portent sur toute la
table : à lancer sur une base de test dédiée, vide en dehors de ces données.
"""
import pytest

from app.database import SessionLocal
from app.models import GeoCode, Population

EPCI = "999999999"
DEP = "99"
REG = "99"

COMMUNES = [
    # codgeo, libgeo, epci, libepci, dep, reg
    ("99001", "Testville", EPCI, "CC de Test", DEP, REG),
    ("99002", "Essai-sur-Mer", EPCI, "CC de Test", DEP, REG),
    ("99003", "Horsepci", None, None, DEP, REG),  # sans EPCI ni population
]

POPULATION = [
    # codgeo, sexe, aged100, nb
    ("99001", "1", "000", 10.0),
    ("99001", "2", "001", 10.0),
    ("99001", "1", "002", 10.0),
    ("99001", "2", "004", 20.0),
    ("99001", "1", "050", 70.0),
    ("99002", "2", "010", 50.0),
]


@pytest.fixture
def population_rows():
    db = SessionLocal()
    codes = [c[0] for c in COMMUNES]
    try:
        for codgeo, libgeo, epci, libepci, dep, reg in COMMUNES:
            db.add(GeoCode(codgeo=codgeo, libgeo=libgeo, epci=epci, libepci=libepci, dep=dep, reg=reg))
        lib = {c[0]: c[1] for c in COMMUNES}
        for codgeo, sexe, age, nb in POPULATION:
            db.add(Population(nivgeo="COM", codgeo=codgeo, libgeo=lib[codgeo], sexe=sexe, aged100=age, nb=nb))
        db.commit()
        yield
    finally:
        db.rollback()
        db.query(Population).filter(Population.codgeo.in_(codes)).delete(synchronize_session=False)
        db.query(GeoCode).filter(GeoCode.codgeo.in_(codes)).delete(synchronize_session=False)
        db.commit()
        db.close()


def get(client, headers, path, status=200):
    r = client.get(path, headers=headers)
    assert r.status_code == status, r.text
    return r.json()


# ---------------------------------------------------------------- pyramide des âges
def test_population_by_code(client, auth_headers, population_rows):
    body = get(client, auth_headers, "/population/99001")
    # Comportement actuel : le response_model convertit SEXE et AGED100 (texte en base, ex. "000") en entiers.
    assert sorted(body, key=lambda r: r["AGED100"]) == [
        {"NIVGEO": "COM", "CODGEO": "99001", "LIBGEO": "Testville", "SEXE": 1, "AGED100": 0, "NB": 10.0},
        {"NIVGEO": "COM", "CODGEO": "99001", "LIBGEO": "Testville", "SEXE": 2, "AGED100": 1, "NB": 10.0},
        {"NIVGEO": "COM", "CODGEO": "99001", "LIBGEO": "Testville", "SEXE": 1, "AGED100": 2, "NB": 10.0},
        {"NIVGEO": "COM", "CODGEO": "99001", "LIBGEO": "Testville", "SEXE": 2, "AGED100": 4, "NB": 20.0},
        {"NIVGEO": "COM", "CODGEO": "99001", "LIBGEO": "Testville", "SEXE": 1, "AGED100": 50, "NB": 70.0},
    ]


def test_population_unknown_code_is_404(client, auth_headers, population_rows):
    assert get(client, auth_headers, "/population/99003", 404) == {"detail": "Code non trouvé"}


def test_population_code_is_not_zero_padded(client, auth_headers, population_rows):
    # Comportement actuel : pas de zfill(5) sur ce service ancien (contrairement à TerritoryStatsService).
    get(client, auth_headers, "/population/9001", 404)


# ---------------------------------------------------------------- enfants 0-5 ans
def test_children_commune(client, auth_headers, population_rows):
    assert get(client, auth_headers, "/population/children/commune/99001") == pytest.approx({
        "total_population": 120.0,
        "children_under_3": 30.0,
        "children_3_to_5": 20.0,
        "under_3_rate": 30 / 120 * 100,  # non arrondi
        "three_to_five_rate": 20 / 120 * 100,
    })


def test_children_commune_without_population_is_zero_not_404(client, auth_headers, population_rows):
    # Comportement actuel : code inconnu → HTTP 200 avec des zéros.
    assert get(client, auth_headers, "/population/children/commune/99003") == {
        "total_population": 0.0, "children_under_3": 0.0, "children_3_to_5": 0.0,
        "under_3_rate": 0.0, "three_to_five_rate": 0.0,
    }


def test_children_epci(client, auth_headers, population_rows):
    assert get(client, auth_headers, f"/population/children/epci/{EPCI}") == pytest.approx({
        "epci": EPCI,
        "epci_name": "CC de Test",
        "total_population": 170.0,
        "children_under_3": 30.0,
        "children_3_to_5": 20.0,
        "under_3_rate": 30 / 170 * 100,
        "three_to_five_rate": 20 / 170 * 100,
        "communes_count": 2,
    })


def test_children_epci_unknown(client, auth_headers, population_rows):
    assert get(client, auth_headers, "/population/children/epci/000000000") == {
        "epci": "000000000", "epci_name": "", "total_population": 0.0, "children_under_3": 0.0,
        "children_3_to_5": 0.0, "under_3_rate": 0.0, "three_to_five_rate": 0.0, "communes_count": 0,
    }


def test_children_department(client, auth_headers, population_rows):
    assert get(client, auth_headers, f"/population/children/department/{DEP}") == pytest.approx({
        "department": DEP,
        "total_population": 170.0,
        "children_under_3": 30.0,
        "children_3_to_5": 20.0,
        "under_3_rate": 30 / 170 * 100,
        "three_to_five_rate": 20 / 170 * 100,
        "communes_count": 3,  # compte aussi la commune sans population
    })


def test_children_region(client, auth_headers, population_rows):
    assert get(client, auth_headers, f"/population/children/region/{REG}") == pytest.approx({
        "region": REG,
        "total_population": 170.0,
        "children_under_3": 30.0,
        "children_3_to_5": 20.0,
        "under_3_rate": 30 / 170 * 100,
        "three_to_five_rate": 20 / 170 * 100,
        "communes_count": 3,
        "departments_count": 1,
    })


def test_children_france(client, auth_headers, population_rows):
    # Somme de toute la table populations (base de test dédiée).
    assert get(client, auth_headers, "/population/children/france") == pytest.approx({
        "total_population": 170.0,
        "children_under_3": 30.0,
        "children_3_to_5": 20.0,
        "under_3_rate": 30 / 170 * 100,
        "three_to_five_rate": 20 / 170 * 100,
        "communes_count": 3,
        "departments_count": 1,
        "regions_count": 1,
    })


def test_children_france_empty_base(client, auth_headers):
    assert get(client, auth_headers, "/population/children/france") == {
        "total_population": 0.0, "children_under_3": 0.0, "children_3_to_5": 0.0,
        "under_3_rate": 0.0, "three_to_five_rate": 0.0,
        "communes_count": 0, "departments_count": 0, "regions_count": 0,
    }


def test_children_by_epci_communes_router(client, auth_headers, population_rows):
    body = get(client, auth_headers, f"/epci/population/children/{EPCI}/communes")
    assert body["epci"] == EPCI
    assert body["epci_name"] == "CC de Test"
    assert body["communes_count"] == 2
    by_code = {c["code"]: c for c in body["communes"]}
    assert set(by_code) == {"99001", "99002"}
    assert by_code["99001"]["name"] == "Testville"
    assert by_code["99001"]["total_population"] == 120.0
    assert by_code["99002"] == {
        "code": "99002", "name": "Essai-sur-Mer", "total_population": 50.0, "children_under_3": 0.0,
        "children_3_to_5": 0.0, "under_3_rate": 0.0, "three_to_five_rate": 0.0,
    }


def test_shared_session_survives_successive_calls(client, auth_headers, population_rows):
    # Session partagée (AUDIT §7) : chaque méthode appelle self.close() en fin d'appel, la session est
    # réutilisée par l'appel suivant. On fige seulement le fait que des appels enchaînés restent corrects ;
    # le scénario « erreur SQL puis session en échec » n'est pas reproductible sans modifier le code.
    for _ in range(3):
        assert get(client, auth_headers, "/population/children/commune/99001")["total_population"] == 120.0
        assert len(get(client, auth_headers, "/population/99001")) == 5
