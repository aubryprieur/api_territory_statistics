"""
Formules des indicateurs d'économie locale et de logement social : tissu économique (Flores), demandeurs
d'emploi (France Travail), créations d'entreprises (SIDE), construction (Sitadel), associations (RNA) et parc
social (RPLS).

Test 5 de AUDIT.md (« Véracité des données », couche B). Plusieurs indicateurs de ces thèmes sont calculés dans
`get` à partir d'une autre table (population ou actifs du recensement) : ces tests passent donc par la base de
test, avec une commune fictive (99001) dont les lignes sont créées puis supprimées. Chaque valeur attendue est
calculée À LA MAIN.
"""
import pytest

from app.database import SessionLocal
from app.models import (AssociationsByTerritory, BusinessCreationsByTerritory, ConstructionByTerritory,
                        EconomicFabricByTerritory, EmploymentByTerritory, JobSeekersByTerritory,
                        PopulationByTerritory, SocialHousingByTerritory)
from app.services.associations_service import THEMES, AssociationsService
from app.services.business_creations_service import BusinessCreationsService, census_year
from app.services.construction_service import ConstructionService
from app.services.economic_fabric_service import SECTORS as FLORES_SECTORS, EconomicFabricService
from app.services.job_seekers_service import JobSeekersService
from app.services.social_housing_service import SocialHousingService

CODE = "99001"


@pytest.fixture
def inserer():
    """Insère des lignes puis supprime, en fin de test, toutes les lignes des mêmes (table, niveau, code)."""
    cles = set()

    def _inserer(*lignes):
        db = SessionLocal()
        for ligne in lignes:
            cles.add((type(ligne), ligne.geo_level, ligne.geo_code))
            db.merge(ligne)
        db.commit()
        db.close()  # libère les tables avant la lecture par le service

    yield _inserer
    db = SessionLocal()
    for modele, niveau, code in cles:
        db.query(modele).filter(modele.geo_level == niveau, modele.geo_code == code).delete(synchronize_session=False)
    db.commit()
    db.close()


def population(annee, pop, **autres):
    return PopulationByTerritory(geo_level="COM", geo_code=CODE, year=annee, pop=float(pop), **autres)


# ------------------------------------------------------------ tissu économique
FLORES = {
    "posts_total": 1000, "ets_total": 200,
    # postes et établissements par secteur ; « trade » est un « dont » des services marchands
    "posts_agriculture": 20, "posts_industry": 150, "posts_construction": 80, "posts_market_services": 450,
    "posts_trade": 180, "posts_non_market": 300,
    "ets_agriculture": 10, "ets_industry": 20, "ets_construction": 30, "ets_market_services": 100,
    "ets_trade": 40, "ets_non_market": 40,
    "posts_presential": 600, "posts_presential_public": 200, "posts_productive_public": 50,
    "ets_size_0": 120, "ets_size_1_9": 60, "ets_size_10_19": 10, "ets_size_20_49": 6, "ets_size_50p": 4,
    "posts_size_1_9": 200, "posts_size_10_19": 150, "posts_size_20_49": 250, "posts_size_50_99": 150,
    "posts_size_100p": 250, "childminder_employers": 30,
}


def ligne_flores(**overrides):
    return EconomicFabricByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                     **{k: float(v) for k, v in {**FLORES, **overrides}.items()})


def test_tissu_economique_parts_sectorielles():
    d = EconomicFabricService().year_data(ligne_flores())
    postes = {"agriculture": 2.0, "industry": 15.0, "construction": 8.0, "market_services": 45.0, "trade": 18.0,
              "non_market": 30.0}
    etablissements = {"agriculture": 5.0, "industry": 10.0, "construction": 15.0, "market_services": 50.0,
                      "trade": 20.0, "non_market": 20.0}
    assert {s: d[f"posts_{s}_share"] for s in FLORES_SECTORS} == postes          # sur 1 000 postes
    assert {s: d[f"ets_{s}_share"] for s in FLORES_SECTORS} == etablissements    # sur 200 établissements
    assert d["posts_other_market_share"] == 27.0               # (450 - 180) / 1 000 : services marchands hors commerce


def test_tissu_economique_sphere_public_et_taille():
    d = EconomicFabricService().year_data(ligne_flores())
    assert d["presential_posts_share"] == 60.0
    assert d["public_posts_share"] == 25.0                     # (200 + 50) / 1 000
    assert d["small_ets_share"] == 90.0                        # (120 + 60) / 200 établissements
    assert d["large_ets_posts_share"] == 40.0                  # (150 + 250) / 1 000 postes
    assert d["posts_per_ets"] == 5.0
    assert [d[f"ets_size_{s}_share"] for s in ("0", "1_9", "10_19", "20_49", "50p")] == [60.0, 30.0, 5.0, 3.0, 2.0]


