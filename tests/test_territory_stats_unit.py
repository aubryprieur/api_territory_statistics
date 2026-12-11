"""
Caractérisation de TerritoryStatsService (app/services/territory_stats_service.py), sans base de données.

Ces tests figent le comportement actuel des helpers et du calcul d'évolution partagés par les 26 thèmes
« *_by_territory ». Un test qui échoue après une modification signale un changement de comportement :
à corriger dans le code, ou à mettre à jour ici si le changement est voulu.
"""
import math

from app.services.territory_stats_service import (
    FRANCE_CODE,
    MIN_EVOLUTION_GAP,
    TerritoryStatsService,
    num,
    pct,
    total,
)


class FakeService(TerritoryStatsService):
    EVOLUTION_METRICS = ["rate", "count"]


svc = FakeService()


# ---------------------------------------------------------------- constantes
def test_constants():
    assert FRANCE_CODE == "FM"
    assert MIN_EVOLUTION_GAP == 5


# ---------------------------------------------------------------- num / pct / total
def test_num():
    assert num(None) is None
    assert num(float("nan")) is None
    assert num(math.inf) is None
    assert num(-math.inf) is None
    assert num("abc") is None
    assert num([1]) is None
    assert num("12.5") == 12.5
    assert num(3) == 3.0
    assert isinstance(num(3), float)
    assert num(0) == 0.0


def test_pct():
    assert pct(None, 10) is None
    assert pct(5, None) is None
    assert pct(5, 0) is None
    assert pct(0, 10) == 0.0
    assert pct(1, 3) == 33.33
    assert pct(2, 3) == 66.67
    assert pct(15, 10) == 150.0


def test_total():
    assert total() is None
    assert total(None, None) is None
    assert total(1, None, 2.5) == 3.5
    assert total(0) == 0


# ---------------------------------------------------------------- période par défaut
def test_default_period_takes_latest_year_at_least_five_years_before():
    assert svc.default_period([2010, 2015, 2016, 2021]) == (2016, 2021)
    assert svc.default_period([2010, 2015, 2020]) == (2015, 2020)


def test_default_period_falls_back_to_first_year():
    # Aucun millésime à ≥ 5 ans : on compare au premier, même s'il est proche.
    assert svc.default_period([2019, 2020, 2021]) == (2019, 2021)
    assert svc.default_period([2021]) == (2021, 2021)


# ---------------------------------------------------------------- évolution
def test_evolution_needs_two_years():
    assert svc.evolution({}) == {}
    assert svc.evolution({2021: {"rate": 1.0}}) == {}


def test_evolution_default_period():
    data = {
        2010: {"rate": 10.0, "count": 200.0},
        2015: {"rate": 12.0, "count": 300.0},
        2020: {"rate": 15.5, "count": 250.0},
    }
    assert svc.evolution(data) == {
        "rate": {
            "start_value": 12.0,
            "end_value": 15.5,
            "difference": 3.5,
            "evolution_percentage": 29.17,
            "period": "2015-2020",
        },
        "count": {
            "start_value": 300.0,
            "end_value": 250.0,
            "difference": -50.0,
            "evolution_percentage": -16.67,
            "period": "2015-2020",
        },
    }


def test_evolution_explicit_years():
    data = {2010: {"rate": 10.0}, 2015: {"rate": 12.0}, 2020: {"rate": 15.0}}
    assert svc.evolution(data, 2010, 2015)["rate"]["period"] == "2010-2015"
    assert svc.evolution(data, start_year=2010)["rate"]["period"] == "2010-2020"


def test_evolution_unknown_year_returns_error():
    data = {2015: {"rate": 1.0}, 2020: {"rate": 2.0}}
    assert svc.evolution(data, 2000, 2020) == {"error": "Millésimes disponibles : 2015, 2020"}


def test_evolution_zero_start_is_not_computable():
    # Départ à 0 : évolution relative indéfinie → None ; l'écart en valeur reste fourni.
    data = {2015: {"rate": 0.0}, 2020: {"rate": 4.0}}
    assert svc.evolution(data)["rate"]["evolution_percentage"] is None
    assert svc.evolution(data)["rate"]["difference"] == 4.0


def test_evolution_skips_missing_metrics():
    data = {2015: {"rate": None, "count": 10.0}, 2020: {"rate": 3.0}}
    assert svc.evolution(data) == {}


def test_year_data_must_be_implemented():
    import pytest

    with pytest.raises(NotImplementedError):
        TerritoryStatsService().year_data(None)
