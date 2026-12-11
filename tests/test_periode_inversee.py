"""
Période inversée : l'API calcule une évolution « 2023-2017 » au lieu de refuser la période (AUDIT.md, constat
« Évolution depuis 0 », second défaut : « une période inversée (`start > end`) est acceptée »).

Constat : `TerritoryStatsService.evolution` (thèmes *_by_territory), `FamilyService._calculate_evolution` et
`HouseholdService._calculate_evolution` vérifient seulement que `start_year` et `end_year` sont des millésimes
disponibles. Avec `?start_year=2023&end_year=2017`, ils renvoient une évolution à rebours (valeur de 2023 en
« départ », de 2017 en « arrivée ») : une hausse est affichée en baisse dans le tableau de bord.

Scénario : une commune fictive (99002) avec deux millésimes, 2017 et 2023, pour un indicateur de chacun des trois
services ; lecture par les endpoints publics avec la période inversée.
Attendu : l'évolution est remplacée par `{"error": ...}` (style d'erreur de ces services, HTTP 200), aucune métrique
calculée. Échoue tant que le correctif n'est pas appliqué.
"""
import pytest

from app.database import SessionLocal
from app.models import FamilyByTerritory, HouseholdByTerritory, HousingByTerritory

CODE = "99002"
MODELES = (HousingByTerritory, FamilyByTerritory, HouseholdByTerritory)


def _supprimer(db):
    for modele in MODELES:
        db.query(modele).filter(modele.geo_level == "COM", modele.geo_code == CODE).delete(synchronize_session=False)
    db.commit()


@pytest.fixture
def deux_millesimes():
    db = SessionLocal()
    _supprimer(db)
    for annee, vacants, peres_seuls, menages in ((2017, 5.0, 20.0, 100.0), (2023, 10.0, 30.0, 120.0)):
        db.add(HousingByTerritory(geo_level="COM", geo_code=CODE, year=annee, dwellings=100.0,
                                  dwellings_vacant=vacants))
        db.add(FamilyByTerritory(geo_level="COM", geo_code=CODE, year=annee, total_families=500.0,
                                 single_parent_families=100.0, single_fathers=peres_seuls))
        db.add(HouseholdByTerritory(geo_level="COM", geo_code=CODE, year=annee, households=menages))
    db.commit()
    db.close()  # libère la table avant les requêtes de l'API
    try:
        yield
    finally:
        db = SessionLocal()
        _supprimer(db)
        db.close()


@pytest.mark.parametrize("endpoint", [
    "/housing/commune/99002",      # TerritoryStatsService
    "/families/commune/99002",     # FamilyService
    "/households/commune/99002",   # HouseholdService
])
def test_periode_inversee_refusee(client, auth_headers, deux_millesimes, endpoint):
    # Témoin : la période dans le bon sens est bien calculée (les données sont là).
    r = client.get(endpoint, params={"start_year": 2017, "end_year": 2023}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert "error" not in r.json()["evolution"]

    r = client.get(endpoint, params={"start_year": 2023, "end_year": 2017}, headers=auth_headers)
    assert r.status_code == 200, r.text
    evo = r.json()["evolution"]
    assert list(evo) == ["error"], f"période 2023-2017 : attendu une erreur, l'API renvoie {evo}"
