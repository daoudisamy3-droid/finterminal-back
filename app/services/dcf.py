"""Coût du capital et DCF — logique PURE, aucun réseau, aucun cache.

Le fetch et le cache vivent dans `app/services/valuation.py`, exactement comme
`quality_scores` / `quality`. Aucune série n'est recalculée ici : les entrées
comptables sont celles de `EDGARService.get_fundamentals_long`, le bêta est
celui de `risk_metrics` (PR #102), les taux sont ceux de la macro déjà servie.

Trois règles commandent la conception, et elles sont dans cet ordre
-------------------------------------------------------------------

1. **La prime de risque actions est une HYPOTHÈSE, jamais une mesure.** Elle
   est servie avec sa valeur, sa date, son auteur et sa méthode, et l'appelant
   peut la surcharger. Elle vit dans `EQUITY_RISK_PREMIUM`, constante datée et
   sourcée, dont la procédure de mise à jour est un script
   (`scripts/measure_equity_risk_premium.py`). Ne JAMAIS servir une prime sans
   sa provenance.

2. **Toute valeur est servie avec sa sensibilité** : la grille 3×3 de
   `sensitivity_grid` dit ce que deviennent le WACC, la croissance implicite
   et la valeur par action à ±1 point de prime et ±1 point de croissance
   perpétuelle. Un lecteur voit immédiatement si la conclusion tient ou si
   elle tient à l'hypothèse.

3. **Le DCF inversé passe devant.** Il n'affirme aucune valeur : il dit quelle
   croissance le cours actuel suppose, et la compare à la croissance
   réellement observée. Le DCF direct vient en second, avec trois scénarios
   dont les hypothèses sont servies et modifiables.

Ce que ce module ne fait pas
----------------------------

- **Aucun verdict, aucune recommandation.** Le vocabulaire est descriptif,
  comme `/quality` : un test verrouille l'absence des mots de recommandation
  dans le payload (`tests/test_dcf.py`).
- **Aucune conversion de change.** La valeur par action exige que la devise de
  cotation soit la devise de présentation, et un déposant domestique (10-K) —
  les deux mêmes conditions que l'Altman Z d'origine, pour les deux mêmes
  raisons (un 20-F cote en ADR, dont le ratio n'est pas dans les
  companyfacts).
- **Aucune variation de besoin en fonds de roulement DANS LE FLUX PAR DÉFAUT.**
  La mesure sur l'univers est faite et COMMITÉE — sonde
  `scripts/measure_working_capital_universe.py`, résultat
  `docs/phase0/working-capital-univers.md` — et elle a tranché dans les deux
  sens. Le terme est trop gros pour être passé sous silence : déplacement
  médian du flux **−10,5 %** (Q1 −34,8 %, Q3 1,9 %) sur 610 émetteurs, dont
  **67,9 %** bougent de plus de 10 %. Et sa couverture est trop partielle pour
  devenir le défaut : **49,8 %** des émetteurs dont le FCFF est calculable ont
  aussi un ΔBFR sur l'exercice de référence, et **56,2 %** de ceux-là — AUTRE
  dénominateur, les deux chiffres ne s'additionnent pas — portent une chaîne
  complète sur dix exercices. Il est donc **servi, chiffré, et offert en
  option** — `include_working_capital=True` — jamais appliqué en silence.
  **Trois chiffres ont été RETIRÉS de ces textes le 2026-10-04 au lieu d'être
  remplacés** : la part du panel coté dont une conclusion bascule, et son
  détail par critère. Ils exigent un cours et un bêta par émetteur, donc le
  payload complet des deux DCF sur tout l'univers, et ne sont pas mesurables
  depuis ce chemin ; un panel choisi ne mesure pas un univers. Le constat
  d'origine — quatre pourcentages servis sans aucune mesure dans le dépôt, et
  deux documents cités qui n'existaient pas — reste lisible dans
  `docs/working-capital-mesure-absente.md`.
- **Aucun chiffre pour un bilan non classé.** Banques et assureurs :
  `not_applicable`, même constante et même raison que `/quality`. Il n'y a pas
  de résultat opérationnel au sens GAAP chez eux, donc pas de FCFF.

L'ÉCART ROIC MOINS WACC — servi, étiqueté, plafonné
---------------------------------------------------
`value_creation_spread` sert la différence des deux taux, en POINTS DE
POURCENTAGE. Elle est servie parce que la commensurabilité des deux jambes est
MESURÉE et non supposée : elles écrêtent le même taux d'impôt effectif aux
mêmes bornes (`effective_tax_rate` refait le calcul de la ligne `roic` et
importe ses deux constantes), sur le même exercice et dans la même devise, et
la garde du bilan non classé sort `not_applicable` des deux côtés.

Ce qui reste asymétrique est ÉTIQUETÉ dans le payload (`bases`) et non
corrigé : capital investi COMPTABLE de clôture contre fonds propres à la
VALEUR DE MARCHÉ, rendement d'exercice ÉCOULÉ contre coût SPOT. Retraiter l'un
pour ressembler à l'autre ajouterait une estimation non mesurée.

Sa couverture est PLAFONNÉE et structurellement nulle hors US : 28,6 % du
panel de référence portent l'écart, contre 64,3 % le ROIC seul et 42,9 % le
WACC seul, parce que `/quality` est sorti de la gate US le 18/09 et que ce
module ne l'est pas. Un écran hors US affiche donc un bloc vide, et il doit en
dire la raison. Mesure et sonde : docs/phase0/roic-wacc-spread.md.

Précision numérique
-------------------
Les montants sont lus en `Decimal` (les séries XBRL le sont) puis convertis en
`float` dès l'entrée du calcul : une actualisation est une suite de puissances
et de divisions, pas une addition de centimes. La bissection de la croissance
implicite reprend le motif d'`app/services/xirr.py` — vingt lignes de stdlib,
aucune dépendance de plus.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from app.services import quality_scores as qs
from app.services.financial_metrics import period_end_of
from app.services.quality_scores import (
    COMPUTED,
    DOMESTIC_ANNUAL_FORMS,
    MISSING_INPUTS,
    NOT_APPLICABLE,
    TAX_RATE_CAP,
    TAX_RATE_FLOOR,
    UNCLASSIFIED,
    UNDEFINED,
    resolve_current_debt,
)
# La table sous-unité → unité principale est IMPORTÉE, jamais recopiée : son
# propre commentaire dit pourquoi (deux tables du même fait divergeraient au
# premier ajout). `total_return` est du stdlib pur, donc cet import ne casse
# pas la règle « aucun réseau, aucun cache » de ce module.
from app.services.total_return import MINOR_UNIT_PARENT

logger = logging.getLogger(__name__)

# Version de FORME du payload, dans la clé de cache (cf. `valuation.py`).
#
# `v2` : `cik_source` entre dans l'en-tête du payload — une valeur par action
# doit nommer l'entité dont elle vient (cf. `app/services/cik_resolution.py`).
#
# `v3` : le bloc `free_cash_flow.working_capital` apparaît — le ΔBFR mesuré, sa
# couverture exercice par exercice, les DEUX valeurs du flux et le déplacement
# entre elles — et `params.flow_definition` nomme la définition retenue. La
# forme change ET le contenu peut changer (sur demande explicite), donc le bump
# n'est pas optionnel : sans lui, un payload déjà chaud servirait pendant les
# 15 minutes du TTL une réponse sans le bloc, indistinguable d'un émetteur sans
# ΔBFR.
#
# POURQUOI `v3` ET NON `v2` : ce chantier et `cik_source` ont été écrits en
# parallèle et ont bumpé v1 -> `v2` CHACUN DE SON CÔTÉ. Au rebase, git a
# auto-fusionné la LIGNE DE VALEUR (les deux la portaient à `"v2"`) et n'a
# signalé que le désaccord des commentaires : sans ce désaccord, la fusion
# passait propre en servant DEUX formes distinctes sous un seul nom de version.
# Un numéro de forme n'est pas un compteur local à une branche.
#
# `v4` : la devise de la CONCLUSION entre dans l'en-tête
# (`value_per_share_currency`) et chaque scénario porte désormais
# `value_per_share_currency`, `price_currency` et `margin_of_safety_reason` —
# la garde de devise de `docs/devise-dcf.md` D3. La forme change ET le contenu
# change (un `margin_of_safety_pct` qui était un nombre sur un émetteur à
# devise divergente devient `null` avec sa raison), donc le bump n'est pas
# optionnel : sans lui, un payload déjà chaud servirait pendant les 15 minutes
# du TTL une valeur par action SANS sa devise, indistinguable d'un payload à
# jour. Même raisonnement que `v3`, et même rappel : un numéro de forme n'est
# pas un compteur local à une branche — si une autre branche a déjà pris `v4`,
# c'est `v5` ici, pas une fusion silencieuse de deux formes sous un seul nom.
# `v5` : `value_creation_spread` apparaît dans le payload de
# `/cost-of-capital`, donc aussi dans `data.cost_of_capital` de `/dcf`. La
# forme change ; le contenu des champs existants, lui, ne change pas d'un bit
# (l'ajout est strictement additif). Le bump n'est pourtant PAS optionnel :
# sans lui, un payload déjà chaud servirait pendant les 15 minutes du TTL une
# réponse SANS le bloc, indistinguable d'un émetteur dont l'écart est refusé —
# et c'est précisément la confusion que ce lot existe pour supprimer.
#
# VALEUR LAISSÉE PAR CE CHANTIER : `v5`. Vérifié le 2026-10-04 avant de la
# prendre — `main` et les QUATRE autres branches ouvertes (`feat/global-
# screener`, `feat/market-news`, `feat/ohlcv-weekly-monthly`, `feat/ttm-non-us`)
# portaient toutes `v4`, dans leur dernier commit comme dans leur copie de
# travail. Un numéro de forme n'est pas un compteur local à une branche : si
# une autre branche prend `v5` d'ici la fusion, c'est `v6` ici, pas une fusion
# silencieuse de deux formes sous un seul nom. Git auto-fusionne la ligne de
# valeur quand les deux côtés écrivent la même chaîne — c'est arrivé sur
# `v2`, et seul le désaccord des commentaires l'a signalé.
#
# `v6` (D34-1) : une dette totale INCONNUE ne vaut plus zéro dans le WACC. La
# forme ne change pas ; le contenu, si : un WACC `computed` à poids de dette
# nul devient `null` avec `book_value_of_debt` dans `missing_inputs` (D34-0 :
# 3 979 émetteurs sur 5 906). Même raisonnement que `v4` : sans bump, un
# payload chaud servirait l'ancien WACC pendant les 15 minutes du TTL.
# Relu sur `main` le 2026-11-27 avant de le prendre : `v5`, aucune PR ouverte.
# `v7` (D224) : la dette de Boeing, Marriott ou Domino's change de poste, et un
# coût de la dette au-dessus de 50 % devient `null` avec sa raison (Domino's :
# 1 328,6 % servis `computed`).
# `v8` (D226) : l'exercice d'une clôture du 1er au 7 janvier est l'année d'avant,
# et la croissance se lit sur le bon nombre d'années.
# `v9` (D224-2) : une dette à long terme comptée avec sa part courante change.
DCF_SHAPE_VERSION = "v9"

# Statut propre à ce module : une valeur POSÉE, pas calculée. `/quality` n'en
# avait pas besoin — il ne sert que des scores lus dans des comptes. Ici la
# prime de risque et la croissance perpétuelle sont des hypothèses, et les
# ranger sous `computed` les ferait passer pour des mesures.
ASSUMPTION = "assumption"

FORMULA_DOC = "docs/reverse-dcf-wacc.md"


# ---------------------------------------------------------------------------
# 1. La prime de risque actions — une hypothèse, datée et sourcée
# ---------------------------------------------------------------------------

# Prime de risque actions IMPLICITE du S&P 500, publiée mensuellement et
# gratuitement par Aswath Damodaran (NYU Stern).
#
# POURQUOI UNE CONSTANTE ET PAS UN APPEL : le fichier officiel a été mesuré
# récupérable ET parsable le 2026-09-18 (HTTP 200, 47 357 octets, feuille
# « Last 12 months data », dernière ligne 2026-09-01 → 4,09 %). Le choix de la
# figer n'est donc pas un renoncement faute de source, et il est argumenté
# dans `docs/reverse-dcf-wacc.md` §2 :
#
#   - un classeur binaire dont la mise en page n'est pas un contrat : une
#     colonne déplacée ferait servir un nombre faux sans rien casser ;
#   - une quatrième autorité extérieure à joindre en séance, avec le budget de
#     débit et la politique de panne que le dépôt exige de chacune, pour un
#     nombre qui bouge de quelques points de base par MOIS ;
#   - une panne de `stern.nyu.edu` rendrait le WACC indisponible, donc il
#     faudrait de toute façon une constante de repli — autant n'en avoir
#     qu'une, et qu'elle soit lisible.
#
# MISE À JOUR : `python -m scripts.measure_equity_risk_premium` relit le
# fichier officiel et imprime le bloc à recopier ici. À faire quand
# `age_days` servi dans le payload dépasse `ERP_STALE_AFTER_DAYS` — le payload
# le dit lui-même (`stale: true`), personne n'a à s'en souvenir.
EQUITY_RISK_PREMIUM: dict[str, Any] = {
    "value": 0.0379,
    "as_of": "2026-11-01",
    "author": "Aswath Damodaran (NYU Stern)",
    "method": (
        "prime de risque IMPLICITE du S&P 500 : taux d'actualisation qui égalise "
        "le niveau de l'indice et la valeur actuelle des flux attendus "
        "(dividendes et rachats), moins le rendement du Trésor US à 10 ans. "
        "Publiée au premier de chaque mois."
    ),
    "reference_url": "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx",
    "reference_page": "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/home.htm",
    "measured_on": "2026-11-21",
    "update_procedure": "python -m scripts.measure_equity_risk_premium",
    # Contexte de la mesure, servi pour que la prime soit relisible sans
    # rouvrir le fichier : indice et taux 10 ans du même mois.
    # Relu le 2026-11-21 (dette D23) : la ligne de septembre du classeur est
    # inchangée, seule la ligne du mois manquait — 81 jours d'âge servis.
    "context": {"sp500_level": 7580.0, "us_treasury_10y": 0.0494},
}

# Au-delà, le payload sert `stale: true`. 45 jours : la publication est
# mensuelle, donc 31 jours suffiraient en théorie ; deux semaines de marge
# évitent de crier au périmé le 2 du mois parce que le fichier n'est pas
# encore à jour.
ERP_STALE_AFTER_DAYS = 45

# Bornes de surcharge de la prime par l'appelant. Larges à dessein : ce n'est
# pas à nous de dire quelle prime est raisonnable, seulement de refuser ce qui
# n'est pas une prime (un négatif, ou un nombre écrit en points au lieu d'une
# fraction).
ERP_MIN = 0.0
ERP_MAX = 0.20


# ---------------------------------------------------------------------------
# 2. Taux sans risque — un par devise de COMPTES, nommé et daté
# ---------------------------------------------------------------------------

# Le taux sans risque suit la devise des FLUX qu'on actualise, c'est-à-dire la
# devise de présentation des comptes (`fundamentals.currency`), jamais celle
# de la place de cotation : actualiser des euros à un taux américain ferait
# porter au modèle un écart de taux d'intérêt qui n'a rien à voir avec
# l'entreprise.
#
# USD -> DGS10, le 10 ans du Trésor US, quotidien.
# EUR -> le 10 ans SOUVERAIN ALLEMAND (Bund). Deux raisons, dans cet ordre :
#   1. la zone euro n'a pas d'émetteur souverain unique. L'agrégat zone euro
#      (`IRLTLT01EZM156N`) est une MOYENNE d'émetteurs de qualités de crédit
#      différentes : il porte le spread italien et le spread grec. Ce n'est
#      pas un taux sans risque, c'est un mélange ;
#   2. mesuré le 2026-09-18 sur l'export public FRED : l'agrégat zone euro
#      s'arrête à 2026-01, la série allemande va jusqu'à 2026-08. La série
#      doctrinalement juste est aussi la plus fraîche.
#
#   Série : le rendement moyen non pondéré des titres fédéraux cotés à 9-10 ans
#   de la Bundesbank, QUOTIDIEN. Mesuré le 2026-11-16 (R11-0b) : la série
#   mensuelle OCDE servie jusque-là (`IRLTLT01DEM156N`) en est la moyenne
#   mensuelle au centième de point de base près sur 441 mois, publiée avec
#   ~47 jours de retard — et ce retard coûtait 53 pb au p95 du coût des fonds
#   propres. Lue sur les `RISK_FREE_EUR_WINDOW_DAYS` derniers jours ; fenêtre
#   vide -> `null`, JAMAIS la moyenne mensuelle en repli (R11-1b, §8-9 de
#   `docs/phase0/taux-sans-risque-euro.md`).
#
# Le €STR n'est PAS candidat, et c'est une question de maturité, pas de
# qualité : `/portfolio/performance` s'en sert pour un excès de rendement
# QUOTIDIEN, où un taux au jour le jour est exactement le bon instrument. Un
# DCF actualise des flux sur dix ans et une perpétuité — un taux overnight y
# serait un contresens.
#
# Toute autre devise de présentation -> `null` + raison. Pas de repli sur le
# dollar : un taux emprunté à une autre devise est un chiffre faux qui ne se
# voit pas.
RISK_FREE_BY_CURRENCY: dict[str, dict[str, str]] = {
    "USD": {
        "series_id": "DGS10",
        "label": "Rendement du Trésor US à 10 ans (maturité constante)",
        "provider": "fred",
        "frequency": "daily",
    },
    "EUR": {
        "series_id": "BBSIS/D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A",
        "label": (
            "Rendement souverain allemand à 10 ans (moyenne non pondérée des "
            "titres fédéraux cotés de durée résiduelle de plus de 9 à 10 ans, "
            "Bundesbank)"
        ),
        "provider": "bundesbank",
        "frequency": "daily",
    },
}

# Fenêtre de lecture de la série EUR, en jours civils. Mesuré le 2026-11-16
# (M7) : le plus long trou entre deux séances depuis 2000 est de 6 jours, et
# c'est toujours Noël ; 7 est la plus petite candidate au-dessus.
RISK_FREE_EUR_WINDOW_DAYS = 7

# Références de marché du coût de la dette, servies À CÔTÉ du taux effectif —
# jamais à sa place. Ce sont des rendements d'indices d'obligations notées, pas
# le coût de la dette de l'émetteur.
COST_OF_DEBT_REFERENCES: dict[str, dict[str, str]] = {
    "moodys_baa": {
        "series_id": "DBAA",
        "label": "Rendement des obligations Moody's Baa (investment grade bas)",
        "provider": "fred",
    },
    "moodys_aaa": {
        "series_id": "DAAA",
        "label": "Rendement des obligations Moody's Aaa (meilleure signature)",
        "provider": "fred",
    },
}


# ---------------------------------------------------------------------------
# 3. Paramètres du modèle
# ---------------------------------------------------------------------------

# Périodes explicites autorisées. Deux valeurs et pas un intervalle : 5 et 10
# ans sont les deux conventions lues dans la littérature, et le choix est
# SERVI dans `params.horizon_years`. Un 7 ans silencieux ne se comparerait à
# rien.
HORIZONS_ALLOWED: tuple[int, ...] = (5, 10)
HORIZON_DEFAULT = 10

# Croissance perpétuelle par défaut : 2 %, la cible d'inflation longue de la
# Fed et de la BCE. C'est une HYPOTHÈSE, servie comme telle et surchargeable.
# Elle est PLAFONNÉE par le taux sans risque servi : une société ne peut pas
# croître à perpétuité plus vite que l'économie dont le taux souverain long
# est le meilleur proxy disponible — sinon elle finit par la dépasser. Le
# plafonnement se VOIT (`terminal_growth.capped_by_risk_free`).
TERMINAL_GROWTH_DEFAULT = 0.02
TERMINAL_GROWTH_MIN = -0.02

# Bornes de la bissection sur la croissance implicite. −50 % à +100 % par an
# sur toute la période explicite : au-delà, ce n'est plus une croissance, et
# on sert `null` avec sa raison plutôt qu'une borne déguisée en résultat.
IMPLIED_GROWTH_MIN = -0.50
IMPLIED_GROWTH_MAX = 1.00
BISECTION_ITERATIONS = 200
BISECTION_TOLERANCE = 1e-10

# Écarts des trois scénarios du DCF direct, en points de pourcentage. Servis
# dans `assumption_rules` : un scénario dont on ne sait pas comment il a été
# fabriqué n'est pas un scénario, c'est un chiffre.
SCENARIO_GROWTH_SPREAD_PP = 3.0
SCENARIO_MARGIN_SPREAD_PP = 2.0
SCENARIO_CAPEX_SPREAD_PP = 1.0

# Pas de la grille de sensibilité : ±1 point de prime de risque et ±1 point de
# croissance perpétuelle (règle 2).
SENSITIVITY_STEP_PP = 1.0

# Horizons de croissance passée comparés à la croissance implicite.
HISTORY_HORIZONS_YEARS: tuple[int, ...] = (3, 5, 10)

# Définitions du flux, SERVIES dans `params.flow_definition` et dans la clé de
# cache. Deux définitions, jamais confondues : c'est le nom qui rend comparables
# deux réponses prises à deux dates.
FLOW_EXCLUDING_WC = "fcff_excluding_working_capital_change"
FLOW_INCLUDING_WC = "fcff_including_working_capital_change"

WORKING_CAPITAL_RULE = (
    "ΔBFR = Δ(créances clients + stocks − dettes fournisseurs) entre DEUX "
    "exercices CONSÉCUTIFS. Un exercice isolé, ou un trou d'un an dans l'une "
    "des trois jambes, ne donne rien — et n'est jamais remplacé par une "
    "variation sur deux jambes. Signe : une HAUSSE du besoin CONSOMME de la "
    "trésorerie, donc `FCFF = EBIT×(1−t) + D&A − capex − ΔBFR`."
)

WORKING_CAPITAL_NOTE = (
    "Le ΔBFR est MESURÉ et servi, mais il n'entre PAS dans le flux par défaut, "
    "et les deux moitiés de cette phrase sont mesurées sur l'univers "
    "(`docs/phase0/working-capital-univers.md`, bulk SEC du 2026-10-03, sonde "
    "`scripts/measure_working_capital_universe.py`). "
    "Pourquoi il est servi : sur les 610 émetteurs à bilan classé, FCFF "
    "calculable, ΔBFR calculable et FCFF positif, l'inclure déplace le flux de "
    "−10,5 % en médiane (Q1 −34,8 %, Q3 1,9 %) et 67,9 % d'entre eux bougent de "
    "plus de 10 %. Un terme de cette taille passé sous silence serait un chiffre "
    "voisin servi sous le nom d'une mesure. "
    "Pourquoi il n'est pas le défaut : sur les 1 339 émetteurs dont le FCFF hors "
    "ΔBFR est calculable, le ΔBFR de l'exercice de référence ne l'est que pour "
    "667, soit 49,8 % ; et parmi CES 667 — le dénominateur change ici, et les "
    "deux pourcentages ne se comparent donc pas — la chaîne tient sur dix "
    "exercices pour 56,2 %. En faire le défaut ferait porter au même champ deux "
    "définitions selon la couverture, et comparerait une croissance implicite "
    "ΔBFR inclus à des CAGR historiques qui, une fois sur deux, ne peuvent pas "
    "l'inclure. "
    "PRÉCÉDENCE DES DEUX REFUS, parce qu'un appelant la devinerait de travers : "
    "quand le ΔBFR n'est pas calculable, `working_capital_reason` porte "
    "`working_capital_change_unavailable_for_fiscal_year` MÊME en "
    "`include_working_capital=false` — la donnée absente gagne sur la décision. "
    "`working_capital_change_not_in_flow` ne paraît donc que là où la donnée EST "
    "présente et où le défaut l'a écartée : tester cette seule raison pour "
    "détecter « le défaut l'a exclu » ne rend rien chez les émetteurs sans ΔBFR. "
    "`include_working_capital=true` bascule la définition ; "
    "`params.flow_definition` dit toujours laquelle a servi."
)

# Avertissement servi dans les deux payloads. Il est écrit SANS aucun mot du
# vocabulaire de la recommandation, et un test le verrouille sur l'ensemble du
# payload sérialisé (`tests/test_dcf.py`). Même doctrine que le `notice` de
# `/quality` : on sert la position, l'appelant décide.
NOTICE = (
    "Modèle sous hypothèses SERVIES. Le DCF inversé n'affirme aucune valeur : "
    "il dit quelle croissance le cours actuel suppose, aux hypothèses affichées. "
    "Le DCF direct affiche trois jeux d'hypothèses et ce qu'ils donnent. Lire "
    "`sensitivity` avant toute lecture du résultat : un chiffre qui change de "
    "sens à ±1 point de prime de risque dépend de l'hypothèse, pas de la "
    "société. Aucune conclusion d'investissement n'en est tirée ici."
)

REASON_UNCLASSIFIED = UNCLASSIFIED
REASON_NO_RISK_FREE = "risk_free_rate_unavailable_for_currency"
REASON_NO_BETA = "beta_unavailable"
REASON_NO_INTEREST = "interest_expense_not_reported"
REASON_NO_DEBT = "debt_not_reported"
REASON_ZERO_DEBT = "no_interest_bearing_debt_reported"
REASON_KD_CEILING = "cost_of_debt_above_ceiling"
REASON_NO_TAX = "tax_rate_undefined_non_positive_pretax_income"
REASON_NO_SHARES = "share_count_unavailable"
REASON_NO_PRICE = "price_unavailable"
REASON_CURRENCY = "quote_currency_differs_from_presentation_currency"
# Le facteur de sous-unité N'EST PAS un taux de change, et les deux refus sont
# donc DISTINCTS. Mesuré sur le panel de 91 symboles de
# `docs/phase0/devise-dcf.md` (M1) : 13 divergences sont des sous-unités
# (`GBp`/`GBX` → `GBP`, `ZAc` → `ZAR`, `ILA` → `ILS`), 34 sont de vrais écarts
# de change. Elles ne se réparent pas pareil — un facteur 100 constant et connu
# d'un côté, un taux DATÉ et SOURCÉ de l'autre — donc un appelant doit pouvoir
# les distinguer. Les confondre est la faute chiffrée par
# `docs/pence-total-return.md` : +50,8 % de rendement total servi au lieu de
# +112,2 %.
REASON_MINOR_UNIT = "quote_currency_is_a_minor_unit_of_presentation_currency"
REASON_ADR = "foreign_private_issuer_adr_ratio_unknown"
REASON_NEGATIVE_FCFF = "non_positive_base_free_cash_flow"
REASON_G_OVER_WACC = "terminal_growth_at_or_above_wacc"
REASON_OUT_OF_BRACKET = "implied_growth_outside_search_bracket"
REASON_NO_WACC = "wacc_unavailable"
# Écart ROIC − WACC. `REASON_NO_WACC` est RÉUTILISÉ pour la jambe modélisée :
# un second nom pour la même absence obligerait l'appelant à tester deux codes
# pour un seul fait.
REASON_NO_ROIC = "roic_unavailable"
REASON_FISCAL_YEAR_MISMATCH = "fiscal_year_mismatch"
# ΔBFR : deux absences DIFFÉRENTES, et les confondre reviendrait à dire « pas
# de donnée » là où il y a une donnée et une décision.
REASON_WC_NOT_IN_FLOW = "working_capital_change_not_in_flow"
REASON_WC_UNAVAILABLE = "working_capital_change_unavailable_for_fiscal_year"

# La PRÉCÉDENCE des deux refus, nommée ici parce qu'elle est servie et qu'un
# appelant la devinerait de travers : quand le ΔBFR n'est PAS calculable,
# `working_capital_reason` porte `REASON_WC_UNAVAILABLE` même en
# `include_working_capital=false`. La donnée absente gagne sur la décision.
# Conséquence qu'il faut lire : tester `reason == ..._not_in_flow` pour détecter
# « le défaut l'a exclu » ne rend RIEN chez ces émetteurs — il n'y avait rien à
# exclure. Épinglé par `tests/test_dcf.py`.
WC_REASON_PRECEDENCE = "data_absence_outranks_flow_decision"

# Le nom du décompte d'exercices du bloc `working_capital_coverage`. Il DIT ce
# qu'il compte, parce que `free_cash_flow.history.years_available` existe deux
# niveaux plus haut et compte autre chose — les exercices avec un chiffre
# d'affaires. Deux `years_available` voisins pour deux grandeurs différentes
# est un contrat qu'on ne peut plus corriger après coup ; celui-ci n'était pas
# encore en production au moment du renommage.
WC_YEARS_KEY = "fiscal_years_with_working_capital_change"
WC_YEARS_MISSING_KEY = "fiscal_years_without_working_capital_change"

# Vocabulaire DESCRIPTIF du sens du ΔBFR, comme les `*_reference_threshold` de
# `/quality` : on sert la position, jamais un jugement.
WC_CONSUMED = "working_capital_consumed_cash"
WC_RELEASED = "working_capital_released_cash"
WC_UNCHANGED = "working_capital_unchanged"

WC_LEGS: tuple[str, ...] = ("accounts_receivable", "inventory", "accounts_payable")

# ---------------------------------------------------------------------------
# Écart ROIC − WACC
# ---------------------------------------------------------------------------

# L'UNITÉ, et elle n'est pas discutable : la différence de deux taux est en
# POINTS DE POURCENTAGE, jamais en pourcentage. `value` reste une FRACTION,
# même base que `roic` et `wacc`, pour que le lecteur refasse la soustraction
# sur les deux nombres qu'il voit — exactement la convention de
# `reverse_dcf.history_comparison.gaps_in_points`, que le front rend déjà avec
# son unité `points`. C'est `unit` qui dit que cette fraction compte des
# points, et pas un commentaire.
VALUE_CREATION_UNIT = "percentage_points"
VALUE_CREATION_UNIT_BASIS = (
    "`value` est une FRACTION, dans la même base que `roic` et `wacc` : la "
    "soustraction se refait à l'œil sur les deux nombres servis. Elle compte "
    "des POINTS DE POURCENTAGE, pas des pourcents — 0,0694 se lit « 6,94 "
    "points », et l'écrire « 6,94 % » en ferait un taux qui ne rapporte rien "
    "à rien."
)

# La PRÉCÉDENCE des refus, servie comme un CHAMP — même raison que
# `WC_REASON_PRECEDENCE` : trois refus peuvent s'appliquer ensemble et rien ne
# disait lequel sort. L'ordre : le bilan non classé d'abord (il n'y a ni ROIC
# ni WACC à comparer, et c'est le refus que les DEUX endpoints partagent),
# puis l'absence d'une jambe, puis la divergence d'exercice. L'absence passe
# devant la divergence parce que servir `fiscal_year_mismatch` sur une jambe
# manquante laisserait croire qu'aligner les exercices ferait apparaître
# l'écart, alors qu'il n'y a rien à aligner.
VALUE_CREATION_REASON_PRECEDENCE = (
    "not_applicable_outranks_data_absence_outranks_fiscal_year_mismatch"
)

VALUE_CREATION_MEASUREMENT_DOC = "docs/phase0/roic-wacc-spread.md"
VALUE_CREATION_DECISION_DOC = "docs/roic-wacc-spread.md"

# LA NOTE SERVIE. Ses trois pourcentages sont mesurés et chacun se retrouve
# LITTÉRALEMENT dans `VALUE_CREATION_MEASUREMENT_DOC` — c'est la règle 2 du
# dépôt, et `tests/test_dcf.py::test_every_roic_wacc_spread_figure_SERVED_has
# _its_MEASUREMENT` l'extrait par regex et le vérifie, sans liste à tenir.
VALUE_CREATION_NOTE = (
    "Différence de deux taux, donc des POINTS DE POURCENTAGE. Ses deux jambes "
    "ne reposent pas sur la même base, et l'asymétrie est ÉTIQUETÉE et non "
    "corrigée (champ `bases`) : le ROIC rapporte un NOPAT à un capital investi "
    "COMPTABLE de clôture, le WACC pondère des fonds propres à la VALEUR DE "
    "MARCHÉ ; le ROIC est un rendement d'exercice ÉCOULÉ, le WACC un coût SPOT "
    "— souverain 10 ans du jour, cours du jour. C'est la convention "
    "praticienne, écrite ici plutôt que supposée connue. Ce qui rend les deux "
    "jambes comparables est MESURÉ, pas supposé : même taux d'impôt effectif "
    "au dernier chiffre, même exercice, même devise. Sa couverture est "
    "PLAFONNÉE et structurellement nulle hors US — 28,6 % du panel de "
    "référence portent l'écart, contre 64,3 % qui portent le ROIC seul et "
    "42,9 % le WACC seul, parce que `/quality` est sorti de la gate US et que "
    "`/cost-of-capital` ne l'est pas. Mesure et panel : "
    "docs/phase0/roic-wacc-spread.md."
)


# ---------------------------------------------------------------------------
# Petits utilitaires
# ---------------------------------------------------------------------------


def _f(value: Any) -> float | None:
    """`float` ou `None`. Ne lève jamais : une série peut porter n'importe quoi."""
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # NaN -> None


