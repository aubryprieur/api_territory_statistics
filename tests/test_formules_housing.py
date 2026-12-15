"""
Formules des indicateurs logement : HousingService.year_data (app/services/housing_service.py).

Test 5 de AUDIT.md (« Véracité des données », couche B) : une ligne HousingByTerritory synthétique aux effectifs
ronds, et chaque indicateur comparé à une valeur calculée À LA MAIN (jamais via pct / _ratio). Les dénominateurs
sont volontairement tous différents (logements 1 000, résidences principales 800, occ_total 760, total chauffage
700, built_known 750) : un indicateur calculé sur le mauvais total fait échouer le test.

Sans base : la ligne n'est jamais ajoutée à une session.
"""
import pytest

from app.models import HousingByTerritory
from app.services.housing_service import (
    BUILT,
    BUILT_DETAIL,
    COUNT_FIELDS,
    HEATING,
    OCCUPANCY,
    ROOMS,
    STAYS,
    TENURES,
    HousingService,
)

svc = HousingService()

COUNTS = {
    # Parc : 800 résidences principales + 80 secondaires + 120 vacants = 1 000 logements
    "dwellings": 1000.0, "dwellings_main": 800.0, "dwellings_secondary": 80.0, "dwellings_vacant": 120.0,
    "dwellings_houses": 600.0, "dwellings_apartments": 400.0,
    "main_houses": 500.0, "main_apartments": 300.0, "main_rooms": 3200.0,
    # Statut d'occupation (somme = 800) ; locataires = 200 + 120 + 40 = 360
    "main_owners": 440.0, "main_tenants_private": 200.0, "main_tenants_social": 120.0,
    "main_tenants_furnished": 40.0, "main_free": 0.0, "main_tenants": 360.0,
    # Pièces (somme = 800)
    "main_r1": 40.0, "main_r2": 80.0, "main_r3": 160.0, "main_r4": 240.0, "main_r5p": 280.0,
    # Population des ménages
    "pop_main": 1800.0, "pop_owners": 1000.0, "pop_tenants": 760.0, "pop_tenants_social": 300.0,
    # Ancienneté d'emménagement (somme = 800) et années cumulées
    "stay_lt2": 80.0, "stay_2_4": 120.0, "stay_5_9": 160.0, "stay_10_19": 200.0, "stay_20_29": 120.0,
    "stay_ge30": 120.0,
    "stay_years": 9600.0, "stay_years_owners": 8800.0, "stay_years_tenants": 2520.0, "stay_years_social": 1200.0,
    # Chauffage : total 700 (≠ 800 résidences principales)
    "heat_town_gas": 300.0, "heat_electric": 250.0, "heat_oil": 50.0, "heat_bottled_gas": 0.0, "heat_other": 100.0,
    # Voitures et stationnement (sur 800)
    "with_parking": 480.0, "cars_0": 120.0, "cars_1": 400.0, "cars_2p": 280.0,
    # Peuplement : occ_total 760 (≠ 800)
    "occ_over_severe": 8.0, "occ_over_moderate": 32.0, "occ_standard": 320.0, "occ_under_moderate": 200.0,
    "occ_under_severe": 120.0, "occ_under_very_severe": 80.0, "occ_total": 760.0,
    # Période de construction : built_known 750 (≠ 800)
    "built_before_1946": 150.0, "built_1946_1990": 350.0, "built_after_1990": 250.0,
    "built_lt1919": 100.0, "built_1919_1945": 50.0, "built_1946_1970": 150.0, "built_1971_1990": 200.0,
    "built_1991_2005": 150.0, "built_2006_plus": 100.0, "built_known": 750.0,
}


def row(**overrides):
    values = {**COUNTS, **overrides}
    return HousingByTerritory(geo_level="COM", geo_code="99001", year=2023, **values)


@pytest.fixture(scope="module")
def d():
    return svc.year_data(row())


def check(d, expected):
    assert {k: d[k] for k in expected} == expected


