"""
Formules des indicateurs de population : PopulationStructureService.year_data et history
(app/services/population_structure_service.py).

Test 5 de AUDIT.md (« Véracité des données », couche B). Ligne synthétique cohérente (femmes + hommes = ensemble,
tranches d'âge = population) ; chaque indicateur est comparé à une valeur calculée À LA MAIN. Les dénominateurs
sont volontairement différents : population 1 000, 15 ans ou plus 830, habitants d'un an ou plus 980, arrivants
d'une autre commune 98, moins de 20 ans 250, 20-64 ans 540.

year_data sans base ; la série longue (history) lit la base de test (lignes créées puis supprimées).
"""
import pytest

from app.database import SessionLocal
from app.models import PopulationByTerritory, PopulationHistoryByTerritory
from app.services.population_structure_service import (
    AGES,
    CHILDHOOD,
    COUNT_FIELDS,
    MOBILITY,
    NEWCOMER_AGES,
    PCS,
    PYRAMID_GROUPS,
    PopulationStructureService,
)

svc = PopulationStructureService()

# (ensemble, femmes, hommes) par tranche d'âge ; tranches détaillées et agrégats somment chacun à la population
AGES_SEXE = {
    "lt15": (170, 80, 90), "15_24": (110, 50, 60), "25_39": (180, 90, 90), "40_54": (200, 100, 100),
    "55_64": (130, 70, 60), "65_79": (150, 85, 65), "ge80": (60, 45, 15),
    "ge65": (210, 130, 80), "lt20": (250, 120, 130), "20_64": (540, 270, 270),
}
PYRAMIDE = {  # (hommes, femmes) ; les autres tranches valent 10
    "60_64": (20, 25), "65_69": (22, 28), "70_74": (18, 22), "75_79": (15, 20), "80_84": (8, 15),
    "85_89": (5, 12), "90_94": (2, 6), "ge95": (0, 2),
}
PCS_EFFECTIFS = {"1": 10, "2": 30, "3": 90, "4": 120, "5": 130, "6": 100, "7": 230, "9": 120}  # somme = 830
MOBILITE = {"same_dwelling": 833, "same_commune": 49, "same_department": 49, "same_region": 20,
            "other_region": 15, "overseas": 4, "abroad": 10}                                  # somme = 980
ARRIVANTS = {"1_14": 20, "15_24": 25, "25_54": 40, "ge55": 13}                                # somme = 98
ENFANCE = {"0_2": 30, "3_5": 35, "6_10": 55, "11_14": 50, "15_17": 36, "18_24": 74}


def _counts():
    c = {"pop": 1000, "pop_women": 520, "pop_men": 480, "pop_15p": 830, "mig_total": 980, "mig_other_commune": 98}
    for a, (t, w, m) in AGES_SEXE.items():
        c.update({f"pop_{a}": t, f"pop_{a}_women": w, f"pop_{a}_men": m})
    for g in PYRAMID_GROUPS:
        c[f"pyr_men_{g}"], c[f"pyr_women_{g}"] = PYRAMIDE.get(g, (10, 10))
    c.update({f"pcs_{p}": v for p, v in PCS_EFFECTIFS.items()})
    c.update({f"mig_{k}": v for k, v in MOBILITE.items()})
    c.update({f"mig_other_commune_{a}": v for a, v in ARRIVANTS.items()})
    c.update({f"age_{k}": v for k, v in ENFANCE.items()})
    return {k: float(v) for k, v in c.items()}


COUNTS = _counts()


def ligne(**overrides):
    return PopulationByTerritory(geo_level="COM", geo_code="99001", year=2023, **{**COUNTS, **overrides})


@pytest.fixture
def d():
    return svc.year_data(ligne())


def test_jeu_de_test_couvre_tous_les_champs():
    assert set(COUNT_FIELDS) <= set(COUNTS)


def test_jeu_de_test_coherent():
    assert sum(AGES_SEXE[a][0] for a in AGES) == COUNTS["pop"]
    assert sum(AGES_SEXE[a][1] for a in AGES) == COUNTS["pop_women"]
    assert sum(AGES_SEXE[a][0] for a in ("lt20", "20_64", "ge65")) == COUNTS["pop"]


def test_structure_par_age_et_sexe(d):
    assert d["women_percentage"] == 52.0                       # 520 / 1 000
    assert d["age_lt15_percentage"] == 17.0                    # 170 / 1 000
    assert d["age_ge65_percentage"] == 21.0
    # Par sexe : rapporté à la population du même sexe (80 / 520, pas 80 / 1 000)
    assert d["age_lt15_percentage_women"] == 15.38
    assert d["age_40_54_percentage_men"] == 20.83              # 100 / 480
    assert d["women_ge80_percentage"] == 75.0                  # 45 / 60 : féminisation du grand âge


def test_indices_de_vieillissement_et_de_dependance(d):
    assert d["aging_index"] == 84.0                            # 210 (65+) pour 100 de moins de 20 ans (250)
    assert d["dependency_ratio"] == 85.2                       # (250 + 210) pour 100 de 20-64 ans (540)


def test_reperes_vieillissement_par_tranches_de_5_ans(d):
    assert d["pop_ge60"] == 255.0                              # 60-64 (20 + 25) + 65 ans ou plus (210)
    assert d["pop_60_74"] == 135.0                             # 45 + 50 + 40
    assert d["pop_ge75"] == 85.0                               # 35 + 23 + 17 + 8 + 2
    assert d["pop_ge85"] == 27.0                               # 17 + 8 + 2
    assert d["youth_index"] == 98.0                            # 250 / 255
    assert d["elderly_generations_index"] == 158.8             # 135 / 85
    assert d["caregiver_ratio"] == 4.8                         # 130 personnes de 55-64 ans / 27 de 85 ans ou +


