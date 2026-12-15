"""
Formules des indicateurs d'éducation et de petite enfance : scolarisation et diplômes (EducationTrainingService),
âge à l'entrée en 6e (SixthGradeService) et offre d'accueil du jeune enfant (ChildcareOfferService).

Test 5 de AUDIT.md (« Véracité des données », couche B). Lignes synthétiques ; chaque indicateur est comparé à
une valeur calculée À LA MAIN. Dénominateurs volontairement différents : population de chaque tranche d'âge pour
la scolarisation, population de 15 ans ou plus non scolarisée (4 000, 1 900 hommes, 2 100 femmes) pour les
diplômes, élèves de chaque groupe pour la 6e, places totales pour l'offre d'accueil.

Sans base : les lignes ne sont jamais ajoutées à une session.
"""
import pytest

from app.models import ChildcareByTerritory, EducationByTerritory, SixthGradeAgeByTerritory
from app.services.childcare_offer_service import ChildcareOfferService
from app.services.education_training_service import (AGES, COUNT_FIELDS, DIPLOMA_LEVELS,
                                                      EducationTrainingService)
from app.services.schools_service import SixthGradeService

CODE = "99001"

# --------------------------------------------------------- scolarisation et diplômes
SCOLARISATION = {  # âge -> (population, scolarisés)
    "2_5": (200, 150), "6_10": (250, 248), "11_14": (200, 199), "15_17": (150, 141), "18_24": (300, 150),
    "25_29": (200, 20), "30_plus": (5000, 50),
    "2": (50, 10), "3_5": (150, 140),
    "15_17_men": (75, 69), "15_17_women": (75, 72), "18_24_men": (150, 66), "18_24_women": (150, 84),
}
DIPLOMES = {"non_enrolled_15_plus": 4000, "no_diploma": 800, "bepc": 200, "cap_bep": 1000, "bac": 800,
            "higher_education": 1200, "bac2": 480, "bac3_4": 400, "bac5_plus": 320, "bac3_plus": 720,
            "non_enrolled_15_plus_men": 1900, "no_diploma_men": 380, "higher_education_men": 532,
            "non_enrolled_15_plus_women": 2100, "no_diploma_women": 420, "higher_education_women": 668}


def _education():
    c = dict(DIPLOMES)
    for a, (pop, scol) in SCOLARISATION.items():
        c[f"pop_{a}"], c[f"enrolled_{a}"] = pop, scol
    return {k: float(v) for k, v in c.items()}


EDUCATION = _education()


@pytest.fixture
def d_edu():
    return EducationTrainingService().year_data(EducationByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                                                     **EDUCATION))


def test_jeu_education_couvre_tous_les_champs():
    assert set(COUNT_FIELDS) <= set(EDUCATION)


def test_scolarisation_par_tranche_d_age(d_edu):
    attendus = {"2_5": 75.0, "6_10": 99.2, "11_14": 99.5, "15_17": 94.0, "18_24": 50.0, "25_29": 10.0,
                "30_plus": 1.0}
    assert {a: d_edu[f"schooling_rate_{a}"] for a in AGES} == attendus
    assert (d_edu["schooling_rate_2"], d_edu["schooling_rate_3_5"]) == (20.0, 93.33)


def test_scolarisation_par_sexe_sur_la_population_du_meme_sexe(d_edu):
    assert (d_edu["schooling_rate_15_17_men"], d_edu["schooling_rate_15_17_women"]) == (92.0, 96.0)
    assert (d_edu["schooling_rate_18_24_men"], d_edu["schooling_rate_18_24_women"]) == (44.0, 56.0)
    assert (d_edu["not_enrolled_15_17"], d_edu["not_enrolled_18_24"]) == (9.0, 150.0)


def test_diplomes_sur_la_population_non_scolarisee(d_edu):
    attendus = {"no_diploma": 20.0, "bepc": 5.0, "cap_bep": 25.0, "bac": 20.0, "higher_education": 30.0,
                "bac2": 12.0, "bac3_4": 10.0, "bac5_plus": 8.0, "bac3_plus": 18.0}
    assert {lvl: d_edu[f"{lvl}_percentage"] for lvl in DIPLOMA_LEVELS} == attendus
    # Les cinq niveaux principaux se partagent la population non scolarisée
    assert sum(attendus[k] for k in ("no_diploma", "bepc", "cap_bep", "bac", "higher_education")) == 100.0
    assert (d_edu["low_qualification"], d_edu["low_qualification_percentage"]) == (1000.0, 25.0)


