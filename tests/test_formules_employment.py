"""
Formules des indicateurs emploi et activité : EmploymentActivityService.year_data
(app/services/employment_activity_service.py).

Test 5 de AUDIT.md (« Véracité des données », couche B), thème emploi : une ligne EmploymentByTerritory
synthétique aux effectifs ronds et cohérents, et chaque indicateur comparé à une valeur calculée À LA MAIN (jamais
via pct). Les dénominateurs sont volontairement différents : population 15-64 ans 1 000, actifs 750, actifs par
diplôme 750, emplois au lieu de travail 800, salariés au lieu de travail 700, actifs occupés navetteurs 640,
salariés résidents 600, salariés résidents de 15-64 ans 560… Un taux calculé sur le mauvais total fait échouer
le test.

Sans base : la ligne n'est jamais ajoutée à une session.
"""
import math

import pytest

from app.models import EmploymentByTerritory
from app.services.employment_activity_service import (
    AGES,
    COMMUTES,
    COUNT_FIELDS,
    DIPLOMAS,
    INACTIVE,
    PCS,
    SECTORS,
    SEXES,
    WORK_AREAS,
    EmploymentActivityService,
)

svc = EmploymentActivityService()

# (âge, sexe) -> (population, actifs, actifs occupés, chômeurs) ; hommes + femmes = ensemble, et les trois
# tranches d'âge 15-24, 25-54, 55-64 somment à 15-64.
ACTIVITE = {
    ("15_64", ""): (1000, 750, 660, 90), ("15_64", "_men"): (500, 400, 350, 50),
    ("15_64", "_women"): (500, 350, 310, 40),
    ("15_24", ""): (200, 80, 60, 20), ("15_24", "_men"): (100, 45, 35, 10), ("15_24", "_women"): (100, 35, 25, 10),
    ("25_54", ""): (600, 540, 480, 60), ("25_54", "_men"): (300, 280, 250, 30),
    ("25_54", "_women"): (300, 260, 230, 30),
    ("55_64", ""): (200, 130, 120, 10), ("55_64", "_men"): (100, 75, 65, 10), ("55_64", "_women"): (100, 55, 55, 0),
}
INACTIFS = {  # retraités, étudiants, au foyer, autres : somme = population - actifs
    "": (40, 120, 30, 60), "_men": (20, 60, 0, 20), "_women": (20, 60, 30, 40),
}
DIPLOMES = {  # actifs, chômeurs (somme des actifs = 750)
    "no_diploma": (100, 25), "bepc": (50, 10), "cap_bep": (200, 30), "bac": (150, 15), "bac2": (100, 8),
    "bac3_4": (80, 4), "bac5_plus": (70, 2),
}
PCS_ACT = {"1": (20, 20), "2": (60, 57), "3": (150, 144), "4": (200, 186), "5": (180, 162), "6": (140, 119)}
RESIDENTS = {  # actifs occupés au lieu de résidence (15 ans ou plus), par sexe
    "": dict(res_workers=660, res_salaried=600, res_non_salaried=60, res_permanent=510, res_fixed_term=90,
             res_part_time=120, res_salaried_part_time=108),
    "_men": dict(res_workers=350, res_salaried=315, res_non_salaried=35, res_permanent=280, res_fixed_term=35,
                 res_part_time=35, res_salaried_part_time=28),
    "_women": dict(res_workers=310, res_salaried=285, res_non_salaried=25, res_permanent=230, res_fixed_term=55,
                   res_part_time=85, res_salaried_part_time=80),
}


