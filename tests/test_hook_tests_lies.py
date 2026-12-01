"""
Tests du hook PostToolUse .claude/hooks/tests-lies.py (tests liés au fichier modifié).

On teste la correspondance fichier → tests (`tests_lies`, chargée depuis le script) et deux entrées
qui ne lancent aucune suite. Ces tests ne touchent pas la base, mais conftest.py exige une DATABASE_URL locale.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
HOOK = RACINE / ".claude" / "hooks" / "tests-lies.py"

_spec = importlib.util.spec_from_file_location("tests_lies_hook", HOOK)
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)


def lies(chemin):
    return hook.tests_lies(chemin, RACINE)


@pytest.mark.parametrize(
    "chemin, attendu",
    [
        ("tests/test_units.py", ["tests/test_units.py"]),
        ("tests/conftest.py", ["tests/test_smoke.py"]),
        ("tests/test_inexistant.py", []),
        ("README.md", []),
        ("alembic/versions/0001_x.py", []),
        ("data/brouillon.py", []),
    ],
)
def test_correspondance(chemin, attendu):
    assert lies(chemin) == attendu


def test_service_importe_par_un_test():
    assert lies("app/services/energy_poverty_service.py") == ["tests/test_territory_stats_api.py"]


def test_hook_cite_par_son_test():
    assert "tests/test_hook_relecteur.py" in lies(".claude/hooks/relecteur-git-lecture-seule.py")


def test_script_importe_par_un_test(tmp_path):
    """Projet factice : ne dépend d'aucun script réel du dépôt."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "import_bidon.py").write_text("")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_bidon.py").write_text("import import_bidon as ib\n")
    (tmp_path / "tests" / "test_autre.py").write_text("import import_bidon_v2\n")
    assert hook.tests_lies("scripts/import_bidon.py", tmp_path) == ["tests/test_bidon.py"]
    assert hook.tests_lies("scripts/sans_test.py", tmp_path) == []


def test_main_inclut_le_snapshot_des_routes():
    assert "tests/test_routes_snapshot.py" in lies("app/main.py")


def test_service_sans_test_repli_smoke():
    assert lies("app/services/service_qui_n_existe_pas.py") == ["tests/test_smoke.py"]


def test_hook_lui_meme_lance_ses_tests():
    assert lies(".claude/hooks/tests-lies.py") == ["tests/test_hook_tests_lies.py"]


@pytest.mark.parametrize(
    "entree",
    [
        json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(RACINE / "README.md")}}).encode(),
        b"pas du json",
        json.dumps({"tool_name": "Write", "tool_input": {"file_path": "/hors/projet/x.py"}}).encode(),
    ],
)
def test_entrees_sans_suite_a_lancer(entree):
    r = subprocess.run([sys.executable, str(HOOK)], input=entree, capture_output=True, timeout=10)
    assert r.returncode == 0
