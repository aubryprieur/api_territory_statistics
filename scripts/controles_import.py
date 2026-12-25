"""
Contrôles communs des imports `*_by_territory` (skill .claude/skills/importer-donnees).

Deux familles de contrôles sur le DataFrame préparé par un script d'import (colonnes geo_level, geo_code, year
puis les mesures) :
  - BLOQUANTS : l'import est refusé (avant écriture) ou annulé (après écriture, dans la même transaction) ;
  - AVERTISSEMENTS : affichés, la décision revient à l'utilisateur.

Écriture : `ecrire_et_verifier` remplace uniquement les millésimes importés (jamais toute la table), puis, dans la
même transaction, vérifie que les autres millésimes sont intacts et relit un échantillon. Commit seulement si tout
est vert, rollback sinon.

Usage dans un script d'import : voir .claude/skills/importer-donnees/modele/import_modele.py.
"""
import io
import logging
import math
import os
import re
import sys

import pandas as pd

logger = logging.getLogger(__name__)

CLE = ["geo_level", "geo_code", "year"]
FORMATS = {
    "COM": r"^(\d{5}|2[AB]\d{3})$",
    "ARM": r"^\d{5}$",
    "EPCI": r"^\d{9}$",
    "DEP": r"^(\d{2}|2[AB]|97\d)$",
    "REG": r"^\d{2}$",
    "FRANCE": r"^F[A-Z]$",  # FM = France métropolitaine, FE = France entière
}
LOCAL_HOSTS = {None, "", "localhost", "127.0.0.1", "::1"}


# --------------------------------------------------------------------------------------------- rapport
class Rapport:
    """Collecte les résultats des contrôles. `bloquants` vide = import autorisé."""

    def __init__(self, titre=""):
        self.titre = titre
        self.bloquants, self.avertissements, self.infos = [], [], []

    def bloquant(self, msg):
        self.bloquants.append(msg)

    def avertissement(self, msg):
        self.avertissements.append(msg)

    def info(self, msg):
        self.infos.append(msg)

    @property
    def ok(self):
        return not self.bloquants

    def afficher(self):
        print(f"\n===== Rapport de contrôle{' : ' + self.titre if self.titre else ''} =====")
        for titre, lignes, marque in (("Informations", self.infos, "ℹ️ "), ("Avertissements", self.avertissements, "⚠️ "),
                                      ("BLOQUANTS", self.bloquants, "❌")):
            print(f"\n{titre} ({len(lignes)})")
            for ligne in lignes:
                print(f"  {marque} {ligne}")
        print(f"\nRésultat : {'OK, import autorisé' if self.ok else 'REFUSÉ'}"
              f" — {len(self.bloquants)} bloquant(s), {len(self.avertissements)} avertissement(s)\n")
        return self

    def exiger_ok(self):
        if not self.ok:
            raise SystemExit(f"Import refusé : {len(self.bloquants)} contrôle(s) bloquant(s).")


def _exemples(valeurs, n=5):
    valeurs = list(valeurs)
    return ", ".join(map(str, valeurs[:n])) + (f"… (+{len(valeurs) - n})" if len(valeurs) > n else "")