def _counts():
    c = {}
    for (a, s), (pop, act, emp, chom) in ACTIVITE.items():
        c.update({f"pop_{a}{s}": pop, f"active_{a}{s}": act, f"employed_{a}{s}": emp, f"unemployed_{a}{s}": chom})
    for s, valeurs in INACTIFS.items():
        c.update({f"{p}_15_64{s}": v for p, v in zip(INACTIVE, valeurs)})
    for dip, (act, chom) in DIPLOMES.items():
        c.update({f"active_{dip}": act, f"unemployed_{dip}": chom})
    for p, (act, emp) in PCS_ACT.items():
        c.update({f"active_pcs_{p}": act, f"employed_pcs_{p}": emp})
    c.update(employed_15_plus=640, jobs=800, jobs_salaried=700, jobs_non_salaried=100,
             jobs_salaried_part_time=140, jobs_women=400,
             jobs_agriculture=20, jobs_industry=120, jobs_construction=60, jobs_trade_services=400,
             jobs_public_services=200)
    # Navettes : 640 actifs occupés ; deux-roues (32) = vélo (16) + deux-roues motorisé (16)
    c.update(workers=640, work_in_commune=160, work_other_commune_dep=320, work_other_dep_region=96,
             work_other_region=48, work_abroad_overseas=16,
             commute_none=32, commute_walk=64, commute_bike=16, commute_two_wheels=32, commute_car=384,
             commute_public=128)
    for s, champs in RESIDENTS.items():
        c.update({f"{k}{s}": v for k, v in champs.items()})
    # Salariés résidents par âge : 15-64 ans = 560 (≠ 600 salariés de 15 ans ou plus)
    for a in AGES:
        for s in SEXES:
            c[f"res_salaried_{a}{s}"], c[f"res_salaried_part_time_{a}{s}"] = 200, 30
    c["res_salaried_15_64"], c["res_salaried_part_time_15_64"] = 560, 98
    return {k: float(v) for k, v in c.items()}


COUNTS = _counts()


def row(**overrides):
    return EmploymentByTerritory(geo_level="COM", geo_code="99001", year=2023, **{**COUNTS, **overrides})


@pytest.fixture
def d():
    return svc.year_data(row())


def test_jeu_de_test_couvre_tous_les_champs():
    # Garde-fou : un champ ajouté au service sans valeur ici ferait passer le test sans rien vérifier.
    assert set(COUNT_FIELDS) <= set(COUNTS)


def test_effectifs_recopies_tels_quels(d):
    assert all(d[f] == COUNTS[f] for f in COUNT_FIELDS)


@pytest.mark.parametrize("s, activite, emploi, chomage", [
    ("", 75.0, 66.0, 12.0),             # 750/1 000, 660/1 000, 90/750 (sur la population : 9 %)
    ("_men", 80.0, 70.0, 12.5),         # 400/500, 350/500, 50/400
    ("_women", 70.0, 62.0, 11.43),      # 350/500, 310/500, 40/350
])
def test_activite_emploi_chomage_15_64(d, s, activite, emploi, chomage):
    assert d[f"activity_rate_15_64{s}"] == activite
    assert d[f"employment_rate_15_64{s}"] == emploi
    assert d[f"unemployment_rate_15_64{s}"] == chomage


@pytest.mark.parametrize("a, activite, emploi, chomage", [
    ("15_24", 40.0, 30.0, 25.0),        # 80/200, 60/200, 20/80
    ("25_54", 90.0, 80.0, 11.11),       # 540/600, 480/600, 60/540
    ("55_64", 65.0, 60.0, 7.69),        # 130/200, 120/200, 10/130
])
def test_activite_emploi_chomage_par_age(d, a, activite, emploi, chomage):
    assert (d[f"activity_rate_{a}"], d[f"employment_rate_{a}"], d[f"unemployment_rate_{a}"]) == \
        (activite, emploi, chomage)


def test_vrai_zero_de_chomage(d):
    # Femmes 55-64 ans : 0 chômeur sur 55 actifs → 0 %, pas une valeur vide.
    assert d["unemployment_rate_55_64_women"] == 0.0


def test_ecarts_femmes_hommes_en_points(d):
    assert d["employment_gap_women_men"] == -8.0     # 62 - 70
    assert d["activity_gap_women_men"] == -10.0      # 70 - 80