def test_tissu_economique_zero_etablissement():
    d = EconomicFabricService().year_data(ligne_flores(ets_total=0.0, posts_total=0.0))
    assert d["posts_per_ets"] is None and d["small_ets_share"] is None and d["posts_industry_share"] is None


def test_assistantes_maternelles_pour_100_enfants_de_moins_de_5_ans(inserer):
    inserer(ligne_flores(), population(2023, 2000, pyr_men_0_4=50.0, pyr_women_0_4=50.0))
    d = EconomicFabricService().get("COM", CODE)["economic_fabric_data"][2023]
    assert d["children_under_5"] == 100.0
    assert d["childminder_employers_per_100_children"] == 30.0


# ------------------------------------------------------------ demandeurs d'emploi
def test_demandeurs_d_emploi_parts_indice_et_part_des_actifs(inserer):
    inserer(
        JobSeekersByTerritory(geo_level="COM", geo_code=CODE, year=2017, abc=200.0, abc_women=100.0, abc_men=100.0,
                              abc_lt25=30.0, abc_25_49=110.0, abc_ge50=60.0),
        JobSeekersByTerritory(geo_level="COM", geo_code=CODE, year=2020, abc=250.0),
        # Données arrondies à 5 : femmes + hommes (230) ≠ abc (235) → parts calculées sur la somme des détails
        JobSeekersByTerritory(geo_level="COM", geo_code=CODE, year=2023, abc=235.0, abc_women=120.0, abc_men=110.0,
                              abc_lt25=30.0, abc_25_49=140.0, abc_ge50=60.0),
        EmploymentByTerritory(geo_level="COM", geo_code=CODE, year=2017, active_15_64=1000.0),
        EmploymentByTerritory(geo_level="COM", geo_code=CODE, year=2023, active_15_64=1000.0),
    )
    r = JobSeekersService().get("COM", CODE)
    d17, d20, d23 = (r["job_seekers_data"][y] for y in (2017, 2020, 2023))
    assert r["base_year"] == 2017
    assert (d17["abc_index"], d20["abc_index"], d23["abc_index"]) == (100.0, 125.0, 117.5)
    assert d23["women_share"] == 52.17                         # 120 / (120 + 110)
    assert (d23["lt25_share"], d23["age_25_49_share"], d23["ge50_share"]) == (13.04, 60.87, 26.09)
    assert (d17["abc_per_100_active"], d23["abc_per_100_active"]) == (20.0, 23.5)
    assert d20["abc_per_100_active"] is None                   # pas de recensement en 2020
    assert r["census_years"] == [2017, 2023]


# ------------------------------------------------------------ créations d'entreprises
def test_recensement_le_plus_proche_et_egalite():
    assert census_year(2019, [2017, 2023]) == 2017
    assert census_year(2020, [2017, 2023]) == 2023             # à égale distance : le plus récent
    assert census_year(2025, []) is None


def test_creations_d_entreprises_taux_et_moyenne_sur_5_ans(inserer):
    creees = {2019: 40, 2020: 45, 2021: 50, 2022: 60, 2023: 55, 2024: 65, 2025: 70}
    individuelles = {2019: 20, 2020: 25, 2021: 30, 2022: 36, 2023: 33, 2024: 39, 2025: 42}
    inserer(*[BusinessCreationsByTerritory(geo_level="COM", geo_code=CODE, year=y, created=float(n),
                                           created_individual=float(individuelles[y]), created_employer=5.0,
                                           sector_trade=10.0) for y, n in creees.items()],
            population(2017, 9000), population(2023, 10000))
    r = BusinessCreationsService().get("COM", CODE)
    data = r["business_creations_data"]
    assert data[2019]["census_year"] == 2017 and data[2019]["created_per_1000"] == 4.44   # 40 / 9 000
    assert data[2020]["census_year"] == 2023 and data[2020]["created_per_1000"] == 4.5    # 45 / 10 000
    assert data[2021]["individual_share"] == 60.0
    s = r["summary"]
    assert s["period"] == "2021-2025" and s["total"] == 300    # 50 + 60 + 55 + 65 + 70
    assert (s["avg"], s["avg_per_1000"]) == (60.0, 6.0)
    assert s["individual_share"] == 60.0                       # 180 / 300
    assert s["employer_share"] == 8.33                         # 25 / 300
    assert s["sector_shares"]["sector_trade"] == 16.67         # 50 / 300
    assert (s["population"], s["population_year"]) == (10000.0, 2023)


