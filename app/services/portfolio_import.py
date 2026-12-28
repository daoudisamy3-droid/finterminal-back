"""Import des transactions depuis un fichier Excel.

Lit UNIQUEMENT la feuille "Transactions" (positions/clôturées sont recalculées).
Pour les transactions USD, le taux EUR/USD à la date est récupéré automatiquement ;
sans taux, la ligne est comptée illisible (D63) et un `replace` est annulé.
Même sort pour une devise autre que l'euro ou le dollar (D64).
Idempotence via le paramètre `replace`.

**`replace=true` est le seul chemin du dépôt qui peut détruire `transactions`
en entier**, c'est-à-dire la seule table non reconstructible. Deux garde-fous,
tous deux nécessaires, et aucun des deux n'exige de migration :

1. **La purge n'est validée que si l'import a produit quelque chose.** Purge et
   insertions partagent une seule session : tant que `commit` n'a pas eu lieu,
   un `rollback` rend la table intacte. Mesuré dans
   `docs/phase0/phase0_portefeuille.md` §11.1 — 15 lignes purgées, 15 lignes
   retrouvées après rollback, contre 0 avec le `commit` inconditionnel d'avant.
2. **Ce qui est écrasé est RENDU à l'appelant**, dans `replaced`, sous la forme
   exacte que sert `GET /transactions`. Une destruction dont on ne récupère pas
   la matière est irréversible ; celle-ci ne l'est plus.

Le défaut corrigé n'était pas théorique : un classeur dont la feuille s'appelle
bien `Transactions` mais dont les en-têtes ne correspondent pas à
`_COLUMN_MAP` (accents perdus, export d'un autre courtier) faisait sauter
chaque ligne **sans alimenter `errors`**, et le `commit` final rendait
`200 {"imported": 0, "skipped": 0, "errors": []}` sur une table vidée.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Any

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_portfolio import TRANSACTION_CURRENCIES
from app.db.models import Transaction
from app.exceptions import ImportAbortedError
from app.services.fx import FXService

logger = logging.getLogger(__name__)

_SHEET = "Transactions"

# Plafond de lignes d'erreur détaillées. Un classeur de 5 000 lignes aux
# en-têtes cassés produirait 5 000 messages identiques : le rapport deviendrait
# lui-même illisible, et c'est précisément le rapport qu'on lit pour comprendre
# ce qui s'est passé. Au-delà, une ligne de synthèse porte le compte exact —
# le nombre n'est jamais tronqué, seule la liste l'est, et elle le dit.
_MAX_REPORTED_ERRORS = 20

# D253 (F40) : le MÊME plafond que `POST /transactions/bulk`, et c'est la raison
# de sa valeur — les deux routes écrivent dans la même table, et une borne qui ne
# vaudrait que pour l'une des deux ne borne rien. `MAX_BULK_ROWS` n'est pas
# importée depuis `app.routes.portfolio` pour ne pas faire dépendre un service
# d'une route ; un test vérifie que les deux valeurs restent ÉGALES, ce qui est
# la garantie là où un import ne serait qu'un raccourci.
#
# Mesuré le 2026-12-25 : un classeur de 10 000 lignes pèse 345 Ko (xlsx étant du
# XML compressé, ~35 octets par ligne), 50 000 lignes 1,7 Mo. Ce n'est donc PAS
# la taille du fichier que la borne protège, c'est le nombre d'allers-retours
# réseau qu'il déclenche — voir `_resoudre_les_changes`.
MAX_IMPORT_ROWS = 10_000

_SENS_MAP = {
    "achat": "BUY",
    "buy": "BUY",
    "vente": "SELL",
    "sell": "SELL",
    "dividende": "DIVIDEND",
    "dividend": "DIVIDEND",
    # Versement d'espèces. Quatre libellés parce qu'un export de courtier ne
    # choisit pas son vocabulaire pour nous, et qu'un sens non reconnu est
    # désormais compté en ligne illisible — donc bruyant.
    "depot": "DEPOSIT",
    "dépôt": "DEPOSIT",
    "versement": "DEPOSIT",
    "deposit": "DEPOSIT",
    # Sortie d'espèces. Mesuré le 2026-11-22 au MCP : 8 des 46 transactions
    # servies sont des `WITHDRAWAL`, et sans ce libellé un classeur qui
    # réimporte l'historique les rendait « sens inconnu » — avec `replace=true`,
    # purgées et non réécrites. Le montant reste POSITIF, comme sur la route.
    "retrait": "WITHDRAWAL",
    "withdrawal": "WITHDRAWAL",
    # Les deux jambes d'un change (D65-2a). Sans elles, une ligne requalifiée
    # par Daoudi devenait « sens inconnu » au réimport, et `replace=true` la
    # purgeait sans la réécrire — trouvé par la suite complète, pas par la
    # Phase 0. Montant POSITIF, le sens est dans le libellé.
    "change sortie": "FX_CONVERSION_OUT",
    "fx_conversion_out": "FX_CONVERSION_OUT",
    "change entrée": "FX_CONVERSION_IN",
    "change entree": "FX_CONVERSION_IN",
    "fx_conversion_in": "FX_CONVERSION_IN",
}

# En-têtes français -> clé interne. Normalisés (lower, strip).
_COLUMN_MAP = {
    "date": "date",
    "heure": "heure",
    "sens": "sens",
    "ticker": "ticker",
    "entreprise": "company",
    "isin": "isin",
    "quantité": "quantity",
    "quantite": "quantity",
    "prix unitaire": "unit_price",
    "devise": "currency",
    "valeur négociée": "traded_value",
    "valeur negociee": "traded_value",
    "frais": "fees",
    "flux net (cash)": "net_cash_flow",
    "flux net": "net_cash_flow",
    "id trading": "trading_id",
    # Lot 22-3b : facultatives, lues sur le relevé, devise native. Absentes du
    # classeur, la ligne s'importe comme avant (`NULL` = pas encore saisi).
    "dividende brut": "dividend_gross_amount",
    "brut": "dividend_gross_amount",
    "retenue à la source": "dividend_withholding_tax",
    "retenue a la source": "dividend_withholding_tax",
    "retenue": "dividend_withholding_tax",
}


def _norm_header(h: Any) -> str:
    return str(h).strip().lower()


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip().replace(" ", "").replace(" ", "").replace(",", ".")
        if s == "" or s == "-":
            return None
        try:
            return float(s)
        except ValueError:
            return None
    if pd.isna(value):
        return None
    return float(value)


def _to_date(value: Any) -> date | None:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return pd.to_datetime(s, dayfirst=True).date()
    except Exception:
        return None


def _clean_str(value: Any) -> str | None:
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    s = str(value).strip()
    return s or None


async def _resoudre_les_changes(
    df: pd.DataFrame,
    fx: FXService,
    fx_cache: dict[date, tuple[float | None, str]],
) -> None:
    """Remplit `fx_cache` pour toutes les dates non-EUR du classeur.

    Appelée AVANT la purge, et c'est tout l'intérêt : après elle, la boucle
    d'écriture ne touche plus le réseau, donc la transaction ne reste pas
    ouverte pendant des minutes d'allers-retours BCE.

    **Les dates sont dédupliquées, et c'est la seule borne qui compte ici.** Un
    classeur de 10 000 lignes réparties sur 3 000 séances coûte 3 000 appels et
    non 10 000 ; le pire cas reste `MAX_IMPORT_ROWS` dates distinctes, et c'est
    exactement pour cela que le plafond de lignes existe.

    **Rien n'est jugé ici.** Une date illisible ou une devise non gérée est
    refusée par la boucle d'écriture, avec son message et son compteur ; cette
    pré-passe ne fait que DEMANDER les taux. Un taux absent reste absent —
    `fx_cache` porte alors `None`, exactement comme avant, et c'est la boucle
    qui en tire le refus (D63). Dupliquer le jugement ici ferait deux endroits
    où une ligne peut être déclarée illisible, donc deux comptes à tenir.
    """
    dates: list[date] = []
    vues: set[date] = set()
    for _, row in df.iterrows():
        devise = (_clean_str(row.get("currency")) or "EUR").upper()
        if devise == "EUR" or devise not in TRANSACTION_CURRENCIES:
            continue
        jour = _to_date(row.get("date"))
        if jour is None or jour in vues:
            continue
        vues.add(jour)
        dates.append(jour)
    for jour in dates:
        resolved = await fx.get_eurusd_rate_at_date(jour)
        eurusd, source = resolved if resolved else (None, "auto")
        fx_cache[jour] = (FXService.usd_to_eur_rate(eurusd), source)

async def import_from_excel(
    file_bytes: bytes, db: AsyncSession, fx: FXService, replace: bool = False
) -> dict[str, Any]:
    """Importe la feuille Transactions. Retourne un rapport d'import."""
    try:
        df = pd.read_excel(BytesIO(file_bytes), sheet_name=_SHEET)
    except ValueError as e:
        return {"imported": 0, "skipped": 0, "errors": [f"Feuille '{_SHEET}' introuvable : {e}"]}
    except Exception as e:
        return {"imported": 0, "skipped": 0, "errors": [f"Lecture Excel échouée : {e}"]}

    rename = {col: _COLUMN_MAP[_norm_header(col)] for col in df.columns if _norm_header(col) in _COLUMN_MAP}
    df = df.rename(columns=rename)

    if len(df) > MAX_IMPORT_ROWS:
        # Refus AVANT toute lecture de la base, donc avant toute purge : un
        # classeur trop gros ne doit pas même faire ouvrir une transaction.
        raise ImportAbortedError(
            existing=0,
            unreadable_rows=len(df),
            errors=[
                f"{len(df)} lignes dans la feuille '{_SHEET}' : plafond de "
                f"{MAX_IMPORT_ROWS} par import, le même que "
                f"`POST /transactions/bulk`."
            ],
        )

    # D253 (F40) — LE CHANGE EST RÉSOLU AVANT LA PURGE, et cette règle est
    # écrite dans ce dépôt depuis `/transactions/bulk`, où elle est présentée
    # comme « la leçon de `/import`, appliquée avant d'en avoir eu besoin ».
    # Elle n'avait jamais été appliquée À `/import` lui-même : la boucle
    # ci-dessous appelait la BCE ligne par ligne, APRÈS le `delete`, donc avec
    # la transaction ouverte et la table déjà vide pendant tout le temps du
    # réseau. Un classeur de 10 000 lignes datées de 10 000 jours distincts
    # faisait jusqu'à 10 000 allers-retours successifs dans cet état.
    fx_cache: dict[date, tuple[float | None, str]] = {}
    await _resoudre_les_changes(df, fx, fx_cache)

    existing = await db.scalar(select(func.count()).select_from(Transaction))
    if existing and not replace:
        return {
            "imported": 0,
            "skipped": int(existing),
            "errors": [],
            "warning": (
                f"{existing} transactions déjà présentes. "
                "Relancer avec replace=true pour écraser."
            ),
        }

    # Sérialisé AVANT la purge : après, il n'y a plus rien à lire. C'est cette
    # liste qui rend la destruction réversible, et elle porte la forme exacte
    # que `GET /transactions` sert — donc celle qu'une restauration réavale.
    replaced: list[dict[str, Any]] = []
    if replace and existing:
        rows = await db.execute(
            select(Transaction).order_by(Transaction.date, Transaction.id)
        )
        replaced = [tx.to_dict() for tx in rows.scalars().all()]
        await db.execute(delete(Transaction))
        logger.info(
            "Table transactions vidée avant import (replace=true) : "
            "%d lignes retenues pour restitution",
            len(replaced),
        )

    imported = 0
    unreadable_rows = 0
    missing_rates = 0
    unsupported_currencies = 0
    errors: list[str] = []

    def _report(message: str) -> None:
        """Ajoute une erreur au rapport, sous le plafond."""
        if len(errors) < _MAX_REPORTED_ERRORS:
            errors.append(message)

    for idx, row in df.iterrows():
        try:
            sens_raw = _clean_str(row.get("sens"))
            ticker = _clean_str(row.get("ticker"))
            if sens_raw is None or ticker is None:
                # Une ligne entièrement vide est une fin de feuille : Excel en
                # produit sans qu'aucune saisie ne manque, et la compter en
                # erreur ferait du bruit sur des fichiers parfaitement valides.
                # Une ligne qui porte QUELQUE CHOSE mais pas ces deux
                # colonnes-là est en revanche le symptôme exact d'en-têtes non
                # reconnus — c'est le silence sur ce cas qui rendait la purge
                # invisible.
                if not row.isna().all():
                    unreadable_rows += 1
                    _report(f"Ligne {idx}: 'sens' ou 'ticker' illisible")
                continue
            ttype = _SENS_MAP.get(sens_raw.lower())
            if ttype is None:
                unreadable_rows += 1
                _report(f"Ligne {idx}: sens inconnu '{sens_raw}'")
                continue

            tx_date = _to_date(row.get("date"))
            if tx_date is None:
                unreadable_rows += 1
                _report(f"Ligne {idx}: date invalide")
                continue

            currency = (_clean_str(row.get("currency")) or "EUR").upper()
            # D64 : tout ce qui n'était pas EUR recevait le taux du dollar. La
            # saisie manuelle refuse la même devise.
            if currency not in TRANSACTION_CURRENCIES:
                unsupported_currencies += 1
                unreadable_rows += 1
                _report(f"Ligne {idx}: devise non gérée '{currency}' (EUR ou USD)")
                continue
            quantity = _to_float(row.get("quantity"))
            unit_price = _to_float(row.get("unit_price"))
            fees = _to_float(row.get("fees")) or 0.0
            net_cash_flow = _to_float(row.get("net_cash_flow"))

            dividend_amount = None
            if ttype == "DIVIDEND":
                dividend_amount = net_cash_flow

            fx_source = "auto"
            if currency == "EUR":
                fx_rate = 1.0
            else:
                if tx_date not in fx_cache:
                    resolved = await fx.get_eurusd_rate_at_date(tx_date)
                    eurusd, source = resolved if resolved else (None, "auto")
                    fx_cache[tx_date] = (FXService.usd_to_eur_rate(eurusd), source)
                fx_rate, fx_source = fx_cache[tx_date]
                # D63 : écrite sans taux, la ligne sortait des totaux en euros
                # sans rien dire. La saisie manuelle refuse en 503 (N5).
                if fx_rate is None:
                    missing_rates += 1
                    unreadable_rows += 1
                    _report(
                        f"Ligne {idx}: taux EUR/USD indisponible au "
                        f"{tx_date.isoformat()}"
                    )
                    continue

            db.add(
                Transaction(
                    date=tx_date,
                    transaction_type=ttype,
                    ticker=ticker.upper(),
                    company=_clean_str(row.get("company")),
                    isin=_clean_str(row.get("isin")),
                    quantity=quantity,
                    unit_price=unit_price,
                    currency=currency,
                    fees=fees,
                    net_cash_flow=net_cash_flow,
                    fx_rate_to_eur=fx_rate,
                    fx_rate_source=fx_source,
                    dividend_amount=dividend_amount,
                    # Leurs règles sont celles de la base : une ligne fautive
                    # annule l'import entier en 422 nommé (route `/import`).
                    dividend_gross_amount=_to_float(row.get("dividend_gross_amount")),
                    dividend_withholding_tax=_to_float(row.get("dividend_withholding_tax")),
                )
            )
            imported += 1
        except Exception as e:
            unreadable_rows += 1
            _report(f"Ligne {idx}: {e}")

    if unreadable_rows > len(errors):
        errors.append(
            f"… et {unreadable_rows - len(errors)} autres lignes illisibles "
            f"({unreadable_rows} au total)."
        )

    # LE GARDE-FOU. `replace` a purgé, l'import n'a rien produit : la purge
    # n'avait donc rien à remplacer, et rien ne justifie de la valider. Le
    # `rollback` précède la levée — l'exception ne doit jamais sortir d'une
    # session dont la purge est encore en vol.
    #
    # `existing` et non `replaced` dans la condition : ce sont les mêmes lignes,
    # mais `existing` est le comptage fait AVANT toute écriture, donc celui qui
    # ne dépend pas du succès de la sérialisation.
    #
    # Un taux manquant ou une devise non gérée annule aussi la purge, même si
    # d'autres lignes passent : la source reviendra ou le classeur se corrige,
    # les lignes effacées non.
    if replace and existing and (
        imported == 0 or missing_rates or unsupported_currencies
    ):
        await db.rollback()
        logger.error(
            "Import annulé : %d transactions présentes, %d lues, "
            "%d lignes illisibles dont %d sans taux et %d en devise non gérée "
            "— purge annulée, table intacte",
            existing,
            imported,
            unreadable_rows,
            missing_rates,
            unsupported_currencies,
        )
        raise ImportAbortedError(
            existing=int(existing),
            unreadable_rows=unreadable_rows,
            errors=errors,
            missing_rates=missing_rates,
            unsupported_currencies=unsupported_currencies,
        )

    await db.commit()
    logger.info(
        "Import terminé : %d transactions importées, %d lignes illisibles, "
        "%d lignes écrasées et restituées",
        imported,
        unreadable_rows,
        len(replaced),
    )
    return {
        "imported": imported,
        "skipped": 0,
        "errors": errors,
        "unreadable_rows": unreadable_rows,
        # Rendu même vide, et c'est délibéré : un champ présent-et-vide dit
        # « rien n'a été écrasé », un champ absent laisse deviner. Même
        # doctrine que le reste du dépôt sur les blocs vides.
        "replaced": replaced,
        "replaced_count": len(replaced),
    }
