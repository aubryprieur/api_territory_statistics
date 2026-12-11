"""
Formules des indicateurs familles : FamilyService._year_data et _calculate_evolution (app/services/family_service.py).

Test 5 de AUDIT.md (« Véracité des données », couche B), thème familles : une ligne FamilyByTerritory synthétique
aux effectifs ronds, et chaque indicateur comparé à une valeur calculée À LA MAIN (jamais via _pct). Les
dénominateurs sont volontairement tous différents : ensemble des familles 1 000, familles monoparentales 150,
couples avec enfant(s) 400, enfants de moins de 2 ans 200, enfants de 2 à 5 ans 500. Un taux calculé sur le
mauvais total fait échouer le test.

Sans base : la ligne n'est jamais ajoutée à une session.
"""
import math

import pytest

from app.models import FamilyByTerritory
from app.services.family_service import CHILD_AGES, COUNT_FIELDS, EVOLUTION_METRICS, PARENT_TYPES, FamilyService

svc = FamilyService()

LT2 = {  # enfants de moins de 2 ans, total 200
    "father_employed": 2.0, "father_not_employed": 1.0, "mother_employed": 6.0, "mother_not_employed": 11.0,
    "couple_both_employed": 120.0, "couple_man_only_employed": 40.0, "couple_woman_only_employed": 10.0,
    "couple_none_employed": 10.0,
}
DE2A5 = {  # enfants de 2 à 5 ans, total 500
    "father_employed": 10.0, "father_not_employed": 5.0, "mother_employed": 40.0, "mother_not_employed": 45.0,
    "couple_both_employed": 280.0, "couple_man_only_employed": 80.0, "couple_woman_only_employed": 20.0,
    "couple_none_employed": 20.0,
}

COUNTS = {
    # Structure : 400 couples avec enfant(s) + 450 sans enfant + 150 monoparentales = 1 000 familles
    "total_families": 1000.0, "couples_with_children": 400.0, "couples_without_children": 450.0,
    "single_parent_families": 150.0,
    # Monoparentales (somme = 150)
    "single_fathers": 30.0, "single_mothers": 120.0,
    # Couples avec enfant(s) (somme = 400)
    "blended_families": 60.0, "traditional_families": 340.0,
    # Nombre d'enfants (somme = 1 000) ; familles nombreuses = 75 + 25 = 100
    "families_0_children": 450.0, "families_1_child": 250.0, "families_2_children": 200.0,
    "families_3_children": 75.0, "families_4_plus_children": 25.0,
    **{f"children_lt2_{t}": v for t, v in LT2.items()},
    **{f"children_2_5_{t}": v for t, v in DE2A5.items()},
}


def row(year=2023, **overrides):
    return FamilyByTerritory(geo_level="COM", geo_code="99001", year=year, **{**COUNTS, **overrides})


@pytest.fixture
def d():
    return svc._year_data(row())


def test_jeu_de_test_couvre_tous_les_champs():
    # Garde-fou : un champ ajouté au service sans valeur ici ferait passer le test sans rien vérifier.
    assert set(COUNT_FIELDS) <= set(COUNTS)


def test_effectifs_recopies_tels_quels(d):
    for champ in ("total_families", "couples_with_children", "couples_without_children", "single_parent_families",
                  "single_fathers", "single_mothers", "blended_families", "traditional_families",
                  "families_0_children", "families_1_child", "families_2_children"):
        assert d[champ] == COUNTS[champ], champ
    # Noms historiques du dashboard
    assert d["families_with_3_children"] == 75.0
    assert d["families_with_4_plus_children"] == 25.0


def test_structure_sur_ensemble_des_familles(d):
    assert d["couples_with_children_percentage"] == 40.0       # 400 / 1 000
    assert d["couples_without_children_percentage"] == 45.0    # 450 / 1 000
    assert d["single_parent_families_percentage"] == 15.0      # 150 / 1 000


def test_familles_nombreuses(d):
    assert d["total_large_families"] == 100.0                  # 75 + 25
    assert d["large_families_percentage"] == 10.0              # 100 / 1 000
    assert d["families_3_children_percentage"] == 7.5          # 75 / 1 000
    assert d["families_4_plus_children_percentage"] == 2.5     # 25 / 1 000


def test_peres_et_meres_seuls_sur_monoparentales(d):
    # Dénominateur : 150 familles monoparentales (sur 1 000 familles, on obtiendrait 3 % et 12 %)
    assert d["single_fathers_percentage"] == 20.0              # 30 / 150
    assert d["single_mothers_percentage"] == 80.0              # 120 / 150


def test_recomposees_et_traditionnelles_sur_couples_avec_enfants(d):
    # Dénominateur : 400 couples avec enfant(s) (sur 1 000 familles, on obtiendrait 6 % et 34 %)
    assert d["blended_families_percentage"] == 15.0            # 60 / 400
    assert d["traditional_families_percentage"] == 85.0        # 340 / 400


