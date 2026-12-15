"""
Secret statistique et sommes partielles : un indicateur dont une composante n'est pas publiée doit être vide.

Constat (AUDIT.md, « Véracité des données ») : `total(*values)` (app/services/territory_stats_service.py) ignore
les valeurs None et renvoie la somme des seules valeurs connues. Employée comme numérateur ou dénominateur d'un
taux, elle publie un chiffre faux au lieu d'une valeur vide, surtout pour les petites communes où l'INSEE masque
des effectifs.

Scénario, par l'API /population-structure/commune/{code} :
  - commune 99801 complète : moins de 20 ans 250, 20-64 ans 540, 65 ans ou plus 210 ; 15 ans ou plus 830 dont
    employés 130 et ouvriers 100 ; 60-64 ans 45 (pyramide) ;
  - commune 99802 identique, mais 65 ans ou plus et ouvriers non publiés (None).
Effet observé avant correctif sur 99802 : rapport de dépendance 46,3 (au lieu de vide ; 85,2 complet), part des
employés et ouvriers 15,66 % (au lieu de vide ; 27,71 % complet), indice de jeunesse 555,6 calculé sur les seuls
60-64 ans (au lieu de vide ; 98,0 complet). Échoue tant que le correctif n'est pas appliqué.

Lignes à codes fictifs, supprimées en fin de test : à lancer sur la base de test dédiée.
"""
import pytest

from app.database import SessionLocal
from app.models import PopulationByTerritory as M

COMPLETE = {"pop_lt20": 250.0, "pop_20_64": 540.0, "pop_ge65": 210.0,
            "pop_15p": 830.0, "pcs_5": 130.0, "pcs_6": 100.0,
            "pyr_men_60_64": 20.0, "pyr_women_60_64": 25.0}
SECRET = {**COMPLETE, "pop_ge65": None, "pcs_6": None}
CODES = {"99801": COMPLETE, "99802": SECRET}


@pytest.fixture
def lignes():
    db = SessionLocal()
    try:
        for code, valeurs in CODES.items():
            db.add(M(geo_level="COM", geo_code=code, year=2023, **valeurs))
        db.commit()
        yield
    finally:
        db.rollback()
        db.query(M).filter(M.geo_level == "COM", M.geo_code.in_(CODES)).delete(synchronize_session=False)
        db.commit()
        db.close()


def annee(client, headers, code):
    r = client.get(f"/population-structure/commune/{code}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["population_data"]["2023"]


def test_indicateurs_calcules_quand_tout_est_publie(client, auth_headers, lignes):
    d = annee(client, auth_headers, "99801")
    assert d["dependency_ratio"] == 85.2               # (250 + 210) / 540
    assert d["working_class_percentage"] == 27.71      # (130 + 100) / 830
    assert d["youth_index"] == 98.0                    # 250 / (45 + 210)


@pytest.mark.parametrize("indicateur", ["dependency_ratio", "working_class_percentage", "youth_index"])
def test_composante_secrete_donne_indicateur_vide(client, auth_headers, lignes, indicateur):
    d = annee(client, auth_headers, "99802")
    assert d[indicateur] is None, f"{indicateur} = {d[indicateur]} calculé sur une somme partielle"
