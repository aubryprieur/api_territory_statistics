"""
Import de l'accueil du jeune enfant (scripts/import_childcare_by_territory.py) sur des mini-fichiers fictifs.

Les fichiers « .parquet » sont écrits en pickle et relus par un read_parquet de remplacement : pyarrow n'est pas
installé en CI. L'écriture se fait dans des tables temporaires de session, qui masquent les vraies tables.
"""
import os
import sys

import pandas as pd
import pytest
from sqlalchemy.orm import sessionmaker

from app.database import engine
from app.services import territory_stats_service

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import controles_import as ci  # noqa: E402
import import_childcare_by_territory as imp  # noqa: E402

CODES = {"com": ["99001", "75101"], "epci": ["999999999"], "dep": ["99"], "reg": ["98"], "nat": ["FRANCE"]}
MODES = {"psu_col": 30, "hors_psu_col": 10, "eaje": 40, "prescol": 5, "am_ind": 50, "gad_ind": 5, "ind": 55}
TEMOINS = [("FRANCE", "FE", 2024, "places_total", 124, 0)]


def fichier(kind, level, years):
    """Places : total de 100 en 2020, + 6 par an ; taux : 100 pour 100 enfants, tous modes confondus."""
    rows = []
    for year in years:
        for code in CODES[level]:
            extra = (year - 2020) * 6 if kind == "nbpla" else 0
            values = {**MODES, "psu_col": 30 + extra, "eaje": 40 + extra}
            prefix = "pl" if kind == "nbpla" else "txcouv"
            row = {"annee": year, imp.LEVELS[level][1]: code}
            if level != "nat":
                row[imp.LEVELS[level][1].replace("num", "nom")] = "Fictif"
            row.update({f"{prefix}_{m}_{level}": float(v) for m, v in values.items()})
            row[f"tot_offre_{level}" if kind == "nbpla" else f"txcouv_{level}"] = float(100 + extra)
            rows.append(row)
    return pd.DataFrame(rows)


@pytest.fixture
def dossiers(tmp_path, monkeypatch):
    caf, legacy = tmp_path / "caf", tmp_path / "legacy"
    caf.mkdir()
    legacy.mkdir()
    for kind in ("nbpla", "txcouv"):
        for level in CODES:
            fichier(kind, level, range(2019, 2023)).to_pickle(caf / f"{kind}_pe_{level}_hist.parquet")
            fichier(kind, level, range(2022, 2025)).to_pickle(caf / f"{kind}_pe_{level}.parquet")
    for year in imp.LEGACY_YEARS:
        (legacy / f"TAUXCOUV{year}.csv").write_text("NUM_COM;tauxcouv_com\n1001;67,6\n01XXX;0\n", encoding="utf-8")
    monkeypatch.setattr(imp.pd, "read_parquet", pd.read_pickle)
    monkeypatch.setattr(imp, "WITNESSES", TEMOINS)
    return caf, legacy


def modifier(chemin, fonction):
    fonction(pd.read_pickle(chemin)).to_pickle(chemin)


class ConnexionPartagee:
    """Connexion psycopg2 que le script peut « fermer » sans perdre les tables temporaires."""

    def __init__(self, brute):
        self.brute = brute

    def __getattr__(self, nom):
        return getattr(self.brute, nom)

    def close(self):
        self.brute.rollback()


@pytest.fixture
def base(monkeypatch):
    with engine.connect() as sa:
        brute = sa.connection.driver_connection
        with brute.cursor() as cur:
            for table in (imp.TABLE, "geo_codes"):
                cur.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        brute.commit()
        monkeypatch.setattr(ci, "connecter", lambda: ConnexionPartagee(brute))
        try:
            yield sa
        finally:
            brute.rollback()
            with brute.cursor() as cur:
                cur.execute(f"DROP TABLE pg_temp.{imp.TABLE}, pg_temp.geo_codes")
            brute.commit()


def lancer(dossiers, *options):
    imp.main(["--dir", str(dossiers[0]), "--legacy-dir", str(dossiers[1]), *options])


def lire(sa):
    lignes = pd.read_sql(f"SELECT * FROM {imp.TABLE} ORDER BY geo_level, geo_code, year", sa)
    sa.rollback()
    return lignes


# --------------------------------------------------------------------------------------------- lecture
def test_lecture(dossiers):
    data = imp.load(*map(str, dossiers))
    assert sorted(data.year.unique()) == [2019, 2020, 2021, 2022, 2023, 2024]
    assert not data.duplicated(imp.KEY).any()  # 2022 présent dans les deux fichiers
    assert set(data[data.geo_code == "75101"].geo_level) == {"ARM"}
    assert set(data[data.geo_code == "01001"].source) == {"cnaf_tauxcouv"}


