"""D252 (F36, F64) — ce que notre code emet vers la BCE et vers Yahoo.

Rejouable, **sans toucher ni la BCE ni Yahoo** : la sortie HTTP est remplacee
par un compteur. On ne mesure pas un fournisseur en le martelant.

Trois sections :

1. **Qui a un budget de debit, et qui n'en a pas** — recense les limiteurs
   declares dans le depot et les points de sortie de chaque service.
2. **La rafale emise vers la BCE** par les chemins les plus lourds, comptee
   route par route.
3. **Les points d'entree Yahoo**, et pourquoi un limiteur pose la ne compte
   pas ce qu'on croit : yfinance emet ses requetes LUI-MEME.

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d252_limiteurs_yahoo_bce
"""

from __future__ import annotations

import ast
import asyncio
import pathlib
import re
from datetime import date
from typing import Any

SERVICES = pathlib.Path("app/services")


def mesure_qui_a_un_budget() -> None:
    print("=== 1. Qui a un budget de debit, et qui n'en a pas ===")
    print()
    limiteurs: dict[str, str] = {}
    for fichier in sorted(SERVICES.glob("*.py")):
        texte = fichier.read_text(encoding="utf-8", errors="ignore")
        for nom in re.findall(r"^([A-Z_]+_LIMITER) = RateLimiter\(", texte, re.M):
            limiteurs[fichier.stem] = nom
    print(f"{len(limiteurs)} services declarent un limiteur :")
    for module, nom in sorted(limiteurs.items()):
        print(f"   {module:<24} {nom}")
    print()
    print("Et ceux qui emettent sans budget :")
    print(f"{'service':<24}{'sorties HTTP':>14}{'acquire()':>12}")
    for module in ("ecb", "yfinance_service"):
        fichier = SERVICES / f"{module}.py"
        if not fichier.exists():
            continue
        texte = fichier.read_text(encoding="utf-8", errors="ignore")
        sorties = len(re.findall(r"\bself\.client\.get\(|\bhttpx\.(?:Async)?Client\(", texte))
        acquis = len(re.findall(r"limiter\.acquire|_run_metered", texte))
        print(f"{module:<24}{sorties:>14}{acquis:>12}")
    print()
    print("`app/config.py` l'ecrit noir sur blanc : « La BCE, elle, n'a pas de")
    print("limiteur du tout (gratuite, illimitee, sans cle) ». Ce n'est donc PAS")
    print("un oubli : c'est une decision. Le constat de l'audit contredit une")
    print("decision ecrite — ce qui oblige a verifier la decision, pas a la")
    print("renverser d'office.")
    print()
    print("CE QUI N'A JAMAIS ETE ETABLI, c'est « illimitee ». Releve le")
    print("2026-12-25 : la BCE NE PUBLIE AUCUNE LIMITE. « Aucune limite publiee »")
    print("et « aucune limite » ne sont pas la meme phrase — et le depot le sait,")
    print("puisqu'il a tranche l'inverse pour la BUNDESBANK sur la MEME preuve :")
    print("   BUNDESBANK_LIMITER = RateLimiter(2.0, capacity=5)")
    print("   « aucune limite n'est documentee, d'ou la prudence »")
    print("Deux sources de meme nature, deux decisions opposees, une seule preuve.")


class _ReponseFactice:
    status_code = 200

    def __init__(self, charge: dict[str, Any]) -> None:
        self._charge = charge

    def json(self) -> dict[str, Any]:
        return self._charge

    def raise_for_status(self) -> None:
        return None


class _ClientCompteur:
    """Remplace la sortie HTTP du client BCE et compte les appels."""

    def __init__(self) -> None:
        self.appels: list[str] = []

    async def get(self, url: str, params: Any = None, **_: Any) -> _ReponseFactice:
        self.appels.append(url)
        # Une reponse SDMX vide : le client doit la traverser sans lever.
        return _ReponseFactice({"dataSets": [], "structure": {}})

    async def aclose(self) -> None:
        return None


async def _compter(nom: str, appel: Any) -> tuple[str, int]:
    from app.services.ecb import EcbClient

    # Un cache en no-op : sans `REDIS_URL` c'est deja ce que l'application
    # construit, donc aucun appel n'est masque par une entree chaude.
    from app.cache import Cache

    client = EcbClient(Cache())
    compteur = _ClientCompteur()
    client.client = compteur  # type: ignore[assignment]
    try:
        await appel(client)
    except Exception as erreur:  # une reponse vide peut faire rendre None, pas lever
        return f"{nom} ({type(erreur).__name__})", len(compteur.appels)
    return nom, len(compteur.appels)


