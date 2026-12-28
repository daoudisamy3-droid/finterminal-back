"""Fiche synthèse d'une page : 26 chiffres déjà servis, choisis, jamais recalculés.

Décision : `docs/phase0/fiche-synthese.md` §6 (R31-0, décision A). Ce module est
PUR : il reçoit les huit réponses telles que `relay_get` les rend
(`{"http_status": 200, "body": …}` ou l'erreur relayée) et en extrait les
concepts du protocole §2. Aucun calcul, aucune conversion, aucune unité
réécrite : la valeur servie est celle de l'outil, avec l'outil, la source et le
chemin qui la portent — un lecteur la retrouve en rappelant l'outil.

Pourquoi relire les ROUTES et non leurs fonctions de service : chaque route
porte sa chaîne de sources, ses normaliseurs, sa garde de devise et son cache.
Les recopier ici referait l'écart que l'ancienne `/all` portait sur la quote (« une
COPIE de la logique de `/quote` […] sert une forme différente »).

Les trois règles du §5.4, mesurées le 2026-11-17 :

- cours et capitalisation sur `ticker_quote` seul (le profil FMP sert une
  autre séance : EOG +1,83 %, TTAN +3,36 %) ;
- bêta de `ticker_risk_metrics` seul, avec son indice et sa fréquence — la
  fréquence hebdomadaire quand titre et indice ne clôturent pas dans le même
  fuseau, règle de l'outil (écarts de 30 à 97 % avec les bêtas Yahoo/FMP) ;
- la volatilité servie est un GARCH(1,1) à un jour annualisé, jamais une
  volatilité réalisée sur un an, et elle le dit (`nature`).

Aucune note globale, aucune couleur, aucun avis : la fiche choisit et cite.
"""

from __future__ import annotations

from typing import Any, Callable

# 6 : `high_low_52w_basis` sur `high_52w` et `low_52w` (D133).
# 5 : `insiders_pct` lu dans `ticker_holders`, en pourcentage (D97).
TEAR_SHEET_SHAPE_VERSION = 6

#: Les huit outils lus, dans l'ordre du §5.5, avec la route qu'ils relaient.
#: `ticker_quality` borné à UN exercice : la fiche n'en lit qu'un.
TOOLS: dict[str, tuple[str, dict[str, Any] | None]] = {
    "ticker_profile": ("profile", None),
    "ticker_quote": ("quote", None),
    "ticker_ratios": ("ratios", None),
    "ticker_quality": ("quality", {"years": 1}),
    "ticker_volatility": ("volatility", None),
    "ticker_risk_metrics": ("risk-metrics", None),
    "ticker_price_target": ("price-target", None),
    "ticker_holders": ("holders", None),
}

#: Protocole §2 — six rubriques, 26 concepts, ordre de la page.
RUBRICS: dict[str, tuple[str, ...]] = {
    "identity": ("name", "sector", "country", "currency", "exchange"),
    "price": ("price", "market_cap", "high_52w", "low_52w"),
    "valuation": ("pe_trailing", "pe_forward", "pb", "ev_ebitda", "dividend_yield"),
    "quality": ("roic", "interest_coverage", "net_debt_to_ebitda", "piotroski", "altman_z"),
    "risk": ("volatility", "beta", "max_drawdown"),
    "consensus_ownership": (
        "target_mean", "analyst_count", "institutions_pct", "insiders_pct",
    ),
}

# Raisons propres à la fiche. Toute autre raison servie est celle de l'outil,
# relayée telle quelle.
REASON_TOOL_UNAVAILABLE = "tool_unavailable"
REASON_NO_SOURCE_ANSWERED = "no_source_answered"
REASON_NOT_SERVED_BY_SOURCE = "not_served_by_source"
REASON_SHAPE_NOT_MAPPED = "source_shape_not_mapped"
REASON_NO_FISCAL_YEAR = "no_fiscal_year_served"
REASON_NON_POSITIVE_EBITDA = "non_positive_ebitda"
REASON_NON_POSITIVE_EARNINGS = "non_positive_earnings"

#: Ce que `insiders_pct` compte : dirigeants, administrateurs ET gros
#: actionnaires, au sens de Yahoo — pas les seuls dirigeants (contre-témoin OXY).
INSIDERS_NATURE = "insiders_incl_large_holders"

NOTICE = (
    "Sélection de chiffres déjà servis par huit outils, sans aucun recalcul : "
    "chaque valeur porte l'outil, la source et le chemin qui la servent. "
    "Aucune note globale, aucun jugement, aucun avis d'achat."
)
RULES = {
    "price_and_market_cap": "ticker_quote seul (le profil FMP peut servir une autre séance)",
    "beta": (
        "ticker_risk_metrics seul, avec son indice ; hebdomadaire quand titre "
        "et indice ne clôturent pas dans le même fuseau"
    ),
    "volatility": "GARCH(1,1) à un jour, annualisé — pas une volatilité réalisée sur un an",
    "measured_in": "docs/phase0/fiche-synthese.md",
}