# ---------------------------------------------------------------- jeu de test lui-même
def test_jeu_de_test_couvre_tous_les_champs():
    # Un champ ajouté à COUNT_FIELDS sans valeur ici rendrait le test aveugle sur ses indicateurs.
    assert set(COUNTS) == set(COUNT_FIELDS)


def test_effectifs_recopies_tels_quels(d):
    assert {k: d[k] for k in COUNT_FIELDS} == COUNTS


# ---------------------------------------------------------------- parc (dénominateur : logements = 1 000)
def test_parc_sur_ensemble_des_logements(d):
    check(d, {
        "main_rate": 80.0,
        "secondary_rate": 8.0,
        "vacancy_rate": 12.0,
        "houses_percentage": 60.0,
        "apartments_percentage": 40.0,
    })


# ---------------------------------------------------------------- résidences principales (dénominateur : 800)
def test_maisons_appartements_sur_residences_principales(d):
    check(d, {"main_houses_percentage": 62.5, "main_apartments_percentage": 37.5})


def test_statut_d_occupation(d):
    check(d, {
        "owners_percentage": 55.0,
        "tenants_private_percentage": 25.0,
        "tenants_social_percentage": 15.0,
        "tenants_furnished_percentage": 5.0,
        "free_percentage": 0.0,
        "tenants_percentage": 45.0,
    })


def test_taille_des_logements(d):
    check(d, {
        "rooms_r1_percentage": 5.0,
        "rooms_r2_percentage": 10.0,
        "rooms_r3_percentage": 20.0,
        "rooms_r4_percentage": 30.0,
        "rooms_r5p_percentage": 35.0,
        "small_dwellings_percentage": 15.0,   # 1 et 2 pièces : 120 / 800
        "average_rooms": 4.0,                 # 3 200 pièces / 800
        "persons_per_dwelling": 2.25,         # 1 800 / 800
        "persons_per_dwelling_social": 2.5,   # 300 / 120 logements HLM
    })


def test_anciennete_d_emmenagement(d):
    check(d, {
        "stay_lt2_percentage": 10.0,
        "stay_2_4_percentage": 15.0,
        "stay_5_9_percentage": 20.0,
        "stay_10_19_percentage": 25.0,
        "stay_20_29_percentage": 15.0,
        "stay_ge30_percentage": 15.0,
        "recent_movers_percentage": 10.0,     # = moins de 2 ans
        "long_stay_percentage": 55.0,         # 10 ans ou plus : 440 / 800
        "average_stay": 12.0,                 # 9 600 / 800
        "average_stay_owners": 20.0,          # 8 800 / 440 propriétaires
        "average_stay_tenants": 7.0,          # 2 520 / 360 locataires
        "average_stay_social": 10.0,          # 1 200 / 120 locataires HLM
    })


def test_voitures_et_stationnement(d):
    check(d, {
        "no_car_percentage": 15.0,
        "one_car_percentage": 50.0,
        "two_cars_percentage": 35.0,
        "parking_percentage": 60.0,
    })


# ---------------------------------------------------------------- autres dénominateurs
def test_peuplement_sur_occ_total(d):
    # 760 et non 800 : un calcul sur les résidences principales donnerait 5,0 % de suroccupation.
    check(d, {
        "occ_over_severe_percentage": 1.05,         # 8 / 760
        "occ_over_moderate_percentage": 4.21,       # 32 / 760
        "occ_standard_percentage": 42.11,           # 320 / 760
        "occ_under_moderate_percentage": 26.32,     # 200 / 760
        "occ_under_severe_percentage": 15.79,       # 120 / 760
        "occ_under_very_severe_percentage": 10.53,  # 80 / 760
        "overcrowding_rate": 5.26,                  # (8 + 32) / 760
        "severe_overcrowding_rate": 1.05,
        "under_occupation_rate": 52.63,             # (200 + 120 + 80) / 760
    })


