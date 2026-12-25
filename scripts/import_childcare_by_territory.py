"""
Import accueil du jeune enfant (CAF / Cnaf) dans childcare_by_territory, à toutes les échelles
(valeurs officielles publiées par la Cnaf, aucune agrégation côté API) :
    COM, ARM, EPCI, DEP, REG, FRANCE ('FE' = France entière hors Mayotte)

Sources (data.caf.fr, « Accueil du jeune enfant », années 2017 à 2024) :
  - nbpla_pe_<niveau>[_hist].parquet  : nombre de places par mode d'accueil
  - txcouv_pe_<niveau>[_hist].parquet : taux de couverture (places pour 100 enfants de moins de 3 ans)
    niveaux : com (communes publiées par la Cnaf, environ 1 000), epci, dep, reg, nat
    Les fichiers « _hist » couvrent 2017-2022 ; les fichiers récents (2022-2024) priment pour 2022 (révisé).
  - TAUXCOUV2020.csv, TAUXCOUV2021.csv : taux de couverture global de toutes les communes
    (complète les communes absentes des fichiers détaillés)

Modes d'accueil : établissements d'accueil du jeune enfant (EAJE) financés par la prestation de service
unique (PSU) ou hors PSU (micro-crèches Paje...), préscolarisation (enfants de 2 ans scolarisés),
assistantes maternelles, garde à domicile.

Contrôles : scripts/controles_import.py. Seuls les millésimes demandés sont remplacés, dans une seule transaction ;
un fichier absent, un doublon, une borne ou un témoin en échec bloquent l'import.
Particularités 2024 : 8 606 places sans département (0,7 % du total France) ; Pierrefitte-sur-Seine (93059) n'est plus
publiée, ses places sont comptées dans Saint-Denis (93066) : évolution à périmètre non constant.

Usage (DATABASE_URL explicite, jamais lue dans .env) :
    DATABASE_URL=<base> python scripts/import_childcare_by_territory.py --annees 2024 --dry-run   # sans écrire
    DATABASE_URL=<base> python scripts/import_childcare_by_territory.py --annees 2024             # 2024 seulement
    DATABASE_URL=<base> python scripts/import_childcare_by_territory.py                           # toutes les années
"""
import argparse
import io
import logging
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import controles_import as ci  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

TABLE = "childcare_by_territory"
DIR = "data/childcare/caf"
LEGACY_DIR = "data/childcare/commune/alternative"
FRANCE_CODE = "FE"   # France entière hors Mayotte (périmètre de publication de la Cnaf)
KEY = ci.CLE
LEGACY_YEARS = (2020, 2021)
LAST_HIST_YEAR = 2022   # dernière année des fichiers « _hist »

LEVELS = {  # niveau de fichier -> (geo_level, colonne du code)
    "com": ("COM", "numcom"),
    "epci": ("EPCI", "numepci"),
    "dep": ("DEP", "numdep"),
    "reg": ("REG", "numregi"),
    "nat": ("FRANCE", "national"),
}
MODES = {  # suffixe CAF -> nom de colonne
    "psu_col": "eaje_psu",
    "hors_psu_col": "eaje_hors_psu",
    "eaje": "eaje",
    "prescol": "preschool",
    "am_ind": "childminder",
    "gad_ind": "home_care",
    "ind": "individual",
}
PLACE_COLUMNS = [f"places_{m}" for m in MODES.values()] + ["places_total"]
RATE_COLUMNS = [f"rate_{m}" for m in MODES.values()] + ["rate_global"]
MEASURES = PLACE_COLUMNS + RATE_COLUMNS
COLUMNS = KEY + MEASURES + ["source"]

# Places pour 100 enfants : un taux peut dépasser 100 (maximum observé 2017-2024 : 160,8)
RATE_MAX = 200

