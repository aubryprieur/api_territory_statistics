"""
Tests de scripts/controles_import.py (contrôles communs des imports, skill importer-donnees).

Contrôles purs sur DataFrame, puis écriture sur une table temporaire de la base de test : remplacement des seuls
millésimes importés, aller-retour et rollback.
"""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import controles_import as ci  # noqa: E402

MESURES = ["taux", "effectif"]
REF = {
    "COM": {"99001", "99002"}, "EPCI": {"999999999"}, "DEP": {"99"}, "REG": {"98"},
    "com_dep": {"99001": "99", "99002": "99"}, "dep_reg": {"99": "98"},
}


def frame(rows):
    d = pd.DataFrame(rows, columns=ci.CLE + MESURES)
    d["year"] = d.year.astype("int64")
    return d


@pytest.fixture
def propre():
    return frame([
        ("COM", "99001", 2023, 10.0, 100.0),
        ("COM", "99002", 2023, 20.0, 50.0),
        ("DEP", "99", 2023, 15.0, 150.0),
        ("REG", "98", 2023, 15.0, 150.0),
        ("FRANCE", "FM", 2023, 12.0, 1000.0),
    ])


def test_donnees_propres_ok(propre):
    r = ci.controler(propre, MESURES, taux=["taux"], positifs=["effectif"], effectifs_additifs=["effectif"],
                     referentiel=REF)
    assert r.ok, r.bloquants
    assert r.avertissements == []


@pytest.mark.parametrize("ligne, attendu", [
    (("COM", "9901", 2023, 1.0, 1.0), "mauvais format"),       # code commune sans zéro
    (("XXX", "99", 2023, 1.0, 1.0), "Niveaux inconnus"),
    (("COM", "99001", 2023, 1.0, 1.0), "doublon"),             # doublon de la première ligne
    (("COM", "99003", 2023, 120.0, 1.0), "hors [0, 100]"),     # taux > 100
    (("COM", "99003", 2023, 1.0, -5.0), "hors [0, None]"),     # effectif négatif
])
def test_bloquants(propre, ligne, attendu):
    data = pd.concat([propre, frame([ligne])], ignore_index=True)
    r = ci.controler(data, MESURES, taux=["taux"], positifs=["effectif"])
    assert not r.ok
    assert any(attendu in b for b in r.bloquants), r.bloquants


def test_secret_statistique_en_texte_est_bloquant(propre):
    propre["effectif"] = propre.effectif.astype(object)
    propre.loc[0, "effectif"] = "s"
    r = ci.controler(propre, MESURES)
    assert any("non numérique" in b for b in r.bloquants)


def test_temoin_faux_est_bloquant(propre):
    r = ci.controler(propre, MESURES, temoins=[("FRANCE", "FM", 2023, "taux", 11.9, 0.001)])
    assert any("Témoin FRANCE FM" in b for b in r.bloquants)
    r = ci.controler(propre, MESURES, temoins=[("FRANCE", "FM", 2023, "taux", 12.0, 0.001)])
    assert r.ok


def test_additivite_et_referentiel_avertissent(propre):
    propre.loc[propre.geo_level == "DEP", "effectif"] = 300.0  # somme communes = 150
    data = pd.concat([propre, frame([("COM", "88888", 2023, 1.0, 1.0)])], ignore_index=True)
    r = ci.controler(data, MESURES, effectifs_additifs=["effectif"], referentiel=REF)
    assert r.ok  # avertissements seulement
    assert any("somme COM ≠ DEP" in a for a in r.avertissements)
    assert any("absent(s) de geo_codes" in a for a in r.avertissements)


def test_changement_d_unite_detecte(propre):
    precedent = propre.copy()
    precedent["year"] = 2022
    courant = propre.copy()
    courant["taux"] = courant.taux * 10  # % devenu ‰
    r = ci.controler(courant, MESURES, precedent=precedent)
    assert any("changement d'unité" in a for a in r.avertissements)


# --------------------------------------------------------------------------- écriture (base de test)
@pytest.fixture
def conn():
    c = ci.connecter()
    with c.cursor() as cur:
        cur.execute("CREATE TEMP TABLE t_import (geo_level varchar(10), geo_code varchar(10), year int, "
                    "taux float, effectif float, PRIMARY KEY (geo_level, geo_code, year))")
        cur.execute("INSERT INTO t_import VALUES ('COM', '99001', 2018, 5, 40), ('COM', '99001', 2023, 1, 1)")
    c.commit()
    yield c
    c.rollback()
    c.close()


def test_ecriture_remplace_seulement_les_millesimes_importes(conn, propre):
    ci.ecrire_et_verifier(conn, "t_import", propre, MESURES)
    lignes = pd.read_sql("SELECT * FROM t_import ORDER BY year, geo_level, geo_code", conn)
    assert len(lignes) == 1 + len(propre)
    assert lignes.iloc[0].tolist() == ["COM", "99001", 2018, 5.0, 40.0]  # millésime 2018 intact
    ecrites = lignes[lignes.year == 2023].set_index(["geo_level", "geo_code"]).taux.to_dict()
    assert ecrites == propre.set_index(["geo_level", "geo_code"]).taux.to_dict()  # ancienne ligne 2023 remplacée


def test_ecriture_annulee_si_controle_apres_ecriture_echoue(conn, propre, monkeypatch):
    def echoue(conn_, table, data, mesures, rapport, **kw):
        rapport.bloquant("simulé")
    monkeypatch.setattr(ci, "verifier_aller_retour", echoue)
    with pytest.raises(SystemExit):
        ci.ecrire_et_verifier(conn, "t_import", propre, MESURES)
    lignes = pd.read_sql("SELECT * FROM t_import ORDER BY year", conn)
    assert lignes.values.tolist() == [["COM", "99001", 2018, 5.0, 40.0], ["COM", "99001", 2023, 1.0, 1.0]]