def _concept(
    tool: str,
    source: str | None,
    path: str | None,
    value: Any,
    reason: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Un concept, toujours sous la même forme : `0` est une valeur, `null` a sa raison."""
    empty = value is None or value == ""
    return {
        "value": None if empty else value,
        "tool": tool,
        "source": source,
        "path": path,
        "unavailable_reason": (reason or REASON_NOT_SERVED_BY_SOURCE) if empty else None,
        **extra,
    }


def _first_row(data: Any) -> tuple[dict[str, Any] | None, str]:
    """Forme FMP (liste) ou dict : la ligne lue et le préfixe de son chemin."""
    if isinstance(data, list):
        row = data[0] if data and isinstance(data[0], dict) else None
        return row, "data[0]"
    if isinstance(data, dict):
        return data, "data"
    return None, "data"


def _dig(obj: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(key)
    return obj


# --- Une fonction par outil : (réponse relayée) -> {concept: entrée} ---------


def _profile(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_profile"
    row, prefix = _first_row(body.get("data"))
    if src == "fmp":
        keys = {"name": "companyName", "sector": "sector", "country": "country",
                "currency": "currency", "exchange": "exchange"}
    elif src == "yfinance":
        keys = {"name": "longName", "sector": "sector", "country": "country",
                "currency": "currency", "exchange": "fullExchangeName"}
    else:
        return {c: _concept(tool, src, None, None, REASON_SHAPE_NOT_MAPPED)
                for c in ("name", "sector", "country", "currency", "exchange")}
    return {concept: _concept(tool, src, f"{prefix}.{key}", row.get(key) if row else None)
            for concept, key in keys.items()}


def _quote(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_quote"
    row, prefix = _first_row(body.get("data"))
    keys = {"price": "price", "market_cap": "marketCap",
            "high_52w": "yearHigh", "low_52w": "yearLow"}
    out = {}
    for concept, key in keys.items():
        value = row.get(key) if row else None
        extra = {}
        if concept == "price":
            # Un prix sans son heure n'est comparable à aucun autre.
            extra = {"priced_at": row.get("priced_at") if row else None,
                     "market_state": row.get("market_state") if row else None}
        elif concept in ("high_52w", "low_52w"):
            # D133 : la liste suivie sert sous le même nom l'extrême des clôtures.
            extra = {k: row.get(k) if row else None for k in (
                "high_low_52w_basis", "high_low_52w_basis_unavailable_reason")}
        out[concept] = _concept(tool, src, f"{prefix}.{key}", value, **extra)
    return out


def _ratios(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_ratios"
    keys = {"pe_trailing": "trailingPE", "pe_forward": "forwardPE",
            "pb": "priceToBook", "ev_ebitda": "enterpriseToEbitda",
            "dividend_yield": "dividendYield"}
    if src != "yfinance":
        # Le chemin FMP sert `/stable/ratios` ANNUEL, aux noms FMP : un P/E
        # d'exercice, pas le P/E courant de la Phase 0. Le ranger sous le même
        # nom serait mélanger deux concepts.
        return {c: _concept(tool, src, None, None, REASON_SHAPE_NOT_MAPPED) for c in keys}
    data = body.get("data") or {}
    check = data.get("currency_check") or {}
    withheld = set(check.get("withheld") or ())
    # D93 : Yahoo sert le multiple même sur une base négative (3 titres sur 12
    # au 05/12, TTAN -121,06) ; un EBITDA non servi ne retient rien.
    ebitda = _dig(data, "amounts", "ebitda")
    loss = ebitda is not None and ebitda <= 0
    # D95 : sans bénéfice Yahoo n'envoie pas `trailingPE`. Au 05/12, 6 P/E
    # absents sur 22 titres, les 6 à marge nette <= 0, aucun P/E servi avec.
    margin = data.get("profitMargins")
    unprofitable = margin is not None and margin <= 0
    out = {}
    for concept, key in keys.items():
        # D13 : cotation et comptes en deux devises -> la raison de la garde.
        reason = check.get("reason") if key in withheld else None
        extra = {"unit": "percent"} if concept == "dividend_yield" else {}
        value = data.get(key)
        if concept == "ev_ebitda" and loss and reason is None:
            value, reason = None, REASON_NON_POSITIVE_EBITDA
        if concept == "pe_trailing" and value is None and reason is None and unprofitable:
            reason = REASON_NON_POSITIVE_EARNINGS
        out[concept] = _concept(tool, src, f"data.{key}", value, reason, **extra)
    return out


def _scored(block: Any) -> tuple[Any, str | None, list[Any]]:
    """Un score de `/quality` : valeur, raison (sinon le statut), postes manquants."""
    if not isinstance(block, dict):
        return None, None, []
    reason = block.get("reason") or (
        block.get("status") if block.get("value") is None else None
    )
    return block.get("value"), reason, list(block.get("missing_inputs") or [])


def _quality(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_quality"
    data = body.get("data") or {}
    years = data.get("years") or []
    concepts = ("roic", "interest_coverage", "net_debt_to_ebitda", "piotroski", "altman_z")
    if not years:
        return {c: _concept(tool, src, None, None, REASON_NO_FISCAL_YEAR) for c in concepts}
    year = years[0]
    common = {"fiscal_year": year.get("fiscal_year"), "currency": data.get("currency")}
    paths = {
        "roic": ("roic",),
        "interest_coverage": ("solvency", "interest_coverage"),
        "net_debt_to_ebitda": ("solvency", "net_debt_to_ebitda"),
        "piotroski": ("piotroski",),
        # Le Z d'ORIGINE n'est servi sur aucun des six titres de la Phase 0
        # (§5.1) : seul le Z'' (1995), qui ne lit aucun prix, entre ici.
        "altman_z": ("altman", "z_double_prime"),
    }
    out = {}
    for concept, keys in paths.items():
        value, reason, missing = _scored(_dig(year, *keys))
        extra: dict[str, Any] = {**common, "missing_inputs": missing}
        if concept == "piotroski":
            block = _dig(year, *keys) or {}
            # 6 sur 7 évalués n'est pas 6 sur 9 : le compte suit le score.
            extra["criteria_evaluated"] = block.get("criteria_evaluated")
            extra["criteria_total"] = block.get("criteria_total")
        if concept == "altman_z":
            extra["variant"] = "z_double_prime"
            # D33 : un passif total reconstruit, et non publié, se dit.
            extra["reconstructed_inputs"] = list(
                (_dig(year, *keys) or {}).get("reconstructed_inputs") or [])
        if concept == "roic":
            extra["unit"] = "fraction"
        leaf = "value"
        if concept == "piotroski":
            # `score` est le chemin que la Phase 0 a lu ; `value` le double.
            leaf, value = "score", (_dig(year, *keys) or {}).get("score", value)
        path = "data.years[0]." + ".".join(keys) + "." + leaf
        out[concept] = _concept(tool, src, path, value, reason, **extra)
    return out


def _volatility(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    garch = _dig(body, "data", "garch") or {}
    return {"volatility": _concept(
        "ticker_volatility", src, "data.garch.volatility.annualized_pct",
        _dig(garch, "volatility", "annualized_pct"), garch.get("degraded_reason"),
        nature="garch_1_1_one_day_annualized", unit="percent",
        currency=_dig(body, "data", "currency"),
    )}


def _risk_metrics(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_risk_metrics"
    data = body.get("data") or {}
    bench = data.get("benchmark") or {}
    regression = data.get("regression") or {}
    frequency = "weekly" if bench.get("close_time_mismatch") else "daily"
    beta = _dig(regression, frequency, "beta") or {}
    beta_reason = beta.get("unavailable_reason") or regression.get("unavailable_reason")
    drawdown = data.get("drawdown") or {}
    return {
        "beta": _concept(
            tool, src, f"data.regression.{frequency}.beta.value", beta.get("value"),
            beta_reason, benchmark=bench.get("symbol"), frequency=frequency,
        ),
        "max_drawdown": _concept(
            tool, src, "data.drawdown.max_drawdown_pct",
            drawdown.get("max_drawdown_pct"), drawdown.get("unavailable_reason"),
            unit="percent",
        ),
    }


def _price_target(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    tool = "ticker_price_target"
    row, prefix = _first_row(body.get("data"))
    out = {}
    for concept, key in (("target_mean", "targetConsensus"),
                         ("analyst_count", "numberOfAnalystOpinions")):
        out[concept] = _concept(tool, src, f"{prefix}.{key}", row.get(key) if row else None)
    return out


def _holders(body: dict[str, Any], src: str | None) -> dict[str, dict[str, Any]]:
    aggregate = _dig(body, "data", "aggregate") or {}
    # D98 : `src` est l'enveloppe, la source du SIGNAL 13F. Les deux parts ont la
    # leur, par champ (4 cases fausses sur 6 au 2026-12-05, EOG et TTAN).
    sources = aggregate.get("sources") or {}
    return {
        # Servi tel quel, jamais borné : TTAN à 106,6 % (Phase 0 §5.6).
        "institutions_pct": _concept(
            "ticker_holders", sources.get("institutional_ownership_pct"),
            "data.aggregate.institutional_ownership_pct",
            aggregate.get("institutional_ownership_pct"), unit="percent",
        ),
        # D97 : le profil FMP des titres américains ne le porte pas (null sur 9
        # sur 9 au 2026-12-05) ; `/holders` le sert sur 21 titres sur 21. Yahoo
        # y compte les gros actionnaires : OXY 26,8 %, quand son proxy donne
        # ≈ 0,5 % aux dirigeants et 32,43 % à Berkshire (`part-dirigeants.md`).
        "insiders_pct": _concept(
            "ticker_holders", sources.get("insiders_ownership_pct"),
            "data.aggregate.insiders_ownership_pct",
            aggregate.get("insiders_ownership_pct"),
            aggregate.get("insiders_ownership_unavailable_reason"),
            unit="percent", nature=INSIDERS_NATURE,
        ),
    }


_EXTRACTORS: dict[str, Callable[[dict[str, Any], str | None], dict[str, dict[str, Any]]]] = {
    "ticker_profile": _profile,
    "ticker_quote": _quote,
    "ticker_ratios": _ratios,
    "ticker_quality": _quality,
    "ticker_volatility": _volatility,
    "ticker_risk_metrics": _risk_metrics,
    "ticker_price_target": _price_target,
    "ticker_holders": _holders,
}

#: Le concept et l'outil qui le porte (règles du §5.4 comprises).
CONCEPT_TOOL: dict[str, str] = {
    **{c: "ticker_profile" for c in ("name", "sector", "country", "currency", "exchange")},
    **{c: "ticker_quote" for c in ("price", "market_cap", "high_52w", "low_52w")},
    **{c: "ticker_ratios" for c in ("pe_trailing", "pe_forward", "pb", "ev_ebitda", "dividend_yield")},
    **{c: "ticker_quality" for c in ("roic", "interest_coverage", "net_debt_to_ebitda", "piotroski", "altman_z")},
    "volatility": "ticker_volatility",
    "beta": "ticker_risk_metrics",
    "max_drawdown": "ticker_risk_metrics",
    "target_mean": "ticker_price_target",
    "analyst_count": "ticker_price_target",
    "institutions_pct": "ticker_holders",
    "insiders_pct": "ticker_holders",
}


def _has_data(data: Any) -> bool:
    return data not in (None, {}, [], "")


def compose(symbol: str, relayed: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """La fiche, depuis les huit réponses relayées (clé = nom de l'outil).

    Un outil muet — erreur HTTP, refus de plafond, aucune source — ne fait
    tomber QUE ses concepts, chacun avec la raison de sa chute, et son nom
    entre dans `tools_unavailable` avec le statut et l'étiquette relayés.

    Un **404 étiqueté** n'est pas un outil muet : il a répondu qu'il ne couvre
    pas ce titre (`out_of_coverage`, « 489 séances exploitables, 1000
    requises » sur TTAN). L'étiquette devient la raison de ses concepts, et le
    nom reste hors de `tools_unavailable` — D40, trois refus sur 88 réponses,
    tous de cette forme (`docs/phase0/fiche-synthese.md` §9).
    """
    tools: dict[str, dict[str, Any]] = {}
    concepts: dict[str, dict[str, Any]] = {}
    unavailable: list[str] = []
    for tool in TOOLS:
        res = relayed.get(tool) or {}
        body = res.get("body") if res.get("http_status") == 200 else None
        src = body.get("source") if isinstance(body, dict) else None
        tools[tool] = {
            "http_status": res.get("http_status"),
            "source": src,
            "error": None if body is not None else res.get("error"),
            "detail": None if body is not None else res.get("detail"),
        }
        mine = [c for c, t in CONCEPT_TOOL.items() if t == tool]
        if not isinstance(body, dict):
            refusal = res.get("error") if res.get("http_status") == 404 else None
            if not refusal:
                unavailable.append(tool)
            for c in mine:
                concepts[c] = _concept(
                    tool, None, None, None, refusal or REASON_TOOL_UNAVAILABLE)
            continue
        if not _has_data(body.get("data")):
            # 200 à `data` vide : aucune source n'a répondu, ce n'est pas un zéro.
            for c in mine:
                concepts[c] = _concept(tool, src, None, None, REASON_NO_SOURCE_ANSWERED)
            continue
        concepts.update(_EXTRACTORS[tool](body, src))

    rubrics = {r: {c: concepts[c] for c in names} for r, names in RUBRICS.items()}
    served = sum(1 for c in concepts.values() if c["value"] is not None)
    return {
        "shape_version": TEAR_SHEET_SHAPE_VERSION,
        "symbol": symbol,
        "notice": NOTICE,
        "rules": RULES,
        "rubrics": rubrics,
        "coverage": {"concepts": len(concepts), "served": served,
                     "null": len(concepts) - served},
        "tools": tools,
        "tools_unavailable": unavailable,
    }