# ------------------------------------------------------------ construction
def test_construction_logements_commences_et_autorises(inserer):
    commences = {2019: 30, 2020: 40, 2021: 50, 2022: 60, 2023: 45, 2024: 55}   # 2025 pas encore publié
    lignes = []
    for y in range(2019, 2026):
        valeurs = {"authorised_total": 60.0}
        if y in commences:
            valeurs.update(started_total=float(commences[y]), started_ind_pure=20.0, started_collective=25.0,
                           started_ind_group=3.0, started_residence=2.0)
        lignes.append(ConstructionByTerritory(geo_level="COM", geo_code=CODE, year=y, **valeurs))
    inserer(*lignes, population(2017, 9000), population(2023, 10000))
    r = ConstructionService().get("COM", CODE)
    data, s = r["construction_data"], r["summary"]
    assert data[2019]["started_per_1000"] == 3.33              # 30 / 9 000 (recensement 2017)
    assert data[2024]["started_per_1000"] == 5.5               # 55 / 10 000
    assert r["started_years"] == [2019, 2020, 2021, 2022, 2023, 2024]
    st = s["started"]
    assert st["period"] == "2020-2024" and st["total"] == 250 and (st["avg"], st["avg_per_1000"]) == (50.0, 5.0)
    assert st["shares"] == {"ind_pure": 40.0, "ind_group": 6.0, "collective": 50.0, "residence": 4.0}
    au = s["authorised"]
    assert au["period"] == "2021-2025" and au["total"] == 300 and au["avg_per_1000"] == 6.0


def test_construction_type_incomplet_donne_une_part_vide(inserer):
    lignes = [ConstructionByTerritory(geo_level="COM", geo_code=CODE, year=y, started_total=50.0,
                                      started_ind_pure=20.0, started_collective=None if y == 2022 else 25.0)
              for y in range(2020, 2025)]
    inserer(*lignes, population(2023, 10000))
    shares = ConstructionService().get("COM", CODE)["summary"]["started"]["shares"]
    assert shares["ind_pure"] == 40.0
    assert shares["collective"] is None                        # une année manquante : pas de somme partielle


# ------------------------------------------------------------ associations
STOCK = {"theme_sport": 15, "theme_culture": 10, "theme_leisure": 8, "theme_social": 6, "theme_education": 3,
         "theme_friendly": 2, "theme_civic": 2, "theme_environment": 1, "theme_economy": 1, "theme_religion": 1,
         "theme_other": 1}  # somme = 50 associations actives


def test_associations_parts_densite_et_creations(inserer):
    creations = {2020: 4, 2021: 5, 2022: 6, 2023: 3, 2024: 7, 2025: 4}
    inserer(*[AssociationsByTerritory(geo_level="COM", geo_code=CODE, year=y, created=float(n))
              for y, n in creations.items()],
            AssociationsByTerritory(geo_level="COM", geo_code=CODE, year=2026, active=50.0,
                                    **{k: float(v) for k, v in STOCK.items()}),
            population(2023, 2000))
    r = AssociationsService().get("COM", CODE)
    stock = r["associations_data"][2026]
    assert stock["share_sport"] == 30.0 and stock["share_social"] == 12.0          # sur 50 actives
    assert abs(sum(stock[t.replace("theme_", "share_")] for t in THEMES) - 100) < 0.05
    assert stock["active_per_1000"] == 25.0                    # 50 / 2 000 habitants
    assert r["associations_data"][2024]["created_per_1000"] == 3.5
    assert r["creations_avg_5y"] == {"period": "2021-2025", "value": 5.0, "per_1000": 2.5}


def test_associations_france_hors_alsace_moselle(inserer):
    # Le RNA ne couvre pas l'Alsace-Moselle (droit local) : population de référence diminuée de 57, 67 et 68.
    inserer(AssociationsByTerritory(geo_level="FRANCE", geo_code="FM", year=2026, active=970.0),
            PopulationByTerritory(geo_level="FRANCE", geo_code="FM", year=2023, pop=100000.0),
            *[PopulationByTerritory(geo_level="DEP", geo_code=dep, year=2023, pop=float(p))
              for dep, p in (("57", 1000), ("67", 1100), ("68", 900))])
    stock = AssociationsService().get("FRANCE", "FM")["associations_data"][2026]
    assert stock["population"] == 97000.0
    assert stock["active_per_1000"] == 10.0                    # 970 / 97 000


