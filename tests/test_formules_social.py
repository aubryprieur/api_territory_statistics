"""
Formules des indicateurs sociaux : prestations CAF (CafBenefitsService), immigrés et étrangers
(ImmigrationService), complémentaire santé solidaire (HealthInsuranceService) et ménages (HouseholdService).

Test 5 de AUDIT.md (« Véracité des données », couche B). Valeurs synthétiques rondes ; chaque indicateur est
comparé à une valeur calculée À LA MAIN, avec des dénominateurs volontairement différents (ménages, population,
20-64 ans, moins de 20 ans, familles monoparentales, familles avec enfants, actifs…).

Sans base, sauf le test de bout en bout CAF qui lit les dénominateurs 2023 dans la base de test (lignes créées
puis supprimées).
"""
import pytest

from app.database import SessionLocal
from app.models import (CafBenefitsByTerritory, FamilyByTerritory, HealthInsuranceByTerritory,
                        HouseholdByTerritory, ImmigrationByTerritory, PopulationByTerritory)
from app.services.caf_benefits_service import CafBenefitsService
from app.services.health_service import HealthInsuranceService
from app.services.household_service import AGES as HH_AGES, COUNT_FIELDS as HH_FIELDS, HOUSEHOLD_TYPES, PCS, \
    HouseholdService
from app.services.immigration_service import ImmigrationService

# ------------------------------------------------------------------ CAF
caf = CafBenefitsService()

FOYERS_CAF = {
    "all_households": 400, "all_persons": 1000, "all_amount": 200000,
    "rsa_households": 60, "rsa_persons": 120, "rsa_amount": 36000,
    "ppa_households": 100, "ppa_persons": 220, "ppa_amount": 20000,
    "insertion_households": 150, "insertion_persons": 320,
    "housing_households": 180, "housing_persons": 360, "housing_amount": 54000,
    "apl_households": 100, "alf_households": 50, "als_households": 50,   # somme 200 ≠ 180 (cumuls possibles)
    "af_households": 90, "af_amount": 13500, "ars_households": 70, "asf_households": 25, "paje_households": 45,
    "cmg_households": 30, "aah_households": 20, "aah_amount": 20000,
    "aah_beneficiaries": 22, "aeeh_beneficiaries": 8,
}
DENOMINATEURS = {"households": 1000, "population": 2400, "population_20_64": 1100, "population_lt20": 600,
                 "children_0_2": 75, "single_parent_families": 125, "families_with_children": 360}


@pytest.fixture
def d_caf():
    return caf.add_rates({k: float(v) for k, v in FOYERS_CAF.items()} | {"ars_amount": None}, DENOMINATEURS)


def test_caf_couverture_sur_menages_et_population(d_caf):
    assert d_caf["households_covered_rate"] == 40.0            # 400 foyers / 1 000 ménages
    assert d_caf["population_covered_rate"] == 41.67           # 1 000 personnes couvertes / 2 400 habitants


@pytest.mark.parametrize("prestation, sur_menages, sur_population", [
    ("rsa", 6.0, 5.0),              # 60 / 1 000 ; 120 / 2 400
    ("ppa", 10.0, 9.17),            # 100 / 1 000 ; 220 / 2 400
    ("insertion", 15.0, 13.33),
    ("housing", 18.0, 15.0),
])
def test_caf_taux_par_prestation(d_caf, prestation, sur_menages, sur_population):
    assert d_caf[f"{prestation}_households_rate"] == sur_menages
    assert d_caf[f"{prestation}_population_rate"] == sur_population


def test_caf_taux_sur_populations_cibles(d_caf):
    assert d_caf["aah_rate"] == 2.0                            # 22 / 1 100 personnes de 20-64 ans
    assert d_caf["aeeh_rate"] == 1.33                          # 8 / 600 jeunes de moins de 20 ans
    assert d_caf["asf_single_parent_rate"] == 20.0             # 25 / 125 familles monoparentales
    assert d_caf["af_families_rate"] == 25.0                   # 90 / 360 familles avec enfants
    assert d_caf["ars_families_rate"] == 19.44                 # 70 / 360
    assert d_caf["cmg_children_rate"] == 40.0                  # 30 / 75 enfants de 0-2 ans


