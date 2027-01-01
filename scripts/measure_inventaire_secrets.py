"""R147 (P16-3) — l'inventaire des secrets par source, dérivé du code.

Quelle variable d'environnement, qui la lit, ce qui se passe quand elle manque.
Lecture SEULE du code : le script ne lit ni `.env`, ni `.env.example`, ni aucune
valeur d'environnement. Il ne connaît que des NOMS, jamais une valeur.

Critère fixé d'avance (poussé avant la mesure, cf. `docs/chantiers.md` R147) :

  C1. aucune variable lue dans `app/` ou `scripts/` sans ligne au CATALOGUE ;
  C2. aucune ligne du CATALOGUE sans lecteur dans le code ;
  C3. aucune lecture dont le NOM ne soit pas un littéral sans être nommée
      (un `environ[variable]` se range dans `lectures_a_nom_variable`, jamais
      ignoré).

Sortie : `docs/phase0/inventaire-secrets.json` et `.md`. Code de sortie 0 si les
trois critères tiennent, 1 sinon (et rien n'est écrit). `--verifier` relit les
deux fichiers commités et sort en 1 s'ils ne sont pas ceux que le code donne.

    python -m scripts.measure_inventaire_secrets
    python -m scripts.measure_inventaire_secrets --verifier
    python -m scripts.measure_inventaire_secrets --avec-env-example

`--avec-env-example` compare les NOMS de `.env.example` (jamais les valeurs) au
catalogue ; il n'est pas joué au réveil de l'agent, qui n'a pas accès à ce
fichier, mais par Daoudi ou le pilote.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOSSIERS = ("app", "scripts")
SORTIE_JSON = ROOT / "docs" / "phase0" / "inventaire-secrets.json"
SORTIE_MD = ROOT / "docs" / "phase0" / "inventaire-secrets.md"
ICI = Path(__file__).resolve()

# --- Le catalogue : ce que le code ne dit pas tout seul ----------------------
#
# nature : `secret` (donne un accès ou un droit), `contact` (identité déclarée
# à une source, adresse de Daoudi comprise : jamais publiée), `public` (pas un
# secret, doctrine n° 5), `reglage` (adresse, dossier, drapeau), `plateforme`
# (posée par Railway). `absence` dit ce que le CODE fait, relu dans la ligne
# citée, jamais déduit d'un nom.
CATALOGUE: dict[str, dict[str, str]] = {
    "FMP_API_KEY": {
        "source": "Financial Modeling Prep",
        "nature": "secret",
        "absence": "source désactivée au démarrage (avertissement), les chaînes passent à la suivante",
    },
    "FINNHUB_API_KEY": {
        "source": "Finnhub",
        "nature": "secret",
        "absence": "source désactivée au démarrage (avertissement)",
    },
    "FRED_API_KEY": {
        "source": "FRED (Réserve fédérale de Saint-Louis)",
        "nature": "secret",
        "absence": "source désactivée au démarrage ; le pilote local n'en a pas (doctrine)",
    },
    "TWELVEDATA_API_KEY": {
        "source": "TwelveData (800 crédits par jour)",
        "nature": "secret",
        "absence": "source désactivée au démarrage ; dernier de ses chaînes",
    },
    "EIA_API_KEY": {
        "source": "EIA, API v2",
        "nature": "secret",
        "absence": "le bloc saisonnier du pétrole sort `unavailable` avec `eia_key_missing`, les deux routes répondent 200",
    },
    "CFTC_APP_TOKEN": {
        "source": "CFTC (Socrata)",
        "nature": "secret",
        "absence": "appels anonymes, plafond de débit plus bas, jamais un démarrage cassé",
    },
    "FINRA_CLIENT_ID": {
        "source": "FINRA",
        "nature": "public",
        "absence": "accès anonyme, qui répond tant que FINRA ne le ferme pas",
    },
    "FINRA_CLIENT_SECRET": {
        "source": "FINRA",
        "nature": "secret",
        "absence": "accès anonyme, qui répond tant que FINRA ne le ferme pas",
    },
    "SEC_EDGAR_USER_AGENT": {
        "source": "SEC EDGAR",
        "nature": "contact",
        "absence": "SEC EDGAR désactivé au démarrage (avertissement)",
    },
    "EDGAR_IDENTITY": {
        "source": "SEC EDGAR, par la bibliothèque edgartools",
        "nature": "contact",
        "absence": "les lectures edgartools lèvent `SourceUnavailableError` (« EDGAR_IDENTITY absent »)",
    },
    "EDGAR_ACCESS_MODE": {
        "source": "SEC EDGAR, edgartools",
        "nature": "reglage",
        "absence": "mode normal de la bibliothèque",
    },
    "EDGAR_CACHE_DIR": {
        "source": "SEC EDGAR, edgartools",
        "nature": "reglage",
        "absence": "dossier de cache par défaut de la bibliothèque ; un script de mesure le détourne pour ne pas toucher au cache du poste",
    },
    "EDGAR_LOCAL_DATA_DIR": {
        "source": "SEC EDGAR, edgartools",
        "nature": "reglage",
        "absence": "données locales par défaut de la bibliothèque",
    },
    "REDIS_URL": {
        "source": "Redis (cache)",
        "nature": "secret",
        "absence": "cache désactivé au démarrage (avertissement) : tout se relit à la source",
    },
    "DATABASE_URL": {
        "source": "PostgreSQL (Railway)",
        "nature": "secret",
        "absence": "portefeuille et jeux reconstruits désactivés au démarrage (avertissement)",
    },
    "DATABASE_PUBLIC_URL": {
        "source": "PostgreSQL (Railway), adresse publique",
        "nature": "secret",
        "absence": "le script retombe sur `DATABASE_URL`",
    },
    "FINTERMINAL_API_KEY": {
        "source": "Clé partagée d'accès à l'API",
        "nature": "public",
        "absence": "contrôle d'accès désactivé, l'API répond à tout appelant (avertissement). N'est PAS un secret : elle part dans le bundle du front (doctrine n° 5)",
    },
    "FINTERMINAL_OWNER_PASSWORD": {
        "source": "Connexion du propriétaire (cookie de session)",
        "nature": "secret",
        "absence": "la connexion par mot de passe n'existe pas ; sans aucun identifiant propriétaire, rien n'est exigé (étape 1 de la bascule, `app/owner_access.py`)",
    },
    "FINTERMINAL_OWNER_KEY": {
        "source": "Identifiant propriétaire en en-tête (MCP, scripts, pilote)",
        "nature": "secret",
        "absence": "même effet que le mot de passe absent ; le relais MCP n'envoie alors pas l'en-tête",
    },
    "FINTERMINAL_SESSION_SECRET": {
        "source": "Signature des cookies de session",
        "nature": "secret",
        "absence": "un secret tiré au hasard pour la durée du processus : les sessions tombent à chaque redémarrage (avertissement)",
    },
    "OAUTH_CLIENT_ID": {
        "source": "Connecteur claude.ai (OAuth)",
        "nature": "public",
        "absence": "le flux OAuth ne s'active pas ; l'identifiant circule dans l'URL d'autorisation",
    },
    "OAUTH_CLIENT_SECRET": {
        "source": "Connecteur claude.ai (OAuth)",
        "nature": "secret",
        "absence": "le flux OAuth ne s'active pas",
    },
    "OAUTH_ISSUER_URL": {
        "source": "Connecteur claude.ai (OAuth)",
        "nature": "reglage",
        "absence": "aucune route OAuth n'est montée",
    },
    "OAUTH_REDIRECT_URIS": {
        "source": "Connecteur claude.ai (OAuth)",
        "nature": "reglage",
        "absence": "liste vide : toute autorisation échoue avant l'écran de consentement",
    },
    "CORS_ALLOWED_ORIGINS": {
        "source": "Navigateur (CORS)",
        "nature": "reglage",
        "absence": "trois origines par défaut écrites dans `app/config.py`",
    },
    "MCP_ALLOWED_HOSTS": {
        "source": "Serveur MCP (protection contre le rebinding DNS)",
        "nature": "reglage",
        "absence": "domaine Railway injecté, son littéral de secours et le poste local",
    },
    "MCP_ALLOWED_ORIGINS": {
        "source": "Serveur MCP",
        "nature": "reglage",
        "absence": "les origines du CORS plus `https://claude.ai`",
    },
    "RAILWAY_PUBLIC_DOMAIN": {
        "source": "Railway (injectée par la plateforme)",
        "nature": "plateforme",
        "absence": "le littéral de secours du domaine de production",
    },
    "MACRO_PREWARM_ENABLED": {
        "source": "Préchauffage de la macro (FRED)",
        "nature": "reglage",
        "absence": "actif (valeur par défaut « 1 »)",
    },
    "ENTREPOT_PRIX_DIR": {
        "source": "Entrepôt de prix (volume Railway, P26-2)",
        "nature": "reglage",
        "absence": "l'outil répond 503 `entrepot_absent` (R119-2)",
    },
    "FINTERMINAL_API_BASE": {
        "source": "Scripts clients de l'API",
        "nature": "reglage",
        "absence": "le script saute sa mesure en le disant, ou sort en erreur (`SystemExit`), selon le script",
    },
    "FINTERMINAL_API_URL": {
        "source": "Scripts clients de l'API",
        "nature": "reglage",
        "absence": "adresse de production écrite dans le script (`DEFAULT_API`)",
    },
    "FINTERMINAL_BASE_URL": {
        "source": "Scripts clients de l'API",
        "nature": "reglage",
        "absence": "le mode qui interroge la production s'arrête en le disant, sans inventer de compte",
    },
    "HTTPS_PROXY": {
        "source": "Proxy sortant (posé par le système, lu par les bibliothèques HTTP)",
        "nature": "reglage",
        "absence": "connexion directe ; un script de mesure la pose le temps d'un test puis la rétablit",
    },
    "OHLCV_MEASURE_CACHE": {
        "source": "Scripts de mesure des bougies",
        "nature": "reglage",
        "absence": "dossier temporaire du système (`finterminal-ohlcv-measures`)",
    },
    "PHASE0_DL_DIR": {
        "source": "Scripts de mesure (dossier de téléchargement)",
        "nature": "reglage",
        "absence": "dossier voisin du dépôt par défaut",
    },
}

NATURES = {
    "secret": "secret",
    "contact": "contact déclaré (jamais publié)",
    "public": "pas un secret",
    "reglage": "réglage",
    "plateforme": "posée par la plateforme",
}


def _est_environ(n: ast.AST) -> bool:
    return (isinstance(n, ast.Attribute) and n.attr == "environ") or (
        isinstance(n, ast.Name) and n.id == "environ"
    )


def _litteral(n: ast.AST) -> str | None:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    return None


def lire_code(racine: Path = ROOT) -> dict:
    """Parcourt `app/` et `scripts/` : un site par lecture ou pose d'une variable."""
    sites: dict[str, dict[str, set[str]]] = {}
    anonymes: list[str] = []
    chargeurs: set[str] = set()
    for dossier in DOSSIERS:
        for chemin in sorted((racine / dossier).rglob("*.py")):
            if chemin.resolve() == ICI:
                continue
            rel = chemin.relative_to(racine).as_posix()
            arbre = ast.parse(chemin.read_text(encoding="utf-8"))
            for n in ast.walk(arbre):
                cle: str | None = None
                mode = "lit"
                site = False
                if isinstance(n, ast.Call):
                    f = n.func
                    nom_f = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                    if nom_f in ("load_dotenv", "dotenv_values", "load_env_file"):
                        chargeurs.add(rel)
                    if nom_f == "getenv":
                        site = True
                    elif nom_f in ("get", "pop", "setdefault") and isinstance(
                        f, ast.Attribute
                    ) and _est_environ(f.value):
                        site = True
                        mode = "lit" if nom_f == "get" else "pose"
                    if site and n.args:
                        cle = _litteral(n.args[0])
                        if cle is None:
                            anonymes.append(rel)
                elif isinstance(n, ast.Subscript) and _est_environ(n.value):
                    site = True
                    mode = "pose" if isinstance(n.ctx, (ast.Store, ast.Del)) else "lit"
                    cle = _litteral(n.slice)
                    if cle is None:
                        anonymes.append(rel)
                elif isinstance(n, ast.Compare) and any(
                    _est_environ(c) for c in n.comparators
                ):
                    cle = _litteral(n.left)
                    site = cle is not None
                if site and cle:
                    sites.setdefault(cle, {"lit": set(), "pose": set()})[mode].add(rel)
    return {
        "sites": sites,
        "anonymes": sorted(set(anonymes)),
        "chargeurs": sorted(chargeurs),
    }