@pytest.mark.parametrize("s, inactifs, taux, inactivite, chomeurs_pop", [
    ("", 250.0, (4.0, 12.0, 3.0, 6.0), 25.0, 9.0),
    ("_men", 100.0, (4.0, 12.0, 0.0, 4.0), 20.0, 10.0),
    ("_women", 150.0, (4.0, 12.0, 6.0, 8.0), 30.0, 8.0),
])
def test_inactivite_sur_population_15_64(d, s, inactifs, taux, inactivite, chomeurs_pop):
    assert d[f"inactive_15_64{s}"] == inactifs                      # population - actifs
    assert tuple(d[f"{p}_rate_15_64{s}"] for p in INACTIVE) == taux
    assert d[f"inactivity_rate_15_64{s}"] == inactivite
    assert d[f"unemployed_pop_rate_15_64{s}"] == chomeurs_pop
    # Décomposition de la population 15-64 ans : en emploi + chômeurs + inactifs = 100 %
    assert math.isclose(d[f"employment_rate_15_64{s}"] + chomeurs_pop + inactivite, 100.0)
    assert math.isclose(sum(taux), inactivite)


def test_chomage_selon_le_diplome(d):
    attendus = {"no_diploma": 25.0, "bepc": 20.0, "cap_bep": 15.0, "bac": 10.0, "bac2": 8.0, "bac3_4": 5.0,
                "bac5_plus": 2.86}
    assert {k: d[f"unemployment_rate_{k}"] for k in DIPLOMAS} == attendus
    assert d["unemployment_rate_low_qualified"] == 23.33       # (25 + 10) / (100 + 50)
    assert d["unemployment_rate_higher_education"] == 5.6      # (8 + 4 + 2) / (100 + 80 + 70)


def test_categories_socioprofessionnelles(d):
    # Part des actifs : sur les 750 actifs des six PCS ; chômage : (actifs - actifs occupés) / actifs
    parts = {"1": 2.67, "2": 8.0, "3": 20.0, "4": 26.67, "5": 24.0, "6": 18.67}
    chomage = {"1": 0.0, "2": 5.0, "3": 4.0, "4": 7.0, "5": 10.0, "6": 15.0}
    assert {p: d[f"pcs_{p}_active_percentage"] for p in PCS} == parts
    assert {p: d[f"unemployment_rate_pcs_{p}"] for p in PCS} == chomage


def test_emploi_au_lieu_de_travail(d):
    assert d["employment_concentration"] == 125.0              # 800 emplois / 640 actifs occupés résidents
    assert d["salaried_percentage"] == 87.5                    # 700 / 800
    assert d["part_time_salaried_percentage"] == 20.0          # 140 / 700 salariés (sur les emplois : 17,5)
    assert d["women_jobs_percentage"] == 50.0                  # 400 / 800
    assert {k: d[f"jobs_{k}_percentage"] for k in SECTORS} == {
        "agriculture": 2.5, "industry": 15.0, "construction": 7.5, "trade_services": 50.0, "public_services": 25.0}


def test_lieu_de_travail(d):
    assert {w: d[f"work_{w}_percentage"] for w in WORK_AREAS} == {
        "in_commune": 25.0, "other_commune_dep": 50.0, "other_dep_region": 15.0, "other_region": 7.5,
        "abroad_overseas": 2.5}
    assert d["work_outside_commune_percentage"] == 75.0        # (320 + 96 + 48 + 16) / 640


def test_modes_de_transport_velo_inclus_dans_deux_roues(d):
    # Total = 640 sans le vélo, déjà compté dans les deux-roues (avec le vélo : 656 et des parts fausses).
    attendus = {"none": 5.0, "walk": 10.0, "bike": 2.5, "two_wheels": 5.0, "car": 60.0, "public": 20.0}
    assert {m: d[f"commute_{m}_percentage"] for m in COMMUTES} == attendus
    assert sum(v for m, v in attendus.items() if m != "bike") == 100.0


