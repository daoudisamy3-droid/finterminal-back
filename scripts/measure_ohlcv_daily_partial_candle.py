"""Phase 0 du lot « la bougie du jour sur le timeframe par défaut » — rejouable.

    python -m scripts.measure_ohlcv_daily_partial_candle calendrier --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_daily_partial_candle regle      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_daily_partial_candle servi      --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_daily_partial_candle amplitude  --out <f> [--json <f>]
    python -m scripts.measure_ohlcv_daily_partial_candle fige       --out <f> [--json <f>] [--tours N] [--attente S]
    python -m scripts.measure_ohlcv_daily_partial_candle all        --out <f> [--json <f>]

**LECTURE SEULE.** Aucun `INSERT`, aucun `create_all`, aucune écriture hors
`--out` et `--json`. La seule source interrogée est Yahoo via `yfinance`, sans
clé — et seulement par les sous-mesures `amplitude` et `fige`. Les trois autres
sont purement locales.

Les mesures rejouées sont celles de `docs/phase0/ohlcv-bougie-quotidienne.md` ;
la décision qu'elles justifient est dans `docs/ohlcv-bougie-quotidienne.md`.

Il existe parce qu'un chiffre publié doit pouvoir être refait — et parce que
deux des chiffres de ce lot ne sont mesurables QU'UN JOUR DE BOURSE : la
mesure du 2026-10-14 a été prise un mercredi à 17:02 à New York, 62 minutes
après la cloche. Rejouée un dimanche, `amplitude` et `fige` ne disent rien.

Les cinq sous-mesures :

`calendrier` — POURQUOI le remède évident est pire que le mal. On applique la
               règle calendaire de `partial_candles` (« un seau est incomplet
               tant que sa date de fin n'est pas passée ») à un seau d'UN JOUR,
               à chaque demi-heure d'une journée. Mesuré : elle ne nomme la
               bougie du jour à AUCUN instant de la séance. Ajouter `1d` à
               `BUCKET_RULES` servirait donc un faux négatif pendant toute la
               séance. **Aucun appel réseau.**

`regle`      — la règle RETENUE, et le cas grave qu'on cherche. Pour trois
               places réelles, 48 instants, on cherche un FAUX NÉGATIF : une
               barre encore en mouvement que la règle déclarerait complète.
               Sydney est dans le panel pour une raison de méthode : sa séance
               traverse minuit UTC, et c'est la seule des trois qui distingue
               la date locale de la date UTC. **Aucun appel réseau.**

`servi`      — ce que les textes RÉELLEMENT servis promettent : la description
               `timeframe` de l'OpenAPI et la description de l'outil MCP lue
               dans `list_tools()`, jamais un grep du source. **Aucun appel
               réseau.**

`amplitude`  — ce que la barre du jour peut encore bouger, en % de sa clôture.
               `High − Low` de la bougie du jour est une borne INFÉRIEURE de
               l'erreur possible : en séance, `Close` vaut le dernier print,
               qui est quelque part dans cet intervalle. **1 appel Yahoo par
               symbole.**

`fige`       — à quel instant la source fige-t-elle la barre du jour ? Lectures
               répétées hors cache, comparées champ par champ. `6525.T` est le
               TÉMOIN : sa séance est fermée depuis des heures, donc sa barre
               doit être immobile — si elle bouge, c'est l'instrument qui est
               en cause et la mesure est à jeter. **N appels Yahoo par symbole.**
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import re
import sys
import time as _time
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

UTC = timezone.utc

#: Les cinq titres américains de la watchlist réelle, plus un titre de Tokyo.
PANEL_US = ("MPWR", "RS", "KEX", "ARDX", "TTAN")
TEMOIN = ("6525.T",)

#: Place, décalage UTC tel que la source l'attache à la ligne, ouverture et
#: clôture LOCALES. Ces deux heures servent à JUGER la règle, jamais à la
#: calculer — c'est tout l'intérêt de la règle mesurée ici.
PLACES = (
    ("New York", timedelta(hours=-4), time(9, 30), time(16, 0)),
    ("Tokyo", timedelta(hours=9), time(9, 0), time(15, 0)),
    ("Sydney", timedelta(hours=11), time(10, 0), time(16, 0)),
)

JOUR = date(2026, 10, 14)
CHAMPS = ("Open", "High", "Low", "Close", "Volume")


class Trace:
    """Écrit la trace COMPLÈTE dans le fichier, et l'écho à l'écran.

    Rien ne tronque entre la mesure et sa lecture : c'est la règle du dépôt, et
    elle a déjà coûté une vérification à refaire (`CLAUDE.md`, « une
    vérification ne doit jamais tronquer sa propre entrée »).
    """

    def __init__(self, chemin: str) -> None:
        self._f = io.open(chemin, "w", encoding="utf-8")

    def __call__(self, ligne: str = "") -> None:
        print(ligne, flush=True)
        self._f.write(ligne + "\n")
        self._f.flush()

    def close(self) -> None:
        self._f.close()


# --- 1. la règle calendaire sur un seau d'un jour -----------------------------


def mesure_calendrier(dire: Trace) -> dict[str, Any]:
    dire("=== `calendrier` : la règle CALENDAIRE appliquée à un seau d'UN JOUR ===")
    dire()
    dire("Règle de `partial_candles` : `end = bucket_end(jour, intervalle)`, et la")
    dire("bougie est nommée si `end > horloge_UTC`. Pour un seau d'un jour,")
    dire("`bucket_end(jour) == jour`. On balaye la journée par demi-heures.")
    dire()
    nommee_en_seance = 0
    instants_de_seance = 0
    lignes = []
    for pas in range(48):
        maintenant = datetime(JOUR.year, JOUR.month, JOUR.day, tzinfo=UTC) + timedelta(
            minutes=30 * pas
        )
        local = maintenant + timedelta(hours=-4)  # New York
        en_seance = time(9, 30) <= local.time() < time(16, 0)
        nommee = JOUR > maintenant.date()  # `end > horloge`
        if en_seance:
            instants_de_seance += 1
            if nommee:
                nommee_en_seance += 1
        lignes.append(
            {
                "utc": maintenant.isoformat(),
                "local_new_york": local.isoformat(),
                "en_seance": en_seance,
                "nommee_par_la_regle_calendaire": nommee,
            }
        )
        if pas % 4 == 0:
            dire(
                "  %s UTC | %s New York | %-10s | regle calendaire : %s"
                % (
                    maintenant.strftime("%H:%M"),
                    local.strftime("%H:%M"),
                    "EN SEANCE" if en_seance else "hors seance",
                    "nommee" if nommee else ">>> declaree COMPLETE",
                )
            )
    dire()
    dire(
        "  --> instants de seance : %d | nommes par la regle calendaire : %d"
        % (instants_de_seance, nommee_en_seance)
    )
    dire()
    if nommee_en_seance == 0:
        dire("  CONCLUSION : la regle calendaire ne nomme la bougie du jour a AUCUN")
        dire("  instant de la seance. Ajouter `1d` a BUCKET_RULES servirait un FAUX")
        dire("  NEGATIF pendant toute la seance — pire que le silence, parce qu'un")
        dire("  bloc qui dit « rien de partiel » se lit comme une garantie.")
    else:
        dire("  CONCLUSION CONTRAIRE a celle du document : la regle calendaire nomme")
        dire("  la bougie %d fois. Le document est a corriger." % nommee_en_seance)
    return {
        "instants_de_seance": instants_de_seance,
        "nommee_en_seance": nommee_en_seance,
        "detail": lignes,
    }


# --- 2. la règle retenue ------------------------------------------------------


def mesure_regle(dire: Trace) -> dict[str, Any]:
    from app.services.ohlcv_intervals import partial_candles

    dire("=== `regle` : la regle de SEANCE, et le FAUX NEGATIF qu'on cherche ===")
    dire()
    resultats: dict[str, Any] = {}
    for nom, decalage, ouverture, cloture in PLACES:
        suffixe = "%+03d:%02d" % (
            decalage.total_seconds() // 3600,
            abs(decalage.total_seconds() % 3600) // 60,
        )
        dire("--- %s (decalage servi %s, %s -> %s locales)"
             % (nom, suffixe, ouverture.strftime("%H:%M"), cloture.strftime("%H:%M")))
        faux_negatifs = []
        exces = 0
        justes = 0
        for pas in range(48):
            maintenant = datetime(
                JOUR.year, JOUR.month, JOUR.day, tzinfo=UTC
            ) + timedelta(minutes=30 * pas)
            local = maintenant + decalage
            avant_ouverture = local.time() < ouverture
            jour_servi = (
                local.date() - timedelta(days=1) if avant_ouverture else local.date()
            )
            bouge = (not avant_ouverture) and local.time() < cloture
            bloc = partial_candles(
                [{"Date": "%sT00:00:00%s" % (jour_servi.isoformat(), suffixe)}],
                "1d",
                window_start=None,
                now=maintenant,
            )
            nommee = bloc["last"] is not None
            if bouge and not nommee:
                faux_negatifs.append(
                    {
                        "utc": maintenant.isoformat(),
                        "local": local.isoformat(),
                        "ligne": jour_servi.isoformat(),
                    }
                )
            elif nommee and not bouge:
                exces += 1
            else:
                justes += 1
        dire("    justes %d | exces prudents %d (= %.1f h/jour) | FAUX NEGATIFS %d"
             % (justes, exces, exces * 0.5, len(faux_negatifs)))
        for fn in faux_negatifs:
            dire("    >>> FAUX NEGATIF %s (local %s), ligne %s"
                 % (fn["utc"], fn["local"], fn["ligne"]))
        resultats[nom] = {
            "justes": justes,
            "exces": exces,
            "heures_d_exces": exces * 0.5,
            "faux_negatifs": faux_negatifs,
        }
    total_fn = sum(len(v["faux_negatifs"]) for v in resultats.values())
    dire()
    if total_fn == 0:
        dire("  CONCLUSION : ZERO faux negatif sur les trois places. La regle ne")
        dire("  declare JAMAIS complete une barre qui bouge encore ; son seul cout")
        dire("  est un exces prudent entre la cloche et minuit local.")
        dire()
        dire("  METHODE — pourquoi SYDNEY est dans le panel : avec New York et Tokyo")
        dire("  seuls, la mutation « date UTC au lieu de date locale » rend ZERO faux")
        dire("  negatif (leurs seances tiennent dans une meme journee UTC). L'ASX")
        dire("  ouvre a 23:00 UTC la veille : elle en rend DEUX. Sans elle, le test")
        dire("  serait reste vert sous une mutation qui vide la regle de son sens.")
    else:
        dire("  CONCLUSION CONTRAIRE : %d faux negatif(s). La regle est INVALIDE."
             % total_fn)
    return resultats


# --- 3. ce que les textes servis promettent -----------------------------------


def mesure_servi(dire: Trace) -> dict[str, Any]:
    dire("=== `servi` : ce que les textes REELLEMENT SERVIS promettent ===")
    dire()
    dire("Jamais un grep du source : l'OpenAPI tel que FastAPI le construit, et la")
    dire("description telle que `list_tools()` la rend.")
    dire()

    from app.main import app
    from app.mcp_server import build_server

    spec = app.openapi()
    chemin = "/api/v1/ticker/{symbol}/ohlcv"
    description_openapi = ""
    for params in spec["paths"][chemin]["get"]["parameters"]:
        if params["name"] == "timeframe":
            description_openapi = params["schema"].get("description") or params.get(
                "description", ""
            )

    outils = asyncio.run(build_server().list_tools())
    description_mcp = [o for o in outils if o.name == "ticker_ohlcv"][0].description or ""

    dire("  outils MCP reellement enregistres : %d" % len(outils))
    dire("  description `timeframe` (OpenAPI) : %d caracteres"
         % len(description_openapi))
    dire("  description `ticker_ohlcv` (MCP)  : %d caracteres" % len(description_mcp))
    dire()

    def phrases(texte: str) -> list[str]:
        return [
            b.strip()
            for b in re.split(r"(?<=[.;])\s+", texte)
            if "partial_candles" in b
        ]

    dire("  --- les phrases de l'OpenAPI qui promettent le bloc :")
    for b in phrases(description_openapi):
        dire("      %s" % b)
    dire("  --- les phrases du MCP qui promettent le bloc :")
    for b in phrases(description_mcp):
        dire("      %s" % b)
    dire()
    controles = {
        "openapi_nomme_1day": "`1day`" in description_openapi,
        "openapi_exclut_l_intraday": "ne portent aucun bloc" in description_openapi,
        "mcp_nomme_la_bougie_du_jour": "LA BOUGIE DU JOUR" in description_mcp,
        "mcp_exclut_l_intraday": "NE PORTENT AUCUN BLOC" in description_mcp,
    }
    for nom, valeur in controles.items():
        dire("  %-30s : %s" % (nom, valeur))
    return {
        "outils_enregistres": len(outils),
        "octets_openapi": len(description_openapi),
        "octets_mcp": len(description_mcp),
        "controles": controles,
    }


# --- 4. ce que la barre du jour peut encore bouger ----------------------------


def _derniere_barre(symbole: str) -> dict[str, Any] | None:
    import yfinance as yf

    try:
        df = yf.Ticker(symbole).history(period="5d", interval="1d", auto_adjust=False)
    except Exception as exc:  # noqa: BLE001 - une sonde ne masque rien
        return {"erreur": "%s: %s" % (type(exc).__name__, exc)}
    if df is None or df.empty:
        return None
    ligne = df.iloc[-1]
    return {
        "date": str(df.index[-1].date()),
        "valeurs": {c: float(ligne[c]) for c in CHAMPS if c in df.columns},
        "n_barres": int(len(df)),
    }


def mesure_amplitude(dire: Trace) -> dict[str, Any]:
    dire("=== `amplitude` : ce que la barre du jour peut encore bouger ===")
    dire()
    dire("`High - Low` de la bougie du jour, en %% de sa cloture. C'est une borne")
    dire("INFERIEURE de l'erreur possible : en seance, `Close` vaut le dernier")
    dire("print, quelque part dans cet intervalle.")
    dire()
    dire("  %-8s %12s %12s %12s %12s %12s %9s"
         % ("titre", "Open", "High", "Low", "Close", "amplitude", "% cloture"))
    resultats: dict[str, Any] = {}
    for s in PANEL_US + TEMOIN:
        barre = _derniere_barre(s)
        if barre is None or "erreur" in barre:
            dire("  %-8s %s" % (s, (barre or {}).get("erreur", "AUCUNE BARRE")))
            resultats[s] = barre
            continue
        v = barre["valeurs"]
        o, h, b, c = v.get("Open"), v.get("High"), v.get("Low"), v.get("Close")
        if None in (h, b, c) or not c:
            dire("  %-8s colonnes incompletes : %s" % (s, sorted(v)))
            resultats[s] = barre
            continue
        amplitude = h - b
        dire("  %-8s %12.4f %12.4f %12.4f %12.4f %12.4f %8.2f%%"
             % (s, o or float("nan"), h, b, c, amplitude, 100 * amplitude / c))
        resultats[s] = {
            "date": barre["date"],
            "open": o,
            "high": h,
            "low": b,
            "close": c,
            "amplitude": amplitude,
            "amplitude_pct_de_la_cloture": 100 * amplitude / c,
        }
    return resultats


# --- 5. a quel instant la source fige-t-elle la barre du jour ? ---------------


def mesure_fige(dire: Trace, tours: int, attente: int) -> dict[str, Any]:
    dire("=== `fige` : a quel instant la source fige-t-elle la barre du jour ? ===")
    dire()
    dire("Lectures repetees HORS CACHE : le cache de la serie est justement ce qui")
    dire("figerait l'objet de la mesure. `6525.T` est le TEMOIN — sa seance est")
    dire("fermee depuis des heures, sa barre DOIT etre immobile.")
    dire()
    dire("DEUX PRECAUTIONS DE METHODE, et la premiere a failli me manquer :")
    dire("  1. On suit `Volume` AUTANT que `Close`. Un `Close` qui cesse de bouger")
    dire("     peut simplement vouloir dire que le titre ne s'echange plus active-")
    dire("     ment, PAS que la source a fige la barre. Le volume bouge a chaque")
    dire("     print et il est REVISE apres la cloche par la consolidation : c'est")
    dire("     lui le temoin honnete du figeage.")
    dire("  2. `last_closed_session_date` est journalisee a CHAQUE tour, horloge de")
    dire("     New York. C'est elle qui rend l'empietement LISIBLE : l'instant ou")
    dire("     elle bascule sur le jour courant, confronte a l'instant ou la barre")
    dire("     cesse enfin de bouger. L'ECART ENTRE LES DEUX EST LA FENETRE.")
    dire()

    from app.services.risk import last_closed_session_date

    ny = ZoneInfo("America/New_York")
    symboles = PANEL_US + TEMOIN
    precedent: dict[str, Any] = {}
    mouvements = {s: 0 for s in symboles}
    dernier_mouvement: dict[str, str] = {}
    bascule_borne: str | None = None
    borne_avant: date | None = None
    for tour in range(1, tours + 1):
        maintenant = datetime.now(UTC)
        local = maintenant.astimezone(ny)
        borne = last_closed_session_date(local, "America/New_York")
        if borne_avant is not None and borne != borne_avant:
            bascule_borne = local.isoformat()
            dire("    >>> LA BORNE BASCULE : %s -> %s a %s New York"
                 % (borne_avant, borne, local.strftime("%H:%M:%S")))
        borne_avant = borne
        dire("--- tour %d/%d  %s UTC  /  %s New York  | last_closed_session_date=%s"
             % (tour, tours, maintenant.strftime("%H:%M:%S"),
                local.strftime("%Y-%m-%d %H:%M:%S"), borne.isoformat()))
        for s in symboles:
            barre = _derniere_barre(s)
            if barre is None or "erreur" in barre:
                dire("    %-8s %s" % (s, (barre or {}).get("erreur", "AUCUNE BARRE")))
                continue
            avant = precedent.get(s)
            if avant is None:
                dire("    %-8s %s  close=%.6f  volume=%d"
                     % (s, barre["date"], barre["valeurs"].get("Close", float("nan")),
                        int(barre["valeurs"].get("Volume", 0))))
            else:
                ecarts = []
                if avant["date"] != barre["date"]:
                    ecarts.append("DATE %s -> %s" % (avant["date"], barre["date"]))
                for c in CHAMPS:
                    a, b = avant["valeurs"].get(c), barre["valeurs"].get(c)
                    if a is not None and b is not None and a != b:
                        ecarts.append("%s %.6f -> %.6f (%+.6f)" % (c, a, b, b - a))
                if ecarts:
                    mouvements[s] += 1
                    dernier_mouvement[s] = local.isoformat()
                    dire("    %-8s BOUGE : %s" % (s, " | ".join(ecarts)))
                else:
                    dire("    %-8s immobile  %s  close=%.6f  volume=%d"
                         % (s, barre["date"],
                            barre["valeurs"].get("Close", float("nan")),
                            int(barre["valeurs"].get("Volume", 0))))
            precedent[s] = barre
        if tour < tours:
            _time.sleep(attente)
    dire()
    dire("  --- bilan : nombre de tours ou la barre a BOUGE, sur %d comparaisons"
         % max(tours - 1, 0))
    for s in symboles:
        dire("    %-8s %-7s %d" % (s, "TEMOIN" if s in TEMOIN else "US", mouvements[s]))
    if mouvements.get("6525.T", 0) and sum(mouvements.values()) == mouvements["6525.T"]:
        dire("  ATTENTION : seul le TEMOIN bouge — suspecter l'instrument, pas le marche.")

    dire()
    dire("  --- LA MESURE CHERCHEE : l'instant du DERNIER mouvement, par titre")
    for s in symboles:
        dire("    %-8s %s" % (s, dernier_mouvement.get(s, "aucun mouvement observe")))
    dire("  --- bascule de `last_closed_session_date` : %s"
         % (bascule_borne or "pas observee dans la fenetre"))
    dire()
    if bascule_borne and dernier_mouvement:
        dire("  LA FENETRE est l'ecart entre la bascule de la borne et le dernier")
        dire("  mouvement observe. Un dernier mouvement APRES la bascule prouve que")
        dire("  `last_closed_session_date` declare la seance close pendant que la")
        dire("  source sert encore une barre mouvante — et en donne la LARGEUR.")
    else:
        dire("  FENETRE NON CONCLUANTE : il manque la bascule ou tout mouvement.")
        dire("  Ne RIEN affirmer dans ce cas : la sonde doit couvrir 15:50 -> 16:40")
        dire("  heure de New York un JOUR DE BOURSE, sinon elle ne mesure rien.")
    return {
        "tours": tours,
        "attente_s": attente,
        "mouvements": mouvements,
        "dernier_mouvement": dernier_mouvement,
        "bascule_borne": bascule_borne,
    }


# --- CLI ----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mesure",
        choices=("calendrier", "regle", "servi", "amplitude", "fige", "all"),
        help="la sous-mesure a rejouer",
    )
    parser.add_argument("--out", required=True, help="fichier de trace lisible")
    parser.add_argument("--json", dest="json_out", help="fichier JSON de la mesure")
    parser.add_argument("--tours", type=int, default=25, help="`fige` : nombre de tours")
    parser.add_argument(
        "--attente", type=int, default=60, help="`fige` : secondes entre deux tours"
    )
    args = parser.parse_args(argv)

    dire = Trace(args.out)
    dire("# Sonde « la bougie du jour sur le timeframe par defaut »")
    dire("# lancee le %s" % datetime.now(UTC).isoformat())
    dire("# mesure : %s" % args.mesure)
    dire()
    dire("ATTENTION : `amplitude` et `fige` ne disent rien un jour de fermeture.")
    dire("La mesure d'origine a ete prise le mercredi 2026-10-14 a 17:02 New York,")
    dire("62 minutes apres la cloche.")
    dire()

    resultats: dict[str, Any] = {}
    try:
        if args.mesure in ("calendrier", "all"):
            resultats["calendrier"] = mesure_calendrier(dire)
            dire()
        if args.mesure in ("regle", "all"):
            resultats["regle"] = mesure_regle(dire)
            dire()
        if args.mesure in ("servi", "all"):
            resultats["servi"] = mesure_servi(dire)
            dire()
        if args.mesure in ("amplitude", "all"):
            resultats["amplitude"] = mesure_amplitude(dire)
            dire()
        if args.mesure in ("fige", "all"):
            resultats["fige"] = mesure_fige(dire, args.tours, args.attente)
            dire()
    finally:
        if args.json_out:
            with io.open(args.json_out, "w", encoding="utf-8") as f:
                json.dump(resultats, f, ensure_ascii=False, indent=2, default=str)
            dire("JSON ecrit dans %s" % args.json_out)
        dire.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
