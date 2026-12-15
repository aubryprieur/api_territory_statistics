"""
Thèmes dont les indicateurs sont publiés par la source et recopiés sans calcul : sport, pass Sport, fragilités,
fragilités des seniors, précarité énergétique, accueil des personnes âgées, élections municipales, professionnels
de santé, affections de longue durée, indicateurs ODD, délinquance.

Test 5 de AUDIT.md (« Véracité des données », couche B). Pour ces thèmes, la seule chose à vérifier est que
l'API rend la valeur importée telle quelle (pas de mise à l'échelle, pas de champ décalé, pas de 0 à la place
d'un secret) : chaque champ reçoit une valeur distincte et doit ressortir à l'identique. Les règles propres à
deux thèmes sont testées à part : arrondi à 2 décimales (ODD, délinquance) et secret SSMSI (« non diffusé »).

Sans base : les lignes ne sont jamais ajoutées à une session.
"""
import math

import pytest

from app.models import (AldByTerritory, DelinquencyByTerritory, ElderlyCareByTerritory, EnergyPovertyByTerritory,
                        FragilitiesByTerritory, HealthProfessionalsByTerritory, MunicipalElectionsByTerritory,
                        PassSportByTerritory, SdgIndicatorsByTerritory, SeniorFragilitiesByTerritory,
                        SportsByTerritory)
from app.services import (delinquency_service, elderly_care_service, energy_poverty_service, fragilities_service,
                          health_service, municipal_elections_service, pass_sport_service, sdg_indicators_service,
                          senior_fragilities_service, sports_service)

CODE = "99001"

# (service, modèle, champs servis = colonnes lues)
RECOPIES = {
    "sport": (sports_service.SportsService(), SportsByTerritory, list(sports_service.INDICATORS)),
    "pass Sport": (pass_sport_service.PassSportService(), PassSportByTerritory, list(pass_sport_service.INDICATORS)),
    "fragilités": (fragilities_service.FragilitiesService(), FragilitiesByTerritory,
                   list(fragilities_service.INDICATORS)),
    "fragilités seniors": (senior_fragilities_service.SeniorFragilitiesService(), SeniorFragilitiesByTerritory,
                           list(senior_fragilities_service.INDICATORS)),
    "précarité énergétique": (energy_poverty_service.EnergyPovertyService(), EnergyPovertyByTerritory,
                              list(energy_poverty_service.INDICATORS)),
    "accueil des personnes âgées": (elderly_care_service.ElderlyCareService(), ElderlyCareByTerritory,
                                    list(elderly_care_service.INDICATORS)),
    "élections municipales": (municipal_elections_service.MunicipalElectionsService(),
                              MunicipalElectionsByTerritory, list(municipal_elections_service.INDICATORS)),
    "professionnels de santé": (health_service.HealthProfessionalsService(), HealthProfessionalsByTerritory,
                                [f"{k}_density" for k in health_service.PROFESSIONS]),
    "affections de longue durée": (health_service.AldService(), AldByTerritory,
                                   [f"{k}_{m}" for k in health_service.ALD for m in ("count", "rate")]),
}


def valeurs_distinctes(champs):
    return {c: 10.0 + i * 1.25 for i, c in enumerate(champs)}   # deux décimales au plus : aucun arrondi en jeu


@pytest.mark.parametrize("theme", RECOPIES)
def test_valeurs_recopiees_telles_quelles(theme):
    svc, modele, champs = RECOPIES[theme]
    valeurs = valeurs_distinctes(champs)
    d = svc.year_data(modele(geo_level="COM", geo_code=CODE, year=2023, **valeurs))
    assert {c: d[c] for c in champs} == valeurs


@pytest.mark.parametrize("theme", RECOPIES)
def test_secret_statistique_rendu_vide_jamais_zero(theme):
    svc, modele, champs = RECOPIES[theme]
    valeurs = valeurs_distinctes(champs) | {champs[0]: float("nan"), champs[-1]: None}
    d = svc.year_data(modele(geo_level="COM", geo_code=CODE, year=2023, **valeurs))
    assert d[champs[0]] is None and d[champs[-1]] is None
    assert d[champs[1]] == valeurs[champs[1]]


def test_indicateurs_odd_arrondis_a_2_decimales():
    champs = list(sdg_indicators_service.INDICATORS)
    valeurs = {c: 10 + i + 0.123456 for i, c in enumerate(champs)} | {champs[1]: None}
    d = sdg_indicators_service.SdgIndicatorsService().year_data(
        SdgIndicatorsByTerritory(geo_level="COM", geo_code=CODE, year=2021, **valeurs))
    assert d[champs[0]] == 10.12 and d[champs[2]] == 12.12
    assert d[champs[1]] is None


def test_delinquance_secret_ssmsi_et_arrondi():
    ind = list(delinquency_service.INDICATORS)
    diffuse, secret = ind[0], ind[1]
    valeurs = {"population": 5000.0, "dwellings": 2500.0}
    for k in ind:
        valeurs.update({f"{k}_diffused": k != secret, f"{k}_count": 12.0, f"{k}_rate": 2.4567})
    d = delinquency_service.DelinquencyService().year_data(
        DelinquencyByTerritory(geo_level="COM", geo_code=CODE, year=2024, **valeurs))
    assert (d[f"{diffuse}_count"], d[f"{diffuse}_rate"]) == (12.0, 2.46)   # taux pour 1 000 publié, arrondi
    # Non diffusé par le SSMSI : ni effectif ni taux, même si le fichier contient une valeur
    assert (d[f"{secret}_diffused"], d[f"{secret}_count"], d[f"{secret}_rate"]) == (False, None, None)
    assert (d["population"], d["dwellings"]) == (5000.0, 2500.0)
    assert not any(isinstance(v, float) and math.isnan(v) for v in d.values())
