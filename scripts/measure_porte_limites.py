"""Lot 15-0 : ce que la porte de limites dirait au livre fictif, selon l'assiette.

Relit `docs/phase0/porte-limites.json` (livre et fiche d'ordre figés par le
MCP) et rejoue dix propositions BUY au montant par défaut du livre, chacune
sur un titre neuf, deux par secteur. Une proposition bloquée n'est pas
inscrite : c'est ce que fera `record_proposal`, donc le livre ne grossit que
des propositions admises.

Trois assiettes pour « 20 % par ligne, 40 % par secteur » :
- A : la valeur du livre APRÈS la proposition (ce que le résumé suggère) ;
- B : un capital déclaré dans le fichier de limites, au plus petit montant qui
  laisse passer une ligne au montant par défaut (5 fois ce montant) ;
- C : le plus grand des deux, le capital servant de plancher.

Aucun réseau, aucune base. Sortie standard en ASCII (console cp1252).
"""

import json
import sys
from pathlib import Path

from app.services.fund_journal import DEFAULT_NOTIONAL_EUR

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "porte-limites.json"

LINE_LIMIT = 0.20
SECTOR_LIMIT = 0.40
FEE_LIMIT = 0.01
ATTEMPTS = 10
FUND_CAPITAL_EUR = 10_000.0  # décidé par Daoudi sur #714, le 2026-11-29


def replay(capital: float | None, floor: bool = False) -> list[str]:
    """Verdict de chaque tentative ; `capital=None` = assiette A, `floor` = C."""
    book: list[tuple[str, float]] = []  # (secteur, montant) des lignes admises
    verdicts = []
    for i in range(ATTEMPTS):
        sector = f"S{i // 2}"
        amount = DEFAULT_NOTIONAL_EUR
        after = sum(a for _, a in book) + amount
        if capital is None:
            base = after
        else:
            base = max(capital, after) if floor else capital
        line_w = amount / base
        sector_w = (sum(a for s, a in book if s == sector) + amount) / base
        if line_w > LINE_LIMIT or sector_w > SECTOR_LIMIT:
            verdicts.append(f"BLOCK(ligne {line_w:.0%}, secteur {sector_w:.0%})")
            continue
        book.append((sector, amount))
        verdicts.append(f"PASS(ligne {line_w:.0%}, secteur {sector_w:.0%})")
    return verdicts


def replay_fund(capital: float) -> list[str]:
    """Assiette D, tranchée par Daoudi sur `#714` : la valeur du FONDS fictif.

    Positions (au coût : aucun cours ne bouge dans ce rejeu) plus liquidités,
    capital de départ `capital`, contrôle APRÈS l'achat avec 1 % de frais
    retirés des liquidités. Un achat que les liquidités ne couvrent pas est
    bloqué : le fonds n'emprunte pas.
    """
    book: list[tuple[str, float]] = []
    cash = capital
    verdicts = []
    for i in range(ATTEMPTS):
        sector = f"S{i // 2}"
        amount = DEFAULT_NOTIONAL_EUR
        cash_after = cash - amount * (1 + FEE_LIMIT)
        value = sum(a for _, a in book) + amount + cash_after
        line_w = amount / value
        sector_w = (sum(a for s, a in book if s == sector) + amount) / value
        if cash_after < 0:
            verdicts.append(f"BLOCK(liquidites {cash:.0f} EUR < {amount * (1 + FEE_LIMIT):.0f})")
            continue
        if line_w > LINE_LIMIT or sector_w > SECTOR_LIMIT:
            verdicts.append(f"BLOCK(ligne {line_w:.1%}, secteur {sector_w:.1%})")
            continue
        book.append((sector, amount))
        cash = cash_after
        verdicts.append(f"PASS(ligne {line_w:.1%}, secteur {sector_w:.1%})")
    return verdicts


def main() -> int:
    data = json.loads(FROZEN.read_text(encoding="utf-8"))
    lines = data["fund_book"]["lines"]
    fee = data["portfolio_order_ticket(amount_eur=1000)"]["order_fee"]
    sys.stdout.write(f"livre fige : {len(lines)} ligne(s)\n")
    sys.stdout.write(f"montant par defaut d'une ligne : {DEFAULT_NOTIONAL_EUR:.2f} EUR\n")

    capital = DEFAULT_NOTIONAL_EUR / LINE_LIMIT
    for name, capital, floor in (
        ("A (valeur du livre apres)", None, False),
        ("B (capital declare)", capital, False),
        ("C (le plus grand des deux)", capital, True),
    ):
        verdicts = replay(capital, floor)
        admitted = sum(v.startswith("PASS") for v in verdicts)
        label = "" if capital is None else f" = {capital:.0f} EUR"
        sys.stdout.write(f"\nassiette {name}{label} : {admitted}/{ATTEMPTS} admises\n")
        for i, v in enumerate(verdicts, 1):
            sys.stdout.write(f"  {i:>2} {v}\n")

    verdicts = replay_fund(FUND_CAPITAL_EUR)
    admitted = sum(v.startswith("PASS") for v in verdicts)
    sys.stdout.write(
        f"\nassiette D (valeur du fonds, capital {FUND_CAPITAL_EUR:.0f} EUR, "
        f"frais 1 %, #714) : {admitted}/{ATTEMPTS} admises\n"
    )
    for i, v in enumerate(verdicts, 1):
        sys.stdout.write(f"  {i:>2} {v}\n")

    observed = fee["observed_fee_eur"]
    sys.stdout.write("\nfrais observe par ordre : %.4f EUR\n" % observed)
    sys.stdout.write(
        "ratio au montant par defaut : %.4f %%\n" % (observed / DEFAULT_NOTIONAL_EUR * 100)
    )
    sys.stdout.write("REVIEW sous : %.2f EUR (sans conversion)\n" % (observed / FEE_LIMIT))
    sys.stdout.write(
        "REVIEW sous : %.2f EUR (avec conversion, servi par la fiche)\n"
        % fee["break_even_amount_eur_with_conversion"]
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
