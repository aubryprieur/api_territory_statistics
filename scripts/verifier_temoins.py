"""
Vérifie les valeurs servies par l'API contre des valeurs publiées relevées à la main (AUDIT.md, « Véracité des
données », test 1).

Fichier des témoins : tests/fixtures/temoins.csv, une ligne par valeur :
    theme, niveau, code, territoire, annee, champ, attendu, tolerance, ou_lire, source
  - attendu vide  → ligne pas encore relevée : ignorée (comptée « à relever ») ;
  - attendu « NA » → donnée non publiée (secret statistique) : l'API doit renvoyer une valeur vide, ou ne pas
    avoir ce millésime pour ce territoire (l'INSEE n'a publié aucune ligne) ;
  - sinon nombre (point ou virgule décimale, espaces ignorés), comparé avec une tolérance ABSOLUE :
    1 pour un effectif (l'INSEE arrondit à l'unité), 0.1 pour un taux en %, 10 pour un montant en €.

L'API est seulement LUE (GET), en production comme en local : aucune écriture, aucune base touchée.
Authentification : jeton dans la variable TERRITORY_API_TOKEN, sinon identifiant et mot de passe demandés au
clavier (getpass, jamais en argument). Le jeton et le mot de passe ne sont jamais affichés.

Usage :
    python scripts/verifier_temoins.py --url https://<api>                 # tous les témoins relevés
    python scripts/verifier_temoins.py --url http://localhost:8000 --theme housing --code 76681
Code de sortie : 0 si aucun écart, 1 sinon (2 si erreur d'usage ou d'authentification).
Dépendances : bibliothèque standard uniquement.
"""
import argparse
import csv
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

FICHIER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures",
                       "temoins.csv")

# thème → (préfixe des endpoints, clé des données annuelles dans la réponse)
THEMES = {
    "population": ("/population-structure", "population_data"),
    "housing": ("/housing", "housing_data"),
    "employment": ("/employment-activity", "employment_data"),
    "revenues": ("/revenues-poverty", "revenues_data"),
}
NIVEAUX = {"COM": "commune", "ARM": "commune", "EPCI": "epci", "DEP": "department", "REG": "region"}
LOCAUX = {"localhost", "127.0.0.1", "::1"}


def erreur(msg):
    print(f"Erreur : {msg}", file=sys.stderr)
    sys.exit(2)


def lire_temoins(chemin, theme=None, code=None):
    with open(chemin, encoding="utf-8", newline="") as f:
        lignes = list(csv.DictReader(f))
    return [r for r in lignes if (not theme or r["theme"] == theme) and (not code or r["code"] == code)]


def lisible(v):
    """Nombre sans notation scientifique : 1260960.0 → '1 260 960', 15486.83 → '15 486.83'."""
    texte = f"{float(v):,.2f}".rstrip("0").rstrip(".")
    return texte.replace(",", " ")


def nombre(texte):
    return float(texte.replace(" ", "").replace("\xa0", "").replace(" ", "").replace(",", "."))


