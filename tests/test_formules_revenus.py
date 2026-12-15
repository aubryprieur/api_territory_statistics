"""
Formules des indicateurs de revenus : RevenuesService.year_data (Filosofi) et TaxHouseholdsService.year_data
(IRCOM, DGFiP).

Test 5 de AUDIT.md (« Véracité des données », couche B). Lignes synthétiques aux valeurs rondes ; chaque
indicateur est comparé à une valeur calculée À LA MAIN. Les taux de pauvreté, déciles et parts de revenus sont
publiés par l'INSEE et recopiés : on vérifie qu'ils ne sont pas transformés ; seuls le rapport interdécile (quand
il manque), l'écart D1 / médiane et les moyennes par foyer fiscal sont calculés ici.

Sans base : les lignes ne sont jamais ajoutées à une session.
"""
import pytest

from app.models import RevenuesByTerritory, TaxHouseholdsByTerritory
from app.services.revenues_service import FIELDS as REV_FIELDS, INCOME_SHARES, RevenuesService
from app.services.tax_households_service import BRACKETS, FIELDS as TAX_FIELDS, TaxHouseholdsService

rev = RevenuesService()
tax = TaxHouseholdsService()

# ------------------------------------------------------------------ Filosofi
REVENUS = {f: float(i + 1) for i, f in enumerate(REV_FIELDS)}  # valeurs distinctes, toutes renseignées
REVENUS.update(median_living_standard=22000.0, d1=11000.0, d9=44000.0, interdecile_ratio=None,
               poverty_rate=14.5, poverty_rate_tenants=27.3, poverty_rate_owners=5.1, share_social_benefits=6.2)


def ligne_revenus(**overrides):
    return RevenuesByTerritory(geo_level="COM", geo_code="99001", year=2021, **{**REVENUS, **overrides})


def test_revenus_valeurs_publiees_recopiees_telles_quelles():
    attendu = {**REVENUS, "interdecile_ratio": 3.7}
    d = rev.year_data(ligne_revenus(interdecile_ratio=3.7))
    assert {f: d[f] for f in REV_FIELDS} == attendu
    assert d["poverty_rate"] == 14.5 and d["poverty_rate_tenants"] == 27.3


def test_rapport_interdecile_calcule_s_il_manque():
    assert rev.year_data(ligne_revenus())["interdecile_ratio"] == 4.0          # 44 000 / 11 000


def test_rapport_interdecile_publie_prioritaire():
    # Publié par l'INSEE : conservé, même s'il diffère du quotient des déciles arrondis
    assert rev.year_data(ligne_revenus(interdecile_ratio=3.7))["interdecile_ratio"] == 3.7


def test_d1_rapporte_a_la_mediane():
    assert rev.year_data(ligne_revenus())["d1_to_median"] == 50.0               # 11 000 / 22 000


@pytest.mark.parametrize("d1, d9, mediane, interdecile, d1_mediane", [
    (None, 44000.0, 22000.0, None, None),     # déciles non publiés (petite commune)
    (0.0, 44000.0, 22000.0, None, 0.0),       # D1 nul : pas de division par zéro
    (11000.0, None, 22000.0, None, 50.0),
    (11000.0, 44000.0, None, 4.0, None),      # médiane absente
    (11000.0, 44000.0, 0.0, 4.0, None),
])
def test_revenus_valeurs_absentes(d1, d9, mediane, interdecile, d1_mediane):
    d = rev.year_data(ligne_revenus(d1=d1, d9=d9, median_living_standard=mediane))
    assert (d["interdecile_ratio"], d["d1_to_median"]) == (interdecile, d1_mediane)


def test_drapeau_detail_publie():
    assert rev.year_data(ligne_revenus())["detailed"] is True
    # Communes et EPCI 2023 : seuls médiane et taux de pauvreté publiés
    seuls = {f: None for f in REV_FIELDS if f not in ("median_living_standard", "poverty_rate")}
    d = rev.year_data(ligne_revenus(**seuls))
    assert d["detailed"] is False
    assert (d["median_living_standard"], d["poverty_rate"]) == (22000.0, 14.5)


def test_revenus_secret_statistique_nan_devient_none():
    d = rev.year_data(ligne_revenus(poverty_rate=float("nan"), d9=float("nan")))
    assert d["poverty_rate"] is None and d["interdecile_ratio"] is None
    assert d["d1_to_median"] == 50.0


def test_revenus_indicateurs_d_evolution_tous_presents():
    d = rev.year_data(ligne_revenus())
    assert not [m for m in rev.EVOLUTION_METRICS if d.get(m) is None]
    assert set(INCOME_SHARES) <= set(d)


# ------------------------------------------------------------- foyers fiscaux
FOYERS = {
    "households": 1000.0, "rfr": 25000.0, "net_tax": 1500.0,  # montants en milliers d'euros
    "taxed_households": 450.0, "wage_households": 600.0, "pension_households": 350.0,
    # Tranches de revenu fiscal de référence (somme = 1 000)
    "hh_0_10k": 120.0, "hh_10_12k": 40.0, "hh_12_15k": 60.0, "hh_15_20k": 100.0, "hh_20_30k": 200.0,
    "hh_30_50k": 250.0, "hh_50_100k": 180.0, "hh_100k_plus": 50.0,
}


def ligne_foyers(**overrides):
    return TaxHouseholdsByTerritory(geo_level="COM", geo_code="99001", year=2024, **{**FOYERS, **overrides})


def test_jeu_foyers_couvre_tous_les_champs():
    assert set(TAX_FIELDS) <= set(FOYERS) and set(BRACKETS) <= set(FOYERS)


def test_parts_de_foyers():
    d = tax.year_data(ligne_foyers())
    assert d["taxed_share"] == 45.0          # 450 / 1 000
    assert d["wage_share"] == 60.0
    assert d["pension_share"] == 35.0
    assert d["low_rfr_share"] == 12.0        # moins de 10 000 €
    assert d["lt15k_share"] == 22.0          # (120 + 40 + 60) / 1 000
    assert d["ge50k_share"] == 23.0          # (180 + 50) / 1 000


def test_montants_moyens_par_foyer_en_euros():
    d = tax.year_data(ligne_foyers())
    assert d["rfr_avg"] == 25000             # 25 000 k€ × 1 000 / 1 000 foyers
    assert d["net_tax_avg"] == 1500


def test_tranche_manquante_rend_le_cumul_inconnu():
    # Pas de somme partielle : une tranche secrète rend la part des moins de 15 000 € inconnue (≠ 16 %)
    d = tax.year_data(ligne_foyers(hh_10_12k=None))
    assert d["lt15k_share"] is None
    assert d["low_rfr_share"] == 12.0 and d["ge50k_share"] == 23.0


def test_zero_foyer_donne_des_valeurs_vides():
    d = tax.year_data(ligne_foyers(households=0.0))
    assert all(d[k] is None for k in ("taxed_share", "rfr_avg", "net_tax_avg", "lt15k_share", "ge50k_share"))


def test_foyers_indicateurs_d_evolution_tous_presents():
    d = tax.year_data(ligne_foyers())
    assert not [m for m in tax.EVOLUTION_METRICS if d.get(m) is None]
