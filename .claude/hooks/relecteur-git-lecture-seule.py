#!/usr/bin/env python3
"""Hook PreToolUse du sous-agent relecteur : n'autorise Bash que pour lire le dépôt avec git.

Commandes permises, une seule à la fois : git diff, show, log, status, merge-base, rev-parse,
grep (remplace l'outil Grep) et ls-files (remplace l'outil Glob).
Refusés :
- enchaînements et redirections (; & | < > ` $ \\ retour à la ligne), options globales avant la
  sous-commande (git -c …) ;
- --output (écrit un fichier), --ext-diff et --show-signature (lancent un programme), --no-index
  (lit hors du dépôt), y compris sous forme abrégée (git accepte --outp=…) ;
- pour git grep : -O / --open-files-in-pager (lance un programme), --untracked et
  --no-exclude-standard (lisent les fichiers ignorés, dont .env).
Pour l'outil Read : refuse .env et ses variantes (.env.local…), sauf .env.example.

Toute commande refusée, et toute erreur du hook lui-même, sort avec le code 2, le seul qui bloque
la commande. Dans l'en-tête de l'agent, « || exit 2 » couvre aussi un python3 introuvable.
Testé par tests/test_hook_relecteur.py.
"""
from __future__ import annotations

import json
import re
import shlex
import sys

SOUS_COMMANDES = ("diff", "show", "log", "status", "merge-base", "rev-parse", "grep", "ls-files")
FORME = re.compile(r"^git [a-z-]+( [^;&|<>`$\\\n\r]*)?$")
OPTIONS_INTERDITES = ("--output", "--ext-diff", "--no-index", "--show-signature")
OPTIONS_INTERDITES_GREP = ("--open-files-in-pager", "--untracked", "--no-exclude-standard")


def lecture_interdite(chemin: str) -> bool:
    """Vrai pour .env et ses variantes (.env.local, .env.production…), sauf .env.example."""
    nom = chemin.replace("\\", "/").rsplit("/", 1)[-1]
    return (nom == ".env" or nom.startswith(".env.")) and nom != ".env.example"


def _option_interdite(jeton: str, interdites: tuple[str, ...]) -> bool:
    """Vrai si le jeton est une option interdite, entière ou abrégée (--outp=f), avec ou sans valeur."""
    nom = jeton.split("=", 1)[0]
    return nom.startswith("--") and len(nom) > 2 and any(o.startswith(nom) for o in interdites)


def raison_du_refus(commande: str) -> str | None:
    """Renvoie None si la commande est permise, sinon la raison du refus."""
    commande = commande.strip()
    if not FORME.match(commande):
        return "forme refusée (enchaînement, redirection, substitution ou option globale)"
    jetons = shlex.split(commande)
    sous_commande = jetons[1]
    if sous_commande not in SOUS_COMMANDES:
        return f"sous-commande « {sous_commande} » non permise"
    interdites = OPTIONS_INTERDITES + (OPTIONS_INTERDITES_GREP if sous_commande == "grep" else ())
    for jeton in jetons[2:]:
        if jeton == "--":
            break
        if _option_interdite(jeton, interdites):
            return f"option « {jeton} » interdite"
        if sous_commande == "grep" and re.match(r"^-[^-]*O", jeton):
            return f"option « {jeton} » interdite (-O lance un programme)"
    return None


def main() -> int:
    try:
        entree = json.load(sys.stdin)
        if entree.get("tool_name") == "Read":
            chemin = entree["tool_input"]["file_path"]
            if not lecture_interdite(chemin):
                return 0
            print(f"Relecteur : lecture de {chemin!r} interdite (fichier de secrets).", file=sys.stderr)
            return 2
        commande = entree["tool_input"]["command"]
        raison = raison_du_refus(commande)
    except Exception as erreur:  # le hook ne doit jamais laisser passer une commande en plantant
        print(f"Relecteur : erreur du hook ({erreur!r}), commande refusée.", file=sys.stderr)
        return 2
    if raison is None:
        return 0
    print(
        f"Relecteur en lecture seule : {raison}. Permis : git {'|'.join(SOUS_COMMANDES)}, une commande "
        f"à la fois, sans redirection ni enchaînement. Refusé : {commande!r}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