@pytest.mark.parametrize("age, effectifs, total, attendus, groupes", [
    ("lt2", LT2, 200.0,
     {"father_employed": 1.0, "father_not_employed": 0.5, "mother_employed": 3.0, "mother_not_employed": 5.5,
      "couple_both_employed": 60.0, "couple_man_only_employed": 20.0, "couple_woman_only_employed": 5.0,
      "couple_none_employed": 5.0},
     # tous en emploi 2+6+120 = 128 ; aucun 1+11+10 = 22 ; monoparental 2+1+6+11 = 20 ; un seul en couple 40+10 = 50
     {"all_parents_employed": 64.0, "no_parent_employed": 11.0, "single_parent": 10.0, "couple_one_employed": 25.0}),
    ("2_5", DE2A5, 500.0,
     {"father_employed": 2.0, "father_not_employed": 1.0, "mother_employed": 8.0, "mother_not_employed": 9.0,
      "couple_both_employed": 56.0, "couple_man_only_employed": 16.0, "couple_woman_only_employed": 4.0,
      "couple_none_employed": 4.0},
     # tous en emploi 10+40+280 = 330 ; aucun 5+45+20 = 70 ; monoparental 100 ; un seul en couple 80+20 = 100
     {"all_parents_employed": 66.0, "no_parent_employed": 14.0, "single_parent": 20.0, "couple_one_employed": 20.0}),
])
def test_jeunes_enfants_selon_activite_des_parents(d, age, effectifs, total, attendus, groupes):
    assert d[f"children_{age}_total"] == total
    for t, pct in attendus.items():
        assert d[f"children_{age}_{t}"] == effectifs[t]
        assert d[f"children_{age}_{t}_percentage"] == pct, t
    for g, pct in groupes.items():
        assert d[f"children_{age}_{g}_percentage"] == pct, g


@pytest.mark.parametrize("champs", [
    ["couples_with_children_percentage", "couples_without_children_percentage", "single_parent_families_percentage"],
    ["single_fathers_percentage", "single_mothers_percentage"],
    ["blended_families_percentage", "traditional_families_percentage"],
    *[[f"children_{a}_{t}_percentage" for t in PARENT_TYPES] for a in CHILD_AGES],
])
def test_repartitions_somment_a_100(d, champs):
    assert math.isclose(sum(d[c] for c in champs), 100.0, abs_tol=0.05), champs


def test_tous_les_taux_entre_0_et_100(d):
    taux = {k: v for k, v in d.items() if k.endswith("_percentage")}
    assert taux and all(0 <= v <= 100 for v in taux.values()), taux


def test_indicateurs_d_evolution_tous_calcules(d):
    assert all(d.get(m) is not None for m in EVOLUTION_METRICS)


def test_evolution_calculee_a_la_main():
    data = {
        2017: svc._year_data(row(2017, total_families=800.0, single_parent_families=100.0,
                                 single_fathers=20.0, single_mothers=80.0)),
        2023: svc._year_data(row(2023)),
    }
    evo = svc._calculate_evolution(data, None, None)
    assert evo["total_families"] == {"start_value": 800.0, "end_value": 1000.0,
                                     "evolution_percentage": 25.0, "period": "2017-2023"}
    assert evo["single_parent_families"]["evolution_percentage"] == 50.0           # 100 → 150
    # Évolution d'un taux : variation relative du taux, pas différence en points (12,5 % → 15 % = +20 %)
    assert evo["single_parent_families_percentage"]["start_value"] == 12.5
    assert evo["single_parent_families_percentage"]["evolution_percentage"] == 20.0


def test_evolution_ignore_un_indicateur_absent_au_depart():
    # Familles recomposées : publiées en 2023 seulement → pas d'évolution, sans erreur.
    data = {2017: svc._year_data(row(2017, blended_families=None, traditional_families=None)),
            2023: svc._year_data(row(2023))}
    evo = svc._calculate_evolution(data, None, None)
    assert "blended_families" not in evo and "blended_families_percentage" not in evo
    assert "total_families" in evo


@pytest.mark.xfail(strict=True, reason="Défaut connu (AUDIT.md, véracité test 10) : une évolution depuis 0 "
                                       "renvoie 0.0 au lieu de None (« non calculable »).")
def test_evolution_depuis_zero_non_calculable():
    data = {2017: svc._year_data(row(2017, single_fathers=0.0)), 2023: svc._year_data(row(2023))}
    assert svc._calculate_evolution(data, None, None)["single_fathers"]["evolution_percentage"] is None


def test_zero_famille_donne_des_taux_vides():
    d = svc._year_data(row(total_families=0.0, single_parent_families=0.0, couples_with_children=0.0))
    for champ in ("couples_with_children_percentage", "single_parent_families_percentage",
                  "large_families_percentage", "single_fathers_percentage", "blended_families_percentage"):
        assert d[champ] is None, champ


def test_secret_statistique_nan_devient_none():
    d = svc._year_data(row(families_3_children=float("nan"), single_fathers=None))
    assert d["families_with_3_children"] is None
    # Familles nombreuses : inconnues si l'un des deux effectifs manque (pas 0 + 25)
    assert d["total_large_families"] is None and d["large_families_percentage"] is None
    assert d["single_fathers_percentage"] is None
    # Le reste n'est pas abîmé
    assert d["single_mothers_percentage"] == 80.0 and d["families_4_plus_children_percentage"] == 2.5


def test_jeunes_enfants_absents_avant_2023():
    vides = {f"children_{a}_{t}": None for a in CHILD_AGES for t in PARENT_TYPES}
    d = svc._year_data(row(2017, **vides))
    assert not any(k.startswith("children_") for k in d)


def test_ligne_vide_ne_plante_pas():
    d = svc._year_data(FamilyByTerritory(geo_level="COM", geo_code="99001", year=2023))
    assert d["total_families"] is None and d["couples_with_children_percentage"] is None
