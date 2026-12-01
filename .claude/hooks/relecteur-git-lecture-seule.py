#!/usr/bin/env python3
"""Hook PreToolUse du sous-agent relecteur : n'autorise Bash que pour lire l'historique git.

Commandes permises : git diff, show, log, status, merge-base, rev-parse, une seule à la fois.
Refusés : enchaînements et redirections (; & | < > ` $ retour à la ligne), options globales
avant la sous-commande (git -c …), --output (écrit un fichier) et --ext-diff (lance un programme).
Code de sortie 2 = commande bloquée, le message sur stderr est renvoyé à l'agent.
"""
import json
import re
import sys

SOUS_COMMANDES = r"(diff|show|log|status|merge-base|rev-parse)"
PERMISE = re.compile(rf"^git {SOUS_COMMANDES}( [^;&|<>`$\\\n\r]*)?$")
OPTIONS_INTERDITES = ("--output", "--ext-diff")


def main() -> int:
    try:
        commande = json.load(sys.stdin).get("tool_input", {}).get("command", "").strip()
    except (json.JSONDecodeError, AttributeError):
        print("Relecteur : entrée du hook illisible, commande refusée.", file=sys.stderr)
        return 2
    if PERMISE.match(commande) and not any(opt in commande for opt in OPTIONS_INTERDITES):
        return 0
    print(
        "Relecteur en lecture seule : seules les commandes « git diff|show|log|status|merge-base|rev-parse » "
        "sont permises, une à la fois, sans redirection, enchaînement, --output ni --ext-diff. "
        f"Refusé : {commande!r}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
