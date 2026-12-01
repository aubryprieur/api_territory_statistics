#!/usr/bin/env python3
"""Hook PostToolUse (Edit|Write) : lance les tests liés au fichier que l'agent vient de modifier.

Correspondance fichier modifié → tests (fonction `tests_lies`, testée à part) :
- fichier non Python, ou sous alembic/, data/, venv*/ → aucun test ;
- tests/test_*.py → ce fichier ; tests/conftest.py → tests/test_smoke.py ;
- app/… et scripts/… → les tests/test_*.py qui importent le module (notation pointée
  `app.services.x`, ou `import x` / `from x import` pour un script) ;
  app/main.py et app/routers/* ajoutent tests/test_routes_snapshot.py ;
  sous app/, si aucun test n'est trouvé → repli sur tests/test_smoke.py (erreurs d'import, app qui démarre) ;
- .claude/hooks/X.py → les tests qui citent « X.py ».

Base : DATABASE_URL est toujours forcée (CLAUDE_TEST_DATABASE_URL si définie, sinon la base locale
territory_test), jamais lue depuis .env ; conftest.py refuse de toute façon une base non locale.

Codes de sortie :
- 0 : rien à lancer, tests verts, ou aucun test collecté (code pytest 5) ;
- 2 : échec des tests (ou erreur de pytest) → en-tête + 30 dernières lignes sur stderr, que Claude Code
  transmet à l'agent ;
- erreur interne du hook (JSON illisible, chemin hors projet…) → 0 avec un message : un hook cassé ne doit
  pas bloquer l'édition.
Lancé par le Python du venv (voir .claude/settings.json). Testé par tests/test_hook_tests_lies.py.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

RACINE = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
BASE_TEST = "postgresql://localhost:5432/territory_test"
LIGNES = 30
DELAI = 170  # secondes, sous le timeout du hook (180) déclaré dans settings.json
IGNORES = ("alembic/", "data/", "venv")


def _tests_existants(racine: Path) -> list[Path]:
    return sorted((racine / "tests").glob("test_*.py"))


def _qui_contiennent(racine: Path, motif: re.Pattern) -> list[str]:
    trouves = []
    for f in _tests_existants(racine):
        try:
            if motif.search(f.read_text(encoding="utf-8")):
                trouves.append(f.relative_to(racine).as_posix())
        except OSError:
            continue
    return trouves


def tests_lies(chemin: str, racine: Path = RACINE) -> list[str]:
    """Fichiers de test (chemins relatifs à la racine) à lancer après modification de `chemin` (relatif)."""
    chemin = chemin.replace("\\", "/")
    if not chemin.endswith(".py") or chemin.startswith(IGNORES):
        return []
    p = Path(chemin)

    if chemin.startswith("tests/"):
        if chemin == "tests/conftest.py":
            return ["tests/test_smoke.py"]
        if p.parent.as_posix() == "tests" and p.name.startswith("test_") and (racine / chemin).exists():
            return [chemin]
        return []

    if chemin.startswith(".claude/hooks/"):
        return _qui_contiennent(racine, re.compile(re.escape(p.name)))

    if chemin.startswith(("app/", "scripts/")):
        parties = list(p.with_suffix("").parts)
        if parties[-1] == "__init__":
            parties.pop()
        module = ".".join(parties)
        motifs = [re.escape(module) + r"(?![\w.])"]
        if chemin.startswith("scripts/"):
            nom = re.escape(parties[-1])
            motifs.append(rf"^\s*(?:import|from)\s+{nom}\b")
        trouves = _qui_contiennent(racine, re.compile("|".join(motifs), re.MULTILINE))
        if chemin == "app/main.py" or chemin.startswith("app/routers/"):
            trouves.append("tests/test_routes_snapshot.py")
        if chemin.startswith("app/") and not trouves:
            trouves = ["tests/test_smoke.py"]
        return sorted(set(t for t in trouves if (racine / t).exists()))

    return []


def main() -> int:
    try:
        entree = json.load(sys.stdin)
        fichier = Path(entree["tool_input"]["file_path"]).resolve()
        relatif = fichier.relative_to(RACINE.resolve()).as_posix()
    except Exception as e:  # hook cassé ou fichier hors projet : ne pas bloquer
        print(f"tests-lies : entrée ignorée ({type(e).__name__})", file=sys.stderr)
        return 0

    tests = tests_lies(relatif)
    if not tests:
        return 0

    env = dict(os.environ, DATABASE_URL=os.environ.get("CLAUDE_TEST_DATABASE_URL") or BASE_TEST)
    commande = [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider",
                "-p", "no:warnings", *tests]  # sans avertissements : les 30 lignes restent utiles
    try:
        r = subprocess.run(commande, cwd=RACINE, env=env, capture_output=True, text=True, timeout=DELAI)
    except subprocess.TimeoutExpired:
        print(f"tests-lies : {relatif} → {' '.join(tests)} : délai de {DELAI} s dépassé.", file=sys.stderr)
        return 2
    if r.returncode in (0, 5):
        return 0

    sortie = (r.stdout + r.stderr).rstrip().splitlines()[-LIGNES:]
    print(f"tests-lies : après modification de {relatif}, échec de {' '.join(tests)} "
          f"(code pytest {r.returncode}). {LIGNES} dernières lignes :", file=sys.stderr)
    print("\n".join(sortie), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