# --------------------------------------------------------------------------------------------- bloquants
def controler_structure(data, mesures, rapport):
    """Colonnes, niveaux, années, formats de codes, unicité de la clé, valeurs infinies."""
    manquantes = [c for c in CLE + list(mesures) if c not in data.columns]
    if manquantes:
        rapport.bloquant(f"Colonnes absentes : {manquantes}")
        return
    if data.empty:
        rapport.bloquant("Aucune ligne à importer")
        return
    niveaux = set(data.geo_level.unique()) - set(FORMATS)
    if niveaux:
        rapport.bloquant(f"Niveaux inconnus : {sorted(niveaux)} (attendus : {sorted(FORMATS)})")
    if data.year.isna().any() or not pd.api.types.is_integer_dtype(data.year):
        rapport.bloquant("Colonne year vide ou non entière")
    if data.geo_code.isna().any() or not data.geo_code.map(lambda v: isinstance(v, str)).all():
        rapport.bloquant("geo_code doit être du texte non vide (codes en chaîne, zéros conservés)")
        return
    for niveau, motif in FORMATS.items():
        codes = data.loc[data.geo_level == niveau, "geo_code"]
        invalides = codes[~codes.str.match(motif)]
        if len(invalides):
            rapport.bloquant(f"{len(invalides)} code(s) {niveau} au mauvais format ({motif}) : "
                             f"{_exemples(invalides.unique())}")
    doublons = data[data.duplicated(CLE, keep=False)]
    if len(doublons):
        rapport.bloquant(f"{len(doublons)} ligne(s) en doublon sur {CLE} : "
                         f"{_exemples(doublons[CLE].drop_duplicates().itertuples(index=False, name=None))}")
    for col in mesures:
        valeurs = pd.to_numeric(data[col], errors="coerce")
        non_num = data[col].notna() & valeurs.isna()
        if non_num.any():
            rapport.bloquant(f"{col} : {int(non_num.sum())} valeur(s) non numérique(s) "
                             f"({_exemples(data.loc[non_num, col].unique())}) — secret statistique → NULL, pas texte")
        if valeurs.map(lambda v: isinstance(v, float) and math.isinf(v)).any():
            rapport.bloquant(f"{col} : valeur(s) infinie(s)")
        if valeurs.notna().sum() == 0:
            rapport.bloquant(f"{col} : entièrement vide")
    annees = sorted(data.year.dropna().unique().tolist())
    rapport.info(f"{len(data):,} lignes, millésime(s) {annees}, par niveau : "
                 f"{data.groupby('geo_level').size().to_dict()}")


def controler_bornes(data, rapport, taux=(), positifs=(), bornes=None):
    """Taux dans [0, 100], effectifs ≥ 0, bornes personnalisées {colonne: (min, max)}."""
    regles = {c: (0, 100) for c in taux}
    regles.update({c: (0, None) for c in positifs})
    regles.update(bornes or {})
    for col, (mini, maxi) in regles.items():
        v = pd.to_numeric(data[col], errors="coerce")
        masque = pd.Series(False, index=data.index)
        if mini is not None:
            masque |= v < mini
        if maxi is not None:
            masque |= v > maxi
        hors = data[masque]
        if len(hors):
            rapport.bloquant(f"{col} : {len(hors)} valeur(s) hors [{mini}, {maxi}] : "
                             f"{_exemples(hors[['geo_level', 'geo_code', col]].itertuples(index=False, name=None))}")


def controler_temoins(data, temoins, rapport):
    """Valeurs publiées connues : [(niveau, code, année, colonne, attendu, tolérance relative)]. Bloquant."""
    for niveau, code, annee, col, attendu, tol in temoins:
        r = data[(data.geo_level == niveau) & (data.geo_code == code) & (data.year == annee)]
        if r.empty or pd.isna(r.iloc[0][col]):
            rapport.bloquant(f"Témoin {niveau} {code} {annee} {col} absent (attendu {attendu})")
            continue
        valeur = float(r.iloc[0][col])
        ecart = abs(valeur - attendu) / abs(attendu) if attendu else abs(valeur)
        if ecart > tol:
            rapport.bloquant(f"Témoin {niveau} {code} {annee} {col} = {valeur:g}, attendu {attendu:g} "
                             f"(écart {ecart:.1%} > {tol:.1%})")
        else:
            rapport.info(f"Témoin {niveau} {code} {annee} {col} = {valeur:g} ✓ (attendu {attendu:g})")