class Api:
    def __init__(self, url, jeton):
        self.url = url.rstrip("/")
        self.jeton = jeton
        self.cache = {}

    @classmethod
    def connecter(cls, url):
        parts = urllib.parse.urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            erreur(f"URL invalide : {url}")
        if parts.scheme == "http" and parts.hostname not in LOCAUX:
            erreur("http n'est accepté qu'en local : utiliser https (le jeton circulerait en clair)")
        jeton = os.environ.get("TERRITORY_API_TOKEN")
        if not jeton:
            utilisateur = input("Identifiant API : ").strip()
            mot_de_passe = getpass.getpass("Mot de passe : ")
            corps = urllib.parse.urlencode({"username": utilisateur, "password": mot_de_passe}).encode()
            req = urllib.request.Request(f"{url.rstrip('/')}/token", data=corps, method="POST",
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    jeton = json.load(r)["access_token"]
            except urllib.error.HTTPError as e:
                erreur(f"authentification refusée (HTTP {e.code})")
            except (urllib.error.URLError, KeyError, ValueError) as e:
                erreur(f"authentification impossible : {e}")
        return cls(url, jeton)

    def territoire(self, theme, niveau, code):
        cle = (theme, niveau, code)
        if cle not in self.cache:
            prefixe = THEMES[theme][0]
            chemin = f"{prefixe}/france" if niveau == "FRANCE" else \
                f"{prefixe}/{NIVEAUX[niveau]}/{urllib.parse.quote(code)}"
            req = urllib.request.Request(self.url + chemin, headers={"Authorization": f"Bearer {self.jeton}"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    self.cache[cle] = json.load(r)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    erreur("jeton refusé ou expiré (HTTP 401)")
                self.cache[cle] = {"error": f"HTTP {e.code} sur {chemin}"}
            except urllib.error.URLError as e:
                self.cache[cle] = {"error": f"API injoignable : {e.reason}"}
        return self.cache[cle]


def verifier(ligne, corps):
    """Renvoie (statut, détail) ; statut ∈ ok, ecart, absent."""
    if "error" in corps:
        return "absent", corps["error"]
    annuel = corps.get(THEMES[ligne["theme"]][1]) or {}
    annee = str(int(ligne["annee"]))
    attendu = ligne["attendu"].strip()
    non_publie = attendu.upper() == "NA"
    if annee not in annuel:
        disponibles = ", ".join(sorted(annuel)) or "aucun"
        if non_publie:  # aucune ligne publiée pour ce millésime : c'est la forme habituelle du secret statistique
            return "ok", f"non publiée comme attendu (millésime {annee} absent ; disponibles : {disponibles})"
        return "absent", f"millésime {annee} absent (disponibles : {disponibles})"
    if ligne["champ"] not in annuel[annee]:
        return "absent", f"champ {ligne['champ']} absent de la réponse"
    servi = annuel[annee][ligne["champ"]]
    if non_publie:
        return ("ok", "vide comme attendu") if servi is None else ("ecart", f"API {lisible(servi)}, attendu vide (NA)")
    if servi is None:
        return "ecart", f"API vide, attendu {attendu}"
    a, tol = nombre(attendu), nombre(ligne["tolerance"] or "0")
    ecart = abs(float(servi) - a)
    detail = f"API {lisible(servi)}, attendu {lisible(a)}, écart {lisible(ecart)} (tolérance {lisible(tol)})"
    return ("ok" if ecart <= tol + 1e-9 else "ecart"), detail  # 1e-9 : arrondis flottants (8.1 - 8.0)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--url", required=True, help="URL de l'API (https en production, http seulement en local)")
    p.add_argument("--fichier", default=FICHIER, help="fichier des témoins (défaut : tests/fixtures/temoins.csv)")
    p.add_argument("--theme", choices=sorted(THEMES), help="limiter à un thème")
    p.add_argument("--code", help="limiter à un code territoire")
    args = p.parse_args()

    lignes = lire_temoins(args.fichier, args.theme, args.code)
    inconnus = {r["theme"] for r in lignes} - set(THEMES)
    if inconnus:
        erreur(f"thème(s) inconnu(s) dans {args.fichier} : {sorted(inconnus)}")
    a_verifier = [r for r in lignes if r["attendu"].strip()]
    a_relever = len(lignes) - len(a_verifier)
    if not a_verifier:
        print(f"Aucune valeur relevée parmi {len(lignes)} ligne(s) : remplir la colonne « attendu » de {args.fichier}.")
        return 0

    api = Api.connecter(args.url)
    compte = {"ok": 0, "ecart": 0, "absent": 0}
    marque = {"ok": "✓", "ecart": "✗", "absent": "?"}
    for r in a_verifier:
        statut, detail = verifier(r, api.territoire(r["theme"], r["niveau"], r["code"]))
        compte[statut] += 1
        print(f"{marque[statut]} {r['theme']:<10} {r['niveau']:<6} {r['code']:<9} {r['annee']} "
              f"{r['champ']:<28} {detail}   [{r['territoire']}]")

    print(f"\n{compte['ok']} conforme(s), {compte['ecart']} écart(s), {compte['absent']} absent(s) côté API, "
          f"{a_relever} ligne(s) à relever.")
    return 1 if compte["ecart"] or compte["absent"] else 0


if __name__ == "__main__":
    sys.exit(main())