def test_ligne_xx_sans_code_ecartee(dossiers):
    chemin = dossiers[0] / "txcouv_pe_reg_hist.parquet"
    modifier(chemin, lambda d: pd.concat([d, d.tail(1).assign(numregi=None, nomregi="XX")], ignore_index=True))
    data = imp.load(*map(str, dossiers))
    assert data.geo_code.notna().all()
    assert set(data[data.geo_level == "REG"].geo_code) == {"98"}


def test_codes_techniques_et_mal_saisis_ecartes(dossiers):
    modifier(dossiers[0] / "nbpla_pe_epci_hist.parquet",
             lambda d: pd.concat([d, d.head(1).assign(numepci="20069730")], ignore_index=True))
    data = imp.load(*map(str, dossiers))
    assert set(data[data.geo_level == "EPCI"].geo_code) == {"999999999"}
    assert not data.geo_code.str.contains("X").any()


def test_code_vide_hors_xx_refuse(dossiers):
    modifier(dossiers[0] / "txcouv_pe_reg.parquet", lambda d: d.assign(numregi=None))
    with pytest.raises(ValueError, match="sans code géographique"):
        imp.load(*map(str, dossiers))


# --------------------------------------------------------------------------------------------- import refusé
def test_fichier_absent(dossiers, base):
    (dossiers[0] / "txcouv_pe_dep.parquet").unlink()
    with pytest.raises(SystemExit, match="txcouv_pe_dep.parquet"):
        lancer(dossiers, "--annees", "2024")
    assert lire(base).empty


def test_doublon(dossiers, base):
    modifier(dossiers[0] / "nbpla_pe_epci.parquet", lambda d: pd.concat([d, d.tail(1)], ignore_index=True))
    with pytest.raises(ValueError, match="doublon"):
        lancer(dossiers, "--annees", "2024")
    assert lire(base).empty


@pytest.mark.parametrize("chemin, colonne, valeur, attendu", [
    ("nbpla_pe_nat.parquet", "tot_offre_nat", 125.0, "Témoin FRANCE FE"),
    ("nbpla_pe_epci.parquet", "tot_offre_epci", 999.0, "places_total ≠ somme des modes"),
    ("txcouv_pe_epci.parquet", "txcouv_epci", 5000.0, "hors [0, 200]"),
    ("nbpla_pe_dep.parquet", "pl_prescol_dep", -5.0, "hors [0, None]"),
])
def test_valeur_fausse(dossiers, base, capsys, chemin, colonne, valeur, attendu):
    modifier(dossiers[0] / chemin, lambda d: d.assign(**{colonne: d[colonne].where(d.annee != 2024, valeur)}))
    with pytest.raises(SystemExit):
        lancer(dossiers, "--annees", "2024")
    assert attendu in capsys.readouterr().out
    assert lire(base).empty


def test_annee_absente_des_fichiers(dossiers, base):
    with pytest.raises(SystemExit):
        lancer(dossiers, "--annees", "2025")


# --------------------------------------------------------------------------------------------- écriture
def test_dry_run_n_ecrit_rien(dossiers, base):
    lancer(dossiers, "--annees", "2024", "--dry-run")
    assert lire(base).empty


def test_import_2024_seul_laisse_les_autres_annees_intactes(dossiers, base):
    lancer(dossiers)
    with base.connection.cursor() as cur:  # valeur propre à la base : ne doit pas être réécrite depuis les fichiers
        cur.execute(f"UPDATE {imp.TABLE} SET places_total = 77 WHERE geo_level = 'DEP' AND year = 2019")
        cur.execute(f"DELETE FROM {imp.TABLE} WHERE year = 2024")
    base.connection.commit()
    avant = lire(base)

    lancer(dossiers, "--annees", "2024")
    apres = lire(base)
    pd.testing.assert_frame_equal(apres[apres.year < 2024].reset_index(drop=True), avant)
    assert (apres.year == 2024).sum() == 6

    lancer(dossiers, "--annees", "2024")  # second import : même résultat
    pd.testing.assert_frame_equal(lire(base), apres)


def test_api_apres_import(dossiers, base, client, auth_headers, monkeypatch):
    lancer(dossiers)
    monkeypatch.setattr(territory_stats_service, "SessionLocal", sessionmaker(bind=base))
    for chemin in ("commune/99001", "commune/75101", "epci/999999999", "department/99", "region/98", "france"):
        d = client.get(f"/childcare-offer/{chemin}", headers=auth_headers).json()
        assert (d["latest_year"], d["comparison_year"]) == (2024, 2019), chemin
        assert d["childcare_data"]["2024"]["places_total"] == 124
        assert d["evolution"]["places_total"]["difference"] == 30
    d = client.get("/childcare-offer/commune/01001", headers=auth_headers).json()  # commune non détaillée
    assert d["available_years"] == [2020, 2021]
