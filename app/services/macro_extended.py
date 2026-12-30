"""Macro étendue : registre des séries FRED, groupes, et calculs purs.

Logique pure, sans réseau : le client FRED (`app/services/fred.py`) va
chercher, ce module décide quoi servir et comment. Décision :
`docs/macro-extended.md`. Mesures datées de chaque série :
`docs/phase0/macro-extended.md`.

Quatre choses vivent ici :

1. **`EXTENDED_SERIES`** — une ligne par série ajoutée, avec son identifiant
   FRED, son libellé servi, son unité et sa fréquence MESURÉES sur la fiche
   FRED (2026-09-17), son groupe et sa nature (taux ou niveau). Le client FRED
   en dérive `SERIES` et `LABELS` : une seule source de vérité.
2. **`GROUPS`** — sept groupes servis par `/macro/us/extended`, chacun
   cohérent avec le tableau de bord historique (valeur, date, deltas 3/6/12
   mois, historique court).
3. **La liquidité nette** — `WALCL − WDTGAL − RRPONTSYD`, calculée SUR DES
   DATES ALIGNÉES et dans UNE unité. Les trois séries n'ont ni la même
   fréquence ni la même unité (millions contre milliards) : les soustraire
   telles quelles serait faux de trois ordres de grandeur.
4. **La courbe à une date** et **le calendrier de publications**.

Séries écartées, et pourquoi (mesuré) :

- `USSLIND` — arrêtée : dernier point 2020-02, fiche mise à jour le
  2020-04-14. Remplacée par l'indicateur avancé OCDE `USALOLITOAASTSAM`.
- `GDPNOW` — une estimation de modèle d'un trimestre non encore publié,
  donc une PRÉVISION. La doctrine (`debrief_roadmap.md`, cat. 10) écarte les
  prévisions : le dépôt sert des mesures datées.
- `DFF` — doublon de `EFFR` avec les week-ends remplis par report du
  vendredi. `EFFR` (NY Fed) porte les mêmes valeurs aux jours ouvrés, sur les
  mêmes dates que `SOFR` : les deux se comparent sans alignement.
- `WTREGEN` n'entre PAS dans la liquidité nette : c'est une MOYENNE
  hebdomadaire, alors que `WALCL` est un niveau du mercredi. `WDTGAL` est le
  niveau du mercredi du même compte. Mesuré sur 294 semaines : écart médian de
  23 Md$ entre les deux variantes, 216 Md$ au pire. `WTREGEN` reste servie
  comme série.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Iterable

from app.services.macro_enrichment import (
    MOMENTUM_SERIES,
    build_enriched_indicator,
    build_momentum,
    find_value_at_or_before,
    shift_months,
)
from app.services import unit_labels

# --- Fréquences et TTL ----------------------------------------------------

# Fréquence MESURÉE sur la fiche FRED → clé de `CACHE_TTL`. Le TTL se cale sur
# la fréquence de CHANGEMENT : une série quotidienne change chaque jour ouvré,
# une série hebdomadaire une fois par semaine (H.4.1 le jeudi 16:30 ET), une
# série mensuelle ou trimestrielle une fois par mois au plus.
FREQUENCY_TTL_KEY: dict[str, str] = {
    "daily": "macro",  # 6 h
    "weekly": "macro_weekly",  # 12 h
    "monthly": "macro_monthly",  # 24 h
    "quarterly": "macro_monthly",  # 24 h
}

# Pour l'historique court des séries quotidiennes : un point par semaine (le
# dernier de la semaine). 250 points quotidiens × 18 séries du groupe « taux »
# pèseraient ~190 Ko, au bord du plafond MCP de 200 Ko ; 53 points par série
# gardent la forme de la courbe annuelle.
DAILY_HISTORY_SAMPLING = "weekly_last"


@dataclass(frozen=True)
class SeriesSpec:
    """Une série FRED du registre étendu."""

    series_id: str
    label: str
    unit: str
    frequency: str  # daily | weekly | monthly | quarterly
    group: str
    # Taux, spread, pourcentage, indicateur 0/1 : la variation se lit en
    # points, jamais en pourcentage d'un pourcentage.
    rate_like: bool
    note: str | None = None


# Avertissement de licence, servi avec chaque série ICE BofA. La fenêtre de
# trois ans GLISSE (D307) : l'export FRED commençait au 2023-09-18 le
# 2026-09-17, au 2023-12-31 le 2026-12-30, quelle que soit la date de début
# demandée. D'où aucune date ici : elle se périmait d'elle-même.
ICE_LICENSE_NOTE = (
    "Série ICE BofA : depuis avril 2026, FRED ne diffuse que 3 ans "
    "d'historique (licence ICE), sur une fenêtre qui glisse : le premier "
    "point avance chaque jour, et la plus ancienne date servie est le vrai début."
)

# Prime de terme : une estimation de modèle, pas un prix observé (famille de
# RECESSION_PROBABILITY). Mesuré en Phase 0 R58-0 (prime-de-terme.md §5, S4) :
# c'est le 10 ans AJUSTÉ par le modèle (THREEFY10), et non la prime, qui est à
# 0,25 point de DGS10 sur 79,11 % des jours depuis 2000 et 100 % depuis 2015 —
# la prime valait 0,9864 % au 2026-11-13, le 10 ans observé 5,15 % (D21).
TERM_PREMIUM_NOTE = (
    "Estimation du modèle Kim-Wright, non observable sur le marché. Le rendement "
    "à 10 ans ajusté par ce même modèle (série THREEFY10, dont la prime est une "
    "composante) colle au rendement observé du Trésor à 10 ans à 0,25 point près "
    "sur 79,11 % des jours depuis 2000 et sur 100 % des jours depuis 2015 ; la "
    "prime elle-même ne se compare pas à ce rendement."
)

EPU_NO_SUM_NOTE = (
    "Les onze indices categoriels ne s'additionnent PAS et ne sont pas bornes "
    "par l'indice d'ensemble : mesure sur 502 mois, leur somme vaut 10,68 fois "
    "l'ensemble en mediane (6,22 au minimum, 25,81 au maximum) et la depasse "
    "sur 502 mois sur 502. Cinq categories depassent meme SEULES l'ensemble la "
    "majorite du temps. Un meme article compte dans plusieurs categories et "
    "chacune est normalisee pour elle-meme : aucun empilement, aucune part du "
    "total."
)

EPU_TWO_OVERALL_NOTE = (
    "Deux series portent le mot Overall dans leur titre FRED et ne mesurent pas "
    "la meme chose : l'indice d'ensemble (USEPUINDXM) et l'ensemble CATEGORIEL "
    "(CATEPUINDXM). Mesure sur 502 mois communs : ecart median de -10,78 points, "
    "jusqu'a +234,40. Et leur fraicheur differe d'un mois."
)

EPU_DAILY_NOTE = (
    "Quotidienne SEPT JOURS SUR SEPT, et ce n'est pas une moyenne mobile malgre "
    "la mention 7-Day de FRED : mesure, 15 318 points pour 15 318 jours civils, "
    "0 trou, et un saut quotidien median de 188,4 points allant jusqu'a 77 % de "
    "l'amplitude du mois. Les valeurs de week-end sont reelles (samedi "
    "2026-12-05 : 861,00 contre 291,88 la veille). Un filtre jours ouvres "
    "supprimerait deux septiemes de la serie. Et le point mensuel n'est PAS la "
    "moyenne des jours : 17,30 % d'ecart median, jusqu'a 172,28 %."
)

EPU_GLOBAL_NOTE = (
    "Le meme indice mondial pondere deux fois, PIB a prix courants ou en parite "
    "de pouvoir d'achat. Les deux sont servis parce qu'aucune n'est "
    "systematiquement au-dessus : mesure sur 359 mois, ecart median +1,29 point "
    "mais le signe change 156 fois sur 359, de -45,49 a +25,84. Choisir pour "
    "l'appelant serait un arbitrage cache."
)

EPU_NEWS_1900_NOTE = (
    "Profondeur exceptionnelle : 1 523 points mensuels depuis JANVIER 1900, la "
    "serie la plus longue du registre. Elle ne mesure pas la meme chose que "
    "l'indice d'ensemble : c'est la seule composante fondee sur la presse, sans "
    "les deux composantes fiscales qui n'existent pas avant-guerre."
)

EPU_REAL_ZERO_NOTE = (
    "Des zeros REELS, et ils sont conserves : 38 mois a 0,0 jusqu'en novembre "
    "2013 pour la dette souveraine, 4 pour la regulation financiere. Aucun "
    "article sur le sujet ce mois-la est une mesure, pas une absence."
)

#: D300 — les series de ce registre qui sont des ECARTS, donc en POINTS.
#:
#: Onze, et le compte s'etablit en relisant les QUARANTE series en `percent`
#: une par une, pas par un mot-cle : un balayage sur « spread / oas / ecart »
#: en avait manque DEUX, parce qu'elles vivent dans un SECOND registre
#: (`CORE_IN_GROUPS`) et portent un libelle vide. Une absence constatee sur un
#: sous-ensemble n'est pas une absence.
#:
#: Chacune mesure un ecart SUR un autre taux : les deux ecarts de courbe
#: (T10Y3M, T10Y2Y), les six OAS d'ICE BofA — un option-adjusted spread EST un
#: ecart a la courbe du Tresor —, les deux ecarts Moody's, et la prime de terme
#: de Kim-Wright, qui est le rendement ajuste moins le rendement neutre au
#: risque. D300 en nommait neuf : `HIGH_YIELD_SPREAD` et `TERM_PREMIUM_10Y`
#: sont venues de la relecture.
#:
#: **Aucune valeur ne change.** Seule l'etiquette, et elle passe par
#: `unit_labels.difference_unit`, jamais par une chaine recopiee.
#:
#: Volontairement DEHORS, et ce n'est pas un oubli — les points morts
#: d'inflation (`BREAKEVEN_5Y`, `BREAKEVEN_10Y`), l'inflation anticipee
#: (`FORWARD_INFLATION_5Y5Y`) et les deux soldes SLOOS. Les trois premieres se
#: CALCULENT comme une difference (T10YIE = DGS10 - DFII10) mais se LISENT
#: comme un taux : « inflation anticipee a 2,3 % » est un pourcentage de prix,
#: pas un ecart entre deux rendements. Les deux SLOOS sont des soldes nets de
#: banques (part qui durcit moins part qui assouplit), donc des indices de
#: diffusion : la question est reelle et elle est inscrite a la file plutot que
#: tranchee ici, parce que changer leur etiquette change ce que le front
#: affiche.
SPREAD_SERIES: frozenset[str] = frozenset(
    {
        "SPREAD_10Y_3M",
        "SPREAD_10Y_2Y",
        "IG_OAS",
        "BBB_OAS",
        "CCC_OAS",
        "EM_CORP_OAS",
        "EURO_HY_OAS",
        "HIGH_YIELD_SPREAD",
        "BAA_SPREAD_10Y",
        "AAA_SPREAD_10Y",
        "TERM_PREMIUM_10Y",
    }
)

#: L'unite d'un ecart de deux taux, DERIVEE et non recopiee.
SPREAD_UNIT = unit_labels.difference_unit("percent")

EXTENDED_SERIES: dict[str, SeriesSpec] = {
    # --- Courbe nominale ---------------------------------------------------
    "TREASURY_1M": SeriesSpec("DGS1MO", "Rendement du Trésor US à 1 mois", "percent", "daily", "rates", True),
    "TREASURY_3M": SeriesSpec("DGS3MO", "Rendement du Trésor US à 3 mois", "percent", "daily", "rates", True),
    "TREASURY_6M": SeriesSpec("DGS6MO", "Rendement du Trésor US à 6 mois", "percent", "daily", "rates", True),
    "TREASURY_1Y": SeriesSpec("DGS1", "Rendement du Trésor US à 1 an", "percent", "daily", "rates", True),
    "TREASURY_3Y": SeriesSpec("DGS3", "Rendement du Trésor US à 3 ans", "percent", "daily", "rates", True),
    "TREASURY_5Y": SeriesSpec("DGS5", "Rendement du Trésor US à 5 ans", "percent", "daily", "rates", True),
    "TREASURY_7Y": SeriesSpec("DGS7", "Rendement du Trésor US à 7 ans", "percent", "daily", "rates", True),
    "TREASURY_20Y": SeriesSpec("DGS20", "Rendement du Trésor US à 20 ans", "percent", "daily", "rates", True),
    "SPREAD_10Y_3M": SeriesSpec("T10Y3M", "Écart de rendement Trésor US 10 ans - 3 mois", SPREAD_UNIT, "daily", "rates", True),
    # --- Taux directeurs quotidiens -----------------------------------------
    "EFFR": SeriesSpec("EFFR", "Taux effectif des fonds fédéraux (quotidien, NY Fed)", "percent", "daily", "rates", True),
    "SOFR": SeriesSpec("SOFR", "SOFR, taux au jour le jour garanti (NY Fed)", "percent", "daily", "rates", True),
    "IORB": SeriesSpec("IORB", "Taux de rémunération des réserves (IORB)", "percent", "daily", "rates", True),
    "FED_TARGET_UPPER": SeriesSpec("DFEDTARU", "Fourchette cible des Fed funds : borne haute", "percent", "daily", "rates", True),
    "FED_TARGET_LOWER": SeriesSpec("DFEDTARL", "Fourchette cible des Fed funds : borne basse", "percent", "daily", "rates", True),
    "TERM_PREMIUM_10Y": SeriesSpec("THREEFYTP10", "Prime de terme du Trésor US à 10 ans (modèle Kim-Wright)", SPREAD_UNIT, "daily", "rates", True, TERM_PREMIUM_NOTE),
    # --- Taux réels et inflation anticipée -----------------------------------
    "TIPS_5Y": SeriesSpec("DFII5", "Taux réel 5 ans (TIPS)", "percent", "daily", "real_rates", True),
    "TIPS_10Y": SeriesSpec("DFII10", "Taux réel 10 ans (TIPS)", "percent", "daily", "real_rates", True),
    "TIPS_30Y": SeriesSpec("DFII30", "Taux réel 30 ans (TIPS)", "percent", "daily", "real_rates", True),
    "BREAKEVEN_5Y": SeriesSpec("T5YIE", "Point mort d'inflation 5 ans", "percent", "daily", "real_rates", True),
    "BREAKEVEN_10Y": SeriesSpec("T10YIE", "Point mort d'inflation 10 ans", "percent", "daily", "real_rates", True),
    "FORWARD_INFLATION_5Y5Y": SeriesSpec("T5YIFR", "Inflation anticipée 5 ans dans 5 ans (5y5y)", "percent", "daily", "real_rates", True),
    # --- Crédit ----------------------------------------------------------------
    "IG_OAS": SeriesSpec("BAMLC0A0CM", "Spread ICE BofA US Corporate investment grade (OAS)", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
    "BBB_OAS": SeriesSpec("BAMLC0A4CBBB", "Spread ICE BofA US Corporate BBB (OAS)", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
    "CCC_OAS": SeriesSpec("BAMLH0A3HYC", "Spread ICE BofA US High Yield CCC et moins (OAS)", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
    "EM_CORP_OAS": SeriesSpec("BAMLEMCBPIOAS", "Spread ICE BofA Emerging Markets Corporate Plus (OAS)", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
    "EURO_HY_OAS": SeriesSpec("BAMLHE00EHYIOAS", "Spread ICE BofA Euro High Yield (OAS)", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
    "MOODYS_BAA": SeriesSpec("DBAA", "Rendement des obligations Moody's Baa", "percent", "daily", "credit", True),
    "MOODYS_AAA": SeriesSpec("DAAA", "Rendement des obligations Moody's Aaa", "percent", "daily", "credit", True),
    "BAA_SPREAD_10Y": SeriesSpec("BAA10Y", "Écart Moody's Baa - Trésor 10 ans", SPREAD_UNIT, "daily", "credit", True),
    "AAA_SPREAD_10Y": SeriesSpec("AAA10Y", "Écart Moody's Aaa - Trésor 10 ans", SPREAD_UNIT, "daily", "credit", True),
    "SLOOS_CI_LARGE": SeriesSpec("DRTSCILM", "SLOOS : banques durcissant le crédit aux grandes et moyennes entreprises (solde net)", "percent", "quarterly", "credit", True),
    "SLOOS_CI_SMALL": SeriesSpec("DRTSCIS", "SLOOS : banques durcissant le crédit aux petites entreprises (solde net)", "percent", "quarterly", "credit", True),
    # --- Liquidité Fed -----------------------------------------------------------
    "FED_BALANCE_SHEET": SeriesSpec("WALCL", "Bilan de la Fed, total de l'actif (niveau du mercredi)", "millions_usd", "weekly", "liquidity", False),
    "TGA_WEDNESDAY": SeriesSpec("WDTGAL", "Compte du Trésor à la Fed, TGA (niveau du mercredi)", "millions_usd", "weekly", "liquidity", False),
    "TGA_WEEKLY_AVG": SeriesSpec("WTREGEN", "Compte du Trésor à la Fed, TGA (moyenne de la semaine)", "millions_usd", "weekly", "liquidity", False),
    "RRP_ON": SeriesSpec("RRPONTSYD", "Prises en pension inversées au jour le jour de la Fed (ON RRP)", "billions_usd", "daily", "liquidity", False),
    "RESERVES": SeriesSpec("WRESBAL", "Réserves des banques à la Fed (moyenne de la semaine)", "millions_usd", "weekly", "liquidity", False),
    # --- Cycle et récession ---------------------------------------------------
    "SAHM_RULE": SeriesSpec("SAHMREALTIME", "Règle de Sahm en temps réel", "percentage_points", "monthly", "cycle", True),
    "RECESSION_PROBABILITY": SeriesSpec("RECPROUSM156N", "Probabilité de récession lissée (Chauvet-Piger)", "percent", "monthly", "cycle", True),
    "NBER_RECESSION": SeriesSpec("USREC", "Indicateur de récession NBER (1 = récession)", "binary", "monthly", "cycle", True),
    "INITIAL_CLAIMS": SeriesSpec("ICSA", "Inscriptions hebdomadaires au chômage", "persons", "weekly", "cycle", False),
    "CONTINUING_CLAIMS": SeriesSpec("CCSA", "Demandeurs d'allocations chômage en cours", "persons", "weekly", "cycle", False),
    "NONFARM_PAYROLLS": SeriesSpec("PAYEMS", "Emplois salariés non agricoles", "thousands_persons", "monthly", "cycle", False),
    "JOB_OPENINGS": SeriesSpec("JTSJOL", "Offres d'emploi (JOLTS)", "thousands", "monthly", "cycle", False),
    "QUITS_RATE": SeriesSpec("JTSQUR", "Taux de démissions (JOLTS)", "percent", "monthly", "cycle", True),
    "INDUSTRIAL_PRODUCTION": SeriesSpec("INDPRO", "Production industrielle (indice 2017 = 100)", "index", "monthly", "cycle", False),
    "CAPACITY_UTILIZATION": SeriesSpec("TCU", "Taux d'utilisation des capacités", "percent", "monthly", "cycle", True),
    "CORE_CAPEX_ORDERS": SeriesSpec("NEWORDER", "Commandes de biens d'équipement hors défense et aéronautique", "millions_usd", "monthly", "cycle", False),
    "CONSUMER_SENTIMENT": SeriesSpec("UMCSENT", "Confiance des consommateurs, Université du Michigan", "index", "monthly", "cycle", False),
    "OECD_LEADING_INDICATOR": SeriesSpec("USALOLITOAASTSAM", "Indicateur composite avancé OCDE, États-Unis (amplitude ajustée)", "index", "monthly", "cycle", False),
    # --- Stress financier -------------------------------------------------------
    "NFCI": SeriesSpec("NFCI", "Conditions financières nationales, Fed de Chicago (NFCI)", "index", "weekly", "stress", True),
    "ANFCI": SeriesSpec("ANFCI", "Conditions financières ajustées, Fed de Chicago (ANFCI)", "index", "weekly", "stress", True),
    "STLFSI": SeriesSpec("STLFSI4", "Indice de stress financier, Fed de Saint-Louis", "index", "weekly", "stress", True),
    "VIX": SeriesSpec("VIXCLS", "VIX, volatilité implicite du S&P 500 (clôture)", "index", "daily", "stress", True),
    # --- Matières premières (prix spot officiels) -------------------------------
    "WTI_SPOT": SeriesSpec("DCOILWTICO", "Pétrole WTI, spot Cushing", "usd_per_barrel", "daily", "commodities", False),
    "BRENT_SPOT": SeriesSpec("DCOILBRENTEU", "Pétrole Brent, spot Europe", "usd_per_barrel", "daily", "commodities", False),
    "HENRY_HUB_SPOT": SeriesSpec("DHHNGSP", "Gaz naturel Henry Hub, spot", "usd_per_mmbtu", "daily", "commodities", False),
    "COPPER_PRICE": SeriesSpec("PCOPPUSDM", "Cuivre, prix mondial (moyenne mensuelle, FMI)", "usd_per_metric_ton", "monthly", "commodities", False),
    "IRON_ORE_PRICE": SeriesSpec("PIORECRUSDM", "Minerai de fer, prix mondial (moyenne mensuelle, FMI)", "usd_per_metric_ton", "monthly", "commodities", False),
    # --- Incertitude de politique economique (chantier Parallele, P19) --------
    #
    # Famille Baker-Bloom-Davis : on compte les articles de presse qui associent
    # economie, politique et incertitude. Ce que le VIX ne dit pas -- lui mesure
    # ce que le marche paie pour se couvrir, celle-ci de QUOI on s'inquiete.
    #
    # Mesures : `docs/phase0/parallele-incertitude-politique.md`. Quatre
    # intuitions y sont refutees par la mesure, dont deux qui changeraient un
    # chiffre servi : les categories ne somment pas (facteur 10) et la
    # quotidienne n'est pas une moyenne mobile.
    #
    # AUCUN VERDICT, AUCUN SEUIL : un indice eleve n'est ni un signal de vente
    # ni une prevision. Les quatre vocabulaires du depot ne sont pas etendus, et
    # le mot << extreme >> n'entre pas plus ici qu'au positionnement CFTC.
    "POLICY_UNCERTAINTY_DAILY": SeriesSpec("USEPUINDXD", "Incertitude de politique economique US, quotidienne (7 j/7)", "index", "daily", "uncertainty", False, EPU_DAILY_NOTE),
    "POLICY_UNCERTAINTY": SeriesSpec("USEPUINDXM", "Incertitude de politique economique US, mensuelle (indice d'ensemble)", "index", "monthly", "uncertainty", False, EPU_TWO_OVERALL_NOTE),
    "POLICY_UNCERTAINTY_NEWS": SeriesSpec("USEPUNEWSINDXM", "Incertitude US fondee sur la presse seule, depuis 1900", "index", "monthly", "uncertainty", False, EPU_NEWS_1900_NOTE),
    "POLICY_UNCERTAINTY_CATEGORICAL": SeriesSpec("CATEPUINDXM", "Incertitude US, ensemble CATEGORIEL (autre serie que l'ensemble)", "index", "monthly", "uncertainty", False, EPU_TWO_OVERALL_NOTE),
    "GLOBAL_UNCERTAINTY_GDP": SeriesSpec("GEPUCURRENT", "Incertitude mondiale, ponderee par le PIB a prix courants", "index", "monthly", "uncertainty", False, EPU_GLOBAL_NOTE),
    "GLOBAL_UNCERTAINTY_PPP": SeriesSpec("GEPUPPP", "Incertitude mondiale, ponderee par le PIB en parite de pouvoir d'achat", "index", "monthly", "uncertainty", False, EPU_GLOBAL_NOTE),
    # Les onze categories. Groupe SEPARE : un groupe est l'unite de CHARGEMENT
    # de `/macro/us/extended`, pas une categorie de rangement -- c'est
    # l'argument qui a cree `profits` a deux series. Les ranger avec les six
    # indices d'ensemble ferait payer DIX-SEPT appels FRED a qui ne veut que
    # l'indice principal.
    "EPU_TRADE": SeriesSpec("EPUTRADE", "Incertitude US : politique commerciale", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_MONETARY": SeriesSpec("EPUMONETARY", "Incertitude US : politique monetaire", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_FISCAL": SeriesSpec("EPUFISCAL", "Incertitude US : politique budgetaire (impots ou depenses)", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_TAXES": SeriesSpec("EPUTAXES", "Incertitude US : fiscalite", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_GOVT_SPENDING": SeriesSpec("EPUGOVTSPEND", "Incertitude US : depenses publiques", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_REGULATION": SeriesSpec("EPUREG", "Incertitude US : reglementation", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_FINREG": SeriesSpec("EPUFINREG", "Incertitude US : reglementation financiere", "index", "monthly", "uncertainty_topics", False, EPU_REAL_ZERO_NOTE),
    "EPU_SOVEREIGN_DEBT": SeriesSpec("EPUSOVDEBT", "Incertitude US : dette souveraine et crises de change", "index", "monthly", "uncertainty_topics", False, EPU_REAL_ZERO_NOTE),
    "EPU_NATIONAL_SECURITY": SeriesSpec("EPUNATSEC", "Incertitude US : securite nationale", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_HEALTHCARE": SeriesSpec("EPUHEALTHCARE", "Incertitude US : sante", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    "EPU_ENTITLEMENTS": SeriesSpec("EPUENTITLE", "Incertitude US : prestations sociales", "index", "monthly", "uncertainty_topics", False, EPU_NO_SUM_NOTE),
    # --- Profits des entreprises (chantier `sectors-and-discovery`) ------------
    #
    # Le DÉNOMINATEUR du P/E du marché, mesuré par le BEA. Le CAPE et le P/E du
    # S&P 500 (`/markets/valuation-history`) disent où est le PRIX dans son
    # histoire ; ces deux séries disent où sont les BÉNÉFICES. Sans elles, un
    # P/E qui monte ne se distingue pas d'un bénéfice qui baisse.
    #
    # Mesuré le 2026-09-18 sur `fredgraph.csv` (sans clé) : les deux séries
    # comptent **318 points, de 1947-01-01 à 2026-04-01**, aux seuls mois 01,
    # 04, 07 et 10 — donc TRIMESTRIELLES, vérifié sur les dates plutôt que lu
    # dans une fiche. Dernier point : `CP` 4 302,416 et `CPATAX` 3 921,445, des
    # ordres de grandeur qui situent l'unité en MILLIARDS de dollars au taux
    # annuel désaisonnalisé (les profits annuels des sociétés américaines se
    # comptent en milliers de milliards).
    #
    # LES DEUX, ET PAS UNE : `CP` est le profit après impôt SANS les deux
    # ajustements comptables du BEA ; `CPATAX` est le même profit AVEC
    # l'ajustement de valorisation des stocks (IVA) et celui de consommation de
    # capital (CCAdj). L'écart mesuré au 2026-04-01 est de **381 Md$, soit
    # 8,9 %** — deux chiffres plausibles, tous deux appelés « profits des
    # entreprises », et qui ne mesurent pas la même chose. Servir l'un seul
    # obligerait à choisir à la place de l'appelant ; les servir côte à côte
    # sous des libellés qui NOMMENT l'ajustement rend l'écart lisible.
    "CORPORATE_PROFITS_AFTER_TAX": SeriesSpec("CP", "Profits des sociétés après impôt, sans ajustements IVA et CCAdj (BEA)", "billions_usd", "quarterly", "profits", False),
    "CORPORATE_PROFITS_ADJUSTED": SeriesSpec("CPATAX", "Profits des sociétés après impôt, avec ajustements IVA et CCAdj (BEA)", "billions_usd", "quarterly", "profits", False),
}

# Métadonnées des clés HISTORIQUES qui entrent aussi dans un groupe étendu.
# Leur identifiant et leur libellé restent dans `FredClient` ; seuls unité,
# fréquence et note sont décrits ici.
CORE_IN_GROUPS: dict[str, SeriesSpec] = {
    "TREASURY_2Y": SeriesSpec("DGS2", "", "percent", "daily", "rates", True),
    "TREASURY_10Y": SeriesSpec("DGS10", "", "percent", "daily", "rates", True),
    "TREASURY_30Y": SeriesSpec("DGS30", "", "percent", "daily", "rates", True),
    "SPREAD_10Y_2Y": SeriesSpec("T10Y2Y", "", SPREAD_UNIT, "daily", "rates", True),
    "HIGH_YIELD_SPREAD": SeriesSpec("BAMLH0A0HYM2", "", SPREAD_UNIT, "daily", "credit", True, ICE_LICENSE_NOTE),
}

GROUP_LABELS: dict[str, str] = {
    "rates": "Courbe des taux et taux directeurs",
    "real_rates": "Taux réels et inflation anticipée",
    "credit": "Crédit",
    "liquidity": "Liquidité de la Fed",
    "cycle": "Cycle et récession",
    "stress": "Stress financier",
    "commodities": "Matières premières (prix spot officiels)",
    "profits": "Profits des entreprises (BEA)",
    "uncertainty": "Incertitude de politique economique (Baker-Bloom-Davis)",
    "uncertainty_topics": "Incertitude de politique economique, par sujet",
}

# Ordre de service des clés dans chaque groupe : la courbe dans l'ordre des
# maturités, puis les écarts, puis les taux directeurs.
GROUPS: dict[str, tuple[str, ...]] = {
    "rates": (
        "TREASURY_1M", "TREASURY_3M", "TREASURY_6M", "TREASURY_1Y",
        "TREASURY_2Y", "TREASURY_3Y", "TREASURY_5Y", "TREASURY_7Y",
        "TREASURY_10Y", "TREASURY_20Y", "TREASURY_30Y",
        "SPREAD_10Y_2Y", "SPREAD_10Y_3M",
        "EFFR", "SOFR", "IORB", "FED_TARGET_UPPER", "FED_TARGET_LOWER",
        "TERM_PREMIUM_10Y",
    ),
    "real_rates": (
        "TIPS_5Y", "TIPS_10Y", "TIPS_30Y",
        "BREAKEVEN_5Y", "BREAKEVEN_10Y", "FORWARD_INFLATION_5Y5Y",
    ),
    "credit": (
        "IG_OAS", "BBB_OAS", "HIGH_YIELD_SPREAD", "CCC_OAS", "EM_CORP_OAS",
        "EURO_HY_OAS", "MOODYS_AAA", "MOODYS_BAA", "AAA_SPREAD_10Y",
        "BAA_SPREAD_10Y", "SLOOS_CI_LARGE", "SLOOS_CI_SMALL",
    ),
    "liquidity": (
        "FED_BALANCE_SHEET", "TGA_WEDNESDAY", "TGA_WEEKLY_AVG", "RRP_ON",
        "RESERVES",
    ),
    "cycle": (
        "SAHM_RULE", "RECESSION_PROBABILITY", "NBER_RECESSION",
        "INITIAL_CLAIMS", "CONTINUING_CLAIMS", "NONFARM_PAYROLLS",
        "JOB_OPENINGS", "QUITS_RATE", "INDUSTRIAL_PRODUCTION",
        "CAPACITY_UTILIZATION", "CORE_CAPEX_ORDERS", "CONSUMER_SENTIMENT",
        "OECD_LEADING_INDICATOR",
    ),
    "stress": ("NFCI", "ANFCI", "STLFSI", "VIX"),
    "commodities": (
        "WTI_SPOT", "BRENT_SPOT", "HENRY_HUB_SPOT", "COPPER_PRICE",
        "IRON_ORE_PRICE",
    ),
    # Huitième groupe. Deux séries seulement, et c'est délibéré : un groupe est
    # l'unité de CHARGEMENT de `/macro/us/extended`, pas une catégorie de
    # rangement. Glisser les profits dans `cycle` (13 séries) ferait payer onze
    # appels FRED à qui ne veut que le dénominateur du P/E — et le budget a
    # déjà dessiné cette API une fois (63 appels et 28,7 s pour les sept
    # groupes, contre 0 s pour un groupe seul).
    "profits": ("CORPORATE_PROFITS_AFTER_TAX", "CORPORATE_PROFITS_ADJUSTED"),
    # Neuvieme et dixieme groupes, et la raison de les SEPARER est celle qui a
    # cree le huitieme : six appels FRED pour les indices d'ensemble, onze pour
    # le detail par sujet. Qui veut repondre << l'incertitude monte-t-elle ? >>
    # paie six appels ; qui veut << de quoi ? >> en paie onze de plus, et
    # seulement s'il le demande.
    "uncertainty": (
        "POLICY_UNCERTAINTY_DAILY", "POLICY_UNCERTAINTY",
        "POLICY_UNCERTAINTY_NEWS", "POLICY_UNCERTAINTY_CATEGORICAL",
        "GLOBAL_UNCERTAINTY_GDP", "GLOBAL_UNCERTAINTY_PPP",
    ),
    # Ordre de service : par popularite FRED mesuree, du plus consulte au moins
    # -- ce n'est pas un classement d'importance, et la popularite ne dit rien
    # de l'information portee (EPUHEALTHCARE, 7/100, depasse SEUL l'indice
    # d'ensemble sur 310 mois sur 502).
    "uncertainty_topics": (
        "EPU_TRADE", "EPU_MONETARY", "EPU_FISCAL", "EPU_SOVEREIGN_DEBT",
        "EPU_FINREG", "EPU_REGULATION", "EPU_HEALTHCARE",
        "EPU_GOVT_SPENDING", "EPU_NATIONAL_SECURITY", "EPU_TAXES",
        "EPU_ENTITLEMENTS",
    ),
}

GROUP_IDS: tuple[str, ...] = tuple(GROUPS)


def spec_for(key: str) -> SeriesSpec | None:
    """Métadonnées d'une clé de groupe (étendue ou historique)."""
    return EXTENDED_SERIES.get(key) or CORE_IN_GROUPS.get(key)