# --------------------------------------------------------------------------------------------- avertissements
def controler_referentiel(data, referentiel, rapport):
    """Codes inconnus du référentiel geo_codes, et couverture par niveau (COM, EPCI, DEP, REG)."""
    if not referentiel or not referentiel.get("COM"):
        rapport.avertissement("Référentiel geo_codes vide : couverture et codes inconnus non vérifiés")
        return
    for niveau in ("COM", "EPCI", "DEP", "REG"):
        codes = set(data.loc[data.geo_level == niveau, "geo_code"])
        if not codes:
            continue
        attendus = referentiel[niveau]
        inconnus, absents = codes - attendus, attendus - codes
        rapport.info(f"{niveau} : {len(codes & attendus):,}/{len(attendus):,} territoires du référentiel couverts")
        if inconnus:
            rapport.avertissement(f"{niveau} : {len(inconnus)} code(s) absent(s) de geo_codes (géographie d'une "
                                  f"autre année ?) : {_exemples(sorted(inconnus))}")
        if absents and len(absents) / len(attendus) > 0.01:
            rapport.avertissement(f"{niveau} : {len(absents)} territoire(s) du référentiel sans ligne "
                                  f"({len(absents) / len(attendus):.1%}) : {_exemples(sorted(absents))}")


def controler_additivite(data, effectifs, referentiel, rapport, tolerance=0.02):
    """Somme des enfants ≈ parent (COM→DEP, DEP→REG) pour des effectifs additifs. Écart > tolérance : avertissement."""
    if not effectifs:
        return
    if not referentiel or not referentiel.get("com_dep"):
        rapport.avertissement("Référentiel geo_codes vide : additivité non vérifiée")
        return
    for enfant, parent, lien in (("COM", "DEP", "com_dep"), ("DEP", "REG", "dep_reg")):
        e = data[data.geo_level == enfant].copy()
        p = data[data.geo_level == parent]
        if e.empty or p.empty:
            continue
        e["parent"] = e.geo_code.map(referentiel[lien])
        for col in effectifs:
            sommes = e.groupby(["year", "parent"])[col].sum(min_count=1)
            p_idx = p.set_index(["year", "geo_code"])[col]
            comp = pd.concat([sommes.rename("somme"), p_idx.rename("parent")], axis=1, join="inner").dropna()
            if comp.empty:
                continue
            ecart = (comp.somme - comp.parent).abs() / comp.parent.abs().where(comp.parent != 0)
            hors = comp[ecart > tolerance]
            if len(hors):
                rapport.avertissement(
                    f"{col} : somme {enfant} ≠ {parent} (> {tolerance:.0%}) pour {len(hors)}/{len(comp)} "
                    f"{parent} (secret statistique ?) : "
                    + _exemples(f"{k[1]} {r.somme:,.0f}/{r.parent:,.0f}" for k, r in hors.iterrows()))
            else:
                rapport.info(f"{col} : somme {enfant} = {parent} (± {tolerance:.0%}) pour {len(comp)} {parent}")


def controler_evolution(data, precedent, mesures, rapport, seuil=0.5):
    """Compare au millésime précédent en base : variations > seuil, changement d'unité, hausse des vides."""
    if precedent is None or precedent.empty:
        rapport.info("Pas de millésime précédent en base : évolution non vérifiée")
        return
    annee_prec = int(precedent.year.max())
    comp = data.merge(precedent, on=["geo_level", "geo_code"], suffixes=("", "_prec"))
    for col in mesures:
        if f"{col}_prec" not in comp.columns:
            continue
        a, b = pd.to_numeric(comp[col], errors="coerce"), pd.to_numeric(comp[f"{col}_prec"], errors="coerce")
        ok = a.notna() & b.notna() & (b != 0)
        if not ok.any():
            continue
        ratio = a[ok] / b[ok]
        mediane = float(ratio.median())
        if not 0.5 <= mediane <= 2:
            rapport.avertissement(f"{col} : rapport médian {mediane:.3g} avec {annee_prec} — changement d'unité "
                                  f"(%, ‰, milliers) ou de définition ?")
        fortes = ((ratio - 1).abs() > seuil)
        part = float(fortes.mean())
        msg = f"{col} : {int(fortes.sum())}/{int(ok.sum())} territoires varient de plus de {seuil:.0%} depuis {annee_prec}"
        (rapport.avertissement if part > 0.05 else rapport.info)(msg + f" ({part:.1%})")
    for col in mesures:
        for niveau, groupe in data.groupby("geo_level"):
            avant = precedent[precedent.geo_level == niveau]
            if avant.empty or col not in avant.columns:
                continue
            vide_n, vide_p = groupe[col].isna().mean(), avant[col].isna().mean()
            if vide_n - vide_p > 0.05:
                rapport.avertissement(f"{col} {niveau} : {vide_n:.1%} de vides contre {vide_p:.1%} en {annee_prec}")