def test_caf_poids_des_prestations_parmi_les_allocataires(d_caf):
    attendus = {"rsa": 15.0, "ppa": 25.0, "housing": 45.0, "af": 22.5, "asf": 6.25, "paje": 11.25, "aah": 5.0}
    assert {b: d_caf[f"{b}_share"] for b in attendus} == attendus


def test_caf_repartition_des_aides_au_logement(d_caf):
    # Sur la somme APL + ALF + ALS (200), pas sur les foyers « aides au logement » (180)
    assert (d_caf["apl_housing_share"], d_caf["alf_housing_share"], d_caf["als_housing_share"]) == (50.0, 25.0, 25.0)


def test_caf_montants_moyens_par_foyer(d_caf):
    attendus = {"all": 500, "rsa": 600, "ppa": 200, "housing": 300, "aah": 1000, "af": 150}
    assert {b: d_caf[f"{b}_average_amount"] for b in attendus} == attendus


def test_caf_denominateurs_absents():
    d = caf.add_rates({k: float(v) for k, v in FOYERS_CAF.items()}, {})
    assert d["households_covered_rate"] is None and d["aah_rate"] is None
    assert d["rsa_share"] == 15.0                              # le reste reste calculé


CODE = "99001"
MODELES_CAF = (CafBenefitsByTerritory, HouseholdByTerritory, PopulationByTerritory, FamilyByTerritory)


@pytest.fixture
def base_caf():
    db = SessionLocal()

    def nettoyer():
        for m in MODELES_CAF:
            db.query(m).filter(m.geo_level == "COM", m.geo_code == CODE).delete(synchronize_session=False)
        db.commit()

    nettoyer()
    db.add_all([
        CafBenefitsByTerritory(geo_level="COM", geo_code=CODE, year=2024,
                               **{k: float(v) for k, v in FOYERS_CAF.items()}),
        HouseholdByTerritory(geo_level="COM", geo_code=CODE, year=2023, households=1000.0),
        PopulationByTerritory(geo_level="COM", geo_code=CODE, year=2023, pop=2400.0, pop_20_64=1100.0,
                              age_0_2=75.0, pop_lt20=600.0),
        FamilyByTerritory(geo_level="COM", geo_code=CODE, year=2023, total_families=500.0,
                          families_0_children=140.0, single_parent_families=125.0),
    ])
    db.commit()
    db.close()
    try:
        yield
    finally:
        db = SessionLocal()
        nettoyer()
        db.close()


def test_caf_de_bout_en_bout_avec_denominateurs_2023(base_caf):
    r = caf.get("COM", CODE)
    assert r["denominators"]["families_with_children"] == 360.0    # 500 familles - 140 sans enfant
    d = r["caf_data"][2024]
    assert (d["households_covered_rate"], d["aah_rate"], d["af_families_rate"]) == (40.0, 2.0, 25.0)


# ------------------------------------------------------------- immigration
imm = ImmigrationService()

IMMIGRATION = {
    "population": 1000, "imm": 120, "imm_women": 65, "nonimm": 880, "foreign": 80, "french": 920,
    "foreign_lt15": 12, "french_lt15": 158, "imm_ge55": 30, "nonimm_ge55": 270,
    "imm_employed_15p": 60, "imm_unemployed_15p": 15, "nonimm_employed_15p": 400, "nonimm_unemployed_15p": 40,
    "imm_25_54": 70, "imm_employed_25_54": 49, "imm_women_25_54": 35, "imm_women_employed_25_54": 21,
    "imm_women_homemakers_25_54": 7,
    "nonimm_25_54": 300, "nonimm_employed_25_54": 255, "nonimm_women_25_54": 150, "nonimm_women_employed_25_54": 120,
    "nonimm_women_homemakers_25_54": 6,
    **{f"imm_pcs{i}": v for i, v in zip("123456", (1, 4, 6, 9, 18, 22))},          # somme 60
    **{f"nonimm_pcs{i}": v for i, v in zip("123456", (8, 24, 72, 96, 100, 100))},  # somme 400
    "foreign_employed_15p": 40, "foreign_unemployed_15p": 10, "french_employed_15p": 420,
    "french_unemployed_15p": 45,
}