def ttl_key_for(spec: SeriesSpec) -> str:
    return FREQUENCY_TTL_KEY[spec.frequency]


def group_ttl_key(group: str) -> str:
    """TTL d'un groupe assemblé : celui de sa série la plus rapide.

    Un groupe qui contient une série quotidienne se recalcule toutes les 6 h,
    même si ses séries mensuelles restent en cache 24 h en dessous.
    """
    order = ["macro", "macro_weekly", "macro_monthly"]
    keys = [ttl_key_for(spec_for(k)) for k in GROUPS[group]]  # type: ignore[arg-type]
    return min(keys, key=order.index)


def sample_weekly_last(
    points: list[tuple[date, float]],
) -> list[tuple[date, float]]:
    """Garde le dernier point de chaque semaine ISO. `points` trié ASC."""
    out: dict[tuple[int, int], tuple[date, float]] = {}
    for d, v in points:
        iso = d.isocalendar()
        out[(iso[0], iso[1])] = (d, v)
    return sorted(out.values(), key=lambda x: x[0])


def build_group_indicator(
    history: list[tuple[date, float]], spec: SeriesSpec
) -> dict[str, Any] | None:
    """Indicateur enrichi (forme du tableau de bord historique) + métadonnées.

    Même calcul que `/macro/us/dashboard` — valeur, date, valeurs et
    variations à 3, 6 et 12 mois — avec un historique court échantillonné à la
    semaine pour les séries quotidiennes (`history_sampling` le dit).
    """
    indicator = build_enriched_indicator(history, is_rate_like=spec.rate_like)
    if indicator is None:
        return None
    sampling = "native"
    if spec.frequency == "daily":
        sampling = DAILY_HISTORY_SAMPLING
        cutoff = shift_months(date.fromisoformat(indicator["date"]), 12)
        recent = [(d, v) for d, v in history if d >= cutoff]
        indicator["history_12mo"] = [
            {"date": d.isoformat(), "value": v}
            for d, v in sample_weekly_last(sorted(recent))
        ]
    if spec.series_id in MOMENTUM_SERIES:
        indicator["momentum_3m_vs_12m"] = build_momentum(
            indicator["history_12mo"], spec.series_id
        )
    indicator["series_id"] = spec.series_id
    indicator["unit"] = spec.unit
    indicator["frequency"] = spec.frequency
    indicator["history_sampling"] = sampling
    if spec.note:
        indicator["note"] = spec.note
    return indicator


