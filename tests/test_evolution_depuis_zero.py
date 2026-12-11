"""
Évolution depuis 0 : l'API annonce « +0 % » au lieu de « non calculable » (AUDIT.md, constat « Évolution depuis 0 »,
véracité test 10).

Constat : `TerritoryStatsService.evolution` (thèmes *_by_territory), `FamilyService._calculate_evolution` et
`HouseholdService._calculate_evolution` calculent `(v1 - v0) / v0 * 100 if v0 else 0.0`. Quand la valeur de départ
vaut 0, l'évolution relative est mathématiquement indéfinie, mais l'API renvoie 0.0 : une hausse de 0 à 10 est
affichée « stable » dans le tableau de bord.

Scénario : une commune fictive (99001) avec deux millésimes, 2017 à 0 et 2023 à une valeur positive, pour un
indicateur de chacun des trois services ; lecture par les endpoints publics.
Attendu : `evolution_percentage` vide (None), l'écart en valeur (`difference`) toujours calculé quand le service
le fournit. Échoue tant que le correctif n'est pas appliqué.
"""
import pytest

from app.database import SessionLocal
from app.models import FamilyByTerritory, HouseholdByTerritory, HousingByTerritory

CODE = "99001"
MODELES = (HousingByTerritory, FamilyByTerritory, HouseholdByTerritory)


def _supprimer(db):
    for modele in MODELES:
        db.query(modele).filter(modele.geo_level == "COM", modele.geo_code == CODE).delete(synchronize_session=False)
    db.commit()


@pytest.fixture
def lignes_depart_zero():
    db = SessionLocal()
    _supprimer(db)
    for annee, vacants, peres_seuls, menages in ((2017, 0.0, 0.0, 0.0), (2023, 10.0, 30.0, 10.0)):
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


@pytest.mark.parametrize("endpoint, indicateur, depart, arrivee", [
    ("/housing/commune/99001", "vacancy_rate", 0.0, 10.0),          # TerritoryStatsService
    ("/families/commune/99001", "single_fathers", 0.0, 30.0),       # FamilyService
    ("/households/commune/99001", "households", 0.0, 10.0),         # HouseholdService
])
def test_evolution_depuis_zero_non_calculable(client, auth_headers, lignes_depart_zero,
                                              endpoint, indicateur, depart, arrivee):
    r = client.get(endpoint, headers=auth_headers)
    assert r.status_code == 200, r.text
    evo = r.json()["evolution"][indicateur]
    assert (evo["start_value"], evo["end_value"], evo["period"]) == (depart, arrivee, "2017-2023")
    assert evo["evolution_percentage"] is None, f"départ à 0 : attendu None, l'API renvoie {evo['evolution_percentage']}"
    if "difference" in evo:
        assert evo["difference"] == arrivee - depart