@pytest.mark.parametrize("s, cdd, cdi, non_salaries, temps_partiel, salaries_temps_partiel", [
    ("", 15.0, 85.0, 9.09, 18.18, 18.0),           # 90/600, 510/600, 60/660, 120/660, 108/600
    ("_men", 11.11, 88.89, 10.0, 10.0, 8.89),      # 35/315, 280/315, 35/350, 35/350, 28/315
    ("_women", 19.3, 80.7, 8.06, 27.42, 28.07),    # 55/285, 230/285, 25/310, 85/310, 80/285
])
def test_conditions_d_emploi_des_habitants(d, s, cdd, cdi, non_salaries, temps_partiel, salaries_temps_partiel):
    # Contrats : en % des salariés ; non-salariat et temps partiel : en % des actifs occupés
    assert d[f"fixed_term_percentage{s}"] == cdd
    assert d[f"permanent_percentage{s}"] == cdi
    assert d[f"non_salaried_percentage{s}"] == non_salaries
    assert d[f"part_time_percentage{s}"] == temps_partiel
    assert d[f"salaried_part_time_percentage{s}"] == salaries_temps_partiel


def test_temps_partiel_par_age_sur_salaries_du_meme_age(d):
    assert d["salaried_part_time_percentage_15_64"] == 17.5    # 98 / 560 (sur les 600 salariés : 16,33)
    assert d["salaried_part_time_percentage_25_54_women"] == 15.0


def test_ecarts_femmes_hommes_conditions_d_emploi(d):
    assert d["part_time_gap_women_men"] == 19.18               # 28,07 - 8,89
    assert d["fixed_term_gap_women_men"] == 8.19               # 19,30 - 11,11


@pytest.mark.parametrize("champs", [
    [f"pcs_{p}_active_percentage" for p in PCS],
    [f"jobs_{k}_percentage" for k in SECTORS],
    [f"work_{w}_percentage" for w in WORK_AREAS],
    [f"commute_{m}_percentage" for m in COMMUTES if m != "bike"],
    ["fixed_term_percentage", "permanent_percentage"],
])
def test_repartitions_somment_a_100(d, champs):
    assert math.isclose(sum(d[c] for c in champs), 100.0, abs_tol=0.05), champs


def test_tous_les_taux_entre_0_et_100(d):
    # Exception attendue : la concentration d'emploi (emplois pour 100 actifs occupés) dépasse 100 dans un pôle.
    taux = {k: v for k, v in d.items() if ("_rate" in k or k.endswith("_percentage")) and v is not None}
    assert taux and all(0 <= v <= 100 for v in taux.values()), {k: v for k, v in taux.items() if not 0 <= v <= 100}


def test_indicateurs_d_evolution_tous_calcules(d):
    manquants = [m for m in svc.EVOLUTION_METRICS if d.get(m) is None]
    assert not manquants, manquants


def test_population_nulle_donne_des_taux_vides():
    d = svc.year_data(row(pop_15_64=0.0, active_15_64=0.0, employed_15_64=0.0, unemployed_15_64=0.0))
    for champ in ("activity_rate_15_64", "employment_rate_15_64", "unemployment_rate_15_64",
                  "retired_rate_15_64", "inactivity_rate_15_64"):
        assert d[champ] is None, champ


def test_secret_statistique_nan_devient_none():
    d = svc.year_data(row(unemployed_15_64_women=float("nan"), active_pcs_3=None, employed_pcs_3=None))
    assert d["unemployment_rate_15_64_women"] is None
    assert d["unemployment_rate_pcs_3"] is None
    # La part d'une PCS absente est vide ; les autres restent calculées (sur le total des PCS connues : 600)
    assert d["pcs_3_active_percentage"] is None
    assert d["pcs_4_active_percentage"] == 33.33               # 200 / 600
    assert d["unemployment_rate_15_64_men"] == 12.5


def test_ligne_vide_ne_plante_pas():
    d = svc.year_data(EmploymentByTerritory(geo_level="COM", geo_code="99001", year=2023))
    assert d["activity_rate_15_64"] is None and d["employment_gap_women_men"] is None


@pytest.mark.parametrize("secret, indicateur", [
    ("active_bepc", "unemployment_rate_low_qualified"), ("unemployed_no_diploma", "unemployment_rate_low_qualified"),
    ("active_bac5_plus", "unemployment_rate_higher_education"),
    ("unemployed_bac3_4", "unemployment_rate_higher_education"),
    ("work_abroad_overseas", "work_outside_commune_percentage"),
])
def test_composante_secrete_donne_indicateur_vide(secret, indicateur):
    assert svc.year_data(row(**{secret: None}))[indicateur] is None