async def _courbe(client: Any, variantes: tuple[str, ...]) -> None:
    """Rejoue ce que la route de la courbe euro demande, par variante.

    Les maturites viennent du REGISTRE reel (`app.services.euro_curve`), jamais
    d'une liste recopiee : c'est lui qui decide combien d'appels partent.
    """
    from app.services import euro_curve

    # `CURVE_TENORS` est le registre reel : un triplet par maturite.
    maturites = [t[0] for t in euro_curve.CURVE_TENORS]
    for variante in variantes:
        for maturite in maturites:
            await client.get_curve_series_history(
                f"{variante}.{maturite}",
                date(2024, 1, 1),
                date(2026, 12, 1),
            )


def mesure_rafale_bce() -> None:
    print()
    print("=== 2. La rafale emise vers la BCE, route par route ===")
    print()

    chemins = [
        ("tableau de bord zone euro", lambda c: c.get_macro_dashboard_eu()),
        ("une serie (latest)", lambda c: c.get_series_latest("FM.D.U2.EUR.4F.KR.DFR.LEV")),
        (
            "courbe euro, UNE variante (11 maturites)",
            lambda c: _courbe(c, ("G_N_A",)),
        ),
        (
            "courbe euro, LES DEUX variantes",
            lambda c: _courbe(c, ("G_N_A", "G_N_C")),
        ),
        (
            "taux de reference EUR/USD",
            lambda c: c.get_eurusd_reference_rates(
                date(2026, 1, 1),
                date(2026, 12, 1),
            ),
        ),
    ]
    print(f"{'chemin':<34}{'appels sortants':>18}")
    total = 0
    for nom, appel in chemins:
        etiquette, nombre = asyncio.run(_compter(nom, appel))
        total += nombre
        print(f"{etiquette:<34}{nombre:>18}")
    print()
    print("Le tableau de bord est la rafale de reference, et le depot l'a deja")
    print("mesuree ailleurs : SEPT appels, et le registre de la courbe euro aurait")
    print("porte ce nombre a VINGT-NEUF s'il avait ete range dans `SERIES`.")
    print("Une rafale de 5, celle de la Bundesbank, ferait donc ATTENDRE le")
    print("tableau de bord — c'est le chiffre a partir duquel un budget se decide,")
    print("et non la valeur du voisin recopiee.")


def mesure_points_yahoo() -> None:
    print()
    print("=== 3. Yahoo : les points d'entree, et ce qu'un limiteur y compterait ===")
    print()
    fichier = SERVICES / "yfinance_service.py"
    arbre = ast.parse(fichier.read_text(encoding="utf-8"))
    dans_thread = 0
    methodes = 0
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.AsyncFunctionDef):
            methodes += 1
        if isinstance(noeud, ast.Call):
            cible = getattr(noeud.func, "attr", None)
            if cible == "to_thread":
                dans_thread += 1
    print(f"methodes asynchrones du service      : {methodes}")
    print(f"blocs passes en thread (`to_thread`) : {dans_thread}")
    print()
    print("ET VOICI LE POINT QUI DECIDE DE LA FORME DU CORRECTIF, et c'est la")
    print("LECON D'EDGARTOOLS RENCONTREE UNE SECONDE FOIS : yfinance est")
    print("synchrone et EMET SES REQUETES LUI-MEME, par sa propre session")
    print("curl_cffi. Un `acquire()` pose avant `to_thread` compterait donc nos")
    print("APPELS, pas les requetes HTTP reellement emises — et un seul appel")
    print("peut en emettre plusieurs.")
    print()
    print("C'est exactement ce que `SEC_LIMITER` a du resoudre pour edgartools,")
    print("avec `_run_metered` : le limiteur est passe DANS le thread, et c'est")
    print("l'appelant synchrone qui fait `acquire_sync()` avant chaque requete.")
    print("Le meme dispositif est le seul honnete ici ; le poser sans mesurer")
    print("combien de requetes chaque entree emet donnerait un budget qui porte")
    print("sur la mauvaise grandeur.")
    print()
    print("CETTE MESURE-LA N'EST PAS FAITE ICI, et c'est dit plutot que devine.")


def main() -> None:
    mesure_qui_a_un_budget()
    mesure_rafale_bce()
    mesure_points_yahoo()


if __name__ == "__main__":
    main()