# Valeurs relevées dans les fichiers de la Cnaf le 2026-12-22 : protègent d'un mauvais fichier ou d'un décalage de
# colonnes. Vérifiées le 2026-12-25 : les 10 fichiers sont identiques aux jeux de données publiés sur data.caf.fr.
WITNESSES = [
    ("FRANCE", "FE", 2023, "places_total", 1285908, 0), ("FRANCE", "FE", 2023, "rate_global", 60.9, 0),
    ("FRANCE", "FE", 2024, "places_total", 1262352, 0), ("FRANCE", "FE", 2024, "rate_global", 62.4, 0),
    ("DEP", "59", 2024, "places_total", 49921, 0), ("DEP", "59", 2024, "rate_global", 60.8, 0),
    ("COM", "59350", 2024, "places_total", 4675, 0), ("COM", "59350", 2024, "rate_global", 67.6, 0),
]

# Code mal saisi par la Cnaf en 2018 (0 place) : la CC des 4 Rivières figure déjà sous son vrai code, 200069730
MISTYPED_CODES = ["20069730"]

# Arrondissements municipaux publiés par la Cnaf comme des communes
ARM_PREFIXES = ("751", "6938", "132")


def missing_files(d=DIR, legacy=LEGACY_DIR, years=None):
    """Fichiers nécessaires aux années demandées (toutes si None) et absents du disque."""
    suffixes = [""] if years and min(years) > LAST_HIST_YEAR else ["_hist", ""]
    paths = [os.path.join(d, f"{kind}_pe_{level}{suffix}.parquet")
             for kind in ("nbpla", "txcouv") for level in LEVELS for suffix in suffixes]
    paths += [os.path.join(legacy, f"TAUXCOUV{y}.csv") for y in LEGACY_YEARS if not years or y in years]
    return [p for p in paths if not os.path.exists(p)]


def _code(level, values):
    v = values.astype(str).str.strip()
    if level == "COM":
        return v.str.zfill(5)
    if level == "DEP":
        return v.where(v.str.len() > 2, v.str.zfill(2))
    if level == "REG":
        return v.str.zfill(2)
    return v


def _read(kind, level_key, d):
    geo_level, code_col = LEVELS[level_key]
    frames = []
    for suffix, rank in [("_hist", 0), ("", 1)]:  # le fichier récent prime (2022 révisé)
        path = os.path.join(d, f"{kind}_pe_{level_key}{suffix}.parquet")
        if not os.path.exists(path):
            logger.warning(f"⚠️ fichier absent : {path}")
            continue
        df = pd.read_parquet(path)
        df["year"] = df["annee"].astype(str).str[:4].astype(int)
        df["_rank"] = rank
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    lvl = f"_{level_key}"
    if kind == "nbpla":
        rename = {f"pl_{k}{lvl}": f"places_{v}" for k, v in MODES.items()}
        rename[f"tot_offre{lvl}"] = "places_total"
    else:
        rename = {f"txcouv_{k}{lvl}": f"rate_{v}" for k, v in MODES.items()}
        rename[f"txcouv{lvl}"] = "rate_global"
    df = df.rename(columns=rename)
    if geo_level == "FRANCE":
        df["geo_code"] = FRANCE_CODE
    else:
        # La Cnaf laisse parfois vide le code des lignes « XX » (non localisé) : même traitement que le code XX
        unlocated = df[code_col].isna() & (df[code_col.replace("num", "nom")] == "XX")
        codes = df[code_col].mask(unlocated, "XX")
        if codes.isna().any():
            raise ValueError(f"{kind}_pe_{level_key} : {int(codes.isna().sum())} ligne(s) sans code géographique")
        df["geo_code"] = _code(geo_level, codes)
    df["geo_level"] = geo_level
    if geo_level == "COM":
        df.loc[df["geo_code"].str.startswith(ARM_PREFIXES) & (df["geo_code"] != "13200"), "geo_level"] = "ARM"
    # Codes techniques (« XX », « COM »...) : hors champ
    df = df[~df["geo_code"].str.contains("X|COM", regex=True) & ~df["geo_code"].isin(MISTYPED_CODES)]
    duplicates = df[df.duplicated(KEY + ["_rank"])]
    if len(duplicates):
        raise ValueError(f"{kind}_pe_{level_key} : {len(duplicates)} doublon(s) dans un même fichier : "
                         f"{duplicates[KEY].head().values.tolist()}")
    df = df.sort_values("_rank").drop_duplicates(KEY, keep="last")
    return df[KEY + list(rename.values())]


