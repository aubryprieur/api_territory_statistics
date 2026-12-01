#!/usr/bin/env python3
"""Hook PreToolUse du sous-agent relecteur : lecture seule du dépôt, jamais de fichier de secrets.

Bash — commandes permises, une seule à la fois : git diff, show, log, status, merge-base, rev-parse,
grep (remplace l'outil Grep) et ls-files (remplace l'outil Glob). Refusés :
- enchaînements, redirections, substitutions (; & | < > ` $ \\ retour à la ligne), options globales
  avant la sous-commande (git -c …) ;
- jokers du shell hors guillemets (* ? [ {) : le shell les développe avant git (.en? → .env) ;
- tout argument qui désigne un fichier de secrets (.env, .env.*, .envrc), y compris accolé à une
  option (-f.env, --file=.env, HEAD:.env) ;
- diff, show, log… : options qui écrivent, lancent un programme ou lisent un fichier choisi
  (--output, --ext-diff, --show-signature, --no-index, --orderfile, -O, --pathspec-from-file),
  y compris abrégées (git accepte --outp=…) ;
- git grep : seules les options de la liste OPTIONS_GREP sont acceptées (liste blanche), ce qui
  écarte -f/--file, -O, --untracked, --no-exclude-standard, --no-index…
Read, Grep, Glob — refuse un chemin, un motif ou un filtre qui vise un fichier de secrets.

Toute commande refusée, et toute erreur du hook lui-même, sort avec le code 2, le seul qui bloque.
Dans l'en-tête de l'agent, « || exit 2 » couvre aussi un python3 introuvable.
Testé par tests/test_hook_relecteur.py.
"""
from __future__ import annotations

import fnmatch
import json
import re
import shlex
import sys

SOUS_COMMANDES = ("diff", "show", "log", "status", "merge-base", "rev-parse", "grep", "ls-files")
FORME = re.compile(r"^git [a-z-]+( [^;&|<>`$\\\n\r]*)?$")
OPTIONS_INTERDITES = (
    "--output", "--ext-diff", "--show-signature", "--no-index", "--orderfile", "--pathspec-from-file",
)
OPTIONS_GREP = {
    "-e", "--and", "--or", "--not", "--all-match", "--cached", "--column", "--count",
    "--extended-regexp", "--files-with-matches", "--files-without-match", "--fixed-strings",
    "--function-context", "--heading", "--break", "--ignore-case", "--invert-match", "--line-number",
    "--name-only", "--only-matching", "--perl-regexp", "--show-function", "--word-regexp", "--full-name",
}
OPTIONS_GREP_COURTES = re.compile(r"^-[nilLwcvEFPhHIopWz]+$|^-[ABCm]\d*$")
OPTIONS_GREP_AVEC_VALEUR = re.compile(r"^--(context|after-context|before-context|max-count|max-depth)=\d+$")
# Sans tenir compte de la casse : sur macOS, .ENV ouvre le même fichier que .env.
SECRET = re.compile(r"(^|[=/:]|^-[A-Za-z])\.env(rc|\.[^/\s]*)?$", re.IGNORECASE)
# Noms qu'un filtre (glob de Grep, motif de Glob) ne doit pas pouvoir désigner.
NOMS_SECRETS = (".env", ".ENV", ".Env", ".envrc", ".env.local", ".env.production", ".env.x")


def filtre_vise_un_secret(filtre: str) -> bool:
    """Vrai si le motif à jokers peut désigner un fichier de secrets (.en[v], .e?v, *nv, **/*…)."""
    if "{" in filtre or lecture_interdite(filtre):  # accolades : on ne les développe pas, on refuse
        return True
    motif = filtre.lower()
    return any(
        fnmatch.fnmatchcase(chemin, motif)
        for nom in NOMS_SECRETS
        for chemin in (nom.lower(), f"dossier/{nom.lower()}")
    )


def lecture_interdite(chemin: str) -> bool:
    """Vrai si le chemin (ou l'argument) désigne .env, une variante .env.* ou .envrc."""
    return bool(SECRET.search(chemin.replace("\\", "/").strip()))


