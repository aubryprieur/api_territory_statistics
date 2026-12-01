"""
Tests du hook PreToolUse du sous-agent relecteur (.claude/hooks/relecteur-git-lecture-seule.py).

Le hook doit laisser passer les seules lectures git et sortir avec le code 2 (le seul qui bloque
la commande) pour tout le reste, y compris quand il plante. Pour l'outil Read, il refuse .env.
Le script est lancé en sous-processus avec l'entrée JSON que Claude Code lui envoie ; ces tests
ne lisent ni n'écrivent la base, mais conftest.py exige quand même une DATABASE_URL locale.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "relecteur-git-lecture-seule.py"


def lancer(entree: bytes) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], input=entree, capture_output=True, timeout=10)


def code_pour(commande: str) -> int:
    entree = json.dumps({"tool_name": "Bash", "tool_input": {"command": commande}}).encode()
    return lancer(entree).returncode


@pytest.mark.parametrize(
    "commande",
    [
        "git show f946965",
        "git diff 2ab640e~1..f946965",
        "git diff develop...HEAD -- app/",
        "git diff --no-ext-diff develop...HEAD",
        "git diff --output-indicator-new=+ HEAD~1",
        "git log --oneline -5",
        "git status",
        "git merge-base develop HEAD",
        "git rev-parse HEAD",
        'git grep -n "SessionLocal()" -- app/',
        "git ls-files 'tests/*.py'",
    ],
)
def test_lectures_git_permises(commande):
    assert code_pour(commande) == 0


@pytest.mark.parametrize(
    "commande",
    [
        "ls",
        "cat .env",
        "git commit -m x",
        "git push",
        "git checkout develop",
        "git -c core.pager=sh diff",
        "git diff > /tmp/x",
        "git status | head -1",
        "git show f946965; rm -rf data",
        "git diff && git commit -m x",
        "git diff $(cat .env)",
        "git diff\nrm x",
        "git diff --output=fichier",
        "git diff --output fichier",
        "git diff --outp=fichier",
        "git diff --ext-diff",
        "git diff --no-index .env /dev/null",
        "git diff --no-ind .env /dev/null",
        "git grep -O motif",
        "git grep -iOvim motif",
        "git grep --open-files-in-pager=vim motif",
        "git grep --no-index motif",
        "git grep --untracked --no-exclude-standard SECRET",
        "git grep --no-exclude-standard SECRET",
        "git grep --untracked SECRET",
        "git grep --no-exclude SECRET",
        "git log --show-signature -1",
        "git show --show-signature HEAD",
        # Lecture détournée de .env (relecture de la PR) : -f/--file, argument ou pathspec .env
        "git grep -f .env motif",
        "git grep -f.env motif",
        "git grep --file=.env motif",
        "git grep -o -f .env",
        "git show HEAD:.env",
        "git diff HEAD -- .env",
        "git log -- .envrc",
        "git diff -O.env HEAD~1",
        "git diff --orderfile=.env HEAD~1",
        "git log --pathspec-from-file=liste",
        # Jokers non protégés : le shell les développe avant git
        "git grep -f .en? motif",
        "git grep -f .e* motif",
        "git grep -f .[e]nv motif",
        "git grep -f .{e,x}nv motif",
        # Options de git grep hors liste blanche
        "git grep --recurse-submodules motif",
        "git grep --textconv motif",
        # Casse : sur macOS, .ENV ouvre le vrai .env
        "git grep -f .ENV motif",
        "git show HEAD:.Env",
        "git log -- .ENVRC",
    ],
)
def test_commandes_refusees(commande):
    assert code_pour(commande) == 2


def code_read(chemin: str) -> int:
    entree = json.dumps({"tool_name": "Read", "tool_input": {"file_path": chemin}}).encode()
    return lancer(entree).returncode


@pytest.mark.parametrize(
    "chemin",
    ["/projet/app/main.py", "CLAUDE.md", "/projet/tests/test_env.py", "/projet/app/config.env.py"],
)
def test_read_permis(chemin):
    assert code_read(chemin) == 0


@pytest.mark.parametrize(
    "chemin",
    ["/projet/.env", ".env", "/projet/.env.local", "/projet/app/.env.production", "/projet/.envrc",
     "/projet/.env.example", "/projet/.ENV", "/projet/.Env", "/projet/.ENV.local", "/projet/.EnvRC"],
)
def test_read_env_refuse(chemin):
    assert code_read(chemin) == 2


def code_outil(outil: str, entree_outil: dict) -> int:
    return lancer(json.dumps({"tool_name": outil, "tool_input": entree_outil}).encode()).returncode


@pytest.mark.parametrize(
    "outil, entree_outil",
    [
        ("Grep", {"pattern": "SessionLocal", "path": "/projet/app", "glob": "*.py"}),
        ("Grep", {"pattern": "def ", "glob": "*.py"}),
        ("Glob", {"pattern": "tests/**/*.py"}),
    ],
)
def test_grep_glob_permis(outil, entree_outil):
    assert code_outil(outil, entree_outil) == 0


@pytest.mark.parametrize(
    "outil, entree_outil",
    [
        ("Grep", {"pattern": "SECRET", "path": "/projet/.env"}),
        ("Grep", {"pattern": "SECRET", "path": "/projet/.envrc"}),
        ("Grep", {"pattern": "SECRET", "glob": ".env*"}),
        ("Glob", {"pattern": "**/.env*"}),
        # Casse
        ("Grep", {"pattern": "SECRET", "path": "/projet/.ENV", "glob": "*"}),
        ("Grep", {"pattern": "SECRET", "glob": ".ENV"}),
        # Jokers sans « .env » littéral
        ("Grep", {"pattern": "SECRET", "path": "/projet", "glob": ".en[v]"}),
        ("Grep", {"pattern": "SECRET", "path": "/projet", "glob": ".e?v"}),
        ("Grep", {"pattern": "SECRET", "path": "/projet", "glob": "*nv"}),
        ("Grep", {"pattern": "SECRET", "path": "/projet", "glob": "*"}),
        ("Grep", {"pattern": "SECRET", "path": "/projet", "glob": "{.e,x}nv"}),
        ("Glob", {"pattern": "**/*"}),
        ("Glob", {"pattern": "**/.e*"}),
        # Grep sans filtre sur un dossier
        ("Grep", {"pattern": "SECRET", "path": "/projet"}),
    ],
)
def test_grep_glob_env_refuse(outil, entree_outil):
    assert code_outil(outil, entree_outil) == 2


@pytest.mark.parametrize(
    "entree",
    [b"pas du json", b"\xff\xfe\x00", b"{}", b'{"tool_input": {"command": 42}}', b'"texte"'],
)
def test_erreur_du_hook_bloque(entree):
    assert lancer(entree).returncode == 2