def test_associations_commune_absente_du_stock(inserer):
    # Commune sans association active au RNA : 0 (et non vide), avec sa population pour la densité.
    inserer(AssociationsByTerritory(geo_level="COM", geo_code=CODE, year=2024, created=1.0), population(2023, 500))
    stock = AssociationsService().get("COM", CODE)["associations_data"][2026]
    assert (stock["active"], stock["active_per_1000"]) == (0.0, 0.0)


# ------------------------------------------------------------ logement social (RPLS)
RPLS = {"social_dwellings": 500, "in_qpv": 150, "individual": 100, "collective": 400,
        "rooms_1": 50, "rooms_2": 100, "rooms_3": 150, "rooms_4": 150, "rooms_5p": 40,      # 490 renseignés
        "fin_plai": 50, "fin_plus_after_77": 300, "fin_plus_before_77": 100, "fin_pls": 30, "fin_pli": 20,
        "age_lt10": 75, "age_ge60": 25, "dpe_done": 400, "dpe_ab": 40, "dpe_fg": 30,
        "vacancy_rate": 2.456, "avg_rent_m2": 6.234}


def test_logement_social_parts():
    d = SocialHousingService().year_data(SocialHousingByTerritory(
        geo_level="COM", geo_code=CODE, year=2025, **{k: float(v) for k, v in RPLS.items()}))
    assert d["qpv_share"] == 30.0                              # 150 / 500 logements
    assert d["individual_share"] == 20.0                       # 100 / (100 + 400)
    assert d["small_share"] == 30.61                           # (50 + 100) / 490 logements au nombre de pièces connu
    assert d["large_share"] == 8.16
    assert (d["plai_share"], d["intermediate_share"]) == (10.0, 10.0)   # sur 500 financements
    assert (d["recent_share"], d["old_share"]) == (15.0, 5.0)
    assert (d["dpe_ab_share"], d["dpe_fg_share"]) == (10.0, 7.5)        # sur 400 DPE réalisés
    assert (d["vacancy_rate"], d["avg_rent_m2"]) == (2.46, 6.23)        # valeurs publiées, arrondies à 2 décimales


def test_logement_social_indice_base_100(inserer):
    inserer(SocialHousingByTerritory(geo_level="COM", geo_code=CODE, year=2021, social_dwellings=400.0),
            SocialHousingByTerritory(geo_level="COM", geo_code=CODE, year=2025, social_dwellings=500.0))
    r = SocialHousingService().get("COM", CODE)
    assert r["base_year"] == 2021
    assert [r["social_housing_data"][y]["social_dwellings_index"] for y in (2021, 2025)] == [100.0, 125.0]


# ------------------------------------------------- secret statistique : pas de somme partielle
@pytest.mark.parametrize("secret, indicateur", [
    ("posts_productive_public", "public_posts_share"), ("ets_size_1_9", "small_ets_share"),
    ("posts_size_100p", "large_ets_posts_share"),
])
def test_tissu_economique_composante_secrete_donne_indicateur_vide(secret, indicateur):
    ligne = ligne_flores()
    setattr(ligne, secret, None)                               # ligne_flores convertit tout en float
    d = EconomicFabricService().year_data(ligne)
    assert d[indicateur] is None


def test_moins_de_5_ans_incomplets_pas_de_taux_d_assistantes_maternelles(inserer):
    inserer(ligne_flores(), population(2023, 2000, pyr_men_0_4=50.0, pyr_women_0_4=None))
    d = EconomicFabricService().get("COM", CODE)["economic_fabric_data"][2023]
    assert d.get("children_under_5") is None and d.get("childminder_employers_per_100_children") is None


def test_demandeurs_d_emploi_sexe_secret_pas_de_part_des_femmes():
    d = JobSeekersService().year_data(JobSeekersByTerritory(geo_level="COM", geo_code=CODE, year=2023, abc=235.0,
                                                            abc_women=120.0, abc_men=None))
    assert d["women_share"] is None                            # et non 100 % (120 / 120)


@pytest.mark.parametrize("secret, indicateur", [
    ("collective", "individual_share"), ("rooms_2", "small_share"), ("fin_pli", "intermediate_share"),
])
def test_logement_social_composante_secrete_donne_indicateur_vide(secret, indicateur):
    valeurs = {k: float(v) for k, v in RPLS.items()} | {secret: None}
    d = SocialHousingService().year_data(SocialHousingByTerritory(geo_level="COM", geo_code=CODE, year=2025,
                                                                  **valeurs))
    assert d[indicateur] is None
