"""R119-1 (S24) : remplir l'entrepôt de prix, vague V1 (émetteurs US), avec reprise.

    python -m scripts.remplir_entrepot_prix --dest <racine>      # ou ENTREPOT_PRIX_DIR
    python -m scripts.remplir_entrepot_prix --dest <racine> --refaire

Trois temps, chacun rejouable :

1. **L'univers**, lu UNE fois par remplissage et figé dans `<racine>/univers.json`
   puis `titres.parquet` : `company_tickers_exchange.json` de la SEC, places
   NYSE, Nasdaq, CBOE et TXSE, un émetteur par CIK (sa première ligne) — la
   règle de R118, 6 026 émetteurs le 2026-12-28. Figé pour que la numérotation
   des lots reste la même d'une reprise à l'autre.
2. **La collecte**, par lots de 50 symboles (R118 : 27,8 s pour 304 symboles,
   ≈ 9 min pour V1 au rythme du poste), `auto_adjust=False` pour garder les
   deux clôtures, `actions=True` pour dater les divisions dans le même appel.
   Un lot déjà écrit n'est pas relu (`--refaire` efface tout). Un lot vide est
   relu deux fois, puis compté et nommé ; un 200 ne prouve rien : une ligne
   sans clôture ajustée strictement positive est rejetée et comptée.
3. **Le compactage** en `seances/place=X/annee=AAAA/` (`entrepot_prix.compacter`).

Codes de sortie : 0 rempli, 3 source muette (SEC injoignable, ou aucun lot
rendu : une panne ne se fige pas en « univers vide »), 2 racine absente.
Pas d'accent sur la sortie standard (console cp1252 du poste).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

from app.services import entrepot_prix as ep

SEC_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
PLACES_US = ("NYSE", "Nasdaq", "CBOE", "TXSE")
DEBUT_HISTO = "2014-12-01"
TAILLE_LOT = 50
ESSAIS = 3


def _stdout(msg: str) -> None:
    sys.stdout.write(msg.encode("ascii", "replace").decode("ascii") + "\n")


def univers_sec() -> list[dict]:
    """La règle de R118 : places US, un émetteur par CIK, sa première ligne."""
    ua = os.environ.get("SEC_EDGAR_USER_AGENT")
    if not ua:
        raise RuntimeError("SEC_EDGAR_USER_AGENT absente")
    req = urllib.request.Request(SEC_URL, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = json.loads(r.read())
    return univers_depuis(raw)


def univers_depuis(raw: dict) -> list[dict]:
    fields = raw["fields"]
    i_cik, i_t, i_n, i_x = (fields.index(k) for k in ("cik", "ticker", "name", "exchange"))
    vus: set[int] = set()
    out: list[dict] = []
    for row in raw["data"]:
        if row[i_x] not in PLACES_US or row[i_cik] in vus or not row[i_t]:
            continue
        vus.add(row[i_cik])
        out.append({"symbole": str(row[i_t]).upper(), "cik": int(row[i_cik]), "nom": row[i_n],
                    "place": row[i_x], "devise": "USD"})
    return out


def yahoo(symboles: list[str], fin: str | None = None) -> pd.DataFrame:
    """Un lot Yahoo, mis à la forme des lots de l'entrepôt (sans place ni devise)."""
    import yfinance as yf

    df = yf.download(
        [s.replace(".", "-") for s in symboles], start=DEBUT_HISTO, end=fin,
        auto_adjust=False, actions=True, group_by="ticker", threads=True, progress=False,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    niveaux = set(df.columns.get_level_values(0))
    morceaux = []
    for s in symboles:
        y = s.replace(".", "-")
        if y not in niveaux:
            continue
        d = df[y].dropna(subset=["Close"])
        if d.empty:
            continue
        div = d["Stock Splits"].astype("float64") if "Stock Splits" in d else pd.Series(0.0, index=d.index)
        morceaux.append(pd.DataFrame({
            "date": d.index.date, "symbole": s,
            "cloture": d["Close"].astype("float64"), "cloture_ajustee": d["Adj Close"].astype("float64"),
            "volume": d["Volume"].astype("float64"),
            # Yahoo écrit 0 les jours sans division : c'est une absence, pas un facteur.
            "division": div.where(div > 0),
        }))
    return pd.concat(morceaux, ignore_index=True) if morceaux else pd.DataFrame()


def mettre_en_forme(d: pd.DataFrame, univers: dict[str, dict], fetched_at: str) -> tuple[pd.DataFrame, int]:
    """Place, devise, source, horodatage ; rejette ce qui n'est pas un prix."""
    ok = d["cloture_ajustee"].notna() & (d["cloture_ajustee"] > 0)
    rejetees = int((~ok).sum())
    d = d[ok].copy()
    d["place"] = d["symbole"].map(lambda s: univers[s]["place"])
    d["devise"] = d["symbole"].map(lambda s: univers[s]["devise"])
    d["source"] = "yahoo"
    d["fetched_at"] = fetched_at
    return d, rejetees


def remplir(racine: Path, *, refaire: bool = False, lire_univers=univers_sec, lire_lot=yahoo,
            pause_s: float = 5.0) -> tuple[int, dict]:
    if refaire:
        for nom in ("lots", "seances", "univers.json", "titres.parquet"):
            cible = racine / nom
            shutil.rmtree(cible, ignore_errors=True) if cible.is_dir() else cible.unlink(missing_ok=True)
    racine.mkdir(parents=True, exist_ok=True)
    fige = racine / "univers.json"
    if fige.exists():
        univ = json.loads(fige.read_text(encoding="utf-8"))
    else:
        try:
            univ = lire_univers()
        except Exception as e:  # réseau, UA absente : rien d'écrit
            _stdout(f"SEC muette : {type(e).__name__}")
            return 3, {}
        fige.write_text(json.dumps(univ, ensure_ascii=False), encoding="utf-8")
    ep.ecrire_titres(racine, univ)
    par_symbole = {u["symbole"]: u for u in univ}
    symboles = [u["symbole"] for u in univ]
    deja = ep.lots_ecrits(racine)
    lots_vides, rejetees, lus = [], 0, 0
    t0 = time.perf_counter()
    for numero, i in enumerate(range(0, len(symboles), TAILLE_LOT), start=1):
        if numero in deja:
            continue
        lot = symboles[i:i + TAILLE_LOT]
        d = pd.DataFrame()
        for essai in range(ESSAIS):
            d = lire_lot(lot)
            if not d.empty:
                break
            if essai < ESSAIS - 1:
                time.sleep(pause_s * (essai + 1))
        if d.empty:
            lots_vides.append(numero)
            _stdout(f"lot {numero}: vide apres {ESSAIS} essais")
            continue
        d, rej = mettre_en_forme(d, par_symbole, ep.maintenant())
        rejetees += rej
        ep.ecrire_lot(racine, numero, d)
        lus += 1
        _stdout(f"lot {numero}: {d['symbole'].nunique()}/{len(lot)} symboles, {len(d)} lignes")
    if not ep.lots_ecrits(racine):
        _stdout("aucun lot rendu : rien de compacte")
        return 3, {}
    bilan = ep.compacter(racine)
    bilan |= {"univers": len(univ), "lots_lus_ce_passage": lus, "lots_deja_ecrits": len(deja),
              "lots_vides": lots_vides, "lignes_rejetees": rejetees,
              "duree_s": round(time.perf_counter() - t0, 1)}
    (racine / "dernier_remplissage.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
    _stdout(f"compacte : {bilan['lignes']} lignes, {bilan['symboles']} symboles, {bilan['octets']} o, "
            f"{len(lots_vides)} lots vides")
    return 0, bilan


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dest", type=Path, default=None)
    p.add_argument("--refaire", action="store_true")
    a = p.parse_args()
    racine = a.dest or ep.racine_configuree()
    if racine is None:
        _stdout("racine absente : --dest ou ENTREPOT_PRIX_DIR")
        return 2
    return remplir(racine, refaire=a.refaire)[0]


if __name__ == "__main__":
    sys.exit(main())
