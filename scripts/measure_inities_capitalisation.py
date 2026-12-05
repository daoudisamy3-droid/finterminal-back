"""D102 — le dénominateur des ventes d'initiés : écart, verdicts, source, date.

Sans option : relit `docs/phase0/inities-capitalisation.json` (valeurs relevées
au MCP) et rend les verdicts qu'une capitalisation de cotation changerait.
`--fetch` : lit en plus `.info` de yfinance, le repli de `_resolve_market_cap`,
et fige de quoi juger C3. Critères : `docs/phase0/inities-capitalisation.md`.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PANEL = Path("docs/phase0/inities-capitalisation.json")
TOLERANCE = 0.01


def verdicts(data: dict) -> list[str]:
    seuil = data["seuil_bps"]
    changes = []
    for symbole, t in data["titres"].items():
        servi = t["value_disposed"] / t["signal_market_cap"] * 1e4
        cotation = t["value_disposed"] / t["quote_market_cap"] * 1e4
        ecart = (t["quote_market_cap"] / t["signal_market_cap"] - 1) * 100
        bascule = (servi > seuil) != (cotation > seuil)
        if bascule:
            changes.append(symbole)
        print(
            f"{symbole:5} source={t['profile_source']:4} ecart={ecart:+6.2f} % "
            f"bps servi={servi:6.2f} cotation={cotation:6.2f} bascule={bascule}"
        )
    print(f"C1 : {len(changes)} verdict(s) changeraient {changes}")
    return changes


def fetch(data: dict) -> int:
    import yfinance as yf

    lus = {}
    for symbole in data["titres"]:
        try:
            info = yf.Ticker(symbole).info
        except Exception as e:  # noqa: BLE001
            print(f"{symbole}: {type(e).__name__}")
            return 3
        cap, prix, heure, actions = (
            info.get(k)
            for k in ("marketCap", "regularMarketPrice", "regularMarketTime", "sharesOutstanding")
        )
        if not (cap and prix and heure and actions):
            print(f"{symbole}: champs manquants")
            return 3
        implicites = info.get("impliedSharesOutstanding")
        lus[symbole] = {
            "marketCap": cap,
            "regularMarketPrice": prix,
            "regularMarketTime": datetime.fromtimestamp(heure, timezone.utc).isoformat(),
            "sharesOutstanding": actions,
            "impliedSharesOutstanding": implicites,
        }
    data["yfinance_info"] = {"lu_le": datetime.now(timezone.utc).isoformat(), "titres": lus}
    PANEL.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return 0


def coherence(data: dict) -> None:
    bloc = data.get("yfinance_info")
    if not bloc:
        print("C3 : yfinance non lu")
        return
    tient = {"sharesOutstanding": 0, "impliedSharesOutstanding": 0}
    for symbole, t in bloc["titres"].items():
        rendu = t["marketCap"] / t["regularMarketPrice"]
        ligne = f"{symbole:5} date={t['regularMarketTime'][:10]}"
        for champ in tient:
            ecart = abs(rendu / t[champ] - 1) if t[champ] else None
            tient[champ] += ecart is not None and ecart <= TOLERANCE
            ligne += f" {champ}={'-' if ecart is None else f'{ecart * 100:.2f} %'}"
        print(ligne)
    print(f"C3 : a 1 % pres sur {len(bloc['titres'])} titres : {tient}")


if __name__ == "__main__":
    data = json.loads(PANEL.read_text(encoding="utf-8"))
    if "--fetch" in sys.argv:
        code = fetch(data)
        if code:
            sys.exit(code)
    verdicts(data)
    coherence(data)