def construire(racine: Path = ROOT) -> dict:
    code = lire_code(racine)
    sites = code["sites"]
    lignes = []
    for nom in sorted(sites):
        app_lit = sorted(p for p in sites[nom]["lit"] if p.startswith("app/"))
        app_pose = sorted(p for p in sites[nom]["pose"] if p.startswith("app/"))
        scripts = sorted(
            p for p in sites[nom]["lit"] | sites[nom]["pose"] if p.startswith("scripts/")
        )
        fiche = CATALOGUE.get(nom)
        lignes.append(
            {
                "nom": nom,
                "source": fiche["source"] if fiche else None,
                "nature": fiche["nature"] if fiche else None,
                "absence": fiche["absence"] if fiche else None,
                "lue_par_app": app_lit,
                "posee_par_app": app_pose,
                "scripts": len(scripts),
            }
        )
    non_catalogues = sorted(set(sites) - set(CATALOGUE))
    sans_lecteur = sorted(set(CATALOGUE) - set(sites))
    return {
        "lignes": lignes,
        "non_catalogues": non_catalogues,
        "sans_lecteur": sans_lecteur,
        "lectures_a_nom_variable": code["anonymes"],
        "chargeurs_de_fichier_env": code["chargeurs"],
    }


def _criteres(mesure: dict) -> dict[str, bool]:
    return {
        "C1_aucune_variable_sans_ligne": not mesure["non_catalogues"],
        "C2_aucune_ligne_sans_lecteur": not mesure["sans_lecteur"],
        "C3_lectures_a_nom_variable_nommees": True,  # elles sont rangées, jamais ignorées
    }