def load(d=DIR, legacy=LEGACY_DIR):
    parts = []
    for level_key in LEVELS:
        places = _read("nbpla", level_key, d)
        rates = _read("txcouv", level_key, d)
        parts.append(places.merge(rates, on=KEY, how="outer"))
    data = pd.concat(parts, ignore_index=True)
    data["source"] = "cnaf_detail"

    # Taux global de toutes les communes (2020, 2021) pour celles que la Cnaf ne détaille pas
    extra = []
    for year in LEGACY_YEARS:
        path = os.path.join(legacy, f"TAUXCOUV{year}.csv")
        if not os.path.exists(path):
            logger.warning(f"⚠️ fichier absent : {path}")
            continue
        csv = pd.read_csv(path, sep=";", dtype=str)
        rate = pd.to_numeric(csv["tauxcouv_com"].str.replace(",", "."), errors="coerce")
        extra.append(pd.DataFrame({"geo_level": "COM", "geo_code": csv["NUM_COM"].str.strip().str.zfill(5),
                                   "year": year, "rate_global": rate, "source": "cnaf_tauxcouv"}))
    if extra:
        extra = pd.concat(extra, ignore_index=True).dropna(subset=["rate_global"])
        extra = extra[~extra["geo_code"].str.contains("X")]  # reliquats départementaux « 01XXX » : hors champ
        extra.loc[extra["geo_code"].str.startswith(ARM_PREFIXES) & (extra["geo_code"] != "13200"), "geo_level"] = "ARM"
        known = data.set_index(KEY).index
        extra = extra[~extra.set_index(KEY).index.isin(known)]
        data = pd.concat([data, extra], ignore_index=True)
    for col in COLUMNS:
        if col not in data.columns:
            data[col] = float("nan")
    return data[COLUMNS].sort_values(KEY).reset_index(drop=True)


def check_consistency(data, years, report):
    """Contrôles propres au thème : années et niveaux présents, totaux = somme des modes, départements ≈ France."""
    for year in years:
        missing = [lv for lv in ci.FORMATS if not ((data.geo_level == lv) & (data.year == year)).any()]
        if missing:
            report.bloquant(f"{year} : aucun territoire pour {missing}")
    detail = data[data.source == "cnaf_detail"]
    for prefix, total, tolerance in (("places", "places_total", 2), ("rate", "rate_global", 1.5)):
        for parts, whole in ((("eaje", "preschool", "individual"), total),
                             (("eaje_psu", "eaje_hors_psu"), f"{prefix}_eaje"),
                             (("childminder", "home_care"), f"{prefix}_individual")):
            gap = (detail[[f"{prefix}_{p}" for p in parts]].sum(axis=1, min_count=len(parts)) - detail[whole]).abs()
            off = detail[gap > tolerance]
            if len(off):
                report.bloquant(f"{whole} ≠ somme des modes (> {tolerance}) pour {len(off)} ligne(s) : "
                                f"{off[KEY].head().values.tolist()}")
            else:
                report.info(f"{whole} = somme des modes (écart max {gap.max():.2f}, arrondis)")
    dep = detail[detail.geo_level == "DEP"].groupby("year")["places_total"].sum()
    for r in detail[detail.geo_level == "FRANCE"].itertuples():
        gap = dep.get(r.year, 0) / r.places_total - 1
        (report.avertissement if abs(gap) > 0.02 else report.info)(
            f"Places {r.year} : départements {dep.get(r.year, 0):,.0f}, France {r.places_total:,.0f} ({gap:+.1%})")


