"""
Codes communes : le zéro de tête doit survivre à l'import (AUDIT.md, « Véracité des données », test 3).

Constat : scripts/import_births.py et scripts/import_historical.py lisent le CSV avec pandas sans `dtype=str`.
pandas devine le type de la colonne de codes : si le fichier ne contient aucun code alphanumérique (pas de commune
corse 2A/2B, extrait régional, fichier départemental…), la colonne devient entière et `01001` devient `1001` :
  - import_births : '1001' enregistré en base (colonne texte) ;
  - import_historical : le code `numpy.int64` fait échouer l'insertion (« can't adapt type 'numpy.int64' »),
    l'erreur est seulement journalisée et le script se termine normalement, sans aucune ligne importée.
Avec les fichiers complets actuels, Corse comprise, le défaut ne se voit pas.

Scénario : on lance le vrai import, sans le modifier, sur un mini-fichier sans commune corse placé dans un dossier
temporaire (les scripts lisent un chemin relatif fixe), puis on relit la base de test. Échoue tant que le
correctif n'est pas appliqué.
"""
import os
import sys

import pytest

from app.database import SessionLocal
from app.models import Birth, Historical

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import import_births  # noqa: E402
import import_historical  # noqa: E402

CODES = ["01001", "01053"]  # L'Abergement-Clémenciat, Bourg-en-Bresse : aucun code corse


def ecrire(dossier, chemin, contenu):
    fichier = dossier / chemin
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(contenu, encoding="utf-8")


def codes_en_base(colonne):
    db = SessionLocal()
    try:
        return sorted(v for (v,) in db.query(colonne).all())
    finally:
        db.close()


def table_vide(modele):
    """Vérifie que la table est vide, puis la vide en fin de test. Aucune session ouverte pendant l'import :
    le TRUNCATE de import_births attendrait sinon le verrou de lecture indéfiniment."""
    db = SessionLocal()
    try:
        n = db.query(modele).count()
    finally:
        db.close()
    assert n == 0, f"base de test non vide : table {modele.__tablename__}"
    yield
    db = SessionLocal()
    try:
        db.query(modele).delete()
        db.commit()
    finally:
        db.close()


@pytest.fixture
def table_births_vide():
    yield from table_vide(Birth)


@pytest.fixture
def table_historical_vide(monkeypatch):
    # Le script supprime puis recrée la table (DROP TABLE … CASCADE) : on garde la table migrée de la base de test.
    monkeypatch.setattr(import_historical, "clean_database", lambda: None)
    monkeypatch.setattr(import_historical, "create_historical_table", lambda: None)
    yield from table_vide(Historical)


def test_naissances_sans_corse_gardent_le_zero(tmp_path, monkeypatch, table_births_vide):
    ecrire(tmp_path, "data/births/DS_ETAT_CIVIL_NAIS_COMMUNES_data.csv",
           "GEO;GEO_OBJECT;TIME_PERIOD;OBS_VALUE\n"
           "01001;COM;2023;8\n"
           "01053;COM;2023;450\n")
    monkeypatch.chdir(tmp_path)

    import_births.import_csv_to_db()

    assert codes_en_base(Birth.geo) == CODES


def test_historique_sans_corse_garde_le_zero(tmp_path, monkeypatch, table_historical_vide):
    ecrire(tmp_path, "data/base-cc-serie-historique-2021.csv",
           "CODGEO;D68_POP;D75_POP;D82_POP;D90_POP;D99_POP;P10_POP;P15_POP;P21_POP\n"
           "01001;340;350;480;580;730;780;770;800\n"
           "01053;37887;40407;40972;40972;40666;40008;41248;41365\n")
    monkeypatch.chdir(tmp_path)

    import_historical.import_historical_data()

    assert codes_en_base(Historical.codgeo) == CODES
