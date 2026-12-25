"""Lot 15-1 — la porte de limites avant chaque proposition du portefeuille fictif.

Logique pure : ni base, ni réseau, ni prix lu ici. Le script de saisie
(`scripts/record_proposal.py`) lit les trois tables du livre, la carte des
secteurs et le frais observé, puis demande à `check_proposal` un verdict :

- **PASS** — la proposition s'inscrit ;
- **REVIEW** — elle s'inscrit, et le script dit pourquoi elle mérite un regard ;
- **BLOCK** — elle ne s'inscrit pas.

## La décision qui fixe tout (Daoudi, `#714`, 2026-11-29)

« Les limites se calculent sur la valeur du fonds fictif, c'est-à-dire
positions au prix du marché plus liquidités, avec un capital de départ fictif
fixé à 10 000 €. Le contrôle se fait après l'achat, frais de 1 % compris. »
Rejouée sur dix propositions (`docs/phase0/porte-limites.md` §7) : 9 admises,
chaque ligne à 10,0-10,1 %, la 10ᵉ bloquée faute de liquidités. L'assiette
« valeur du livre » seule fermait le livre (0 sur 10, §3).

Une ligne qui a monté au-delà de sa limite n'est **jamais vendue** par la
porte : plus aucun achat sur elle, c'est tout (état REDUCING). Le −15 % est un
**stop par ligne** depuis le prix d'entrée ; il est servi et fait passer un
achat sur cette ligne en REVIEW, il ne vend rien non plus. L'état HALTED du
résumé du lot n'a plus de déclencheur — son seul candidat était le −15 % du
livre — donc il n'existe pas ici plutôt que d'exister sans jamais être rendu.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping, Sequence

from app.services.fund_journal import (
    ACTION_EXIT,
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_PENDING_ENTRY,
    position_status,
)

__all__ = [
    "BLOCK",
    "LIMITS",
    "PASS",
    "REVIEW",
    "STATE_ALLOWED",
    "STATE_REDUCING",
    "check_proposal",
    "fund_snapshot",
]

#: Le fichier de limites, UNIQUE et en lecture seule. Le changer est un commit,
#: jamais un argument du script : une limite qu'on desserre à la saisie n'en
#: est pas une.
LIMITS: Mapping[str, float] = MappingProxyType(
    {
        # #714 : capital de départ fictif.
        "starting_capital_eur": 10_000.0,
        "max_line_weight": 0.20,
        "max_sector_weight": 0.40,
        # #714 : « frais de 1 % compris » — une HYPOTHÈSE prudente retirée des
        # liquidités à chaque achat, et à chaque vente depuis `#1317`, chaque
        # fois sur le montant de l'ordre. Le frais observé (0,0997 % d'une
        # ligne de 1 000 €, Phase 0 §4) est une mesure, et il a son propre seuil.
        "assumed_fee_rate": 0.01,
        # #714 : stop par ligne, depuis le prix d'entrée.
        "stop_loss": -0.15,
        # Résumé du lot : frais 1 % = REVIEW, jamais BLOCK. Égal à
        # `order_ticket.FEE_LIMIT_RATIO`, épinglé par un test.
        "fee_review_ratio": 0.01,
    }
)

PASS = "PASS"
REVIEW = "REVIEW"
BLOCK = "BLOCK"

STATE_ALLOWED = "ALLOWED"
STATE_REDUCING = "REDUCING"


def _latest_marks(valuations: Sequence[Mapping[str, Any]]) -> dict[Any, Mapping[str, Any]]:
    latest: dict[Any, Mapping[str, Any]] = {}
    for row in sorted(valuations, key=lambda r: str(r.get("session_date") or "")):
        latest[row.get("position_id")] = row
    return latest


def fund_snapshot(
    proposals: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    limits: Mapping[str, float] = LIMITS,
) -> dict[str, Any]:
    """Liquidités, exposition par symbole et valeur du fonds fictif.

    - un achat inscrit retire `montant × (1 + frais)` des liquidités ;
    - une ligne en attente d'entrée vaut son montant : à l'entrée, quantité ×
      prix × change = montant, par construction de `quantity_for` ;
    - une ligne ouverte vaut sa dernière valorisation du soir ;
    - une ligne soldée rend sa **valorisation de la séance de sortie**, moins
      le frais de vente qui porte sur le montant vendu (`#1317`). Lue et non
      recalculée (D275) : `quantité × prix de sortie × change` croiserait une
      quantité gelée à l'entrée avec un prix lu dans une série rétro-ajustée
      des divisions — 250 € pour 1 000 € sur un 4:1, mesuré.

    Une ligne ouverte sans valorisation, ou soldée sans produit calculable,
    rend la valeur **inconnue** (`None`) et se nomme dans `unvalued` : une
    valeur partielle se lirait comme un fonds plus petit, donc des poids plus
    gros qu'ils ne sont.
    """
    fee = limits["assumed_fee_rate"]
    by_proposal = {p.get("id"): p for p in proposals}
    marks = _latest_marks(valuations)

    cash = limits["starting_capital_eur"]
    # S1 exige un `cash_impact_eur` SIGNÉ par opération. Il est bâti ici et la
    # trésorerie en découle (`cash` reste la somme courante), plutôt que d'être
    # recalculé ailleurs : deux calculs de trésorerie divergeraient sur le cas
    # limite — une sortie dont le produit est inconnu — sans qu'aucun test ne
    # casse. C'est la règle appliquée à `total_return.py` et au parseur de
    # TwelveData, sur un troisième chemin.
    flows: list[dict[str, Any]] = []
    exposure: dict[str, float] = {}
    unvalued: list[dict[str, Any]] = []
    stops: list[dict[str, Any]] = []

    for position in positions:
        symbol = position.get("symbol")
        notional = (by_proposal.get(position.get("proposal_id")) or {}).get("notional_eur")
        if notional is None:
            unvalued.append({"symbol": symbol, "reason": "notional_missing"})
            continue
        cash -= float(notional) * (1 + fee)
        flows.append(
            {
                "position_id": position.get("id"),
                "symbol": symbol,
                "kind": "entry",
                # Signé : un achat SORT de la trésorerie. Le signe est la moitié
                # de l'information, et un signe faux referme la somme tout aussi
                # bien (leçon de R115).
                "cash_impact_eur": -float(notional) * (1 + fee),
                "notional_eur": float(notional),
                "fee_eur": float(notional) * fee,
            }
        )

        status = position_status(position)
        if status == STATUS_PENDING_ENTRY:
            exposure[symbol] = exposure.get(symbol, 0.0) + float(notional)
        elif status == STATUS_OPEN:
            mark = marks.get(position.get("id"))
            value = mark.get("value_eur") if mark else None
            if value is None:
                unvalued.append({"symbol": symbol, "reason": "no_valuation"})
                continue
            exposure[symbol] = exposure.get(symbol, 0.0) + float(value)
            entry = position.get("entry_price")
            close = mark.get("close_native")
            if entry and close is not None:
                change = float(close) / float(entry) - 1
                if change <= limits["stop_loss"] + 1e-12:
                    stops.append(
                        {
                            "symbol": symbol,
                            "position_id": position.get("id"),
                            "entry_price": entry,
                            "last_close": close,
                            "last_session": mark.get("session_date"),
                            "return_since_entry": change,
                        }
                    )
        elif status == STATUS_CLOSED:
            # D275 : le produit se LIT dans la valorisation de la séance de
            # SORTIE, il ne se recalcule pas. `quantity × exit_price × fx`
            # croisait une quantité gelée à l'entrée avec un prix de sortie
            # lu dans une série déjà rétro-ajustée des divisions : mesuré,
            # **250 € servis pour 1 000 €** sur un 4:1 à cours inchangé, et
            # une trésorerie de 9 237,50 € au lieu de 9 980,00 € — 742,50 €
            # de moins, soit les 750 € de produit brut diminués du frais.
            #
            # La marque est JUSTE depuis D239 (quantité remise à l'échelle),
            # `exposed_on` inclut la séance de sortie des deux côtés, et son
            # `close_native` est `exit_price` au bit près — même passage du
            # job, même lecture de la série. Vérifié par mesure, pas déduit.
            #
            # Et c'est la règle que la docstring de `cash_impact_eur` invoque
            # trois paragraphes plus haut, appliquée à la ligne d'à côté :
            # deux calculs de la valeur d'une ligne divergeraient sur le cas
            # limite — une division entre entrée et sortie — sans qu'aucun
            # test ne casse.
            mark = marks.get(position.get("id"))
            proceeds = mark.get("value_eur") if mark else None
            if proceeds is None:
                unvalued.append({"symbol": symbol, "reason": "exit_proceeds_unknown"})
                continue
            proceeds = float(proceeds)
            # `#1317` (Daoudi, 2026-12-22) : 1 % à la vente aussi, sur le
            # montant de l'ordre de vente, déduit du cash récupéré. R114 avait
            # mesuré qu'un aller-retour à prix inchangé ne coûtait qu'UN frais
            # (`docs/phase0/tresorerie-livre.md`) : 0,05 % à 0,2 % du fonds
            # non prélevés par aller-retour, selon la taille de la ligne.
            cash += proceeds * (1 - fee)
            flows.append(
                {
                    "position_id": position.get("id"),
                    "symbol": symbol,
                    "kind": "exit",
                    "cash_impact_eur": proceeds * (1 - fee),
                    "notional_eur": proceeds,
                    "fee_eur": proceeds * fee,
                }
            )

    known = not unvalued
    flows_total = sum(f["cash_impact_eur"] for f in flows)
    return {
        "capital_eur": limits["starting_capital_eur"],
        "cash_eur": cash if known else None,
        # Les TROIS termes, comme les trois composantes de la liquidité nette :
        # la somme se vérifie sans refaire le parcours. S2 demande « solde
        # stocké contre capital plus somme des flux » ; aucun solde n'est
        # stocké, donc l'identité est vraie PAR CONSTRUCTION et c'est elle
        # qu'on sert, pas un rapprochement qui n'aurait rien à rapprocher.
        "cash_flows": flows,
        "cash_flows_total_eur": flows_total if known else None,
        "cash_reconciles": (
            abs(cash - (limits["starting_capital_eur"] + flows_total)) <= 1e-9
            if known
            else None
        ),
        # La convention des frais, SERVIE : personne ne peut la deviner du
        # chiffre seul. Les deux compteurs restent pour qu'un écart futur
        # entre ce qui est prélevé et ce qu'un courtier prend se lise ici.
        "fee_convention": {
            "assumed_fee_rate": fee,
            "charged_on": "buy_and_sell",
            "fee_basis": "order_amount",
            "round_trip_fees_charged": 2,
            "round_trip_fees_real": 2,
            # `#1317` : le −15 % se lit sur le prix, frais exclus.
            "stop_loss_basis": "price_excluding_fees",
            # D275 : et il se lit en DEVISE NATIVE, ce que `price_excluding_fees`
            # ne disait pas. Les frais étaient nommés, la devise non — l'autre
            # moitié de la même phrase. `realized_return` (`fund_scorecard.py`)
            # est en EUROS, change compris : les deux « rendements » du livre
            # n'ont donc pas la même base, et il faut le lire avant de les
            # comparer.
            #
            # Mesuré sur la bande de change RÉELLE du portefeuille (17 taux,
            # 3,37 % d'amplitude) : une ligne américaine qui touche le stop à
            # −15,00 % en natif rend entre −12,14 % et −17,77 % en euros, soit
            # jusqu'à **2,86 points** d'écart. Donc une ligne peut toucher le
            # stop sans avoir perdu 15 % en euros, et l'inverse.
            #
            # Le stop N'EST PAS converti : le poste a été pris sur un prix, le
            # stop se lit sur ce prix, et un stop en euros se déclencherait sur
            # un mouvement de change qui ne dit rien de l'entreprise. On nomme
            # la base, on ne change pas la règle.
            "stop_loss_currency_basis": "native_quote_currency",
            "stop_loss_comparable_to_realized_return": False,
            "decision": "#1317",
        },
        "exposure_eur": exposure,
        "value_eur": cash + sum(exposure.values()) if known else None,
        "unvalued": unvalued,
        "stops_hit": stops,
    }


def _sector_exposure(
    exposure: Mapping[str, float], sectors: Mapping[str, str | None]
) -> dict[str, float]:
    by_sector: dict[str, float] = {}
    for symbol, value in exposure.items():
        sector = sectors.get(symbol)
        if sector is not None:
            by_sector[sector] = by_sector.get(sector, 0.0) + value
    return by_sector


def _state(
    snapshot: Mapping[str, Any],
    sectors: Mapping[str, str | None],
    limits: Mapping[str, float],
) -> str | None:
    value = snapshot["value_eur"]
    if value is None:
        return None
    lines_over = any(v / value > limits["max_line_weight"] for v in snapshot["exposure_eur"].values())
    sectors_over = any(
        v / value > limits["max_sector_weight"]
        for v in _sector_exposure(snapshot["exposure_eur"], sectors).values()
    )
    return STATE_REDUCING if lines_over or sectors_over else STATE_ALLOWED


def check_proposal(
    fields: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    sectors: Mapping[str, str | None],
    observed_fee_eur: float | None,
    limits: Mapping[str, float] = LIMITS,
) -> dict[str, Any]:
    """Le verdict de la porte sur une proposition déjà validée.

    `sectors` : `{symbole portefeuille: secteur ou None}`, la forme de
    `load_sector_map`, pour le symbole proposé ET chaque symbole exposé.
    `observed_fee_eur` : `order_fee.observed_fee_eur` de la fiche d'ordre
    (`None` quand le compte n'a aucun ordre payé — inconnu, pas nul).

    Chaque raison porte son propre verdict ; celui de la proposition est le
    plus sévère. Un `EXIT` réduit l'exposition : il passe toujours.
    """
    state = _state(snapshot, sectors, limits)
    # S1 : la trésorerie SERVIE à côté du verdict, et pas seulement calculée.
    # `insufficient_cash` se décide ici ; servir les trois termes à côté du
    # refus est ce qui permet de vérifier la soustraction sans refaire les
    # appels — même règle que les trois composantes de la liquidité nette.
    cash = {
        "capital_eur": snapshot["capital_eur"],
        "cash_flows_total_eur": snapshot["cash_flows_total_eur"],
        "cash_eur": snapshot["cash_eur"],
        "reconciles": snapshot["cash_reconciles"],
        "flows": snapshot["cash_flows"],
        "fee_convention": snapshot["fee_convention"],
    }
    if fields.get("action") == ACTION_EXIT:
        return {
            "verdict": PASS,
            "reasons": [],
            "state": state,
            "weights": None,
            "cash": cash,
        }

    symbol = fields["symbol"]
    amount = float(fields["notional_eur"])
    reasons: list[dict[str, Any]] = []

    def flag(code: str, verdict: str, detail: str) -> None:
        reasons.append({"code": code, "verdict": verdict, "detail": detail})

    weights: dict[str, Any] | None = None
    value = snapshot["value_eur"]
    if value is None:
        names = ", ".join(f"{u['symbol']} ({u['reason']})" for u in snapshot["unvalued"])
        flag("fund_value_unknown", REVIEW, f"valeur du fonds inconnue : {names}")
    else:
        exposure = snapshot["exposure_eur"]
        cash_after = snapshot["cash_eur"] - amount * (1 + limits["assumed_fee_rate"])
        value_after = value - amount * limits["assumed_fee_rate"]
        line_before = exposure.get(symbol, 0.0) / value
        line_after = (exposure.get(symbol, 0.0) + amount) / value_after
        weights = {
            "value_before_eur": value,
            "value_after_eur": value_after,
            "cash_after_eur": cash_after,
            "line_before": line_before,
            "line_after": line_after,
            "sector": sectors.get(symbol),
            "sector_before": None,
            "sector_after": None,
        }
        if cash_after < 0:
            flag(
                "insufficient_cash",
                BLOCK,
                f"liquidités {snapshot['cash_eur']:.2f} € pour un achat de "
                f"{amount * (1 + limits['assumed_fee_rate']):.2f} € frais compris",
            )
        max_line = limits["max_line_weight"]
        if line_after > max_line:
            drift = line_before > max_line
            flag(
                "line_over_limit_by_drift" if drift else "line_limit",
                BLOCK,
                f"ligne {symbol} à {line_after:.2%} après l'achat (limite {max_line:.0%})"
                + (f", déjà à {line_before:.2%} par la hausse des cours" if drift else ""),
            )

        missing = sorted(s for s in {symbol, *exposure} if sectors.get(s) is None)
        if missing:
            flag(
                "sector_unknown",
                REVIEW,
                f"secteur absent de l'univers pour {', '.join(missing)} : "
                "la limite de secteur n'est pas évaluée",
            )
        else:
            sector = sectors[symbol]
            held = _sector_exposure(exposure, sectors).get(sector, 0.0)
            weights["sector_before"] = held / value
            weights["sector_after"] = (held + amount) / value_after
            max_sector = limits["max_sector_weight"]
            if weights["sector_after"] > max_sector:
                drift = weights["sector_before"] > max_sector
                flag(
                    "sector_over_limit_by_drift" if drift else "sector_limit",
                    BLOCK,
                    f"secteur {sector} à {weights['sector_after']:.2%} après l'achat "
                    f"(limite {max_sector:.0%})",
                )

    for stop in snapshot["stops_hit"]:
        if stop["symbol"] == symbol:
            flag(
                "stop_loss_hit",
                REVIEW,
                f"{symbol} à {stop['return_since_entry']:.2%} depuis son entrée "
                f"(stop {limits['stop_loss']:.0%})",
            )
            break

    if observed_fee_eur is None:
        flag("fee_unknown", REVIEW, "aucun frais observé sur le compte : inconnu, pas nul")
    elif observed_fee_eur > limits["fee_review_ratio"] * amount:
        flag(
            "fee_over_limit",
            REVIEW,
            f"frais observé {observed_fee_eur:.2f} € = "
            f"{observed_fee_eur / amount:.2%} du montant (seuil "
            f"{limits['fee_review_ratio']:.0%})",
        )

    verdicts = {r["verdict"] for r in reasons}
    verdict = BLOCK if BLOCK in verdicts else REVIEW if REVIEW in verdicts else PASS
    return {
        "verdict": verdict,
        "reasons": reasons,
        "state": state,
        "weights": weights,
        "cash": cash,
    }