def controler(data, mesures, *, taux=(), positifs=(), effectifs_additifs=(), bornes=None, temoins=(),
              referentiel=None, precedent=None, titre=""):
    """Enchaîne tous les contrôles sur le DataFrame préparé et renvoie le Rapport (déjà affiché)."""
    rapport = Rapport(titre)
    controler_structure(data, mesures, rapport)
    if rapport.ok:
        controler_bornes(data, rapport, taux=taux, positifs=positifs, bornes=bornes)
        controler_temoins(data, temoins, rapport)
        controler_referentiel(data, referentiel, rapport)
        controler_additivite(data, list(effectifs_additifs), referentiel, rapport)
        controler_evolution(data, precedent, mesures, rapport)
    return rapport.afficher()


# --------------------------------------------------------------------------------------------- base
def connecter():
    """Connexion psycopg2 sur DATABASE_URL, qui doit être passée explicitement (jamais lue dans .env)."""
    if not os.environ.get("DATABASE_URL"):
        raise SystemExit("DATABASE_URL doit être passée explicitement (le .env peut viser la production).")
    import psycopg2
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app.database import engine
    url = engine.url
    params = dict(host=url.host, port=url.port or 5432, dbname=url.database, user=url.username, password=url.password)
    if url.host not in LOCAL_HOSTS:
        params["sslmode"] = "require"
    logger.info(f"🔌 Base visée : {url.host or 'localhost'}/{url.database} "
                f"({'LOCALE' if url.host in LOCAL_HOSTS else 'DISTANTE'})")
    return psycopg2.connect(**params)


def lire_referentiel(conn):
    """Codes attendus par niveau et liens COM→DEP, DEP→REG, depuis geo_codes."""
    ref = pd.read_sql("SELECT codgeo, epci, dep, reg FROM geo_codes", conn)
    return {
        "COM": set(ref.codgeo),
        "EPCI": set(ref.epci.dropna()),
        "DEP": set(ref.dep),
        "REG": set(ref.reg),
        "com_dep": dict(zip(ref.codgeo, ref.dep)),
        "dep_reg": dict(zip(ref.dep, ref.reg)),
    }


def _ident(nom):
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", nom):
        raise ValueError(f"Identifiant SQL invalide : {nom}")
    return nom


def lire_precedent(conn, table, mesures, avant_annee):
    """Lignes du dernier millésime strictement antérieur à `avant_annee`, ou None."""
    cols = ", ".join(_ident(c) for c in CLE + list(mesures))
    with conn.cursor() as cur:
        cur.execute(f"SELECT max(year) FROM {_ident(table)} WHERE year < %s", (int(avant_annee),))
        annee = cur.fetchone()[0]
    if annee is None:
        return None
    return pd.read_sql(f"SELECT {cols} FROM {_ident(table)} WHERE year = %(y)s", conn, params={"y": annee})


def photo(conn, table, mesures):
    """Lignes, sommes et vides par (year, geo_level) : sert à comparer la table avant et après l'import."""
    agg = ", ".join(f"sum({_ident(c)}) AS sum_{c}, count({_ident(c)}) AS n_{c}" for c in mesures)
    return pd.read_sql(f"SELECT year, geo_level, count(*) AS lignes, {agg} FROM {_ident(table)} "
                       f"GROUP BY year, geo_level ORDER BY year, geo_level", conn)