def test_chauffage_sur_total_des_combustibles(d):
    # 700 et non 800 : un calcul sur les résidences principales donnerait 6,25 % de fioul.
    check(d, {
        "heat_town_gas_percentage": 42.86,   # 300 / 700
        "heat_electric_percentage": 35.71,   # 250 / 700
        "heat_oil_percentage": 7.14,         # 50 / 700
        "heat_bottled_gas_percentage": 0.0,
        "heat_other_percentage": 14.29,      # 100 / 700
    })


def test_periode_de_construction_sur_built_known(d):
    check(d, {
        "built_before_1946_percentage": 20.0,   # 150 / 750
        "built_1946_1990_percentage": 46.67,    # 350 / 750
        "built_after_1990_percentage": 33.33,   # 250 / 750
        "built_lt1919_percentage": 13.33,
        "built_1919_1945_percentage": 6.67,
        "built_1946_1970_percentage": 20.0,
        "built_1971_1990_percentage": 26.67,
        "built_1991_2005_percentage": 20.0,
        "built_2006_plus_percentage": 13.33,
    })


# ---------------------------------------------------------------- cohérence des répartitions
@pytest.mark.parametrize("champs", [
    [f"{k}_percentage" for k in TENURES],
    [f"rooms_{k}_percentage" for k in ROOMS],
    [f"stay_{k}_percentage" for k in STAYS],
    [f"heat_{k}_percentage" for k in HEATING],
    [f"occ_{k}_percentage" for k in OCCUPANCY],
    [f"built_{k}_percentage" for k in BUILT],
    [f"built_{k}_percentage" for k in BUILT_DETAIL],
    ["no_car_percentage", "one_car_percentage", "two_cars_percentage"],
    ["main_rate", "secondary_rate", "vacancy_rate"],
], ids=["statuts", "pieces", "anciennete", "chauffage", "peuplement", "construction", "construction_detail",
        "voitures", "parc"])
def test_repartitions_somment_a_100(d, champs):
    assert sum(d[k] for k in champs) == pytest.approx(100.0, abs=0.05)


def test_tous_les_taux_entre_0_et_100(d):
    taux = {k: v for k, v in d.items() if k.endswith(("_rate", "_percentage"))}
    assert taux and all(0 <= v <= 100 for v in taux.values()), taux


def test_indicateurs_d_evolution_tous_calcules(d):
    assert [m for m in svc.EVOLUTION_METRICS if d.get(m) is None] == []


# ---------------------------------------------------------------- valeurs absentes
def test_zero_residence_principale_donne_none(d):
    z = svc.year_data(row(dwellings_main=0.0))
    assert z["owners_percentage"] is None
    assert z["average_rooms"] is None
    assert z["persons_per_dwelling"] is None
    assert z["main_rate"] == 0.0                 # 0 / 1 000 logements : vrai zéro
    assert z["vacancy_rate"] == d["vacancy_rate"]  # dénominateur différent : inchangé


def test_ligne_vide_ne_plante_pas():
    vide = svc.year_data(HousingByTerritory(geo_level="COM", geo_code="99001", year=2023))
    assert all(vide[k] is None for k in COUNT_FIELDS)
    assert all(v is None for k, v in vide.items() if k.endswith(("_rate", "_percentage")))


def test_secret_statistique_nan_devient_none():
    s = svc.year_data(row(dwellings_vacant=float("nan"), main_owners=None))
    assert s["dwellings_vacant"] is None
    assert s["vacancy_rate"] is None
    assert s["owners_percentage"] is None
    assert s["average_stay_owners"] is None   # dénominateur absent
    assert s["secondary_rate"] == 8.0         # le reste est intact


@pytest.mark.parametrize("secret, indicateur", [
    ("main_r2", "small_dwellings_percentage"), ("occ_over_moderate", "overcrowding_rate"),
    ("occ_under_very_severe", "under_occupation_rate"), ("stay_ge30", "long_stay_percentage"),
])
def test_composante_secrete_donne_indicateur_vide(secret, indicateur):
    assert svc.year_data(row(**{secret: None}))[indicateur] is None