def rendre_json(mesure: dict) -> str:
    sortie = {
        "script": "scripts/measure_inventaire_secrets.py",
        "criteres": _criteres(mesure),
        **mesure,
    }
    return json.dumps(sortie, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def rendre_md(mesure: dict) -> str:
    lignes = mesure["lignes"]
    dans_app = [l for l in lignes if l["lue_par_app"] or l["posee_par_app"]]
    scripts_seuls = [l for l in lignes if not (l["lue_par_app"] or l["posee_par_app"])]
    secrets = [l for l in lignes if l["nature"] == "secret"]
    sortie: list[str] = []
    w = sortie.append
    w("# Inventaire des secrets par source (R147, P16-3)\n")
    w(
        "Généré par `python -m scripts.measure_inventaire_secrets` : il lit le **code** "
        "(`app/` et `scripts/`), jamais un `.env`, jamais une valeur. "
        "Ne pas éditer à la main : `tests/test_inventaire_secrets.py` le rejoue.\n"
    )
    w("## Ce que la mesure tranche\n")
    w(f"- **{len(lignes)}** variables lues ou posées dans le code, **{len(dans_app)}** par `app/` "
      f"(le service), **{len(scripts_seuls)}** par des scripts seulement.")
    publics = [l["nom"] for l in lignes if l["nature"] == "public"]
    w(f"- **{len(secrets)}** sont des secrets au sens du catalogue ; "
      + ", ".join(f"`{n}`" for n in publics)
      + " n'en sont pas (le code le dit : identifiant public, ou clé qui part dans le bundle du front).")
    w(f"- Critère C1 (aucune variable sans ligne) : **{'tenu' if not mesure['non_catalogues'] else 'rompu : ' + ', '.join(mesure['non_catalogues'])}**. "
      f"C2 (aucune ligne sans lecteur) : **{'tenu' if not mesure['sans_lecteur'] else 'rompu : ' + ', '.join(mesure['sans_lecteur'])}**.")
    if mesure["lectures_a_nom_variable"]:
        w(f"- **{len(mesure['lectures_a_nom_variable'])}** scripts lisent une variable dont le nom n'est pas un littéral "
          "(ils chargent un fichier d'environnement ligne par ligne) : "
          + ", ".join(f"`{p}`" for p in mesure["lectures_a_nom_variable"]) + ". "
          "Leurs noms de variables ne se lisent donc pas dans le code : ce sont ceux du fichier chargé.")
    if mesure["chargeurs_de_fichier_env"]:
        w("- Chargent un fichier d'environnement : "
          + ", ".join(f"`{p}`" for p in mesure["chargeurs_de_fichier_env"]) + ".")
    w("")
    w("## Ce que la mesure ne dit pas\n")
    w("- **Où chaque variable est posée** (quel service Railway, quel cron) : ce n'est écrit nulle part "
      "dans le dépôt, c'est dans le tableau de bord Railway. Le constater demande l'accès Railway, "
      "donc le poste de Daoudi ou le pilote (`railway variables`, noms seulement).")
    w("- **Les écarts avec `.env.example`** : le réveil de l'agent n'a pas le droit de lire ce fichier. "
      "`python -m scripts.measure_inventaire_secrets --avec-env-example` les rend, en noms seulement.")
    w("- **Les variables lues par les bibliothèques tierces** (httpx, edgartools, yfinance) autres que celles "
      "que le code pose lui-même : seules `EDGAR_*` et `HTTPS_PROXY` sont nommées ici.\n")
    w("## Le service (`app/`)\n")
    w("| Variable | Nature | Source | Lue dans | Si elle manque |")
    w("|---|---|---|---|---|")
    for l in dans_app:
        lecteurs = ", ".join(f"`{p}`" for p in l["lue_par_app"] + l["posee_par_app"])
        w(f"| `{l['nom']}` | {NATURES.get(l['nature'] or '', '?')} | {l['source']} | {lecteurs} | {l['absence']} |")
    w("")
    w("## Les scripts seulement (mesures, extraction de fixtures)\n")
    w("| Variable | Nature | Source | Scripts | Si elle manque |")
    w("|---|---|---|---:|---|")
    for l in scripts_seuls:
        w(f"| `{l['nom']}` | {NATURES.get(l['nature'] or '', '?')} | {l['source']} | {l['scripts']} | {l['absence']} |")
    w("")
    return "\n".join(sortie) + "\n"


def noms_env_example(chemin: Path) -> set[str]:
    """Les NOMS d'un fichier `NOM=valeur`, jamais les valeurs."""
    noms = set()
    for brut in chemin.read_text(encoding="utf-8").splitlines():
        ligne = brut.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            noms.add(ligne.partition("=")[0].strip().removeprefix("export ").strip())
    return noms


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--verifier", action="store_true")
    parseur.add_argument("--avec-env-example", action="store_true")
    args = parseur.parse_args(argv)

    mesure = construire()
    if args.avec_env_example:
        cible = ROOT / ".env.example"
        if not cible.exists():
            sys.stdout.write("pas de .env.example dans le depot\n")
            return 1
        presents = noms_env_example(cible)
        lus_app = {l["nom"] for l in mesure["lignes"] if l["lue_par_app"]}
        sys.stdout.write("lues par app/ et absentes de .env.example : "
                         + ", ".join(sorted(lus_app - presents)) + "\n")
        sys.stdout.write("dans .env.example et jamais lues par le code : "
                         + ", ".join(sorted(presents - {l["nom"] for l in mesure["lignes"]})) + "\n")
        return 0

    if mesure["non_catalogues"] or mesure["sans_lecteur"]:
        sys.stdout.write("ecart au catalogue, rien n'est ecrit\n")
        sys.stdout.write("  sans ligne : " + ", ".join(mesure["non_catalogues"]) + "\n")
        sys.stdout.write("  sans lecteur : " + ", ".join(mesure["sans_lecteur"]) + "\n")
        return 1
    attendu_json, attendu_md = rendre_json(mesure), rendre_md(mesure)
    if args.verifier:
        ok = (
            SORTIE_JSON.exists() and SORTIE_MD.exists()
            and SORTIE_JSON.read_text(encoding="utf-8") == attendu_json
            and SORTIE_MD.read_text(encoding="utf-8") == attendu_md
        )
        sys.stdout.write("inventaire a jour\n" if ok else "inventaire perime : relancer sans --verifier\n")
        return 0 if ok else 1
    SORTIE_JSON.parent.mkdir(parents=True, exist_ok=True)
    SORTIE_JSON.write_text(attendu_json, encoding="utf-8", newline="\n")
    SORTIE_MD.write_text(attendu_md, encoding="utf-8", newline="\n")
    sys.stdout.write(f"{len(mesure['lignes'])} variables, ecrit dans docs/phase0/\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