def group_status(indicators: dict[str, Any]) -> str:
    """`ok` si tout est servi, `unavailable` si rien, `partial` sinon."""
    served = sum(1 for v in indicators.values() if v is not None)
    if served == 0:
        return "unavailable"
    if served == len(indicators):
        return "ok"
    return "partial"


# --- Liquidité nette --------------------------------------------------------

NET_LIQUIDITY_SERIES: dict[str, str] = {
    "balance_sheet": "WALCL",
    "tga": "WDTGAL",
    "rrp": "RRPONTSYD",
}
NET_LIQUIDITY_UNIT = "millions_usd"
# RRPONTSYD est publiée en MILLIARDS, WALCL et WDTGAL en MILLIONS (mesuré sur
# les fiches FRED). Oublier la conversion au 2023-01-04 aurait retranché
# 2 229,5 M$ au lieu de 2 229 542 M$ : 8 125 579 M$ servis au lieu de
# 5 898 267 M$, soit 2,23 billions de dollars de trop.
RRP_BILLIONS_TO_MILLIONS = 1000.0
# Première date servie par la série longue. Mesuré sur tout l'historique :
# avant la facilité ON RRP permanente (fin 2013), `RRPONTSYD` n'a de valeur
# que les jours d'opération — 4 mercredis alignés sur 53 en 2003, 0 de 2004 à
# 2006, 16 sur 52 en 2013, puis 50 à 53 par an dès 2014. Un « . » y signifie
# « pas d'opération », que la doctrine `null ≠ 0` interdit de lire comme zéro.
# Avant 2014, la série serait donc un gruyère : on la refuse en 422.
NET_LIQUIDITY_MIN_START = date(2014, 1, 1)
NET_LIQUIDITY_DEFAULT_YEARS = 2
NET_LIQUIDITY_METHOD = (
    "WALCL (niveau du mercredi, M$) - WDTGAL (TGA, niveau du mercredi, M$) - "
    "RRPONTSYD (ON RRP du même mercredi, Md$ convertis en M$). Une semaine sans "
    "les trois valeurs au MÊME mercredi est écartée, jamais complétée par report."
)


