"""
Créations d'entreprises : la moyenne « 5 dernières années » porte sur les 5 dernières années AYANT une ligne, pas
sur les 5 dernières années du millésime (AUDIT.md, « Véracité des données », formules ; défaut voisin des sommes
partielles).

Constat : l'import SIDE (scripts/import_business_creations_by_territory.py) agrège le fichier détail de l'Insee
par groupby : une commune sans aucune création une année n'a pas de ligne cette année-là (0 création, pas un
secret). `BusinessCreationsService.get` prend `sorted(data)[-WINDOW:]` : pour une petite commune, la fenêtre saute
les années sans création, remonte avant la période annoncée et divise par le nombre d'années présentes. La
moyenne, le taux pour 1 000 habitants et l'intitulé de la période sont faux.

Scénario : France métropolitaine avec tous les millésimes 2019-2025 (dernier millésime publié : 2025) ; commune
fictive 99001 avec des créations seulement en 2019 (10), 2021 (6) et 2023 (4) ; commune témoin 99002 avec une
ligne chaque année. Lecture par l'endpoint public.
Attendu pour 99001 : période 2021-2025, 10 créations, moyenne 2,0 par an (années sans ligne = 0).
L'API renvoie aujourd'hui 2019-2023, 20 créations, moyenne 6,7. Échoue tant que le correctif n'est pas appliqué.
"""
import pytest

from app.database import SessionLocal
from app.models import BusinessCreationsByTerritory, PopulationByTerritory

PETITE, TEMOIN = "99001", "99002"
CLES = (("COM", PETITE), ("COM", TEMOIN), ("FRANCE", "FM"))


def _supprimer(db):
    for modele in (BusinessCreationsByTerritory, PopulationByTerritory):
        for niveau, code in CLES:
            db.query(modele).filter(modele.geo_level == niveau, modele.geo_code == code) \
                .delete(synchronize_session=False)
    db.commit()


def _creations(niveau, code, annee, n):
    return BusinessCreationsByTerritory(geo_level=niveau, geo_code=code, year=annee, created=float(n),
                                        created_individual=float(n) / 2, created_employer=0.0)


@pytest.fixture
def communes():
    db = SessionLocal()
    _supprimer(db)
    db.add_all([_creations("FRANCE", "FM", y, 1000) for y in range(2019, 2026)])
    db.add_all([_creations("COM", PETITE, y, n) for y, n in ((2019, 10), (2021, 6), (2023, 4))])
    db.add_all([_creations("COM", TEMOIN, y, 50) for y in range(2019, 2026)])
    db.add_all([PopulationByTerritory(geo_level="COM", geo_code=c, year=2023, pop=p)
                for c, p in ((PETITE, 400.0), (TEMOIN, 10000.0))])
    db.commit()
    db.close()  # libère les tables avant les requêtes de l'API
    try:
        yield
    finally:
        db = SessionLocal()
        _supprimer(db)
        db.close()


def _resume(client, auth_headers, code):
    r = client.get(f"/business-creations/commune/{code}", headers=auth_headers)
    assert r.status_code == 200, r.text
    return r.json()["summary"]


def test_commune_avec_creations_chaque_annee(client, auth_headers, communes):
    s = _resume(client, auth_headers, TEMOIN)
    assert (s["period"], s["total"], s["avg"], s["avg_per_1000"]) == ("2021-2025", 250, 50.0, 5.0)


def test_annees_sans_creation_comptees_pour_zero_dans_la_fenetre(client, auth_headers, communes):
    s = _resume(client, auth_headers, PETITE)
    assert s["period"] == "2021-2025", f"fenêtre attendue 2021-2025, l'API renvoie {s['period']}"
    assert s["total"] == 10                                    # 6 (2021) + 4 (2023) ; 2022, 2024, 2025 : 0
    assert s["avg"] == 2.0, f"moyenne attendue 2,0 par an, l'API renvoie {s['avg']}"
    assert s["avg_per_1000"] == 5.0                            # 2,0 pour 400 habitants
    assert s["individual_share"] == 50.0
