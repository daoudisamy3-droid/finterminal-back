"""Fige les fixtures RÉELLES du lot « volatilité implicite et chaîne d'options ».

    python -m scripts.extract_option_chain_fixtures [--out tests/fixtures/option_chain]

**LECTURE SEULE** côté réseau ; écrit uniquement dans le dossier de fixtures.

Onzième `extract_*_fixtures.py` du dépôt. Comme les dix autres, il rejoue la
mesure d'origine et réécrit `tests/fixtures/option_chain/` : **les ré-extraire
fait bouger les nombres attendus de `tests/test_option_chain.py`, et c'est
voulu** — un nombre attendu qui ne bouge pas quand la donnée bouge ne teste
rien.

CHAQUE FIXTURE PROTÈGE UNE DÉCISION NOMMÉE
-------------------------------------------

| symbole | décision protégée |
|---|---|
| `AAPL` | le témoin POSITIF : chaîne peuplée, la sentinelle `1e-05` et les lignes périmées dans la MÊME chaîne |
| `RIO.L` | cotation CONNUE sans options listées — bloc de cotation peuplé, zéro échéance |
| `ZZZZ` | symbole INCONNU — bloc de cotation VIDE : c'est le discriminateur, et sans cette fixture rien ne prouve qu'il discrimine |
| `SAP`  | le CONTRE-EXEMPLE : un émetteur hors US dont la cotation américaine sert 15 échéances, quand `SAP.DE` n'en sert aucune |

L'extraction **assure** que le jeu figé porte au moins une sentinelle et au
moins une ligne périmée, et échoue autrement : une fixture qui ne contient pas
le cas qu'elle est censée protéger est du poids sans garde.

Les échéances sont bornées (`EXPIRATIONS_PER_SYMBOL`) : la chaîne complète
d'AAPL fait 2 573 lignes, soit plusieurs mégaoctets de JSON versionné pour une
information que trois échéances portent déjà.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_OUT = REPO_ROOT / "tests" / "fixtures" / "option_chain"

# Le symbole, et la décision qu'il protège. Le commentaire n'est pas
# décoratif : la doctrine du dépôt interdit d'ajouter une fixture sans dire
# quelle décision elle garde.
PANEL: dict[str, str] = {
    "AAPL": "temoin_positif_chaine_peuplee_sentinelle_et_perime",
    "RIO.L": "cotation_connue_sans_options_listees",
    "ZZZZ": "symbole_inconnu_bloc_de_cotation_vide",
    "SAP": "contre_exemple_adr_us_d_un_emetteur_hors_us",
}

# Trois échéances suffisent à porter une structure par terme, un skew et les
# deux pathologies. Au-delà, le JSON versionné grossit sans rien prouver.
EXPIRATIONS_PER_SYMBOL = 3

# Les colonnes figées. Ce sont les 14 que la source sert, mesurées — on ne
# choisit pas un sous-ensemble, parce qu'un champ absent de la fixture est un
# champ qu'aucun test ne pourra jamais surveiller.
COLUMNS = (
    "contractSymbol", "lastTradeDate", "strike", "lastPrice", "bid", "ask",
    "change", "percentChange", "volume", "openInterest", "impliedVolatility",
    "inTheMoney", "contractSize", "currency",
)


def _rows(frame: Any) -> list[dict[str, Any]]:
    """Les lignes d'un `DataFrame` de chaîne, dates en ISO, `NaN` en `None`.

    Les `NaN` deviennent `None` parce que JSON n'a pas de `NaN` : les écrire
    produirait un fichier que `json.load` refuse. **`0.0` reste `0.0`** — c'est
    une valeur, pas une absence, et toute la décision de ce lot tient sur cette
    distinction.
    """
    if frame is None:
        return []
    out: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        row: dict[str, Any] = {}
        for key in COLUMNS:
            value = record.get(key)
            if value is None:
                row[key] = None
                continue
            iso = getattr(value, "isoformat", None)
            if callable(iso) and not isinstance(value, (int, float, str)):
                row[key] = iso()
                continue
            try:
                if value != value:  # NaN
                    row[key] = None
                    continue
            except (TypeError, ValueError):
                pass
            row[key] = (
                bool(value) if isinstance(value, bool)
                else value if isinstance(value, (int, float, str))
                else str(value)
            )
        out.append(row)
    return out


def main() -> int:
    import yfinance as yf
    from curl_cffi import requests as curl_requests

    from app.services.option_chain import (
        IV_SENTINEL_CEILING,
        STALE_AFTER_DAYS,
        age_days,
        implied_volatility_of,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    session = curl_requests.Session(impersonate="chrome124")
    now = datetime.now(tz=timezone.utc)
    sentinels = 0
    stale = 0
    written: list[str] = []

    for symbol, decision in PANEL.items():
        ticker = yf.Ticker(symbol, session=session)
        first = ticker.option_chain()
        underlying = getattr(ticker, "_underlying", {}) or {}  # noqa: SLF001
        expirations = list(ticker.options)
        chains: dict[str, dict[str, list[dict[str, Any]]]] = {}
        if expirations:
            chains[expirations[0]] = {
                "calls": _rows(first.calls),
                "puts": _rows(first.puts),
            }
            for iso in expirations[1:EXPIRATIONS_PER_SYMBOL]:
                chain = ticker.option_chain(iso)
                chains[iso] = {
                    "calls": _rows(chain.calls),
                    "puts": _rows(chain.puts),
                }
        for chain in chains.values():
            for row in chain["calls"] + chain["puts"]:
                if implied_volatility_of(row)[0] is None:
                    sentinels += 1
                age = age_days(row.get("lastTradeDate"), now)
                if age is not None and age > STALE_AFTER_DAYS:
                    stale += 1
        payload = {
            "symbol": symbol,
            "decision_protegee": decision,
            "extracted_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "yfinance_version": yf.__version__,
            "sentinel_ceiling": IV_SENTINEL_CEILING,
            "stale_after_days": STALE_AFTER_DAYS,
            # Le bloc de cotation ENTIER, et c'est volontaire : son NOMBRE DE
            # CLÉS est le discriminateur (0 sur ZZZZ, 62 à 84 ailleurs), donc
            # en figer un extrait détruirait la garde.
            "underlying": {str(k): v for k, v in underlying.items()},
            "expirations": expirations,
            "expirations_frozen": list(chains),
            "chains": chains,
        }
        path = out_dir / f"{symbol.replace('.', '_')}.json"
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        written.append(str(path))

    # Les deux garanties du jeu. Sans elles, une extraction un jour calme
    # produirait des fixtures sans aucune des deux pathologies, et les tests
    # passeraient en ne vérifiant rien.
    if sentinels == 0:
        raise SystemExit(
            "ÉCHEC : aucune sentinelle d'IV dans le jeu figé. Les fixtures "
            "existent pour garder le refus de la sentinelle ; sans elle, le "
            "test ne vérifie rien. Élargir EXPIRATIONS_PER_SYMBOL."
        )
    if stale == 0:
        raise SystemExit(
            "ÉCHEC : aucune ligne périmée dans le jeu figé. Même raison."
        )
    for path in written:
        print(path)
    print(f"sentinelles figées : {sentinels} | lignes périmées : {stale}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