@pytest.fixture
def d_imm():
    return imm.year_data(ImmigrationByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                                **{k: float(v) for k, v in IMMIGRATION.items()}))


def test_immigration_parts_dans_la_population(d_imm):
    assert d_imm["immigrant_rate"] == 12.0                     # 120 / 1 000
    assert d_imm["foreigner_rate"] == 8.0
    assert d_imm["immigrant_women_share"] == 54.17             # 65 / 120
    assert d_imm["foreign_lt15_rate"] == 7.06                  # 12 / (12 + 158)
    assert d_imm["immigrant_share_ge55"] == 10.0               # 30 / (30 + 270)
    assert (d_imm["imm_ge55_share"], d_imm["nonimm_ge55_share"]) == (25.0, 30.68)


def test_immigration_chomage_sur_les_actifs(d_imm):
    # 15 / (60 + 15) actifs, et non 15 / 120 immigrés
    assert (d_imm["imm_unemployment_rate"], d_imm["nonimm_unemployment_rate"]) == (20.0, 9.09)
    assert (d_imm["foreign_unemployment_rate"], d_imm["french_unemployment_rate"]) == (20.0, 9.68)


def test_immigration_emploi_des_25_54_ans(d_imm):
    assert (d_imm["imm_employment_rate_25_54"], d_imm["nonimm_employment_rate_25_54"]) == (70.0, 85.0)
    assert (d_imm["imm_women_employment_rate_25_54"], d_imm["nonimm_women_employment_rate_25_54"]) == (60.0, 80.0)
    assert (d_imm["imm_women_homemakers_rate_25_54"], d_imm["nonimm_women_homemakers_rate_25_54"]) == (20.0, 4.0)


def test_immigration_ouvriers_et_employes_parmi_les_actifs_occupes(d_imm):
    assert (d_imm["imm_workers_employees_share"], d_imm["nonimm_workers_employees_share"]) == (66.67, 50.0)


# ----------------------------------------------- complémentaire santé solidaire
c2s = HealthInsuranceService()

ASSURES = {"insured": 2000, "c2s_free": 200, "c2s_paid": 60,
           "insured_lt18": 500, "c2s_free_lt18": 80, "insured_18_24": 200, "c2s_free_18_24": 30,
           "insured_25_49": 700, "c2s_free_25_49": 60, "insured_50_59": 250, "c2s_free_50_59": 15,
           "insured_60_74": 250, "insured_ge75": 100, "c2s_free_ge60": 15,
           "c2s_free_women": 110, "c2s_free_men": 90}


def test_c2s_taux_par_age_sur_assures_du_meme_age():
    d = c2s.year_data(HealthInsuranceByTerritory(geo_level="COM", geo_code=CODE, year=2025,
                                                 **{k: float(v) for k, v in ASSURES.items()}))
    assert (d["c2s_free_rate"], d["c2s_paid_rate"], d["c2s_rate"]) == (10.0, 3.0, 13.0)
    assert d["c2s_free_lt18_rate"] == 16.0                     # 80 / 500
    assert d["c2s_free_18_24_rate"] == 15.0
    assert d["c2s_free_25_49_rate"] == 8.57
    assert d["c2s_free_50_59_rate"] == 6.0
    assert d["c2s_free_ge60_rate"] == 4.29                     # 15 / (250 + 100)
    assert d["c2s_free_women_share"] == 55.0                   # 110 / (110 + 90)


# ------------------------------------------------------------------ ménages
men = HouseholdService()