def test_pyramide_et_enfance_en_pourcentage_de_la_population(d):
    assert d["pyr_women_60_64_percentage"] == 2.5              # 25 / 1 000
    assert d["pyr_women_ge95_percentage"] == 0.2
    assert d["age_0_2_percentage"] == 3.0
    assert d["age_18_24_percentage"] == 7.4


def test_categories_socioprofessionnelles_sur_15_ans_ou_plus(d):
    assert d["pcs_3_percentage"] == 10.84                      # 90 / 830 (sur la population : 9 %)
    assert d["pcs_7_percentage"] == 27.71                      # 230 / 830
    assert d["working_class_percentage"] == 27.71              # (130 + 100) / 830
    assert d["upper_to_working_class_ratio"] == 91.3           # (90 + 120) pour 100 (130 + 100)
    assert abs(sum(d[f"pcs_{p}_percentage"] for p in PCS) - 100) < 0.05


def test_mobilite_residentielle_sur_habitants_d_un_an_ou_plus(d):
    assert d["same_dwelling_percentage"] == 85.0               # 833 / 980 (sur la population : 83,3 %)
    assert d["moved_within_commune_percentage"] == 5.0
    assert d["newcomers_percentage"] == 10.0                   # 98 / 980
    assert d["from_abroad_percentage"] == 1.02                 # 10 / 980
    assert abs(sum(d[f"mobility_{k}_percentage"] for k in MOBILITY) - 100) < 0.05


def test_nouveaux_arrivants_par_age(d):
    attendus = {"1_14": 20.41, "15_24": 25.51, "25_54": 40.82, "ge55": 13.27}   # sur 98 arrivants
    assert {a: d[f"newcomers_{a}_percentage"] for a in NEWCOMER_AGES} == attendus


def test_tous_les_taux_entre_0_et_100(d):
    taux = {k: v for k, v in d.items() if k.endswith(("_percentage", "_percentage_women", "_percentage_men"))}
    assert taux and all(0 <= v <= 100 for v in taux.values())


def test_indicateurs_d_evolution_tous_calcules(d):
    assert not [m for m in svc.EVOLUTION_METRICS if d.get(m) is None]
    assert set(f"age_{k}_percentage" for k in CHILDHOOD) <= set(d)


def test_pyramide_absente_avant_2023():
    vides = {f"pyr_{s}_{g}": None for s in ("men", "women") for g in PYRAMID_GROUPS}
    d = svc.year_data(ligne(**vides))
    assert d["pop_ge60"] is None and d["youth_index"] is None and d["caregiver_ratio"] is None
    assert d["aging_index"] == 84.0                            # le reste n'est pas abîmé


def test_population_nulle_et_secret():
    d = svc.year_data(ligne(pop=0.0, pop_15p=None, mig_total=float("nan")))
    assert d["women_percentage"] is None and d["pcs_3_percentage"] is None and d["newcomers_percentage"] is None


# ------------------------------------------------------------- série longue
CODE = "99001"


@pytest.fixture
def historique():
    db = SessionLocal()

    def nettoyer():
        db.query(PopulationHistoryByTerritory).filter(PopulationHistoryByTerritory.geo_code == CODE) \
            .delete(synchronize_session=False)
        db.commit()

    nettoyer()
    db.add_all([
        PopulationHistoryByTerritory(geo_level="COM", geo_code=CODE, year=1990, population=800.0, area_km2=12.5,
                                     dwellings=400.0, dwellings_main=320.0, dwellings_vacant=40.0,
                                     households_population=784.0),
        PopulationHistoryByTerritory(geo_level="COM", geo_code=CODE, year=1999, population=900.0, births=90.0,
                                     deaths=45.0, area_km2=12.5, dwellings=450.0, dwellings_main=375.0,
                                     dwellings_vacant=45.0, households_population=870.0),
    ])
    db.commit()
    try:
        yield svc.history("COM", CODE)
    finally:
        nettoyer()
        db.close()


def test_serie_longue_recensements(historique):
    r90, r99 = historique["censuses"]
    assert historique["area_km2"] == 12.5
    assert r99["index_base_100"] == 112.5                      # 900 / 800
    assert r99["density"] == 72.0                              # 900 / 12,5
    assert r99["vacancy_rate"] == 10.0                         # 45 / 450
    assert r90["persons_per_dwelling"] == 2.45                 # 784 / 320


def test_serie_longue_periode_et_soldes(historique):
    (p,) = historique["periods"]
    # Dates exactes des recensements : 5 mars 1990 → 8 mars 1999 = 3 290 jours
    annees = 3290 / 365.25
    assert p["years"] == round(annees, 2) == 9.01
    tvam = ((900 / 800) ** (1 / annees) - 1) * 100
    pop_moyenne = (800 + 900) / 2
    taux_naturel = (90 - 45) / (pop_moyenne * annees) * 100
    assert p["population_change"] == 100
    assert p["annual_growth_rate"] == round(tvam, 2) == 1.32
    assert p["natural_balance"] == 45 and p["migration_balance"] == 55      # 100 - 45 : solde apparent
    assert p["annual_natural_rate"] == round(taux_naturel, 2) == 0.59
    assert p["annual_migration_rate"] == round(tvam - taux_naturel, 2)
    assert p["birth_rate"] == 11.8                             # 90 / (850 × 9,01) × 1 000
    assert p["death_rate"] == 5.9