def compute_net_liquidity(
    balance_sheet: Iterable[tuple[date, float]],
    tga: Iterable[tuple[date, float]],
    rrp: Iterable[tuple[date, float]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Série de liquidité nette sur les mercredis où les trois valeurs existent.

    Rend `(points, dates_écartées)`. Chaque point porte ses trois composantes
    en millions de dollars, pour que la soustraction reste vérifiable.

    Aucun report de valeur : mesuré sur 297 mercredis depuis 2021, l'ON RRP
    manque 3 fois (2024-06-19, 2024-12-25, 2025-01-01, jours fériés). Prendre
    la valeur de la veille soustrairait une opération d'un autre jour.
    """
    tga_by = dict(tga)
    rrp_by = dict(rrp)
    points: list[dict[str, Any]] = []
    skipped: list[str] = []
    for d, assets in sorted(balance_sheet):
        t = tga_by.get(d)
        r = rrp_by.get(d)
        if t is None or r is None:
            skipped.append(d.isoformat())
            continue
        rrp_m = r * RRP_BILLIONS_TO_MILLIONS
        points.append(
            {
                "date": d.isoformat(),
                "value": round(assets - t - rrp_m, 3),
                "balance_sheet": assets,
                "tga": t,
                "rrp": round(rrp_m, 3),
            }
        )
    return points, skipped


def build_net_liquidity_indicator(
    points: list[dict[str, Any]], skipped: list[str]
) -> dict[str, Any] | None:
    """Indicateur de la forme du tableau de bord, plus composantes et méthode."""
    history = [(date.fromisoformat(p["date"]), p["value"]) for p in points]
    indicator = build_enriched_indicator(history, is_rate_like=False)
    if indicator is None:
        return None
    last = points[-1]
    indicator.update(
        {
            "series_id": None,
            "label": "Liquidité nette de la Fed (bilan - TGA - ON RRP)",
            "unit": NET_LIQUIDITY_UNIT,
            "frequency": "weekly",
            "history_sampling": "native",
            "components": {
                "balance_sheet": last["balance_sheet"],
                "tga": last["tga"],
                "rrp": last["rrp"],
            },
            "component_series": dict(NET_LIQUIDITY_SERIES),
            "method": NET_LIQUIDITY_METHOD,
            "dates_skipped": skipped,
        }
    )
    return indicator


# --- Courbe à une date --------------------------------------------------------

# Maturité → clé du registre. Ordre croissant.
CURVE_TENORS: tuple[tuple[str, str, float], ...] = (
    ("1M", "TREASURY_1M", 1 / 12),
    ("3M", "TREASURY_3M", 0.25),
    ("6M", "TREASURY_6M", 0.5),
    ("1Y", "TREASURY_1Y", 1.0),
    ("2Y", "TREASURY_2Y", 2.0),
    ("3Y", "TREASURY_3Y", 3.0),
    ("5Y", "TREASURY_5Y", 5.0),
    ("7Y", "TREASURY_7Y", 7.0),
    ("10Y", "TREASURY_10Y", 10.0),
    ("20Y", "TREASURY_20Y", 20.0),
    ("30Y", "TREASURY_30Y", 30.0),
)
REAL_CURVE_TENORS: tuple[tuple[str, str, float], ...] = (
    ("5Y", "TIPS_5Y", 5.0),
    ("10Y", "TIPS_10Y", 10.0),
    ("30Y", "TIPS_30Y", 30.0),
)
# La date de référence est lue sur le 10 ans : c'est la maturité dont
# l'historique FRED est continu depuis 1962 (le 20 ans a un trou 1987-1993,
# le 30 ans 2002-2006, le 1 mois ne commence qu'en 2001).
CURVE_REFERENCE_KEY = "TREASURY_10Y"
CURVE_COMPARISONS: tuple[tuple[str, int], ...] = (("1m_ago", 1), ("1y_ago", 12))


def _reference_date(
    reference: list[tuple[date, float]], target: date
) -> date | None:
    found = find_value_at_or_before(reference, target)
    return found[0] if found else None


def _curve_at(
    tenors: tuple[tuple[str, str, float], ...],
    histories: dict[str, dict[date, float]],
    on: date,
) -> tuple[list[dict[str, Any]], list[str]]:
    points: list[dict[str, Any]] = []
    missing: list[str] = []
    for label, key, years in tenors:
        value = histories.get(key, {}).get(on)
        if value is None:
            missing.append(label)
        points.append({"tenor": label, "years": years, "value": value})
    return points, missing


def build_curve(
    histories: dict[str, list[tuple[date, float]]],
    requested: date | None = None,
) -> dict[str, Any] | None:
    """Courbe nominale (et réelle) à une date, et aux dates de comparaison.

    Les dates sont ALIGNÉES : chaque courbe est lue à UNE date de séance,
    prise sur le 10 ans (dernière séance au plus tard à la date visée). Une
    maturité sans valeur ce jour-là sort à `null` et est nommée dans
    `missing_tenors` — jamais complétée par la valeur d'un autre jour, qui
    mélangerait deux séances dans une même courbe.
    """
    reference = sorted(histories.get(CURVE_REFERENCE_KEY) or [])
    if not reference:
        return None
    as_of = _reference_date(reference, requested or reference[-1][0])
    if as_of is None:
        return None
    by_key = {k: dict(v) for k, v in histories.items()}

    curves: dict[str, Any] = {}
    targets: list[tuple[str, date | None, date | None]] = [
        ("as_of", as_of, as_of)
    ]
    for name, months in CURVE_COMPARISONS:
        wanted = shift_months(as_of, months)
        targets.append((name, wanted, _reference_date(reference, wanted)))

    for name, wanted, on in targets:
        if on is None:
            curves[name] = {
                "date": None,
                "target_date": wanted.isoformat() if wanted else None,
                "nominal": [],
                "real": [],
                "missing_tenors": [t for t, _, _ in CURVE_TENORS],
                "unavailable_reason": "no_observation_before_target",
            }
            continue
        nominal, missing = _curve_at(CURVE_TENORS, by_key, on)
        real, missing_real = _curve_at(REAL_CURVE_TENORS, by_key, on)
        curves[name] = {
            "date": on.isoformat(),
            "target_date": wanted.isoformat() if wanted else None,
            "nominal": nominal,
            "real": real,
            "missing_tenors": missing,
            "missing_real_tenors": missing_real,
        }

    def _get(curve: dict[str, Any], tenor: str) -> float | None:
        for p in curve.get("nominal", []):
            if p["tenor"] == tenor:
                return p["value"]
        return None

    now = curves["as_of"]
    spreads: dict[str, float | None] = {}
    for label, long_t, short_t in (("10Y_2Y", "10Y", "2Y"), ("10Y_3M", "10Y", "3M")):
        lv, sv = _get(now, long_t), _get(now, short_t)
        spreads[label] = round(lv - sv, 4) if lv is not None and sv is not None else None

    return {
        "as_of": now["date"],
        "requested_date": requested.isoformat() if requested else None,
        # D268 : une unité PAR BLOC. Ce champ-ci couvrait les DEUX, et les deux
        # n'ont pas la même : les rendements sont des pourcents par an, les
        # écarts sont des POINTS de pourcentage. Mesuré sur le payload du
        # 2026-12-22, et vérifiable depuis lui seul : 10Y 5,02 et 2Y 4,85
        # donnent `10Y_2Y: 0,17`, qui est une différence. Les valeurs ne
        # bougent pas — c'est l'étiquette qui était fausse.
        "unit": "percent",
        "curves_unit": "percent",
        "spreads_unit": unit_labels.difference_unit("percent"),
        "reference_tenor": "10Y",
        "curves": curves,
        # Écarts recalculés sur la courbe servie, à la même séance. FRED publie
        # aussi T10Y2Y / T10Y3M : mêmes valeurs aux arrondis près.
        "spreads": spreads,
    }


# --- Calendrier de publications ------------------------------------------------

# Publications suivies, par identifiant de release FRED. Identifiants MESURÉS
# sur les fiches des séries (lien « release calendar ») le 2026-09-17.
#
# Écartée : `101` (FOMC Press Release). Mesuré sur le calendrier FRED, elle
# apparaît CHAQUE JOUR — c'est un flux de données, pas le calendrier des
# réunions. La servir ferait croire à une décision de la Fed quotidienne.
TRACKED_RELEASES: dict[int, tuple[str, str]] = {
    10: ("CPI", "Indice des prix à la consommation (CPI)"),
    46: ("PPI", "Indice des prix à la production (PPI)"),
    50: ("EMPLOYMENT", "Rapport sur l'emploi (NFP, chômage)"),
    53: ("GDP", "Produit intérieur brut (PIB)"),
    54: ("PCE", "Revenus et dépenses des ménages (PCE)"),
    9: ("RETAIL_SALES", "Ventes de détail (estimation avancée)"),
    192: ("JOLTS", "Offres d'emploi et rotation (JOLTS)"),
    180: ("JOBLESS_CLAIMS", "Inscriptions hebdomadaires au chômage"),
    13: ("INDUSTRIAL_PRODUCTION", "Production industrielle et utilisation des capacités (G.17)"),
    91: ("CONSUMER_SENTIMENT", "Confiance des consommateurs (Université du Michigan)"),
    27: ("HOUSING_STARTS", "Mises en chantier (New Residential Construction)"),
}

CALENDAR_DEFAULT_DAYS = 30
CALENDAR_MAX_DAYS = 90
# `releases/dates` rend au plus 1 000 lignes par appel, TOUTES publications
# confondues : mesuré, le calendrier FRED de septembre 2026 en compte 870 (les
# séries quotidiennes y publient chaque jour). 90 jours tiennent en 3 pages.
CALENDAR_PAGE_SIZE = 1000
CALENDAR_MAX_PAGES = 3


def build_calendar(
    rows: Iterable[dict[str, Any]],
    start: date,
    end: date,
    today: date,
) -> list[dict[str, Any]]:
    """Filtre les dates de publication sur `TRACKED_RELEASES`, triées.

    Une ligne sans identifiant ou sans date lisible est ignorée ; une date hors
    de la fenêtre aussi (FRED borne par la période « temps réel », on
    revérifie).
    """
    seen: set[tuple[int, str]] = set()
    out: list[dict[str, Any]] = []
    for row in rows:
        try:
            rid = int(row.get("release_id"))
            d = date.fromisoformat(str(row.get("date"))[:10])
        except (TypeError, ValueError):
            continue
        if rid not in TRACKED_RELEASES or not (start <= d <= end):
            continue
        if (rid, d.isoformat()) in seen:
            continue
        seen.add((rid, d.isoformat()))
        key, label = TRACKED_RELEASES[rid]
        out.append(
            {
                "date": d.isoformat(),
                "days_ahead": (d - today).days,
                "release_id": rid,
                "key": key,
                "label": label,
                "fred_name": row.get("release_name"),
            }
        )
    out.sort(key=lambda x: (x["date"], x["release_id"]))
    return out


def calendar_window(today: date, days: int) -> tuple[date, date]:
    return today, today + timedelta(days=days)
