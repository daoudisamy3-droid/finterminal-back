"""D311-2 : le poids du plus lourd classeur que `POST /portfolio/import` accepte.

Rejouable, hors réseau : `.venv/Scripts/python -m scripts.measure_d311_2_poids_import`.

Le classeur est construit avec TOUTES les colonnes que lit l'import
(`_COLUMN_MAP`), remplies sans case vide, au format du relevé (dates, ISIN,
libellés longs), aux tailles :

- 46 lignes : le portefeuille réel, compté au MCP `portfolio_transactions`
  le 2026-12-31 ;
- `MAX_IMPORT_ROWS` (10 000) : au-delà, l'import refuse déjà (D253) ;
- 10 000 lignes de valeurs toutes distinctes : le pire cas de la compression
  (xlsx est du XML zippé, des valeurs répétées s'y écrasent).

Écrit `docs/phase0/d311-2-poids-import.json`. Sortie ASCII seulement (console
cp1252 du poste).
"""

from __future__ import annotations

import datetime as dt
import io
import json
import pathlib
import random

from openpyxl import Workbook

from app.services.portfolio_import import MAX_IMPORT_ROWS, _SHEET

SORTIE = pathlib.Path("docs/phase0/d311-2-poids-import.json")

EN_TETES = [
    "Date", "Heure", "Sens", "Ticker", "Entreprise", "ISIN", "Quantité",
    "Prix unitaire", "Devise", "Valeur négociée", "Frais", "Flux net (cash)",
    "ID trading", "Dividende brut", "Retenue à la source",
]


def classeur(lignes: int, distinctes: bool) -> bytes:
    rnd = random.Random(311)
    wb = Workbook()
    ws = wb.active
    ws.title = _SHEET
    ws.append(EN_TETES)
    debut = dt.date(2020, 1, 1)
    for i in range(lignes):
        k = i if distinctes else i % 46
        ws.append([
            debut + dt.timedelta(days=k % 2500),
            f"{9 + k % 8:02d}:{k % 60:02d}:{(k * 7) % 60:02d}",
            "Achat" if k % 3 else "Vente",
            f"T{k:05d}" if distinctes else "AIXA.DE",
            f"Société exemple numéro {k} Class A Common Stock",
            f"US{k:09d}{k % 10}",
            round(rnd.uniform(0.001, 50), 8),
            round(rnd.uniform(1, 900), 4),
            "USD" if k % 2 else "EUR",
            round(rnd.uniform(5, 5000), 2),
            1.16,
            round(rnd.uniform(-5000, 5000), 2),
            f"{4_000_000_000 + k}",
            round(rnd.uniform(0, 10), 2),
            round(rnd.uniform(0, 2), 2),
        ])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def main() -> int:
    mesures = []
    for lignes, distinctes, nom in [
        (46, False, "portefeuille_reel_46_lignes"),
        (MAX_IMPORT_ROWS, False, "plafond_lignes_valeurs_repetees"),
        (MAX_IMPORT_ROWS, True, "plafond_lignes_valeurs_distinctes"),
    ]:
        octets = len(classeur(lignes, distinctes))
        mesures.append({"cas": nom, "lignes": lignes, "colonnes": len(EN_TETES), "octets": octets})
        print(nom, lignes, octets)
    SORTIE.write_text(
        json.dumps(
            {
                "mesure_le": dt.date.today().isoformat(),
                "max_import_rows": MAX_IMPORT_ROWS,
                "mesures": mesures,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
