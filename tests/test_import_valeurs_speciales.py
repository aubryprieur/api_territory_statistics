"""
Valeurs spéciales des fichiers sources → NULL, jamais 0 ni texte (AUDIT.md, « Véracité des données », test 4).

Les fichiers INSEE, CAF, SSMSI… marquent le secret statistique ou l'absence de donnée par du texte (« s », « nd »,
« n.d. », « - », cellule vide…). Converti en 0, un secret fausserait les taux et les cartes (commune « à 0 % ») ;
gardé en texte, il ferait échouer l'insertion dans une colonne Float.

La plupart des scripts d'import convertissent en ligne avec `pd.to_numeric(..., errors="coerce")`. Quatre ont leur
propre fonction de conversion : ce sont elles qui sont testées ici, sur les mêmes entrées.
Sans base : fonctions pures.
"""
import math
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import import_delinquency_by_territory  # noqa: E402
import import_iris_indicators  # noqa: E402
import import_revenues_by_territory  # noqa: E402
import import_tax_households_by_territory  # noqa: E402

CONVERTISSEURS = {
    "revenus (Filosofi)": import_revenues_by_territory._num,
    "délinquance (SSMSI)": import_delinquency_by_territory._num,
    "foyers fiscaux (DGFiP)": import_tax_households_by_territory.to_num,
    "indicateurs IRIS": import_iris_indicators.num,
}
ids = list(CONVERTISSEURS)
convertisseurs = list(CONVERTISSEURS.values())

# Marqueurs de secret ou d'absence rencontrés dans les fichiers sources
MARQUEURS = ["s", "nd", "n.d.", "ND", "secret", "-", "", " ", None, float("nan")]


def convertir(fonction, valeurs):
    return fonction(pd.Series(valeurs, dtype=object))


@pytest.mark.parametrize("fonction", convertisseurs, ids=ids)
def test_marqueurs_deviennent_vides(fonction):
    resultat = convertir(fonction, MARQUEURS)
    assert resultat.isna().all(), dict(zip(map(repr, MARQUEURS), resultat.tolist()))


@pytest.mark.parametrize("fonction", convertisseurs, ids=ids)
def test_jamais_zero_ni_texte(fonction):
    resultat = convertir(fonction, MARQUEURS)
    assert not (resultat == 0).any(), "un marqueur de secret est devenu 0"
    assert pd.api.types.is_float_dtype(resultat), f"colonne non numérique : {resultat.dtype}"


@pytest.mark.parametrize("fonction", convertisseurs, ids=ids)
def test_nombres_conserves(fonction):
    # Virgule décimale française, point, entier, nombre déjà numérique, et vrai zéro (≠ secret).
    entree = ["12,5", "12.5", "7", 3.25, 0, "0", "0,0"]
    attendu = [12.5, 12.5, 7.0, 3.25, 0.0, 0.0, 0.0]
    resultat = convertir(fonction, entree).tolist()
    assert all(math.isclose(r, a) for r, a in zip(resultat, attendu)), resultat


@pytest.mark.parametrize("fonction", convertisseurs, ids=ids)
def test_secret_au_milieu_d_une_colonne(fonction):
    # Cas réel : une colonne majoritairement numérique avec quelques secrets ; seuls les secrets deviennent vides.
    resultat = convertir(fonction, ["1520", "s", "38,4", "nd", "0"]).tolist()
    assert resultat[0] == 1520.0 and resultat[2] == 38.4 and resultat[4] == 0.0
    assert math.isnan(resultat[1]) and math.isnan(resultat[3])