def test_diplomes_par_sexe(d_edu):
    assert (d_edu["no_diploma_percentage_men"], d_edu["no_diploma_percentage_women"]) == (20.0, 20.0)
    assert d_edu["higher_education_percentage_men"] == 28.0    # 532 / 1 900
    assert d_edu["higher_education_percentage_women"] == 31.81 # 668 / 2 100 (sur 4 000 : 16,7 %)


def test_education_indicateurs_d_evolution_et_valeurs_absentes(d_edu):
    assert not [m for m in EducationTrainingService.EVOLUTION_METRICS if d_edu.get(m) is None]
    d = EducationTrainingService().year_data(EducationByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                                                  **{**EDUCATION, "pop_18_24": 0.0,
                                                                     "enrolled_15_17": None}))
    assert d["schooling_rate_18_24"] is None and d["not_enrolled_15_17"] is None


# --------------------------------------------------------- âge à l'entrée en 6e
SIXIEME = {  # groupe -> (élèves, à l'heure, en avance, en retard)
    "total": (200, 160, 4, 36), "girls": (100, 84, 2, 14), "boys": (100, 76, 2, 22),
    "public": (150, 118, 2, 30), "private": (50, 42, 2, 6),
}


def test_retard_a_l_entree_en_6e_sur_les_eleves_de_chaque_groupe():
    valeurs = {f"{m}_{g}": float(v) for g, t in SIXIEME.items()
               for m, v in zip(("pupils", "on_time", "early", "late"), t)}
    d = SixthGradeService().year_data(SixthGradeAgeByTerritory(geo_level="COM", geo_code=CODE, year=2024, **valeurs))
    assert (d["late_rate"], d["early_rate"], d["on_time_rate"]) == (18.0, 2.0, 80.0)
    assert (d["late_rate_girls"], d["late_rate_boys"]) == (14.0, 22.0)
    assert (d["late_rate_public"], d["late_rate_private"]) == (20.0, 12.0)   # 30 / 150 ; 6 / 50


# --------------------------------------------------------- accueil du jeune enfant
PLACES = {"eaje_psu": 40, "eaje_hors_psu": 10, "eaje": 50, "preschool": 5, "childminder": 60, "home_care": 5,
          "individual": 65, "total": 120}  # EAJE + préscolarisation + individuel = 120


def ligne_accueil(source="cnaf_detail", **overrides):
    valeurs = {f"places_{k}": float(v) for k, v in PLACES.items()} | {"rate_global": 60.0}
    return ChildcareByTerritory(geo_level="COM", geo_code=CODE, year=2022, source=source, **{**valeurs, **overrides})


def test_offre_d_accueil_repartition_des_places():
    d = ChildcareOfferService().year_data(ligne_accueil())
    attendus = {"eaje": 41.67, "eaje_psu": 33.33, "eaje_hors_psu": 8.33, "preschool": 4.17, "childminder": 50.0,
                "home_care": 4.17, "individual": 54.17}
    assert {m: d[f"places_{m}_share"] for m in attendus} == attendus
    assert d["detailed"] is True


def test_enfants_de_moins_de_3_ans_deduits_du_taux_de_couverture():
    # 120 places pour un taux de couverture de 60 places pour 100 enfants → 200 enfants
    assert ChildcareOfferService().year_data(ligne_accueil())["children_under3_estimate"] == 200
    assert ChildcareOfferService().year_data(ligne_accueil(rate_global=0.0))["children_under3_estimate"] is None
    assert ChildcareOfferService().year_data(ligne_accueil(source="cnaf_total"))["detailed"] is False


def test_brevet_secret_pas_de_faible_qualification():
    d = EducationTrainingService().year_data(EducationByTerritory(geo_level="COM", geo_code=CODE, year=2023,
                                                                  **(EDUCATION | {"bepc": None})))
    assert d["low_qualification"] is None and d["low_qualification_percentage"] is None