MENAGES = {
    "households": 1000, "household_population": 2150,
    "one_person": 380, "men_alone": 160, "women_alone": 220, "other_without_family": 40, "with_family": 580,
    "single_parent": 90, "couple_without_children": 250, "couple_with_children": 240,
    **{f"pcs_{p}": v for p, v in zip(PCS, (10, 50, 120, 150, 130, 120, 350, 70))},   # somme 1 000
}
SEULS = {"15_24": (250, 25), "25_39": (400, 60), "40_54": (450, 54), "55_64": (300, 45), "65_79": (350, 105),
         "80_plus": (100, 50)}  # (population des ménages, personnes seules)
for a, (p, s) in SEULS.items():
    MENAGES[f"household_population_{a}"], MENAGES[f"living_alone_{a}"] = p, s


@pytest.fixture
def d_men():
    return men._year_data(HouseholdByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                               **{k: float(v) for k, v in MENAGES.items()}))


def test_menages_jeu_couvre_tous_les_champs():
    assert set(HH_FIELDS) <= set(MENAGES)


def test_menages_taille_moyenne_et_composition(d_men):
    assert d_men["average_household_size"] == 2.15            # 2 150 / 1 000
    attendus = {"one_person": 38.0, "men_alone": 16.0, "women_alone": 22.0, "other_without_family": 4.0,
                "with_family": 58.0, "single_parent": 9.0, "couple_without_children": 25.0,
                "couple_with_children": 24.0}
    assert {t: d_men[f"{t}_percentage"] for t in HOUSEHOLD_TYPES} == attendus
    assert abs(sum(d_men[f"pcs_{p}_percentage"] for p in PCS) - 100) < 0.05


def test_menages_personnes_seules_par_age(d_men):
    attendus = {"15_24": 10.0, "25_39": 15.0, "40_54": 12.0, "55_64": 15.0, "65_79": 30.0, "80_plus": 50.0}
    assert {a: d_men[f"living_alone_rate_{a}"] for a in HH_AGES} == attendus
    assert d_men["living_alone"] == 339.0
    assert d_men["living_alone_rate_15_plus"] == 18.32         # 339 / 1 850
    assert d_men["living_alone_65_plus"] == 155.0
    assert d_men["living_alone_rate_65_plus"] == 34.44         # 155 / 450


def test_menages_zero_menage():
    d = men._year_data(HouseholdByTerritory(geo_level="COM", geo_code=CODE, year=2023, households=0.0,
                                            household_population=10.0))
    assert d["average_household_size"] is None and d["one_person_percentage"] is None


# ------------------------------------------------- secret statistique : pas de somme partielle
@pytest.mark.parametrize("secret, indicateurs", [
    ("french_lt15", ["foreign_lt15_rate"]),                              # dénominateur étrangers + Français
    ("nonimm_ge55", ["immigrant_share_ge55"]),
    ("imm_employed_15p", ["imm_unemployment_rate"]),                     # actifs = occupés + chômeurs
    ("french_employed_15p", ["french_unemployment_rate"]),
    ("imm_pcs1", ["imm_workers_employees_share"]),                       # dénominateur des six PCS
    ("imm_pcs6", ["imm_workers_employees_share"]),                       # numérateur employés + ouvriers
])
def test_immigration_composante_secrete_donne_indicateur_vide(secret, indicateurs):
    valeurs = {k: float(v) for k, v in IMMIGRATION.items()} | {secret: None}
    d = imm.year_data(ImmigrationByTerritory(geo_level="COM", geo_code=CODE, year=2023, **valeurs))
    assert {i: d[i] for i in indicateurs} == dict.fromkeys(indicateurs)


@pytest.mark.parametrize("secret, indicateur", [
    ("c2s_paid", "c2s_rate"), ("insured_ge75", "c2s_free_ge60_rate"), ("c2s_free_men", "c2s_free_women_share"),
])
def test_c2s_composante_secrete_donne_indicateur_vide(secret, indicateur):
    valeurs = {k: float(v) for k, v in ASSURES.items()} | {secret: None}
    d = c2s.year_data(HealthInsuranceByTerritory(geo_level="COM", geo_code=CODE, year=2025, **valeurs))
    assert d[indicateur] is None