def comparer_photos(avant, apres, annees_importees, rapport):
    """Les millésimes non importés doivent être strictement identiques avant et après. Bloquant."""
    garder = lambda p: p[~p.year.isin(annees_importees)].reset_index(drop=True)
    a, b = garder(avant), garder(apres)
    if not a.round(6).equals(b.round(6)):
        rapport.bloquant("Des millésimes non importés ont changé pendant l'import :\n"
                         f"      avant :\n{a.to_string()}\n      après :\n{b.to_string()}")
    else:
        rapport.info(f"Millésimes non importés intacts : {sorted(a.year.unique().tolist()) or 'aucun'}")


def verifier_aller_retour(conn, table, data, mesures, rapport, n=50, graine=0):
    """Relit en base un échantillon des lignes écrites et compare aux valeurs préparées. Bloquant."""
    echantillon = data.sample(min(n, len(data)), random_state=graine)
    cols = ", ".join(_ident(c) for c in mesures)
    erreurs = []
    with conn.cursor() as cur:
        for r in echantillon.itertuples(index=False):
            cur.execute(f"SELECT {cols} FROM {_ident(table)} WHERE geo_level = %s AND geo_code = %s AND year = %s",
                        (r.geo_level, r.geo_code, int(r.year)))
            lu = cur.fetchone()
            if lu is None:
                erreurs.append(f"{r.geo_level} {r.geo_code} {r.year} absente")
                continue
            for col, v_base in zip(mesures, lu):
                v_fich = getattr(r, col)
                if pd.isna(v_fich) and v_base is None:
                    continue
                if pd.isna(v_fich) or v_base is None or not math.isclose(float(v_fich), float(v_base),
                                                                         rel_tol=1e-9, abs_tol=1e-9):
                    erreurs.append(f"{r.geo_level} {r.geo_code} {r.year} {col} : fichier {v_fich}, base {v_base}")
    if erreurs:
        rapport.bloquant(f"Aller-retour : {len(erreurs)} écart(s) sur {len(echantillon)} lignes : {_exemples(erreurs)}")
    else:
        rapport.info(f"Aller-retour : {len(echantillon)} lignes relues en base, identiques")


def ecrire_et_verifier(conn, table, data, mesures, titre=""):
    """Remplace les millésimes présents dans `data`, vérifie dans la transaction, commit seulement si tout est OK."""
    colonnes = CLE + list(mesures)
    annees = sorted(int(a) for a in data.year.unique())
    rapport = Rapport(f"écriture {table}{' — ' + titre if titre else ''}")
    buf = io.StringIO()
    for row in data[colonnes].itertuples(index=False):
        buf.write("\t".join("\\N" if pd.isna(v) else str(v) for v in row) + "\n")
    buf.seek(0)
    try:
        avant = photo(conn, table, mesures)
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {_ident(table)} WHERE year = ANY(%s)", (annees,))
            supprimees = cur.rowcount
            cur.copy_expert(f"COPY {_ident(table)} ({', '.join(map(_ident, colonnes))}) "
                            f"FROM STDIN WITH (FORMAT text, NULL '\\N')", buf)
            ecrites = cur.rowcount
            cur.execute(f"SELECT count(*) FROM {_ident(table)} WHERE year = ANY(%s)", (annees,))
            en_base = cur.fetchone()[0]
        rapport.info(f"Millésimes {annees} : {supprimees:,} ligne(s) supprimée(s), {ecrites:,} écrite(s)")
        if en_base != len(data):
            rapport.bloquant(f"Lignes en base pour {annees} : {en_base:,}, attendu {len(data):,}")
        comparer_photos(avant, photo(conn, table, mesures), annees, rapport)
        verifier_aller_retour(conn, table, data, mesures, rapport)
        rapport.afficher()
        if not rapport.ok:
            conn.rollback()
            raise SystemExit("Import annulé (rollback) : contrôle après écriture en échec.")
        conn.commit()
        logger.info(f"✅ Commit : {ecrites:,} lignes dans {table} pour {annees}")
        return rapport
    except BaseException:
        conn.rollback()
        raise