def _round(value: float | None, digits: int = 6) -> float | None:
    return None if value is None else round(value, digits)


def term(
    value: float | None,
    *,
    status: str | None = None,
    reason: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Un terme servi : sa valeur, son statut, sa raison d'absence, son origine.

    Même contrat de lecture que `/quality` : **`status` se lit AVANT `value`**,
    et `null` n'est jamais zéro.
    """
    if status is None:
        status = COMPUTED if value is not None else MISSING_INPUTS
    out: dict[str, Any] = {"value": value, "status": status, "reason": reason}
    out.update(extra)
    return out


def cagr(first: float | None, last: float | None, years: int) -> float | None:
    """Croissance annuelle composée, `None` si elle n'est pas définie.

    Une base négative ou nulle ne donne pas de CAGR : `(-3 -> 5)` n'a pas de
    taux réel, et servir une racine de nombre négatif serait fabriquer un
    chiffre. Un point d'arrivée négatif non plus.
    """
    if first is None or last is None or years <= 0:
        return None
    if first <= 0 or last <= 0:
        return None
    return (last / first) ** (1.0 / years) - 1.0


# ---------------------------------------------------------------------------
# Lecture des entrées comptables
# ---------------------------------------------------------------------------


def total_debt(series: qs._Series, year: int) -> tuple[float | None, dict[str, Any]]:
    """Dette financière totale d'un exercice = long terme + courante.

    **Cette addition-là est licite, celle des trois concepts courants ne l'est
    pas.** `resolve_current_debt` tranche d'abord entre `debt_current`,
    `long_term_debt_current` et `short_term_borrowings` — jamais leur somme,
    qui dépasse le total publié chez 22,5 % des émetteurs qui publient les
    trois. Le RÉSULTAT de cet arbitrage s'ajoute ensuite au long terme, qui est
    un autre poste du bilan : additionner le long terme et le courant n'est pas
    additionner deux fois le courant.

    **Les DEUX jambes sont exigées.** Une jambe absente n'est pas une jambe
    nulle — « absence de tag ≠ dette nulle » est la doctrine d'`xbrl_facts`, et
    servir le seul long terme sous le nom de « dette totale » sous-estimerait
    le poids de la dette dans le WACC sans que rien ne le dise. C'est déjà
    l'arbitrage du ROIC de `/quality`, qui compte `current_debt` dans ses
    `missing_inputs` ; les deux endpoints doivent refuser aux mêmes endroits,
    sinon le même émetteur a un capital investi et pas de WACC, ou l'inverse.
    """
    ltd = _f(series.value("long_term_debt", year))
    current, basis, reason = resolve_current_debt(series, year)
    current_f = _f(current)
    detail = {
        "long_term_debt": ltd,
        "current_debt": current_f,
        "current_debt_basis": basis,
        "current_debt_reason": reason
        or (None if ltd is not None else "long_term_debt_not_reported"),
    }
    if ltd is None or current_f is None:
        return None, detail
    return ltd + current_f, detail


def effective_tax_rate(series: qs._Series, year: int) -> dict[str, Any]:
    """Taux d'impôt effectif borné à [0 ; 50 %], **exactement comme `/quality`**.

    Mêmes bornes, même écrêtage visible, même refus de substituer un taux légal
    quand le résultat avant impôt est négatif : un taux négatif ferait un NOPAT
    subventionné, un taux de 200 % un NOPAT négatif sur un bénéfice, et un taux
    légal serait une hypothèse de plus non arbitrée. Mesuré sur le bulk :
    médiane 21,5 %, 7,6 % des taux sous zéro, 5,2 % au-dessus de 50 %.
    """
    tax = series.value("income_tax", year)
    ebt = series.value("pretax_income", year)
    if tax is None or ebt is None:
        return term(
            None,
            reason="tax_inputs_missing",
            effective=None,
            applied=None,
            bounded=None,
            bounds=[float(TAX_RATE_FLOOR), float(TAX_RATE_CAP)],
        )
    if ebt <= 0:
        return term(
            None,
            status=UNDEFINED,
            reason=REASON_NO_TAX,
            effective=None,
            applied=None,
            bounded=None,
            bounds=[float(TAX_RATE_FLOOR), float(TAX_RATE_CAP)],
        )
    raw = tax / ebt
    applied = min(max(raw, TAX_RATE_FLOOR), TAX_RATE_CAP)
    return term(
        float(applied),
        effective=float(raw),
        applied=float(applied),
        bounded=bool(applied != raw),
        bounds=[float(TAX_RATE_FLOOR), float(TAX_RATE_CAP)],
    )


def share_count(
    series: qs._Series, year: int, splits: list[tuple[date, Decimal]] | None
) -> dict[str, Any]:
    """Nombre d'actions RAMENÉ DANS LA BASE D'AUJOURD'HUI.

    C'est le piège des splits, rencontré ici pour la troisième fois du dépôt
    (portefeuille, Altman Z, puis ce module) : le nombre d'actions XBRL est
    dans la base de son DÉPÔT, le cours servi est celui d'aujourd'hui. Sur
    AAPL 2013 — 6 294 M d'actions déposées après le 7:1, puis le 4:1 de 2020 —
    les multiplier tels quels rate la capitalisation d'un facteur 4.
    `actions d'aujourd'hui = actions déposées × Π(splits postérieurs au dépôt)`,
    et le facteur est servi.

    **Actions DILUÉES d'abord**, nombre d'actions en circulation en repli : un
    DCF se partage entre tous les porteurs qu'il finira par y avoir, et c'est
    le poste que la PR #101 a livré pour ça. La base retenue est servie —
    `diluted_weighted_average` et `outstanding_end` ne sont pas le même nombre.
    """
    for concept, basis in (
        ("shares_outstanding_diluted", "diluted_weighted_average"),
        ("shares_outstanding_end", "outstanding_end"),
    ):
        point = series.point(concept, year)
        if point is None:
            continue
        filed = str(point.get("filed") or "")
        value = _f(point.get("value"))
        if value is None or value <= 0 or not filed:
            continue
        form = str(point.get("form") or "")
        if form not in DOMESTIC_ANNUAL_FORMS:
            return term(None, status=UNDEFINED, reason=REASON_ADR, basis=basis, form=form)
        factor = float(qs._split_factor(splits or [], filed, None))
        return term(
            value * factor,
            basis=basis,
            shares_as_filed=value,
            filed=filed,
            form=form,
            split_factor_since_filing=factor,
        )
    return term(None, reason=REASON_NO_SHARES, basis=None)


def working_capital(series: qs._Series, year: int) -> float | None:
    """Besoin en fonds de roulement d'un exercice, `None` si une jambe manque.

    **Les TROIS jambes sont exigées.** Deux emplois sans la ressource qui les
    finance donneraient un besoin systématiquement trop grand, et il aurait
    l'air juste — c'est la faute que la v7 d'`xbrl_facts` a rendue évitable en
    ajoutant `accounts_payable` en face de ses deux emplois.
    """
    legs = [_f(series.value(leg, year)) for leg in WC_LEGS]
    if any(value is None for value in legs):
        return None
    receivable, inventory, payable = legs
    return receivable + inventory - payable


def working_capital_change(series: qs._Series, year: int) -> dict[str, Any]:
    """ΔBFR entre `year - 1` et `year`, ou `null` avec la jambe qui manque.

    **Deux exercices CONSÉCUTIFS, jamais deux exercices quelconques.** Un trou
    d'un an dans une seule des trois jambes suffit à ne rien rendre : un ΔBFR
    mesuré sur deux ans compté comme un ΔBFR annuel doublerait le terme sans
    que rien ne le dise.

    Ce que cette exigence coûte est MESURÉ
    (`docs/phase0/working-capital-univers.md`) : sur les 1 339 émetteurs dont le
    FCFF hors ΔBFR est calculable, **667** seulement portent les trois jambes
    sur le couple CONSÉCUTIF incluant l'exercice de référence, soit **49,8 %**.
    Pour mémoire et sur un autre périmètre — des symboles, pas des CIK
    distincts, et des exercices COMMUNS, pas consécutifs — la §3.3 de
    `docs/phase0/xbrl-concepts-v7.md` compte 2 438 émetteurs à trois jambes :
    les deux nombres ne mesurent pas la même chose et ne se soustraient pas.

    Le SENS est servi en vocabulaire descriptif (`direction`) : une hausse du
    besoin consomme de la trésorerie. Aucun verdict — ni « dégradation », ni
    « tension ».
    """
    current = working_capital(series, year)
    previous = working_capital(series, year - 1)
    detail = {
        "fiscal_year": year,
        "previous_fiscal_year": year - 1,
        "basis": "consecutive_fiscal_year_ends",
        "rule": WORKING_CAPITAL_RULE,
        "working_capital": current,
        "working_capital_previous": previous,
        "legs": {
            leg: {
                str(year): _f(series.value(leg, year)),
                str(year - 1): _f(series.value(leg, year - 1)),
            }
            for leg in WC_LEGS
        },
    }
    missing = [
        f"{leg}[{y}]"
        for y in (year, year - 1)
        for leg in WC_LEGS
        if series.value(leg, y) is None
    ]
    if current is None or previous is None:
        return term(None, reason=REASON_WC_UNAVAILABLE, missing_inputs=missing,
                    direction=None, **detail)
    change = current - previous
    direction = (
        WC_UNCHANGED if change == 0 else (WC_CONSUMED if change > 0 else WC_RELEASED)
    )
    return term(change, missing_inputs=[], direction=direction, **detail)


def working_capital_coverage(series: qs._Series, years: list[int]) -> dict[str, Any]:
    """Quels exercices ont un ΔBFR, et lesquels n'en ont pas.

    Exigence de la décision : la couverture n'est pas totale, donc elle est
    SERVIE exercice par exercice. Sans cette liste, un CAGR de flux libre
    calculé sur une série partiellement ΔBFR-incluse ne serait pas
    identifiable depuis la réponse.
    """
    available = [y for y in sorted(years) if working_capital_change(series, y)["value"] is not None]
    missing = [y for y in sorted(years) if y not in set(available)]
    latest = max(years) if years else None
    chains: dict[str, bool] = {}
    for horizon in HISTORY_HORIZONS_YEARS:
        window = [] if latest is None else list(range(latest - horizon + 1, latest + 1))
        chains[f"complete_{horizon}y"] = bool(window) and all(y in set(available) for y in window)
    return {
        WC_YEARS_KEY: available,
        WC_YEARS_MISSING_KEY: missing,
        "years_total": len(years),
        "chain": chains,
        "note": (
            f"`{WC_YEARS_MISSING_KEY}` liste les exercices SANS ΔBFR calculable. Un "
            "CAGR de flux libre ΔBFR inclus n'est servi que si toute sa fenêtre est "
            f"dans `{WC_YEARS_KEY}` — un CAGR dont une borne change de définition ne "
            "mesure pas une croissance. Ces deux clés ne portent PAS le nom "
            "`years_available` de `free_cash_flow.history`, qui compte les exercices "
            "avec un chiffre d'affaires : deux noms identiques pour deux grandeurs "
            "différentes à deux niveaux voisins seraient illisibles."
        ),
    }


def free_cash_flow_to_firm(
    series: qs._Series,
    year: int,
    tax_rate: float | None,
    *,
    include_working_capital: bool = False,
) -> dict[str, Any]:
    """FCFF = EBIT×(1−t) + D&A − capex [− ΔBFR], et les DEUX valeurs sont servies.

    `capex` d'`xbrl_facts` est un DÉCAISSEMENT publié en positif : il est
    soustrait tel quel. Les tags REIT en sont exclus à la source (entretien et
    acquisitions sont deux notions différentes), donc un foncier sort en
    `missing_inputs` plutôt qu'avec un capex d'acquisitions.

    **Le ΔBFR est toujours MESURÉ, et n'entre dans la valeur servie que si
    l'appelant le demande.** Les deux valeurs sont servies côte à côte avec le
    déplacement entre elles, parce qu'un terme qui déplace le flux de −10,5 %
    en médiane ne peut pas être laissé au lecteur à deviner. `flow_definition`
    dit laquelle des deux porte `value` — c'est ce nom qui rend deux réponses
    comparables d'une date à l'autre.
    """
    ebit = _f(series.value("operating_income", year))
    da = _f(series.value("depreciation_amortization", year))
    capex = _f(series.value("capex", year))
    missing = [
        f"{name}[{year}]"
        for name, value in (
            ("operating_income", ebit),
            ("depreciation_amortization", da),
            ("capex", capex),
        )
        if value is None
    ]
    change = working_capital_change(series, year)
    delta = change["value"]
    components = {
        "operating_income": ebit,
        "tax_rate_applied": tax_rate,
        "nopat": None if (ebit is None or tax_rate is None) else ebit * (1.0 - tax_rate),
        "depreciation_amortization": da,
        "capex": capex,
        "working_capital_change": delta,
        "working_capital_status": change["status"],
        # La raison DIT laquelle des deux absences on regarde : le terme n'est
        # pas dans le flux (décision, données présentes) ou il n'est pas
        # calculable (données absentes). Les confondre enverrait chercher la
        # panne au mauvais endroit — la leçon du `reason` de FINRA.
        "working_capital_reason": (
            change["reason"] if delta is None
            else (None if include_working_capital else REASON_WC_NOT_IN_FLOW)
        ),
        "working_capital_in_flow": bool(include_working_capital and delta is not None),
    }
    coherence = capex_coherence(capex, da)
    definition = FLOW_INCLUDING_WC if include_working_capital else FLOW_EXCLUDING_WC
    if missing or tax_rate is None:
        if tax_rate is None:
            missing.append(f"tax_rate[{year}]")
        return term(None, reason=None, missing_inputs=missing, components=components,
                    capex_coherence=coherence, note=WORKING_CAPITAL_NOTE,
                    flow_definition=definition,
                    working_capital=_working_capital_block(change, None, include_working_capital))
    excluding = ebit * (1.0 - tax_rate) + da - capex
    including = None if delta is None else excluding - delta
    if include_working_capital and delta is None:
        # Demandé mais non calculable : on ne retombe PAS en silence sur l'autre
        # définition. `value` reste `null` et la raison le dit — un flux servi
        # sous le nom d'une définition qu'il n'a pas est exactement le chiffre
        # plausible que ce module refuse.
        return term(None, status=MISSING_INPUTS, reason=REASON_WC_UNAVAILABLE,
                    missing_inputs=change["missing_inputs"], components=components,
                    capex_coherence=coherence, note=WORKING_CAPITAL_NOTE,
                    flow_definition=definition,
                    working_capital=_working_capital_block(change, excluding,
                                                           include_working_capital))
    value = including if include_working_capital else excluding
    return term(value, missing_inputs=[], components=components,
                capex_coherence=coherence, note=WORKING_CAPITAL_NOTE,
                flow_definition=definition,
                working_capital=_working_capital_block(change, excluding,
                                                       include_working_capital))


WC_BIAS_OVERSTATES = "excluded_flow_overstates_free_cash_flow"
WC_BIAS_UNDERSTATES = "excluded_flow_understates_free_cash_flow"


def _working_capital_block(
    change: dict[str, Any], excluding: float | None, included: bool
) -> dict[str, Any]:
    """Le ΔBFR, les deux flux, le déplacement, et le sens du biais — CHIFFRÉ.

    Le sens du biais était servi comme une phrase générale (« pour une société
    en croissance dont le BFR augmente… »). Il est désormais mesuré POUR CET
    ÉMETTEUR : le signe du ΔBFR le dit, et le déplacement le chiffre. Une
    phrase qui décrit deux cas de figure quand on connaît celui qu'on regarde
    n'est plus une garantie, c'est du bruit.
    """
    delta = change["value"]
    including = None if (delta is None or excluding is None) else excluding - delta
    displacement = None
    if delta is not None and excluding not in (None, 0):
        displacement = (including / excluding - 1.0) * 100.0
    bias = None
    if delta is not None and delta != 0:
        bias = WC_BIAS_OVERSTATES if delta > 0 else WC_BIAS_UNDERSTATES
    return {
        **change,
        "in_flow": bool(included and delta is not None),
        # La précédence des deux refus, SERVIE et non seulement commentée. Un
        # agent qui lit ce bloc n'a pas à déduire de la prose que l'absence de
        # donnée masque la décision : le champ le dit.
        "reason_precedence": WC_REASON_PRECEDENCE,
        "flow_excluding_working_capital_change": excluding,
        "flow_including_working_capital_change": including,
        "displacement_pct": displacement,
        "bias_when_excluded": bias,
        "flow_sign_changes": (
            None if (excluding is None or including is None)
            else (excluding > 0) != (including > 0)
        ),
        "note": WORKING_CAPITAL_NOTE,
    }


CAPEX_BELOW_DA = "capex_below_depreciation"
CAPEX_AT_OR_ABOVE_DA = "capex_at_or_above_depreciation"

CAPEX_COHERENCE_NOTE = (
    "Indicateur de COHÉRENCE, jamais une correction : un capex durablement "
    "inférieur à la dotation aux amortissements n'est pas soutenable pour une "
    "entreprise en activité, et signale le plus souvent que le tag de capex ne "
    "porte pas tout l'investissement de l'émetteur. Le cas qui a fait naître "
    "cet indicateur est CORRIGÉ à la source depuis la v7 d'`xbrl_facts` : la "
    "chaîne `capex` retenait chez EOG `PaymentsToAcquireOilAndGasProperty` "
    "(269 M$ en 2025, ses seules acquisitions de gisements) au lieu de "
    "`PaymentsToAcquireOilAndGasPropertyAndEquipment` (6 115 M$, son "
    "investissement de développement), pour 4 461 M$ d'amortissements — un "
    "flux libre 2,7 fois trop haut. L'indicateur reste servi, parce que le "
    "sous-tagage n'est pas propre à un secteur et qu'aucune chaîne ne peut "
    "prétendre couvrir tous les émetteurs : `tag_used`, dans "
    "`/fundamentals/long`, dit toujours d'où vient le chiffre."
)


def capex_coherence(capex: float | None, da: float | None) -> dict[str, Any]:
    """Capex rapporté aux amortissements, en vocabulaire DESCRIPTIF.

    Aucune valeur n'est modifiée, aucune n'est refusée : la position est servie
    comme les `*_reference_threshold` de `/quality`, et l'appelant décide.
    Un écart silencieux serait une omission silencieuse.
    """
    if capex is None or da is None or da <= 0:
        return {"ratio": None, "position": None, "capex": capex,
                "depreciation_amortization": da, "note": CAPEX_COHERENCE_NOTE}
    ratio = capex / da
    return {
        "ratio": ratio,
        "position": CAPEX_BELOW_DA if ratio < 1.0 else CAPEX_AT_OR_ABOVE_DA,
        "capex": capex,
        "depreciation_amortization": da,
        "note": CAPEX_COHERENCE_NOTE,
    }


# ---------------------------------------------------------------------------
# WACC
# ---------------------------------------------------------------------------


def cost_of_equity(
    risk_free: float | None, beta: float | None, premium: float | None
) -> dict[str, Any]:
    """MEDAF : `ke = rf + β × prime`. Un terme absent rend `null` + sa raison."""
    missing = [
        name
        for name, value in (
            ("risk_free_rate", risk_free),
            ("beta", beta),
            ("equity_risk_premium", premium),
        )
        if value is None
    ]
    formula = "capm: risk_free_rate + beta * equity_risk_premium"
    if missing:
        return term(None, reason=None, missing_inputs=missing, formula=formula)
    return term(risk_free + beta * premium, missing_inputs=[], formula=formula)


# Au-delà, le quotient n'est plus un taux d'emprunt : la dette a été convertie ou
# remboursée (Rocket Lab 92 %), la charge porte sur autre chose (Elbit 144 %), ou
# la dette lue est partielle. 23 des 781 coûts calculés, 2,9 %
# (`docs/phase0/dette-postes.md`). Large exprès : les taux de 20 à 35 % d'une
# société en difficulté restent servis.
COST_OF_DEBT_CEILING = 0.50


def _no_debt_reason(detail_end: dict[str, Any], detail_begin: dict[str, Any]) -> str:
    """Pourquoi la dette est inconnue aux deux bouts : `debt_not_reported` n'est
    vrai que si AUCUNE jambe n'est publiée. Dès qu'une l'est (NAVN : 124,8 M$ de
    long terme, la part courante absente), la raison nomme le poste qui manque,
    comme le bloc « dette au bilan » du même payload (`docs/phase0/cout-dette-raison.md`).
    Le taux reste `null` : on ne devine pas une jambe."""
    for detail in (detail_end, detail_begin):
        if detail["long_term_debt"] is not None or detail["current_debt"] is not None:
            return detail["current_debt_reason"] or REASON_NO_DEBT
        if detail["current_debt_reason"] == "current_debt_components_without_total":
            return detail["current_debt_reason"]
    return REASON_NO_DEBT


def _cost_of_debt_one_year(series: qs._Series, year: int) -> dict[str, Any]:
    """Le taux effectif d'UN exercice précis.

    Dette MOYENNE et non dette de clôture : les intérêts sont un flux de
    l'exercice, la dette de clôture un instantané de sa fin. Une société qui se
    désendette en décembre afficherait un coût de la dette absurde sur un
    dénominateur de clôture. Si le bilan d'ouverture manque, on retombe sur la
    clôture SEULE et la base le dit (`average_of_two_year_ends` /
    `closing_balance_only`).
    """
    interest = _f(series.value("interest_expense", year))
    debt_end, detail_end = total_debt(series, year)
    debt_begin, detail_begin = total_debt(series, year - 1)
    extra = {
        "interest_expense": interest,
        "debt_end": debt_end,
        "debt_begin": debt_begin,
        "debt_end_detail": detail_end,
        "average_debt": None,
        "debt_basis": None,
        "formula": "interest_expense / average(total_debt[t-1], total_debt[t])",
    }
    if interest is None:
        return term(None, reason=REASON_NO_INTEREST, **extra)
    if debt_end is None and debt_begin is None:
        return term(None, reason=_no_debt_reason(detail_end, detail_begin), **extra)
    if debt_begin is None or debt_end is None:
        average = debt_end if debt_end is not None else debt_begin
        basis = "closing_balance_only"
    else:
        average = (debt_begin + debt_end) / 2.0
        basis = "average_of_two_year_ends"
    extra["average_debt"] = average
    extra["debt_basis"] = basis
    if average is None or average <= 0:
        return term(None, status=UNDEFINED, reason=REASON_ZERO_DEBT, **extra)
    rate = interest / average
    if rate > COST_OF_DEBT_CEILING:
        return term(None, status=UNDEFINED, reason=REASON_KD_CEILING,
                    rejected_rate=rate, ceiling=COST_OF_DEBT_CEILING, **extra)
    return term(rate, **extra)


# Profondeur de repli du coût de la dette, en exercices. Trois, et la raison
# est mesurable : entre 2021 et 2023 le taux directeur américain est passé de
# 0 à plus de 5 %, donc un taux emprunté à un exercice plus ancien a traversé
# un cycle de taux entier et ne décrit plus le même instrument. En deçà, le
# taux reste celui de la dette de l'émetteur, et son ÂGE est servi.
COST_OF_DEBT_MAX_LOOKBACK_YEARS = 3


def cost_of_debt_effective(series: qs._Series, year: int) -> dict[str, Any]:
    """Charges d'intérêts / dette moyenne, à l'exercice de référence ou juste avant.

    **Le repli sur un exercice antérieur existe parce qu'un émetteur peut
    cesser de TAGUER une charge qu'il paie toujours.** Mesuré sur AAPL : la
    chaîne `interest_expense` s'arrête à FY2023 (3 933 M$) alors que la dette
    long terme dépasse 85 Md$ en FY2025 — Apple a fondu la charge dans
    « Other income/(expense), net ». Servir `null` là serait dire « Apple n'a
    pas de coût de la dette », ce qui est faux ; servir le taux de 2023 en
    disant que c'est celui de 2023 est exact et utile. `fiscal_year_used` et
    `years_before_reference` sont TOUJOURS dans la réponse.

    Au-delà de `COST_OF_DEBT_MAX_LOOKBACK_YEARS`, `null` et la raison.

    `interest_expense` absent de toute la série → `null`. C'est le cas de RIO :
    `xbrl_facts` écarte délibérément l'IFRS `FinanceCosts`, plus large que la
    charge d'intérêts (SAP 2025 : 1 377 contre 492 M€), et aucun autre tag ne
    le remplace. **Aucun repli sur un rendement de marché** : une référence
    Moody's est le coût d'une SIGNATURE, pas celui de CETTE dette, et la
    substituer en silence ferait passer une hypothèse pour une mesure.
    """
    reference = _cost_of_debt_one_year(series, year)
    reference.update(fiscal_year_used=year, years_before_reference=0,
                     lookback_limit_years=COST_OF_DEBT_MAX_LOOKBACK_YEARS)
    if reference["value"] is not None or reference["reason"] != REASON_NO_INTEREST:
        return reference
    refused = None
    for back in range(1, COST_OF_DEBT_MAX_LOOKBACK_YEARS + 1):
        candidate = _cost_of_debt_one_year(series, year - back)
        if candidate["reason"] == REASON_KD_CEILING and refused is None:
            refused = {**candidate, "fiscal_year_used": year - back, "years_before_reference": back,
                       "lookback_limit_years": COST_OF_DEBT_MAX_LOOKBACK_YEARS}
        if candidate["value"] is not None:
            candidate.update(
                fiscal_year_used=year - back,
                years_before_reference=back,
                lookback_limit_years=COST_OF_DEBT_MAX_LOOKBACK_YEARS,
                note=(
                    f"Charge d'intérêts non taguée à l'exercice {year} : taux mesuré "
                    f"sur l'exercice {year - back}, le plus récent qui en porte une. "
                    "L'âge est servi, jamais masqué."
                ),
            )
            return candidate
    if refused is not None:
        return refused
    reference["reason"] = "interest_expense_not_reported_within_lookback"
    return reference


def wacc(
    ke: float | None,
    kd: float | None,
    tax_rate: float | None,
    equity_value: float | None,
    debt_value: float | None,
) -> dict[str, Any]:
    """`WACC = E/(D+E)·ke + D/(D+E)·kd·(1−t)`, poids par valeur.

    Poids des fonds propres à la VALEUR DE MARCHÉ (cours × actions), poids de
    la dette à la VALEUR COMPTABLE : c'est la convention praticienne, et elle
    est servie plutôt que supposée. Une valeur de marché de la dette
    demanderait un prix d'obligation par ligne, que nous n'avons pas — et la
    supposer égale au nominal, ce qu'on ferait implicitement, est justement ce
    que fait la valeur comptable, en le disant.

    Une dette **publiée nulle** (`0.0`) n'est pas un cas d'échec : poids de la
    dette nul, `WACC = ke`. Une dette **inconnue** (`None`) n'est pas une dette
    nulle : `null` et `book_value_of_debt` dans `missing_inputs`. D34-0 a mesuré
    3 979 émetteurs sur 5 906 servis à poids nul par l'ancien `or 0.0`, dont
    2 022 publiant une dette sous un autre tag ; la règle « zéro sans indice »
    en gardait 20,4 % à tort (docs/phase0/wacc-dette-inconnue.md).
    """
    formula = "E/(D+E)*ke + D/(D+E)*kd*(1-t)"
    missing = [n for n, v in (("cost_of_equity", ke), ("market_value_of_equity", equity_value),
                              ("book_value_of_debt", debt_value))
               if v is None]
    if missing:
        return term(None, reason=None, missing_inputs=missing, formula=formula,
                     weight_equity=None, weight_debt=None)
    debt = debt_value
    if debt > 0 and (kd is None or tax_rate is None):
        return term(
            None, reason=None, formula=formula, weight_equity=None, weight_debt=None,
            missing_inputs=[n for n, v in (("cost_of_debt", kd), ("tax_rate", tax_rate))
                            if v is None],
        )
    total = equity_value + debt
    if total <= 0:
        return term(None, status=UNDEFINED, reason="non_positive_enterprise_capital",
                     formula=formula, weight_equity=None, weight_debt=None)
    we = equity_value / total
    wd = debt / total
    value = we * ke + (wd * kd * (1.0 - tax_rate) if debt > 0 else 0.0)
    return term(value, missing_inputs=[], formula=formula,
                 weight_equity=we, weight_debt=wd)


# ---------------------------------------------------------------------------
# DCF inversé — la lecture par défaut
# ---------------------------------------------------------------------------


def present_value(
    base_flow: float, growth: float, horizon: int, discount: float, terminal_growth: float
) -> float | None:
    """Valeur d'entreprise d'un flux qui croît à `growth` puis à `terminal_growth`.

    Croissance CONSTANTE sur la période explicite, puis perpétuité — la
    convention du DCF inversé, et celle qui rend le résultat lisible : « le
    marché suppose X % par an pendant N ans ». Un profil qui s'estompe
    donnerait un nombre qu'on ne saurait pas nommer.
    """
    if discount <= terminal_growth:
        return None
    total = 0.0
    flow = base_flow
    for period in range(1, horizon + 1):
        flow = flow * (1.0 + growth)
        total += flow / (1.0 + discount) ** period
    terminal = flow * (1.0 + terminal_growth) / (discount - terminal_growth)
    return total + terminal / (1.0 + discount) ** horizon


def implied_growth(
    enterprise_value: float,
    base_flow: float,
    horizon: int,
    discount: float,
    terminal_growth: float,
) -> dict[str, Any]:
    """Croissance que le cours suppose, par BISSECTION.

    La valeur actuelle est strictement croissante en `g` dès que `base_flow > 0`
    et `discount > terminal_growth` : la bissection converge donc sans dérivée
    et sans dépendance, comme le solveur XIRR du dépôt. Hors bornes de
    recherche, on sert `null` et la raison — une borne rendue comme résultat
    serait un chiffre fabriqué.
    """
    extra = {
        "method": "bissection sur la valeur actuelle, bornes [-50 % ; +100 %]",
        "search_bracket": [IMPLIED_GROWTH_MIN, IMPLIED_GROWTH_MAX],
        "growth_pattern": "constant_over_explicit_period",
    }
    if base_flow is None or base_flow <= 0:
        return term(None, status=UNDEFINED, reason=REASON_NEGATIVE_FCFF, **extra)
    if discount is None or discount <= terminal_growth:
        return term(None, status=UNDEFINED, reason=REASON_G_OVER_WACC, **extra)
    if enterprise_value is None or enterprise_value <= 0:
        return term(None, status=UNDEFINED, reason="non_positive_market_enterprise_value",
                     **extra)

    def gap(g: float) -> float:
        pv = present_value(base_flow, g, horizon, discount, terminal_growth)
        return float("nan") if pv is None else pv - enterprise_value

    low, high = IMPLIED_GROWTH_MIN, IMPLIED_GROWTH_MAX
    f_low, f_high = gap(low), gap(high)
    if f_low != f_low or f_high != f_high or f_low * f_high > 0:
        return term(None, status=UNDEFINED, reason=REASON_OUT_OF_BRACKET, **extra)
    for _ in range(BISECTION_ITERATIONS):
        mid = (low + high) / 2.0
        f_mid = gap(mid)
        if abs(f_mid) < BISECTION_TOLERANCE * max(abs(enterprise_value), 1.0):
            return term(mid, **extra)
        if f_low * f_mid <= 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid
    return term((low + high) / 2.0, **extra)


def growth_history(
    series: qs._Series,
    years: list[int],
    tax_rate: float | None,
    *,
    include_working_capital: bool = False,
) -> dict[str, Any]:
    """Croissance RÉELLEMENT observée du chiffre d'affaires et du flux libre.

    C'est la moitié utile du DCF inversé : une croissance implicite de 12 %
    ne dit rien seule, elle dit quelque chose à côté des 4 % que la société a
    faits sur dix ans. Le taux d'impôt de l'exercice de référence est appliqué
    à toute la série de FCFF — un FCFF historique recalculé avec le taux de
    CHAQUE exercice mélangerait un effet fiscal et un effet d'exploitation dans
    une même pente.

    **La série suit la MÊME définition de flux que le flux de base**, ΔBFR
    compris ou non. C'est l'argument qui a écarté l'inclusion par défaut :
    comparer une croissance implicite ΔBFR inclus à un CAGR qui ne peut pas
    l'inclure ferait un écart en points entre deux grandeurs différentes. Un
    exercice sans ΔBFR rend donc son FCFF `null`, et le CAGR dont une borne
    manque est `null` à son tour — honnêtement, et non sur la définition
    d'à côté.
    """
    revenue_by_year = {y: _f(series.value("revenues", y)) for y in years}
    fcff_by_year: dict[int, float | None] = {}
    for y in years:
        ebit = _f(series.value("operating_income", y))
        da = _f(series.value("depreciation_amortization", y))
        capex = _f(series.value("capex", y))
        if ebit is None or da is None or capex is None or tax_rate is None:
            fcff_by_year[y] = None
            continue
        flow = ebit * (1.0 - tax_rate) + da - capex
        if include_working_capital:
            delta = working_capital_change(series, y)["value"]
            flow = None if delta is None else flow - delta
        fcff_by_year[y] = flow

    def _cagrs(values: dict[int, float | None]) -> dict[str, Any]:
        if not years:
            return {f"{h}y": None for h in HISTORY_HORIZONS_YEARS}
        latest = max(years)
        out: dict[str, Any] = {}
        for horizon in HISTORY_HORIZONS_YEARS:
            start = latest - horizon
            out[f"{horizon}y"] = _round(
                cagr(values.get(start), values.get(latest), horizon), 6
            )
        return out

    return {
        "reference_year": max(years) if years else None,
        "years_available": len(years),
        "revenue_cagr": _cagrs(revenue_by_year),
        "free_cash_flow_cagr": _cagrs(fcff_by_year),
        "revenues": {str(y): revenue_by_year[y] for y in sorted(years, reverse=True)},
        "free_cash_flow": {str(y): fcff_by_year[y] for y in sorted(years, reverse=True)},
        "tax_rate_applied_to_history": tax_rate,
        "flow_definition": FLOW_INCLUDING_WC if include_working_capital else FLOW_EXCLUDING_WC,
        "working_capital_coverage": working_capital_coverage(series, years),
        "note": (
            "CAGR sur les exercices publiés ; `null` quand la base ou l'arrivée est "
            "négative ou nulle — une croissance composée n'y est pas définie. "
            "`flow_definition` dit si le ΔBFR est dans la série ; quand il y est, "
            "un exercice sans ΔBFR rend son flux `null` plutôt que de revenir à "
            "l'autre définition."
        ),
    }


# ---------------------------------------------------------------------------
# DCF direct FCFF — trois scénarios dont les hypothèses sont servies
# ---------------------------------------------------------------------------


def scenario_assumptions(
    series: qs._Series,
    year: int,
    years: list[int],
    terminal_growth: float,
    overrides: dict[str, float | None] | None = None,
    *,
    include_working_capital: bool = False,
) -> dict[str, dict[str, Any]]:
    """Les hypothèses des trois scénarios, DÉRIVÉES DE L'HISTOIRE et servies.

    - **croissance** : le CAGR du chiffre d'affaires sur 5 ans (ou la plus
      longue période disponible) ; bas et haut à ∓3 points ;
    - **marge opérationnelle** : celle de l'exercice de référence ; ∓2 points ;
    - **capex / chiffre d'affaires** : la moyenne des cinq derniers exercices
      publiés — un capex d'une seule année est un événement, pas un régime ;
      le scénario BAS porte le capex le PLUS haut (+1 point) ;
    - **D&A / chiffre d'affaires** : celui de l'exercice de référence, identique
      dans les trois scénarios ; ce n'est pas la variable qui fait le débat ;
    - **ΔBFR / chiffre d'affaires** (seulement si le ΔBFR est demandé dans le
      flux) : la MOYENNE des cinq derniers exercices, identique dans les trois
      scénarios. La moyenne et non l'exercice de référence, et c'est mesuré
      (`docs/phase0/working-capital-univers.md`) : sur 613 émetteurs portant au
      moins trois rapports ΔBFR/chiffre d'affaires dans cette même fenêtre de
      cinq exercices, le ΔBFR de l'exercice de référence n'a le même signe que
      la moyenne que **69,7 %** du temps, et son rapport à la moyenne a une
      médiane de 0,689 pour un Q1 de −0,21 et un Q3 de 1,66. **Un ΔBFR d'un
      seul exercice est un
      événement, pas un régime** — exactement l'argument du capex moyen.
      Identique dans les trois scénarios pour la même raison : un signe
      instable ne fabrique pas une fourchette ;
    - **croissance perpétuelle** : le paramètre, identique dans les trois.

    Aucun écrêtage d'absurdité : un CAGR de +80 % sort tel quel, comme les Z″ à
    −5 000 000 de `/quality`. C'est la grille de sensibilité qui le rend
    lisible, pas un plafond arbitraire qui le cacherait.
    """
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    revenue = _f(series.value("revenues", year))
    ebit = _f(series.value("operating_income", year))
    da = _f(series.value("depreciation_amortization", year))

    horizon = 5 if (year - 5) in years else (max(years) - min(years) if len(years) > 1 else 0)
    base_growth = cagr(
        _f(series.value("revenues", year - horizon)) if horizon else None, revenue, horizon
    )

    margin = None if (ebit is None or not revenue) else ebit / revenue
    da_ratio = None if (da is None or not revenue) else da / revenue

    ratios = []
    wc_ratios = []
    for y in sorted(years, reverse=True)[:5]:
        rev_y = _f(series.value("revenues", y))
        capex_y = _f(series.value("capex", y))
        if rev_y and capex_y is not None and rev_y > 0:
            ratios.append(capex_y / rev_y)
        if include_working_capital and rev_y and rev_y > 0:
            delta_y = working_capital_change(series, y)["value"]
            if delta_y is not None:
                wc_ratios.append(delta_y / rev_y)
    capex_ratio = sum(ratios) / len(ratios) if ratios else None
    wc_ratio = sum(wc_ratios) / len(wc_ratios) if wc_ratios else None

    growth = overrides.get("revenue_growth", base_growth)
    margin = overrides.get("operating_margin", margin)
    capex_ratio = overrides.get("capex_pct_of_revenue", capex_ratio)
    wc_ratio = overrides.get("working_capital_pct_of_revenue", wc_ratio)
    overridden = sorted(overrides)

    def _shift(value: float | None, points: float) -> float | None:
        return None if value is None else value + points / 100.0

    def _shift_capex(value: float | None, points: float) -> float | None:
        """Même décalage, **plancher à zéro**.

        Ce n'est pas un écrêtage d'absurdité : un capex négatif n'est pas un
        capex faible, c'est un encaissement, et la formule le compterait comme
        une ressource. Le cas se produit dès que le ratio historique est sous
        un point. EOG en était l'exemple — 0,98 % du chiffre d'affaires, donc
        −0,02 % dans le scénario haut — mais pour une mauvaise raison : son
        capex ne portait que les acquisitions de gisements. La v7 d'`xbrl_facts`
        l'a corrigé (21,9 %), et le plancher reste : les émetteurs dont le
        capex est réellement négligeable, eux, n'ont pas disparu.
        """
        shifted = _shift(value, points)
        return None if shifted is None else max(shifted, 0.0)

    scenarios = {
        "low": (-SCENARIO_GROWTH_SPREAD_PP, -SCENARIO_MARGIN_SPREAD_PP, +SCENARIO_CAPEX_SPREAD_PP),
        "central": (0.0, 0.0, 0.0),
        "high": (+SCENARIO_GROWTH_SPREAD_PP, +SCENARIO_MARGIN_SPREAD_PP, -SCENARIO_CAPEX_SPREAD_PP),
    }
    return {
        name: {
            "revenue_growth": _shift(growth, dg),
            "operating_margin": _shift(margin, dm),
            "capex_pct_of_revenue": _shift_capex(capex_ratio, dc),
            "da_pct_of_revenue": da_ratio,
            "working_capital_pct_of_revenue": wc_ratio,
            "working_capital_years_used": len(wc_ratios),
            "flow_definition": FLOW_INCLUDING_WC if include_working_capital else FLOW_EXCLUDING_WC,
            "terminal_growth": terminal_growth,
            "base_revenue": revenue,
            "base_fiscal_year": year,
            "overridden_by_caller": overridden,
        }
        for name, (dg, dm, dc) in scenarios.items()
    }


def currency_refusal(
    price_currency: str | None, value_currency: str | None
) -> str | None:
    """Nom du refus de la comparaison valeur ↔ cours, ou `None` si elle est licite.

    `value_currency` est la devise de PUBLICATION des comptes (celle de la
    valeur par action), `price_currency` celle de COTATION. La marge de
    sécurité les divise : si elles diffèrent, le quotient n'a pas d'unité.

    **Deux refus distincts, et ce n'est pas un détail de nommage** :

    - `REASON_MINOR_UNIT` quand la cotation est une SOUS-UNITÉ de la devise de
      publication (`GBp` contre `GBP`) : il manque une division par cent,
      facteur constant et connu, aucun taux ni aucune date ;
    - `REASON_CURRENCY` dans tous les autres cas de divergence : il manque un
      taux de change DATÉ et SOURCÉ (cf. `docs/devise-dcf.md` D1 — taux moyen
      de l'exercice pour les flux, taux de clôture pour les positions, taux du
      jour pour un cours).

    Une sous-unité d'une AUTRE devise (`GBp` contre `USD`) rend
    `REASON_CURRENCY` : il y faut les deux opérations, et celle qui bloque est
    le taux. Une devise inconnue d'un côté rend aussi `REASON_CURRENCY` — la
    licéité de la comparaison n'est alors pas démontrée, et c'est déjà la
    lecture de `capital_structure`.

    **Aucune conversion n'est faite ici.** Ce module nomme le refus ; il ne
    divise pas par cent et ne lit aucun taux (`docs/devise-dcf.md` D3 : ce lot
    livre la garde, parce qu'aucun émetteur ne serait débloqué par une
    conversion tant que le ratio ADR est inconnu).
    """
    if price_currency is None or value_currency is None:
        return REASON_CURRENCY
    if price_currency == value_currency:
        return None
    if MINOR_UNIT_PARENT.get(price_currency) == value_currency:
        return REASON_MINOR_UNIT
    return REASON_CURRENCY


def run_scenario(
    assumptions: dict[str, Any],
    horizon: int,
    discount: float | None,
    net_debt: float | None,
    shares: float | None,
    price: float | None,
    *,
    value_currency: str | None,
    price_currency: str | None,
) -> dict[str, Any]:
    """Valeur d'entreprise, valeur des fonds propres, valeur par action.

    `FCFF_t = CA_t × [marge×(1−t) + D&A/CA − capex/CA (− ΔBFR/CA)]`, avec le
    taux d'impôt déjà porté par `margin_after_tax` et le dernier terme seulement
    si `flow_definition` le demande. La valeur des fonds propres retranche la
    dette NETTE (dette financière − trésorerie), et la valeur par action la
    divise par les actions diluées ramenées dans la base d'aujourd'hui.

    **Les DEUX devises sont des paramètres obligatoires**, et pas par
    coquetterie : `value_per_share` sort en devise de PUBLICATION et `price`
    arrive en devise de COTATION. Les diviser sans vérifier qu'elles
    concordent rendrait un `margin_of_safety_pct` sans unité — jusqu'à 15,81 %
    d'écart mesuré entre taux candidats sur un exercice
    (`docs/phase0/devise-dcf.md` M5.2). Le refus du dépôt était INDIRECT :
    devise divergente → capitalisation `undefined` → WACC `null` → tout
    `null`, alors que `price` et `shares` sont remplis MÊME SUR CE REFUS
    (`capital_structure`, dict `cap_extra`). Qui lèvera le verrou du ratio ADR
    aurait donc obtenu un chiffre faux ; la garde est ici, nommée, et ne
    dépend plus d'aucun effet de bord.

    `value_per_share` reste SERVI dans tous les cas : il est juste, dans sa
    devise, et cette devise est maintenant dite (`value_per_share_currency`).
    Seule la comparaison au cours est refusée, avec sa raison
    (`margin_of_safety_reason` — cf. `currency_refusal` pour la disjonction
    sous-unité / change).

    `margin_of_safety_reason` ne nomme que ce qui est PROPRE à la marge de
    sécurité : l'absence de cours d'abord, la devise ensuite — la même
    précédence que `capital_structure`, parce que sans cours il n'y a pas de
    devise de cotation à comparer. Quand le scénario entier manque d'un
    ingrédient (pas de WACC, pas d'actions), ce sont `status`, `reason` et
    `missing_inputs` du scénario qui le disent, et ce champ reste à la raison
    de devise s'il y en a une, sinon à `None`.
    """
    # La devise se tranche AVANT tout calcul : c'est une propriété des unités,
    # pas du résultat, et elle vaut donc même sur les chemins de refus.
    #
    # PRÉCÉDENCE, et elle est celle de `capital_structure`, pas une autre :
    # l'absence de COURS passe devant la devise. Sans cours, il n'y a pas de
    # devise de cotation à comparer — `market` non chargé rend `price` ET
    # `quote_currency` à `None` — et servir là un refus de devise nommerait un
    # défaut d'unité là où il n'y a qu'une donnée manquante.
    if price is None or price <= 0:
        mos_reason = REASON_NO_PRICE
    else:
        mos_reason = currency_refusal(price_currency, value_currency)
    revenue = assumptions.get("base_revenue")
    growth = assumptions.get("revenue_growth")
    margin_after_tax = assumptions.get("margin_after_tax")
    da_ratio = assumptions.get("da_pct_of_revenue")
    capex_ratio = assumptions.get("capex_pct_of_revenue")
    terminal = assumptions.get("terminal_growth")
    # Le ΔBFR n'entre dans le flux unitaire que si la définition le demande, et
    # il est alors EXIGÉ : sans lui, le scénario retomberait en silence sur
    # l'autre définition tout en portant son nom.
    wants_wc = assumptions.get("flow_definition") == FLOW_INCLUDING_WC
    wc_ratio = assumptions.get("working_capital_pct_of_revenue")
    required = [
        ("base_revenue", revenue),
        ("revenue_growth", growth),
        ("margin_after_tax", margin_after_tax),
        ("da_pct_of_revenue", da_ratio),
        ("capex_pct_of_revenue", capex_ratio),
        ("wacc", discount),
    ]
    if wants_wc:
        required.append(("working_capital_pct_of_revenue", wc_ratio))
    missing = [name for name, value in required if value is None]
    empty = {
        "enterprise_value": None,
        "equity_value": None,
        "value_per_share": None,
        # La valeur par action NOMME sa devise, et le cours la sienne. Une
        # valeur par action sans son unité est inutilisable — c'est la classe
        # de défaut de « la capitalisation servie sans unité », déjà payée deux
        # fois dans ce dépôt.
        "value_per_share_currency": value_currency,
        "price": price,
        "price_currency": price_currency,
        "margin_of_safety_pct": None,
        "margin_of_safety_reason": mos_reason,
        "base_free_cash_flow": None,
    }
    if missing:
        return term(None, reason=None, missing_inputs=missing, **empty)
    if discount <= terminal:
        return term(None, status=UNDEFINED, reason=REASON_G_OVER_WACC,
                     missing_inputs=[], **empty)
    unit = margin_after_tax + da_ratio - capex_ratio - (wc_ratio if wants_wc else 0.0)
    base_flow = revenue * unit
    ev = present_value(base_flow, growth, horizon, discount, terminal)
    if ev is None:
        return term(None, status=UNDEFINED, reason=REASON_G_OVER_WACC,
                     missing_inputs=[], **empty)
    filled = {**empty, "enterprise_value": ev, "base_free_cash_flow": base_flow}
    if net_debt is None:
        return term(None, reason=None, missing_inputs=["net_debt"], **filled)
    equity = ev - net_debt
    filled["equity_value"] = equity
    if shares is None or shares <= 0:
        return term(None, reason=REASON_NO_SHARES, missing_inputs=[], **filled)
    per_share = equity / shares
    filled["value_per_share"] = per_share
    # LA GARDE. `per_share` est en devise de PUBLICATION, `price` en devise de
    # COTATION : sans `mos_reason is None`, ce quotient n'aurait pas d'unité.
    if mos_reason is None:
        filled["margin_of_safety_pct"] = (per_share / price - 1.0) * 100.0
    return term(per_share, missing_inputs=[], **filled)


# ---------------------------------------------------------------------------
# Sensibilité — règle 2
# ---------------------------------------------------------------------------


def sensitivity_grid(
    *,
    risk_free: float | None,
    beta: float | None,
    premium: float | None,
    kd: float | None,
    tax_rate: float | None,
    equity_value: float | None,
    debt_value: float | None,
    market_enterprise_value: float | None,
    base_flow: float | None,
    horizon: int,
    terminal_growth: float,
    central_assumptions: dict[str, Any] | None,
    net_debt: float | None,
    shares: float | None,
    price: float | None,
    value_currency: str | None,
    price_currency: str | None,
) -> dict[str, Any]:
    """Grille 3×3 : ±1 point de prime de risque × ±1 point de croissance perpétuelle.

    Chaque cellule refait le WACC, la croissance implicite et la valeur par
    action du scénario central. C'est la règle 2 du chantier : **une valeur
    sans sa sensibilité n'est pas servie**. Le coût est nul — neuf
    actualisations sur une poignée de flottants, aucun appel réseau.
    """
    step = SENSITIVITY_STEP_PP / 100.0
    cells: list[dict[str, Any]] = []
    for d_erp in (-step, 0.0, step):
        for d_g in (-step, 0.0, step):
            erp = None if premium is None else max(premium + d_erp, 0.0)
            g_term = terminal_growth + d_g
            ke = cost_of_equity(risk_free, beta, erp)["value"]
            w = wacc(ke, kd, tax_rate, equity_value, debt_value)["value"]
            implied = (
                implied_growth(market_enterprise_value, base_flow, horizon, w, g_term)["value"]
                if (w is not None and market_enterprise_value is not None
                    and base_flow is not None)
                else None
            )
            per_share = None
            if central_assumptions is not None:
                per_share = run_scenario(
                    {**central_assumptions, "terminal_growth": g_term},
                    horizon, w, net_debt, shares, price,
                    value_currency=value_currency, price_currency=price_currency,
                )["value"]
            cells.append({
                "equity_risk_premium_delta_pp": round(d_erp * 100, 6),
                "terminal_growth_delta_pp": round(d_g * 100, 6),
                "equity_risk_premium": _round(erp),
                "terminal_growth": _round(g_term),
                "wacc": _round(w),
                "implied_growth": _round(implied),
                "value_per_share": _round(per_share, 4),
            })
    return {
        "step_pp": SENSITIVITY_STEP_PP,
        "axes": ["equity_risk_premium", "terminal_growth"],
        "scenario": "central",
        "note": (
            "Chaque cellule est le modèle complet refait avec la prime et la "
            "croissance perpétuelle de la cellule. Une conclusion qui change de "
            "sens d'une cellule à l'autre dépend de l'hypothèse."
        ),
        "cells": cells,
    }


# ---------------------------------------------------------------------------
# Assemblage
# ---------------------------------------------------------------------------


def premium_block(override: float | None) -> dict[str, Any]:
    """La prime servie, avec sa provenance COMPLÈTE — surchargée ou non.

    Une prime surchargée par l'appelant garde la constante sous
    `default_assumption` : la réponse doit rester relisible par quelqu'un qui
    ne connaît pas l'appel qui l'a produite.
    """
    ref = dict(EQUITY_RISK_PREMIUM)
    published = ref.pop("value")
    as_of = date.fromisoformat(ref["as_of"])
    age = (date.today() - as_of).days
    base = {
        **ref,
        "age_days": age,
        "stale": age > ERP_STALE_AFTER_DAYS,
        "stale_after_days": ERP_STALE_AFTER_DAYS,
    }
    if override is None:
        return term(published, status=ASSUMPTION, source="damodaran",
                    overridden=False, **base)
    return term(
        override,
        status=ASSUMPTION,
        source="caller",
        overridden=True,
        default_assumption={"value": published, **base},
        note="Prime imposée par l'appelant ; la source par défaut est conservée ci-dessous.",
    )


def terminal_growth_block(requested: float | None, risk_free: float | None) -> dict[str, Any]:
    """La croissance perpétuelle servie, PLAFONNÉE par le taux sans risque.

    Le plafond n'est pas une précaution de style : au-delà du taux souverain
    long, la perpétuité fait croître l'entreprise plus vite que l'économie qui
    la porte, indéfiniment. Le plafonnement est SERVI, jamais silencieux.
    """
    asked = TERMINAL_GROWTH_DEFAULT if requested is None else requested
    capped = False
    value = asked
    if risk_free is not None and asked > risk_free:
        value, capped = risk_free, True
    return term(
        value,
        status=ASSUMPTION,
        source="caller" if requested is not None else "default",
        requested=asked,
        default=TERMINAL_GROWTH_DEFAULT,
        capped_by_risk_free=capped,
        risk_free_cap=risk_free,
        rule=(
            "croissance perpétuelle plafonnée par le taux sans risque servi ; "
            f"défaut {TERMINAL_GROWTH_DEFAULT:.1%}, l'inflation de long terme "
            "visée par la Fed et la BCE"
        ),
    )


def risk_free_block(currency: str | None, rates: dict[str, Any] | None) -> dict[str, Any]:
    """Le taux sans risque de la devise des COMPTES, nommé, daté et sourcé."""
    spec = RISK_FREE_BY_CURRENCY.get((currency or "").upper())
    rule = (
        "souverain 10 ans de la devise de présentation des comptes ; "
        "USD : Trésor US, EUR : Bund allemand, titres fédéraux cotés à 9-10 ans "
        "(la zone euro n'a pas d'émetteur unique)"
    )
    if spec is None:
        return term(None, reason=REASON_NO_RISK_FREE, currency=currency,
                     series_id=None, rule=rule,
                     supported_currencies=sorted(RISK_FREE_BY_CURRENCY))
    observed = (rates or {}).get(spec["series_id"])
    extra = {
        "currency": (currency or "").upper(),
        "series_id": spec["series_id"],
        "label": spec["label"],
        "source": spec["provider"],
        "frequency": spec["frequency"],
        "rule": rule,
    }
    if observed is None or observed.get("value") is None:
        return term(None, reason="rate_source_unavailable", observation_date=None, **extra)
    # FRED et la Bundesbank servent les taux en POURCENTS ; tout ce module
    # travaille en fractions.
    return term(
        float(observed["value"]) / 100.0,
        observation_date=observed.get("date"),
        value_percent=float(observed["value"]),
        **extra,
    )


def market_reference_block(rates: dict[str, Any] | None) -> dict[str, Any]:
    """Rendements Moody's Baa/Aaa, servis À CÔTÉ du coût de la dette mesuré."""
    out: dict[str, Any] = {
        "note": (
            "Rendements d'indices d'obligations NOTÉES, pas le coût de la dette de "
            "cet émetteur. Servis pour recoupement : un taux effectif très loin de "
            "la fourchette Aaa-Baa signale en général une dette non publiée, une "
            "charge d'intérêts capitalisée, ou un exercice à dette très mobile."
        ),
        "source": "fred",
    }
    for key, spec in COST_OF_DEBT_REFERENCES.items():
        observed = (rates or {}).get(spec["series_id"])
        value = None if observed is None else observed.get("value")
        out[key] = {
            "value": None if value is None else float(value) / 100.0,
            "series_id": spec["series_id"],
            "label": spec["label"],
            "observation_date": None if observed is None else observed.get("date"),
        }
    return out


def _debt_position(effective: float | None, reference: dict[str, Any]) -> str | None:
    """Position DESCRIPTIVE du taux effectif dans la fourchette Aaa-Baa.

    Vocabulaire descriptif, jamais un jugement — même doctrine que les
    `*_reference_threshold` de `/quality`.
    """
    aaa = reference.get("moodys_aaa", {}).get("value")
    baa = reference.get("moodys_baa", {}).get("value")
    if effective is None or aaa is None or baa is None:
        return None
    if effective < aaa:
        return "below_aaa_reference_yield"
    if effective > baa:
        return "above_baa_reference_yield"
    return "between_aaa_and_baa_reference_yields"


def value_creation_spread(
    series: qs._Series,
    year: int | None,
    classified: bool,
    wacc_value: float | None,
    *,
    wacc_sensitivity: dict[str, float | None] | None = None,
    currency: str | None = None,
    roic_year: int | None = None,
    roic_block: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Écart ROIC − WACC, en POINTS DE POURCENTAGE, avec ses deux bases NOMMÉES.

    Le chemin passe par ici et non par `/quality` parce que ce module tient
    déjà tout : il construit le même `qs._Series`, résout le même `year` par la
    même expression, porte la même garde `classified` et détient le WACC. Le
    ROIC n'est donc pas recopié — `qs.roic` est APPELÉ.

    **Ce qui autorise la soustraction est mesuré, pas supposé.** Les deux
    jambes écrêtent le MÊME taux d'impôt effectif aux MÊMES bornes :
    `effective_tax_rate` refait le calcul de la ligne `roic` et importe
    `TAX_RATE_FLOOR` / `TAX_RATE_CAP` de `quality_scores`, avec le même refus
    sur un résultat avant impôt négatif. Sur les quatre émetteurs du panel de
    référence qui portent les deux grandeurs, le taux est identique au dernier
    chiffre, l'exercice est identique et la devise est identique — et la garde
    du bilan non classé sort `not_applicable` DES DEUX CÔTÉS.

    **Ce qui ne l'autorise pas est étiqueté, pas corrigé** (`bases`) : un
    capital investi COMPTABLE de clôture contre des fonds propres à la VALEUR
    DE MARCHÉ, et un rendement d'exercice ÉCOULÉ contre un coût SPOT.

    **La couverture est plafonnée, et elle est SERVIE** : 28,6 % du panel de
    référence portent l'écart. Elle est structurellement nulle hors US, parce
    que `/quality` est sorti de la gate US et que ce module ne l'est pas — un
    écran hors US doit donc afficher la RAISON, jamais un tiret nu. Mesure :
    docs/phase0/roic-wacc-spread.md.

    Trois refus nommés et disjoints, et leur PRÉCÉDENCE est un champ
    (`reason_precedence`) parce que plusieurs peuvent s'appliquer ensemble :
    `roic_unavailable`, `wacc_unavailable`, `fiscal_year_mismatch`.

    **Honnêteté sur la portée de `fiscal_year_mismatch`** : appelé depuis
    `build_cost_of_capital`, `roic_year` VAUT `year`, donc la garde ne filtre
    rien — c'est un TRIPWIRE, pas un filtre. Les deux endpoints résolvent
    aujourd'hui leur exercice avec la même expression (`sorted(net_income)`
    décroissant) écrite à deux endroits ; la garde casse le jour où l'une des
    deux bouge. La divergence qu'elle ne peut PAS voir est celle des deux
    caches indépendants de `/quality` et `/cost-of-capital` : c'est pour elle
    que `roic_fiscal_year` est SERVI, afin qu'un lecteur la constate.
    """
    roic_year = year if roic_year is None else roic_year
    if roic_block is None and year is not None:
        roic_block = qs.roic(series, year, classified)
    roic_block = roic_block or {}
    roic_value = roic_block.get("value")

    sens_in = wacc_sensitivity or {}
    bases = {
        # Le champ qui NOMME les deux bases. Pas une note de bas de page : un
        # lecteur qui ne connaît pas la convention ne peut pas la déduire du
        # nombre, et c'est ce nombre-là qu'il croira sans vérifier.
        "roic": {
            "numerator": "nopat_of_the_closed_fiscal_year",
            "capital_base": "book_value_closing_balances",
            "capital_formula": (
                "stockholders_equity + long_term_debt + current_debt "
                "- cash_and_equivalents"
            ),
            "time_basis": "trailing_fiscal_year",
        },
        "wacc": {
            "equity_weight_base": "market_value",
            "debt_weight_base": "book_value",
            "time_basis": "spot",
            "spot_inputs": ["sovereign_10y_of_the_day", "quote_price_of_the_day"],
        },
        "shared": {
            "tax_rate": "effective_tax_rate_bounded_to_the_same_two_bounds",
            "tax_rate_bounds": [float(TAX_RATE_FLOOR), float(TAX_RATE_CAP)],
            "fiscal_year": year,
            "currency": currency,
            # UNE seule devise de présentation est lue, et les deux jambes la
            # lisent au même endroit (`fundamentals["currency"]`). Il n'y a donc
            # PAS de refus `currency_mismatch` ici : il serait inatteignable par
            # construction, et une raison inatteignable se lit comme une
            # garantie. La garde de devise qui mord est celle de la CONCLUSION
            # du DCF (`REASON_CURRENCY`), qui compare la devise des comptes à
            # celle du cours — pas deux devises de comptes.
            "currency_is_single_sourced": True,
        },
        "asymmetry": (
            "Un rendement comptable d'exercice clos rapporté à un coût de "
            "marché du jour. Les deux termes ne sont pas mesurés sur la même "
            "base ni à la même date."
        ),
        "asymmetry_handling": "labeled_not_corrected",
        "convention": (
            "Convention praticienne (Damodaran calcule le même écart de la "
            "même façon). Aucun des deux termes n'est retraité pour ressembler "
            "à l'autre : un capital investi réévalué au marché serait une "
            "estimation de plus, non mesurée."
        ),
    }

    base: dict[str, Any] = {
        "formula": "roic - wacc",
        "unit": VALUE_CREATION_UNIT,
        "unit_basis": VALUE_CREATION_UNIT_BASIS,
        "reason_precedence": VALUE_CREATION_REASON_PRECEDENCE,
        "fiscal_year": year,
        "roic_fiscal_year": roic_year,
        "currency": currency,
        "bases": bases,
        "note": VALUE_CREATION_NOTE,
        "measurement_doc": VALUE_CREATION_MEASUREMENT_DOC,
        "decision_doc": VALUE_CREATION_DECISION_DOC,
    }

    def served_roic() -> dict[str, Any] | None:
        if not roic_block:
            return None
        return {
            "value": roic_value,
            "status": roic_block.get("status"),
            "reason": roic_block.get("reason"),
            "nopat": roic_block.get("nopat"),
            "invested_capital": roic_block.get("invested_capital"),
            "tax_rate_effective": roic_block.get("tax_rate_effective"),
            "tax_rate_applied": roic_block.get("tax_rate_applied"),
            "tax_rate_bounded": roic_block.get("tax_rate_bounded"),
            "current_debt_basis": roic_block.get("current_debt_basis"),
            "fiscal_year": roic_year,
        }

    def sensitivity(spread_served: bool) -> dict[str, Any]:
        """L'écart à ±1 point de prime. Le ROIC n'y bouge pas d'un bit."""
        cells: dict[str, Any] = {}
        for sign in ("minus", "plus"):
            key = f"equity_risk_premium_{sign}_1pp"
            w = sens_in.get(key)
            cells[key] = {
                "wacc": w,
                "roic": roic_value if spread_served else None,
                # NON ARRONDI, délibérément : la cellule doit être la
                # différence EXACTE des deux nombres servis à côté d'elle,
                # sinon le lecteur qui refait la soustraction n'obtient pas ce
                # qu'il lit. `wacc` l'est déjà (il vient de `w_sens`), le ROIC
                # ne l'est pas, et un arrondi de la différence casserait
                # l'identité sans rien gagner à l'écran.
                "value": (
                    roic_value - w
                    if spread_served and w is not None and roic_value is not None
                    else None
                ),
            }
        return {
            "step_pp": SENSITIVITY_STEP_PP,
            "axis": "equity_risk_premium",
            # LE FAIT QUI COMPTE : toute la sensibilité de l'écart à la prime
            # vit dans la jambe WACC. Le ROIC est lu dans des comptes clos.
            "roic_invariant_to_premium": True,
            "note": (
                "Une prime plus élevée fait un coût du capital plus élevé, donc "
                "un écart plus bas, d'autant de points. Le ROIC ne dépend "
                "d'aucune hypothèse de marché et ne se déplace pas."
            ),
            **cells,
        }

    if not classified:
        # Banques et assureurs : ni ROIC ni WACC des DEUX côtés, même constante
        # et même raison que `/quality`. `missing_legs` reste vide — rien ne
        # MANQUE, le calcul est hors sujet, et confondre les deux ferait
        # chercher une donnée absente.
        return {
            **base,
            "value": None,
            "status": NOT_APPLICABLE,
            "reason": REASON_UNCLASSIFIED,
            "missing_legs": [],
            "roic": None,
            "wacc": None,
            "sensitivity": sensitivity(False),
        }

    missing_legs = [
        name for name, value in (("roic", roic_value), ("wacc", wacc_value))
        if value is None
    ]
    if missing_legs:
        reason, status = (
            REASON_NO_ROIC if "roic" in missing_legs else REASON_NO_WACC,
            MISSING_INPUTS,
        )
    elif roic_year != year:
        # `undefined` et NON `missing_inputs` : les deux jambes sont là, rien
        # ne manque — c'est la soustraction qui n'a pas de sens entre deux
        # exercices. Les deux statuts sont disjoints et mènent le lecteur à
        # deux endroits différents.
        reason, status = REASON_FISCAL_YEAR_MISMATCH, UNDEFINED
    else:
        reason, status = None, COMPUTED

    return {
        **base,
        # NON ARRONDI : `value` doit être exactement `roic - wacc` sur les deux
        # nombres que le même payload sert, au bit près. Un arrondi à six
        # décimales rendrait l'identité fausse au septième chiffre sans rien
        # gagner — ni `roic` ni `wacc` ne sont arrondis.
        "value": None if reason else roic_value - wacc_value,
        "status": status,
        "reason": reason,
        "missing_legs": missing_legs,
        "roic": served_roic(),
        "wacc": wacc_value,
        "sensitivity": sensitivity(reason is None),
    }


def build_cost_of_capital(
    symbol: str,
    fundamentals: dict[str, Any],
    market: dict[str, Any] | None,
    rates: dict[str, Any] | None,
    beta_block: dict[str, Any] | None,
    *,
    equity_risk_premium: float | None = None,
    cost_of_debt_override: float | None = None,
) -> dict[str, Any]:
    """Payload `/cost-of-capital` : chaque terme du WACC avec son origine.

    `market` : `{"status": "loaded", "price", "price_date", "quote_currency",
    "splits", "source"}` ou `{"status": "unavailable"|"not_requested",
    "reason"}`. `rates` : `{series_id: {"value", "date"}}`. `beta_block` : le
    bloc de régression déjà résolu par `valuation.load_beta`.
    """
    fundamentals = fundamentals or {}
    series = qs._Series(fundamentals)
    currency = fundamentals.get("currency")
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    years = sorted(series.values.get("net_income", {}), reverse=True)
    year = years[0] if years else None

    header = {
        "symbol": symbol.upper(),
        "entity_name": fundamentals.get("entity_name"),
        "cik": fundamentals.get("cik"),
        # Provenance du CIK — cf. `app/services/cik_resolution.py`. Une valeur
        # par action qui ne dit pas de quelle entité elle vient est
        # inutilisable. `null` hors chemin SEC.
        "cik_source": fundamentals.get("cik_source"),
        "taxonomy": fundamentals.get("taxonomy"),
        "currency": currency,
        # La devise dans laquelle le DCF CONCLUT. C'est la devise de
        # PUBLICATION des comptes, parce que la valeur par action descend du
        # FCFF, et le dire explicitement n'est pas une redite de `currency` :
        # l'en-tête portait jusqu'ici UN seul champ de devise, et rien ne
        # disait que la conclusion n'était pas dans la devise du COURS auquel
        # elle est comparée (`capital_structure.market_value_of_equity`
        # .quote_currency). Une valeur par action sans son unité est
        # inutilisable — cf. `docs/devise-dcf.md` D3.
        "value_per_share_currency": currency,
        "balance_sheet": "classified" if classified else "unclassified",
        "fiscal_year": year,
        "fiscal_period_end": period_end_of(series.concepts, year) if year else None,
        "shape_version": DCF_SHAPE_VERSION,
        "notice": NOTICE,
        "definitions_doc": FORMULA_DOC,
    }

    if not classified:
        # Banques et assureurs : bilan non classé, aucun résultat opérationnel
        # au sens GAAP, donc aucun FCFF et aucun WACC. `not_applicable`, jamais
        # un chiffre — même règle et même constante que `/quality`.
        return {
            **header,
            "status": NOT_APPLICABLE,
            "reason": REASON_UNCLASSIFIED,
            "applicability_note": (
                "Bilan non classé (banque, assureur, société d'investissement) : "
                "ni résultat opérationnel au sens GAAP, ni distinction courant / "
                "non courant. Un FCFF y serait un chiffre sans référent — la "
                "valorisation de ces émetteurs passe par des modèles de fonds "
                "propres que ce module ne sert pas."
            ),
            "risk_free_rate": None,
            "equity_risk_premium": None,
            "beta": None,
            "cost_of_equity": None,
            "cost_of_debt": None,
            "tax_rate": None,
            "capital_structure": None,
            "wacc": None,
            # Servi, et NON `None` comme ses voisins : c'est le seul refus de
            # ce payload que `/quality` partage mot pour mot, et le front doit
            # pouvoir afficher sa raison NOMMÉE sans la déduire de l'enveloppe.
            # Un tiret nu est le défaut qu'on refuse de reproduire.
            "value_creation_spread": value_creation_spread(
                series, year, False, None, currency=currency
            ),
        }
    if year is None:
        return {
            **header,
            "status": MISSING_INPUTS,
            "reason": "no_fiscal_year_with_net_income",
            "risk_free_rate": None, "equity_risk_premium": None, "beta": None,
            "cost_of_equity": None, "cost_of_debt": None, "tax_rate": None,
            "capital_structure": None, "wacc": None,
            # Aucun exercice du tout : il n'y a pas DEUX jambes dont une
            # manque, il n'y a pas de série. La raison nommée est celle de
            # l'enveloppe (`no_fiscal_year_with_net_income`) ; servir
            # `roic_unavailable` ici désignerait la mauvaise cause.
            "value_creation_spread": None,
        }

    rf = risk_free_block(currency, rates)
    erp = premium_block(equity_risk_premium)
    beta = dict(beta_block or term(None, reason=REASON_NO_BETA))
    ke = cost_of_equity(rf["value"], beta.get("value"), erp["value"])

    kd_effective = cost_of_debt_effective(series, year)
    reference = market_reference_block(rates)
    kd_effective["position_vs_reference"] = _debt_position(kd_effective["value"], reference)
    if cost_of_debt_override is not None:
        kd = term(cost_of_debt_override, status=ASSUMPTION, source="caller",
                   retained="caller_override", effective=kd_effective,
                   market_reference=reference,
                   note="Coût de la dette imposé par l'appelant ; le taux mesuré reste servi.")
    else:
        kd = term(
            kd_effective["value"],
            status=kd_effective["status"],
            reason=kd_effective["reason"],
            source="computed_from_xbrl",
            retained="effective_interest_rate",
            effective=kd_effective,
            market_reference=reference,
            note=(
                "Taux RETENU : charges d'intérêts / dette moyenne, mesuré dans les "
                "comptes. Les rendements Moody's sont servis pour recoupement et ne "
                "le remplacent JAMAIS — une référence de signature n'est pas le coût "
                "de cette dette. Sans charge d'intérêts publiée, `null` et la raison."
            ),
        )

    tax = effective_tax_rate(series, year)
    structure = capital_structure(series, year, market, currency, kd_effective)
    w = wacc(ke["value"], kd["value"], tax["value"],
             structure["market_value_of_equity"]["value"], structure["book_value_of_debt"]["value"])

    step = SENSITIVITY_STEP_PP / 100.0
    premium_value = erp["value"]
    w_sens = {
        f"equity_risk_premium_{sign}_1pp": _round(
            wacc(
                cost_of_equity(rf["value"], beta.get("value"),
                               None if premium_value is None else max(premium_value + delta, 0.0))["value"],
                kd["value"], tax["value"],
                structure["market_value_of_equity"]["value"],
                structure["book_value_of_debt"]["value"],
            )["value"]
        )
        for sign, delta in (("minus", -step), ("plus", step))
    }

    return {
        **header,
        "status": w["status"],
        "reason": w["reason"],
        "risk_free_rate": rf,
        "equity_risk_premium": erp,
        "beta": beta,
        "cost_of_equity": ke,
        "cost_of_debt": kd,
        "tax_rate": tax,
        "capital_structure": structure,
        "wacc": {**w, "sensitivity": w_sens},
        # L'écart ROIC − WACC. Il vit ICI et non dans `/quality` parce que ce
        # module tient déjà les quatre choses qu'il faut : la même série, le
        # même `year`, la même garde `classified` et le WACC. Le ROIC n'est pas
        # recopié, `qs.roic` est appelé.
        "value_creation_spread": value_creation_spread(
            series, year, classified, w["value"],
            wacc_sensitivity=w_sens, currency=currency,
        ),
    }


def capital_structure(
    series: qs._Series,
    year: int,
    market: dict[str, Any] | None,
    currency: str | None,
    debt_detail: dict[str, Any],
) -> dict[str, Any]:
    """Poids du WACC : fonds propres à la valeur de marché, dette au bilan.

    La capitalisation exige les deux mêmes conditions que l'Altman Z
    d'origine — devise de cotation = devise de présentation, déposant
    domestique — et pour les deux mêmes raisons. Elles sont servies telles
    quelles plutôt que contournées par un change : un ADR dont le ratio nous
    est inconnu ne donne pas un nombre d'actions.
    """
    market = market or {"status": "not_requested", "reason": None}
    # `_parse_splits` et pas une conversion locale : c'est le même parseur que
    # `/quality`, donc le même traitement d'une date ou d'un ratio illisible.
    # Deux conversions du même plan de splits divergeraient un jour sur le cas
    # limite sans qu'aucun test ne casse.
    shares = share_count(series, year, qs._parse_splits(market.get("splits")))
    price = _f(market.get("price")) if market.get("status") == "loaded" else None
    quote_currency = market.get("quote_currency")

    cap_extra = {
        "price": price,
        "price_date": market.get("price_date"),
        "price_source": market.get("source"),
        "quote_currency": quote_currency,
        "presentation_currency": currency,
        "shares": shares,
    }
    if market.get("status") != "loaded" or price is None:
        cap = term(None, reason=market.get("reason") or REASON_NO_PRICE, **cap_extra)
    elif quote_currency != currency:
        cap = term(None, status=UNDEFINED, reason=REASON_CURRENCY, **cap_extra)
    elif shares["value"] is None:
        cap = term(None, status=shares["status"], reason=shares["reason"], **cap_extra)
    else:
        cap = term(price * shares["value"], **cap_extra)

    debt_value, detail = total_debt(series, year)
    debt = term(
        debt_value,
        reason=None if debt_value is not None else (detail.get("current_debt_reason")
                                                    or REASON_NO_DEBT),
        basis="book_value",
        **detail,
    )
    cash = _f(series.value("cash_and_equivalents", year))
    net_debt = None if debt_value is None or cash is None else debt_value - cash
    total = None
    if cap["value"] is not None and debt_value is not None:
        total = cap["value"] + debt_value
    return {
        "market_value_of_equity": cap,
        "book_value_of_debt": debt,
        "cash_and_equivalents": term(
            cash, reason=None if cash is not None else "cash_not_reported"
        ),
        "net_debt": term(
            net_debt,
            reason=None if net_debt is not None else "net_debt_requires_debt_and_cash",
            formula="total_debt - cash_and_equivalents",
        ),
        "enterprise_capital": total,
        "weights_rule": (
            "fonds propres à la VALEUR DE MARCHÉ (cours × actions diluées), dette à "
            "la VALEUR COMPTABLE — aucun prix d'obligation disponible ici"
        ),
        "interest_expense": debt_detail.get("interest_expense"),
    }


def build_dcf(
    cost_block: dict[str, Any],
    fundamentals: dict[str, Any],
    *,
    horizon_years: int = HORIZON_DEFAULT,
    terminal_growth: float | None = None,
    scenario_overrides: dict[str, float | None] | None = None,
    include_working_capital: bool = False,
) -> dict[str, Any]:
    """Payload `/dcf` : le DCF INVERSÉ d'abord, le DCF direct ensuite.

    L'ordre des clés n'est pas cosmétique : le DCF inversé n'affirme aucune
    valeur et c'est la lecture par défaut du chantier (règle 3). Le DCF direct
    vient après, avec ses trois jeux d'hypothèses affichés.
    """
    fundamentals = fundamentals or {}
    series = qs._Series(fundamentals)
    # Filtre par clés NOMMÉMENT listées : un champ absent de cette liste ne
    # serait JAMAIS servi par `/dcf`, en silence. C'est le piège qui guette
    # `value_per_share_currency` — la devise de la conclusion, qui doit
    # voyager jusqu'au payload y compris sur les chemins de refus précoce.
    base = {k: v for k, v in cost_block.items()
            if k in ("symbol", "entity_name", "cik", "cik_source", "taxonomy",
                     "currency", "value_per_share_currency", "balance_sheet",
                     "fiscal_year", "fiscal_period_end", "shape_version",
                     "notice", "definitions_doc")}

    # La DÉFINITION demandée survit au refus. `params` complet n'a pas de sens
    # ici — il n'y a ni horizon retenu ni scénario — mais le nom de la
    # définition, lui, en a : sans lui, un appelant qui a demandé le ΔBFR et
    # reçoit un refus rangerait la réponse sous l'AUTRE définition.
    asked = {
        "flow_definition": FLOW_INCLUDING_WC if include_working_capital
        else FLOW_EXCLUDING_WC,
        "include_working_capital": bool(include_working_capital),
    }

    if cost_block.get("status") == NOT_APPLICABLE:
        return {
            **base,
            "status": NOT_APPLICABLE,
            "reason": cost_block.get("reason"),
            "applicability_note": cost_block.get("applicability_note"),
            "params": asked,
            "cost_of_capital": cost_block,
            "free_cash_flow": None,
            "reverse_dcf": None,
            "dcf_fcff": None,
        }

    year = cost_block.get("fiscal_year")
    if year is None:
        return {
            **base, "status": MISSING_INPUTS, "reason": "no_fiscal_year_with_net_income",
            "params": asked,
            "cost_of_capital": cost_block, "free_cash_flow": None,
            "reverse_dcf": None, "dcf_fcff": None,
        }

    years = sorted(series.values.get("net_income", {}))
    rf = (cost_block.get("risk_free_rate") or {}).get("value")
    g_term_block = terminal_growth_block(terminal_growth, rf)
    g_term = g_term_block["value"]
    w = (cost_block.get("wacc") or {}).get("value")
    tax_rate = (cost_block.get("tax_rate") or {}).get("value")
    structure = cost_block.get("capital_structure") or {}
    cap = (structure.get("market_value_of_equity") or {}).get("value")
    debt = (structure.get("book_value_of_debt") or {}).get("value")
    cash = (structure.get("cash_and_equivalents") or {}).get("value")
    net_debt = (structure.get("net_debt") or {}).get("value")
    shares = ((structure.get("market_value_of_equity") or {}).get("shares") or {}).get("value")
    price = (structure.get("market_value_of_equity") or {}).get("price")
    # Les DEUX devises de la conclusion, relues là où elles sont déjà servies
    # (`cap_extra`). Elles descendent jusqu'à `run_scenario`, qui les EXIGE :
    # le refus ne dépend plus de l'absence accidentelle de WACC.
    price_currency = (structure.get("market_value_of_equity") or {}).get("quote_currency")
    value_currency = cost_block.get("currency")

    fcff = free_cash_flow_to_firm(
        series, year, tax_rate, include_working_capital=include_working_capital
    )
    history = growth_history(
        series, years, tax_rate, include_working_capital=include_working_capital
    )

    # Valeur d'entreprise IMPLIQUÉE PAR LE COURS : capitalisation + dette
    # comptable − trésorerie. C'est le nombre que le DCF inversé prend comme
    # donné ; tout le reste de ce bloc en découle.
    market_ev = None
    if cap is not None and debt is not None and cash is not None:
        market_ev = cap + debt - cash

    implied = implied_growth(market_ev, fcff["value"], horizon_years, w, g_term) \
        if (market_ev is not None and fcff["value"] is not None and w is not None) \
        else term(None, reason=_first_missing(market_ev, fcff["value"], w),
                   method="bissection sur la valeur actuelle, bornes [-50 % ; +100 %]",
                   search_bracket=[IMPLIED_GROWTH_MIN, IMPLIED_GROWTH_MAX],
                   growth_pattern="constant_over_explicit_period")

    comparison = None
    if implied["value"] is not None:
        comparison = {
            key: _round(implied["value"] - value, 6) if value is not None else None
            for key, value in (
                (f"implied_minus_revenue_cagr_{h}y", history["revenue_cagr"][f"{h}y"])
                for h in HISTORY_HORIZONS_YEARS
            )
        }
        comparison.update({
            f"implied_minus_free_cash_flow_cagr_{h}y": (
                _round(implied["value"] - history["free_cash_flow_cagr"][f"{h}y"], 6)
                if history["free_cash_flow_cagr"][f"{h}y"] is not None else None
            )
            for h in HISTORY_HORIZONS_YEARS
        })

    assumptions = scenario_assumptions(
        series, year, years, g_term, scenario_overrides,
        include_working_capital=include_working_capital,
    )
    for block in assumptions.values():
        margin = block.get("operating_margin")
        block["margin_after_tax"] = (
            None if (margin is None or tax_rate is None) else margin * (1.0 - tax_rate)
        )
        block["tax_rate_applied"] = tax_rate
    scenarios = {
        name: run_scenario(block, horizon_years, w, net_debt, shares, price,
                           value_currency=value_currency,
                           price_currency=price_currency)
        for name, block in assumptions.items()
    }
    for name, block in assumptions.items():
        scenarios[name]["assumptions"] = block

    grid = sensitivity_grid(
        risk_free=rf,
        beta=(cost_block.get("beta") or {}).get("value"),
        premium=(cost_block.get("equity_risk_premium") or {}).get("value"),
        kd=(cost_block.get("cost_of_debt") or {}).get("value"),
        tax_rate=tax_rate,
        equity_value=cap,
        debt_value=debt,
        market_enterprise_value=market_ev,
        base_flow=fcff["value"],
        horizon=horizon_years,
        terminal_growth=g_term,
        central_assumptions=assumptions.get("central"),
        net_debt=net_debt,
        shares=shares,
        price=price,
        value_currency=value_currency,
        price_currency=price_currency,
    )

    return {
        **base,
        "status": implied["status"],
        "reason": implied["reason"],
        "params": {
            "horizon_years": horizon_years,
            "horizons_allowed": list(HORIZONS_ALLOWED),
            "growth_pattern": "constant_over_explicit_period",
            "terminal_growth": g_term_block,
            "flow": "free_cash_flow_to_firm",
            # La DÉFINITION du flux est servie, parce qu'un flux libre qui
            # changerait de définition sans se nommer serait invisible pour un
            # lecteur qui compare deux dates. Elle entre aussi dans la clé de
            # cache (cf. `valuation.build_cache_key`).
            "flow_definition": fcff.get("flow_definition"),
            "include_working_capital": bool(include_working_capital),
            "working_capital_rule": WORKING_CAPITAL_RULE,
            "discount_rate": "wacc",
        },
        "cost_of_capital": cost_block,
        "free_cash_flow": {
            **fcff,
            "fiscal_year": year,
            "formula": (
                "operating_income*(1-t) + depreciation_amortization - capex"
                " - working_capital_change" if include_working_capital
                else "operating_income*(1-t) + depreciation_amortization - capex"
            ),
            "history": history,
        },
        # --- Le DCF INVERSÉ passe devant (règle 3) -------------------------
        "reverse_dcf": {
            "question": (
                "Quelle croissance annuelle du flux de trésorerie disponible sur "
                f"{horizon_years} ans le cours actuel suppose-t-il, aux hypothèses servies ?"
            ),
            "market_enterprise_value": term(
                market_ev,
                reason=None if market_ev is not None else "enterprise_value_inputs_missing",
                formula="market_value_of_equity + book_value_of_debt - cash_and_equivalents",
                market_value_of_equity=cap,
                book_value_of_debt=debt,
                cash_and_equivalents=cash,
            ),
            "base_free_cash_flow": fcff["value"],
            "base_flow_definition": fcff.get("flow_definition"),
            "working_capital": fcff.get("working_capital"),
            "implied_growth": implied,
            "history_comparison": {
                **history,
                "gaps_in_points": comparison,
                "reading": (
                    "La croissance implicite se lit CONTRE l'histoire de la société, "
                    "jamais seule. Un écart positif dit que le cours suppose mieux que "
                    "ce qui a été fait ; il ne dit pas si ce sera fait."
                ),
            },
            "sensitivity": grid,
        },
        # --- Le DCF direct vient en second --------------------------------
        "dcf_fcff": {
            "scenarios": scenarios,
            # Recopié ici et pas seulement dans `free_cash_flow` : c'est la
            # valeur par action qu'un lecteur regarde en premier, et un
            # indicateur de cohérence rangé deux blocs plus haut ne serait pas
            # lu au moment où il compte.
            "capex_coherence": (fcff.get("capex_coherence") or {}),
            "assumption_rules": {
                "revenue_growth": (
                    "CAGR du chiffre d'affaires sur 5 exercices (ou la plus longue "
                    f"période disponible) ; bas −{SCENARIO_GROWTH_SPREAD_PP:g} pt, "
                    f"haut +{SCENARIO_GROWTH_SPREAD_PP:g} pt"
                ),
                "operating_margin": (
                    "marge opérationnelle de l'exercice de référence ; "
                    f"bas −{SCENARIO_MARGIN_SPREAD_PP:g} pt, haut +{SCENARIO_MARGIN_SPREAD_PP:g} pt"
                ),
                "capex_pct_of_revenue": (
                    "moyenne capex / chiffre d'affaires sur 5 exercices ; "
                    f"bas +{SCENARIO_CAPEX_SPREAD_PP:g} pt (capex plus lourd), "
                    f"haut −{SCENARIO_CAPEX_SPREAD_PP:g} pt, plancher à 0 "
                    "(un capex négatif serait un encaissement)"
                ),
                "da_pct_of_revenue": (
                    "D&A / chiffre d'affaires de l'exercice de référence, identique "
                    "dans les trois scénarios"
                ),
                "working_capital_pct_of_revenue": (
                    "MOYENNE du ΔBFR / chiffre d'affaires sur 5 exercices, identique "
                    "dans les trois scénarios, et prise en compte SEULEMENT si "
                    "`include_working_capital=true` — un ΔBFR d'un seul exercice est un "
                    "événement, pas un régime (même signe que la moyenne 69,7 % du "
                    "temps, mesuré sur 613 émetteurs)"
                ),
                "working_capital_change": WORKING_CAPITAL_NOTE,
                "overridable": [
                    "revenue_growth", "operating_margin", "capex_pct_of_revenue",
                    "working_capital_pct_of_revenue",
                    "terminal_growth", "equity_risk_premium", "cost_of_debt",
                ],
            },
            "sensitivity": grid,
        },
    }


def _first_missing(market_ev: Any, flow: Any, discount: Any) -> str:
    if discount is None:
        return REASON_NO_WACC
    if flow is None:
        return "base_free_cash_flow_unavailable"
    return "enterprise_value_inputs_missing"