def _jokers_hors_guillemets(commande: str) -> bool:
    guillemet = None
    for car in commande:
        if guillemet:
            if car == guillemet:
                guillemet = None
        elif car in "'\"":
            guillemet = car
        elif car in "*?[{":
            return True
    return False


def _option_interdite(jeton: str) -> bool:
    """Vrai si le jeton est une option interdite, entière ou abrégée (--outp=f), ou -O<fichier>."""
    nom = jeton.split("=", 1)[0]
    if re.match(r"^-[^-]*O", jeton):
        return True
    return nom.startswith("--") and len(nom) > 2 and any(o.startswith(nom) for o in OPTIONS_INTERDITES)


def _option_grep_permise(jeton: str) -> bool:
    return (
        jeton in OPTIONS_GREP
        or bool(OPTIONS_GREP_COURTES.match(jeton))
        or bool(OPTIONS_GREP_AVEC_VALEUR.match(jeton))
    )


def raison_du_refus(commande: str) -> str | None:
    """Renvoie None si la commande Bash est permise, sinon la raison du refus."""
    commande = commande.strip()
    if not FORME.match(commande):
        return "forme refusée (enchaînement, redirection, substitution ou option globale)"
    if _jokers_hors_guillemets(commande):
        return "joker du shell hors guillemets (* ? [ {)"
    jetons = shlex.split(commande)
    sous_commande = jetons[1]
    if sous_commande not in SOUS_COMMANDES:
        return f"sous-commande « {sous_commande} » non permise"
    apres_double_tiret = False
    for jeton in jetons[2:]:
        if lecture_interdite(jeton):
            return f"argument « {jeton} » : fichier de secrets"
        if apres_double_tiret or not jeton.startswith("-"):
            continue
        if jeton == "--":
            apres_double_tiret = True
        elif sous_commande == "grep":
            if not _option_grep_permise(jeton):
                return f"option « {jeton} » hors de la liste blanche de git grep"
        elif _option_interdite(jeton):
            return f"option « {jeton} » interdite"
    return None


def raison_du_refus_outil(nom_outil: str, entree: dict) -> str | None:
    """Read, Grep, Glob : refuse un chemin, un motif ou un filtre qui vise un fichier de secrets."""
    # Chemins comparés exactement (sans casse) ; filtres à jokers testés contre les noms de secrets.
    chemins = {"Read": ("file_path",), "Grep": ("path",), "Glob": ("path",)}[nom_outil]
    filtres = {"Read": (), "Grep": ("glob",), "Glob": ("pattern",)}[nom_outil]
    for champ in chemins + filtres:
        valeur = entree.get(champ)
        if valeur is None:
            continue
        if not isinstance(valeur, str):
            raise TypeError(f"champ {champ} non textuel")
        if lecture_interdite(valeur) or (champ in filtres and filtre_vise_un_secret(valeur)):
            return f"{champ} « {valeur} » peut viser un fichier de secrets"
    if nom_outil == "Grep" and not entree.get("glob"):
        # Sans filtre, une recherche dans un dossier pourrait parcourir les fichiers cachés ou ignorés.
        return "Grep sans filtre glob (donner par exemple glob « *.py »)"
    return None


def main() -> int:
    try:
        entree = json.load(sys.stdin)
        nom_outil = entree.get("tool_name", "Bash")
        if nom_outil in ("Read", "Grep", "Glob"):
            raison = raison_du_refus_outil(nom_outil, entree["tool_input"])
            cible = json.dumps(entree["tool_input"], ensure_ascii=False)
        else:
            cible = entree["tool_input"]["command"]
            if not isinstance(cible, str):
                raise TypeError("commande non textuelle")
            raison = raison_du_refus(cible)
    except Exception as erreur:  # le hook ne doit jamais laisser passer une commande en plantant
        print(f"Relecteur : erreur du hook ({erreur!r}), refusé.", file=sys.stderr)
        return 2
    if raison is None:
        return 0
    print(
        f"Relecteur en lecture seule : {raison}. Bash permis : git {'|'.join(SOUS_COMMANDES)}, une commande "
        f"à la fois ; jamais .env, .env.* ni .envrc. Refusé : {cible}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