def check(data, years, reference=None, previous=None):
    """Tous les contrôles avant écriture ; renvoie le rapport affiché."""
    report = ci.Rapport(f"{TABLE} {years}")
    ci.controler_structure(data, MEASURES, report)
    if report.ok:
        detail = data[data.source == "cnaf_detail"]  # les CSV TAUXCOUV ont des taux aberrants (petites communes)
        ci.controler_bornes(detail, report, positifs=PLACE_COLUMNS, bornes={c: (0, RATE_MAX) for c in RATE_COLUMNS})
        ci.controler_bornes(data, report, positifs=["rate_global"])
        ci.controler_temoins(data, [w for w in WITNESSES if w[2] in years], report)
        check_consistency(data, years, report)
        ci.controler_referentiel(data, reference, report)
        # La Cnaf ne détaille qu'environ 1 000 communes : additivité vérifiée des départements vers les régions
        ci.controler_additivite(data[data.geo_level != "COM"], ["places_total"], reference, report)
        ci.controler_evolution(data, previous, MEASURES, report)
    return report.afficher()


def write(conn, data, years):
    """Remplace les millésimes `years`, contrôle dans la transaction, commit seulement si tout est vert."""
    report = ci.Rapport(f"écriture {TABLE} {years}")
    buf = io.StringIO()
    data[COLUMNS].to_csv(buf, sep="\t", header=False, index=False, na_rep="\\N")
    buf.seek(0)
    try:
        before = ci.photo(conn, TABLE, MEASURES)
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {TABLE} WHERE year = ANY(%s)", (years,))
            deleted = cur.rowcount
            cur.copy_expert(f"COPY {TABLE} ({', '.join(COLUMNS)}) FROM STDIN WITH (FORMAT text, NULL '\\N')", buf)
            cur.execute(f"SELECT source, count(*) FROM {TABLE} WHERE year = ANY(%s) GROUP BY source", (years,))
            in_base = dict(cur.fetchall())
        report.info(f"{deleted:,} ligne(s) supprimée(s), {len(data):,} écrite(s)")
        if in_base != data.source.value_counts().to_dict():
            report.bloquant(f"Lignes en base par source : {in_base}, attendu {data.source.value_counts().to_dict()}")
        after = ci.photo(conn, TABLE, MEASURES)
        # Toutes les années remplacées : rien à comparer (deux photos vides de types différents seraient « modifiées »)
        if not (before.year.isin(years).all() and after.year.isin(years).all()):
            ci.comparer_photos(before, after, years, report)
        ci.verifier_aller_retour(conn, TABLE, data, MEASURES, report)
        report.afficher()
        if not report.ok:
            raise SystemExit("Import annulé (rollback) : contrôle après écriture en échec.")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    with conn.cursor() as cur:
        cur.execute(f"ANALYZE {TABLE}")
    conn.commit()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", default=DIR, help="dossier des fichiers parquet de la Cnaf")
    parser.add_argument("--legacy-dir", default=LEGACY_DIR, help="dossier des fichiers TAUXCOUV<année>.csv")
    parser.add_argument("--annees", type=int, nargs="+", help="millésimes à remplacer (défaut : tous)")
    parser.add_argument("--dry-run", action="store_true", help="contrôles uniquement, aucune écriture")
    args = parser.parse_args(argv)

    missing = missing_files(args.dir, args.legacy_dir, args.annees)
    if missing:
        raise SystemExit("Import refusé, fichier(s) absent(s) : " + ", ".join(missing))
    data = load(args.dir, args.legacy_dir)
    if args.annees:
        data = data[data.year.isin(args.annees)].reset_index(drop=True)
    years = sorted(set(args.annees or data.year.unique().tolist()))

    conn = ci.connecter()
    try:
        previous = ci.lire_precedent(conn, TABLE, MEASURES, min(years))
        check(data, years, ci.lire_referentiel(conn), previous).exiger_ok()
        if args.dry_run:
            logger.info("🧪 Dry-run : rien n'a été écrit en base")
            return
        write(conn, data, years)
        logger.info("🏁 Import terminé")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
